import asyncio
import json
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlencode

import httpx
import psycopg
from alembic import command
from alembic.config import Config
from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import IntegrityError

from app import memory, rag, workflow
from app.config import settings
from app.database import Approval, Document, Event, Integration, Memory, Quota, Session, Task, Todo, User, now, record, uid
from app.integrations import GOOGLE_AUTH, SCOPES, get_grant, google_available, google_exchange, put_grant
from app.providers import Provider
from app.security import COOKIE, authenticate, contains_secret, digest, issue, passwords, quota, redact, verify_password
from app.tools import REGISTRY

cfg = settings()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("nexus.api")
ROOT = Path(__file__).resolve().parents[1]


async def worker(app, graph):
    jobs = app.state.jobs
    cleanup_at = now()
    try:
        while True:
            with Session.begin() as db:
                if now() >= cleanup_at:
                    db.execute(delete(Quota).where(Quota.expires_at < now()))
                    db.execute(delete(Memory).where(Memory.expires_at < now()))
                    db.execute(delete(User).where(User.demo.is_(True), User.created_at < now() - timedelta(days=1)))
                    cleanup_at = now() + timedelta(minutes=10)
                if "document" not in jobs:
                    doc = db.scalar(select(Document).where(Document.status == "queued").order_by(Document.created_at).limit(1))
                    if doc:
                        doc.status, doc.progress = "processing", 15
                else:
                    doc = None
                active_tasks = [key for key in jobs if key != "document"]
                free = 2 - len(active_tasks)
                pending = db.scalars(select(Task.id).where(
                    Task.status.in_(["queued", "scheduled"]), (Task.scheduled_at.is_(None) | (Task.scheduled_at <= now())),
                    Task.id.not_in(active_tasks),
                ).order_by(Task.created_at).limit(free)).all() if free else []
                if pending:
                    db.execute(update(Task).where(Task.id.in_(pending), Task.status == "scheduled").values(status="queued"))
            if doc:
                jobs["document"] = asyncio.create_task(asyncio.to_thread(rag.ingest, doc.id))
            for task_id in pending:
                jobs[task_id] = asyncio.create_task(workflow.run(graph, task_id))
            for key, job in list(jobs.items()):
                if job.done():
                    if not job.cancelled() and job.exception():
                        logger.error("background_job_failed id=%s error=%s", key, type(job.exception()).__name__)
                    jobs.pop(key)
            await asyncio.sleep(0.25)
    finally:
        running = list(jobs.values())
        for job in running:
            job.cancel()
        await asyncio.gather(*running, return_exceptions=True)


async def run_scheduler(app):
    async def start():
        manager = (AsyncPostgresSaver.from_conn_string(cfg.psycopg_url) if cfg.postgres
                   else AsyncSqliteSaver.from_conn_string(cfg.checkpoint_path))
        async with manager as saver:
            await saver.setup()
            graph = workflow.compile_graph(saver)
            with Session.begin() as db:
                db.execute(update(Task).where(Task.status == "running").values(status="queued"))
                db.execute(update(Document).where(Document.status == "processing")
                           .values(status="queued", progress=0))
            await worker(app, graph)

    if not cfg.postgres:
        await start()
        return
    # During a rolling deploy both HTTP servers may accept requests. The Postgres session
    # lock keeps one scheduler active and releases automatically when that process exits.
    async with await psycopg.AsyncConnection.connect(cfg.psycopg_url, autocommit=True) as connection:
        while True:
            cursor = await connection.execute("SELECT pg_try_advisory_lock(61490025)")
            result = await cursor.fetchone()
            if result and result[0]:
                await start()
                return
            await asyncio.sleep(1)


@asynccontextmanager
async def lifespan(app):
    if cfg.auto_migrate:
        command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    app.state.jobs = {}
    loop = asyncio.create_task(run_scheduler(app))
    app.state.scheduler = loop
    try:
        yield
    finally:
        loop.cancel()
        result = (await asyncio.gather(loop, return_exceptions=True))[0]
        if isinstance(result, Exception):
            logger.error("scheduler_failed error=%s", type(result).__name__)


app = FastAPI(title="NEXUS AI API", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[cfg.frontend_url], allow_credentials=True,
                   allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["*"])


@app.exception_handler(RequestValidationError)
async def validation_error(_request, exc):
    return JSONResponse({"detail": [
        {"loc": error["loc"], "type": error["type"], "msg": error["msg"]}
        for error in exc.errors()
    ]}, status_code=422)


@app.middleware("http")
async def limit_request(request, call_next):
    if request.method in {"POST", "PATCH", "DELETE"}:
        origin = request.headers.get("origin")
        if origin and origin != cfg.frontend_url:
            return JSONResponse({"detail": "Origin is not allowed."}, status_code=403)
        try:
            length = int(request.headers.get("content-length", "0"))
        except ValueError:
            return JSONResponse({"detail": "Invalid content length."}, status_code=400)
        maximum = cfg.max_upload_mb * 1024 * 1024 + 16_384 if request.url.path == "/api/documents/upload" else 96_000
        if length > maximum:
            return JSONResponse({"detail": "Request exceeds the upload limit."}, status_code=413)
        original_receive = request.receive
        total = 0

        async def bounded_receive():
            nonlocal total
            message = await original_receive()
            total += len(message.get("body", b""))
            if total > maximum:
                raise HTTPException(413, "Request exceeds the upload limit.")
            return message

        request._receive = bounded_receive
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store, no-transform"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Credentials(Body):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    password: str = Field(min_length=10, max_length=128)


class Objective(Body):
    objective: str = Field(min_length=2, max_length=6000)
    document_ids: list[str] = Field(default_factory=list, max_length=12)
    use_memory: bool = False
    workspace: Literal["command", "coding"] = "command"
    language: str = Field(default="python", max_length=24)
    tool: str | None = Field(default=None, max_length=50)
    arguments: dict[str, Any] = Field(default_factory=dict)
    parent_task: str | None = None
    scheduled_at: datetime | None = None

    @field_validator("scheduled_at")
    @classmethod
    def timezone_required(cls, dt):
        if dt is not None and dt.tzinfo is None:
            raise ValueError("Scheduled time requires a time zone.")
        return dt


class MemoryInput(Body):
    category: Literal["long-term", "episodic", "semantic"] = "long-term"
    content: str = Field(min_length=3, max_length=3000)


class Preferences(Body):
    disabled_tools: list[str] = Field(default_factory=list, max_length=30)
    retention_days: int = Field(default=90, ge=1, le=3650)
    theme: Literal["midnight", "contrast"] = "midnight"
    model: str | None = Field(default=None, max_length=120)


class Edited(Body):
    arguments: dict[str, Any]


class TodoChange(Body):
    done: bool


def timestamp(value):
    return value.isoformat() + "Z" if value else None


def account(user):
    return {"id": user.id, "email": user.email if not user.demo else "Demo workspace",
            "demo": user.demo, "preferences": user.preferences}


def cookie(response, user):
    minutes = 45 if user.demo else 30
    response.set_cookie(COOKIE, issue(user, minutes), max_age=minutes * 60, httponly=True,
                        secure=cfg.environment == "production", samesite="lax", path="/")
    return account(user)


def client_key(request):
    return request.client.host if request.client else "unknown"


def owns(db, model, object_id, user):
    result = db.scalar(select(model).where(model.id == object_id, model.owner_id == user.id))
    if result is None:
        raise HTTPException(404, "Resource not found.")
    return result


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    try:
        with Session() as db:
            db.execute(text("SELECT 1"))
        if app.state.scheduler.done():
            raise RuntimeError()
    except Exception:
        raise HTTPException(503, "Workspace scheduler or database unavailable.") from None
    return {"status": "ready", "database": "postgresql" if cfg.postgres else "sqlite"}


@app.get("/api/config")
def public_config():
    return {"demo": cfg.demo_mode, "max_upload_mb": cfg.max_upload_mb}


@app.post("/api/auth/register", status_code=201)
def register(body: Credentials, request: Request, response: Response):
    quota("register", client_key(request), 8, 3600)
    stored = User(email=body.email.lower(), password_hash=passwords.hash(body.password), preferences={})
    with Session() as db:
        db.add(stored)
        try:
            db.commit()
        except IntegrityError:
            raise HTTPException(409, "This account already exists.") from None
    return cookie(response, stored)


@app.post("/api/auth/login")
def login(body: Credentials, request: Request, response: Response):
    quota("login", client_key(request), 25, 900)
    quota("login-account", body.email.lower(), 8, 900)
    with Session() as db:
        user = db.scalar(select(User).where(User.email == body.email.lower()))
    if not verify_password(user, body.password):
        raise HTTPException(401, "Email or password is incorrect.")
    return cookie(response, user)


@app.post("/api/auth/demo")
def demo(request: Request, response: Response):
    if not cfg.demo_mode:
        raise HTTPException(404, "Demo mode is disabled.")
    quota("demo-sessions", client_key(request), 12, 3600)
    ident = uid()
    user = User(id=ident, email=f"{ident}@demo.nexus.invalid", password_hash="disabled", demo=True)
    with Session.begin() as db:
        db.add(user)
        db.flush()
        for filename, media, payload in [
            ("Cooling Study.md", "text/markdown",
             "# Urban heat field notes\nA simulated classroom dataset compares shaded and exposed urban locations.\n"
             "# Methods\nSix sensors collected hourly observations from 10:00 to 16:00 across three clear days.\n"
             "# Findings\nMedian surface temperature was 36 °C on exposed pavement and 28 °C under trees. "
             "Air temperature differences were smaller at 1.5 °C.\n"
             "# Limitations\nThree days at one location cannot represent an entire city. This document is sample data."),
            ("Study Tracker.csv", "text/csv", "subject,hours,score\nBiology,3,85\nPhysics,4,90\nMath,5,94\n"),
        ]:
            raw = payload.encode()
            db.add(Document(owner_id=ident, filename=filename, media_type=media, size=len(raw), raw=raw))
        db.add(Memory(owner_id=ident, category="long-term", content="Demo preference: use concise research summaries.",
                      fingerprint=memory.fingerprint("Demo preference: use concise research summaries."),
                      expires_at=now() + timedelta(days=1)))
    return cookie(response, user)


@app.post("/api/auth/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE, path="/", secure=cfg.environment == "production", samesite="lax")
    return {"signed_out": True}


@app.get("/api/auth/me")
def me(user=Depends(authenticate)):
    return account(user)


@app.patch("/api/settings")
async def preferences(body: Preferences, user=Depends(authenticate)):
    if any(value not in REGISTRY for value in body.disabled_tools):
        raise HTTPException(422, "A tool selection is unknown.")
    if body.model and body.model not in (await Provider().discover())["available"]:
        raise HTTPException(422, "Select an installed model.")
    with Session.begin() as db:
        saved = db.get(User, user.id)
        saved.preferences = body.model_dump()
        return account(saved)


def task_view(row):
    return {"id": row.id, "objective": row.objective, "status": row.status, "plan": row.plan, "answer": row.answer,
            "citations": row.citations, "error": row.error, "created_at": timestamp(row.created_at),
            "scheduled_at": timestamp(row.scheduled_at), "started_at": timestamp(row.started_at),
            "finished_at": timestamp(row.finished_at), "workspace": row.inputs.get("workspace", "command")}


@app.post("/api/chat", status_code=202)
@app.post("/api/tasks", status_code=202)
def create_task(body: Objective, user=Depends(authenticate)):
    if contains_secret(body.objective) or contains_secret(body.arguments):
        raise HTTPException(422, "Remove credentials before submitting this task.")
    schedule = body.scheduled_at.astimezone(timezone.utc).replace(tzinfo=None) if body.scheduled_at else None
    if schedule and (user.demo or schedule > now() + timedelta(days=30)):
        raise HTTPException(422, "Scheduling is available to signed-in accounts up to 30 days ahead.")
    if body.tool:
        tool = REGISTRY.get(body.tool)
        if not tool or not workflow.authorized(user.id, tool):
            raise HTTPException(403, "Tool is unavailable for this account.")
        try:
            body.arguments = tool.inputs.model_validate(body.arguments).model_dump(mode="json")
        except ValidationError as exc:
            raise HTTPException(422, exc.errors(include_context=False, include_input=False)) from None
    elif body.arguments:
        raise HTTPException(422, "Choose a tool for structured arguments.")
    quota("tasks", user.id, cfg.demo_daily_tasks if user.demo else cfg.max_daily_tasks, 86400)
    with Session.begin() as db:
        argument_docs = body.arguments.get("document_ids", [])
        if body.arguments.get("document_id"):
            argument_docs = [*argument_docs, body.arguments["document_id"]]
        for doc_id in set(body.document_ids + argument_docs):
            doc = owns(db, Document, doc_id, user)
            if doc.status != "ready":
                raise HTTPException(409, "Wait until selected attachments are indexed.")
        inputs = body.model_dump(mode="json", exclude={"objective", "scheduled_at", "parent_task"})
        inputs["model"] = user.preferences.get("model")
        if body.parent_task:
            previous = owns(db, Task, body.parent_task, user)
            inputs["context"] = redact((previous.objective + "\n" + (previous.answer or ""))[:3000])
        if body.use_memory and user.demo:
            inputs["use_memory"] = False
        task = Task(id=uid(), owner_id=user.id, objective=body.objective, inputs=inputs, scheduled_at=schedule,
                    status="scheduled" if schedule and schedule > now() else "queued")
        db.add(task)
        db.flush()
        record(db, task.id, task.status, agent="Supervisor", message="Scheduled task" if task.status == "scheduled" else "Received objective")
        return task_view(task)


@app.get("/api/tasks")
def list_tasks(user=Depends(authenticate)):
    with Session() as db:
        return [task_view(row) for row in db.scalars(select(Task).where(Task.owner_id == user.id)
                .order_by(Task.created_at.desc()).limit(100))]


@app.get("/api/tasks/{task_id}")
def get_task(task_id: str, user=Depends(authenticate)):
    with Session() as db:
        return task_view(owns(db, Task, task_id, user))


@app.post("/api/tasks/{task_id}/cancel")
def cancel(task_id: str, user=Depends(authenticate)):
    with Session.begin() as db:
        task = owns(db, Task, task_id, user)
        if task.status in workflow.TERMINAL:
            return task_view(task)
        task.status, task.finished_at, task.updated_at = "cancelled", now(), now()
        db.execute(update(Approval).where(Approval.task_id == task_id, Approval.status == "pending")
                   .values(status="cancelled", decided_at=now()))
        record(db, task_id, "cancelled", message="Task cancelled", agent="Supervisor")
        return task_view(task)


def event_view(row):
    return {"id": row.id, "kind": row.kind, "data": row.data, "created_at": timestamp(row.created_at)}


@app.get("/api/tasks/{task_id}/stream")
async def stream(task_id: str, request: Request, after: int = 0, user=Depends(authenticate)):
    with Session() as db:
        owns(db, Task, task_id, user)
    last_id = request.headers.get("last-event-id", "")
    cursor = max(after, int(last_id)) if last_id.isdigit() and len(last_id) < 16 else max(0, after)

    async def generate():
        nonlocal cursor
        ticks = 0
        while ticks < 195 and not await request.is_disconnected():
            with Session() as db:
                rows = db.scalars(select(Event).where(Event.task_id == task_id, Event.id > cursor)
                                  .order_by(Event.id).limit(100)).all()
                current = db.get(Task, task_id)
            for row in rows:
                cursor = row.id
                yield f"id: {row.id}\ndata: {json.dumps(event_view(row))}\n\n"
            if current is None or current.status in workflow.TERMINAL and len(rows) < 100:
                yield "event: end\ndata: {}\n\n"
                break
            if not rows and ticks % 20 == 0:
                yield ": heartbeat\n\n"
            await asyncio.sleep(0.3)
            ticks += 1

    return StreamingResponse(generate(), media_type="text/event-stream", headers={
        "X-Accel-Buffering": "no", "Cache-Control": "no-cache, no-transform",
    })


@app.get("/api/agents")
def agents(_user=Depends(authenticate)):
    return workflow.AGENTS


@app.get("/api/tools")
def tools(user=Depends(authenticate)):
    return [tool.info() | {"enabled": workflow.authorized(user.id, tool)} for tool in REGISTRY.values()]


@app.get("/api/approvals")
def approvals(user=Depends(authenticate)):
    with Session() as db:
        return [workflow.approval_details(row) for row in db.scalars(
            select(Approval).where(Approval.owner_id == user.id).order_by(Approval.created_at.desc()).limit(100))]


def decide(approval_id, status, user):
    with Session.begin() as db:
        row = owns(db, Approval, approval_id, user)
        if row.status == status:
            return workflow.approval_details(row)
        if row.status != "pending":
            raise HTTPException(409, "This request has already been resolved.")
        task = owns(db, Task, row.task_id, user)
        if task.status != "waiting_approval":
            raise HTTPException(409, "The task is no longer waiting for a decision.")
        changed = db.execute(update(Approval).where(Approval.id == approval_id, Approval.status == "pending",
                            Approval.binding == row.binding).values(status=status, decided_at=now())).rowcount
        if not changed:
            raise HTTPException(409, "The request changed. Reload the exact arguments before approving.")
        db.execute(update(Task).where(Task.id == row.task_id, Task.status == "waiting_approval")
                   .values(status="queued", updated_at=now()))
        record(db, row.task_id, "approval_decided", approval_id=row.id, decision=status, tool=row.tool,
               message=f"Approval {status}")
        return workflow.approval_details(row)


@app.post("/api/approvals/{approval_id}/approve")
def approve(approval_id: str, user=Depends(authenticate)):
    return decide(approval_id, "approved", user)


@app.post("/api/approvals/{approval_id}/reject")
def reject(approval_id: str, user=Depends(authenticate)):
    return decide(approval_id, "rejected", user)


@app.patch("/api/approvals/{approval_id}")
def edit_approval(approval_id: str, body: Edited, user=Depends(authenticate)):
    with Session.begin() as db:
        row = owns(db, Approval, approval_id, user)
        if row.status != "pending":
            raise HTTPException(409, "Only pending approvals can be edited.")
        try:
            args = REGISTRY[row.tool].inputs.model_validate(body.arguments).model_dump(mode="json")
        except ValidationError as exc:
            raise HTTPException(422, exc.errors(include_input=False, include_context=False)) from None
        if contains_secret(args):
            raise HTTPException(422, "Remove credentials from the arguments.")
        binding = workflow.approval_binding(user.id, row.task_id, row.step, row.tool, args)
        new_id = uid()
        # Change the identifier as well as the binding so a stale approval click cannot authorize edited inputs.
        changed = db.execute(update(Approval).where(Approval.id == approval_id, Approval.status == "pending",
                            Approval.binding == row.binding).values(id=new_id, args=args, binding=binding)).rowcount
        if not changed:
            raise HTTPException(409, "This approval was already updated.")
        edited = db.get(Approval, new_id)
        record(db, row.task_id, "approval", approval_id=new_id, risk=row.risk, tool=row.tool, step=row.step,
               message="Request edited; review the new arguments")
        return workflow.approval_details(edited)


def doc_view(row):
    return {"id": row.id, "filename": row.filename, "size": row.size, "media_type": row.media_type, "status": row.status,
            "progress": row.progress, "error": row.error, "created_at": timestamp(row.created_at)}


@app.post("/api/documents/upload", status_code=202)
async def upload(file: UploadFile = File(...), user=Depends(authenticate)):
    quota("uploads", user.id, 12 if user.demo else 40, 3600)
    maximum = min(cfg.max_upload_mb, 2) if user.demo else cfg.max_upload_mb
    payload = await file.read(maximum * 1024 * 1024 + 1)
    await file.close()
    if len(payload) > maximum * 1024 * 1024:
        raise HTTPException(413, f"File exceeds the {maximum} MB limit.")
    try:
        rag.validate(file.filename or "", file.content_type or "", payload)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    with Session.begin() as db:
        count = db.scalar(select(func.count()).select_from(Document).where(Document.owner_id == user.id))
        if count >= (5 if user.demo else cfg.max_documents):
            raise HTTPException(429, "Document limit reached.")
        doc = Document(owner_id=user.id, filename=redact(file.filename), media_type=file.content_type or "",
                       size=len(payload), raw=payload)
        db.add(doc)
        db.flush()
        return doc_view(doc)


@app.get("/api/documents")
def documents(user=Depends(authenticate)):
    with Session() as db:
        return [doc_view(row) for row in db.scalars(select(Document).where(Document.owner_id == user.id)
                         .order_by(Document.created_at.desc()))]


@app.get("/api/documents/search")
def document_search(q: str, document_id: str | None = None, user=Depends(authenticate)):
    if not 2 <= len(q) <= 600:
        raise HTTPException(422, "Use a search phrase between 2 and 600 characters.")
    return rag.search(user.id, q, [document_id] if document_id else [])


@app.get("/api/documents/{document_id}")
def document_preview(document_id: str, user=Depends(authenticate)):
    with Session() as db:
        row = owns(db, Document, document_id, user)
        payload = doc_view(row) | {"passages": rag.preview(user.id, [document_id])}
        if row.raw and row.filename.lower().endswith((".py", ".js", ".ts", ".json")):
            payload["source"] = redact(row.raw.decode("utf-8-sig"))[:20_000]
        return payload


@app.delete("/api/documents/{document_id}", status_code=204)
def delete_document(document_id: str, user=Depends(authenticate)):
    with Session.begin() as db:
        db.delete(owns(db, Document, document_id, user))


@app.get("/api/memory")
def list_memory(q: str = "", user=Depends(authenticate)):
    if q.strip():
        if len(q) > 600:
            raise HTTPException(422, "Search query is too long.")
        return memory.retrieve(user.id, q, limit=80)
    with Session() as db:
        return [memory.serialize(row) for row in db.scalars(select(Memory).where(
            Memory.owner_id == user.id, Memory.expires_at > now()).order_by(Memory.created_at.desc()).limit(250))]


@app.get("/api/memory/export")
def export_memory(user=Depends(authenticate)):
    return JSONResponse(list_memory(user=user), headers={"Content-Disposition": 'attachment; filename="nexus-memory.json"'})


@app.post("/api/memory", status_code=201)
def add_memory(body: MemoryInput, user=Depends(authenticate)):
    quota("memory-writes", user.id, 15 if user.demo else 100, 3600)
    try:
        return memory.serialize(memory.save(user.id, body.category, body.content))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.patch("/api/memory/{memory_id}")
def edit_memory(memory_id: str, body: MemoryInput, user=Depends(authenticate)):
    if contains_secret(body.content):
        raise HTTPException(422, "Remove credentials before saving memory.")
    with Session() as db:
        row = owns(db, Memory, memory_id, user)
        row.category, row.content, row.fingerprint = body.category, body.content, memory.fingerprint(body.content)
        try:
            db.commit()
        except IntegrityError:
            raise HTTPException(409, "A duplicate memory exists.") from None
        return memory.serialize(row)


@app.delete("/api/memory/{memory_id}", status_code=204)
def delete_memory(memory_id: str, user=Depends(authenticate)):
    with Session.begin() as db:
        db.delete(owns(db, Memory, memory_id, user))


@app.get("/api/todos")
def todos(user=Depends(authenticate)):
    with Session() as db:
        return [{"id": row.id, "title": row.title, "done": row.done, "due": row.due}
                for row in db.scalars(select(Todo).where(Todo.owner_id == user.id).order_by(Todo.created_at.desc()).limit(100))]


@app.patch("/api/todos/{todo_id}")
def update_todo(todo_id: str, body: TodoChange, user=Depends(authenticate)):
    with Session.begin() as db:
        row = owns(db, Todo, todo_id, user)
        row.done = body.done
        return {"id": row.id, "title": row.title, "done": row.done, "due": row.due}


@app.get("/api/analytics")
def analytics(user=Depends(authenticate)):
    from collections import Counter

    since = now() - timedelta(days=30)
    with Session() as db:
        tasks = db.scalars(select(Task).where(Task.owner_id == user.id, Task.created_at >= since)).all()
        events = db.scalars(select(Event).join(Task).where(Task.owner_id == user.id, Event.created_at >= since)).all()
        approvals_ = db.scalars(select(Approval).where(Approval.owner_id == user.id, Approval.created_at >= since)).all()
    status = Counter(task.status for task in tasks)
    series = Counter(str(task.created_at.date()) for task in tasks)
    use = Counter(event.data.get("tool") for event in events if event.kind == "tool_started")
    elapsed = [(task.finished_at - task.started_at).total_seconds() * 1000 for task in tasks
               if task.finished_at and task.started_at]
    reviews = sum(row.status in {"approved", "rejected"} for row in approvals_)
    evaluation_path = ROOT / "evaluation" / "results.json"
    return {"counts": dict(status), "total": len(tasks),
            "completion_rate": round(100 * status["completed"] / len(tasks), 1) if tasks else 0,
            "error_rate": round(100 * status["failed"] / len(tasks), 1) if tasks else 0,
            "approval_rate": round(100 * sum(row.status == "approved" for row in approvals_) / reviews, 1) if reviews else 0,
            "latency_ms": round(sum(elapsed) / len(elapsed)) if elapsed else 0,
            "tools": [{"name": name, "count": count} for name, count in use.most_common()],
            "series": [{"date": date, "count": count} for date, count in sorted(series.items())],
            "memory_retrievals": use["memory_retrieve"],
            "output_tokens": sum(event.data.get("output_tokens", 0) for event in events if event.kind == "model_usage"),
            "evaluation": json.loads(evaluation_path.read_text()) if evaluation_path.exists() else None}


@app.get("/api/models")
async def models(_user=Depends(authenticate)):
    return await Provider().discover()


@app.get("/api/integrations")
def integrations(user=Depends(authenticate)):
    return {"google_available": google_available() and not user.demo,
            "google_connected": bool(get_grant(user.id)) if not user.demo else False,
            "sandbox_available": bool(cfg.sandbox_url) and not user.demo,
            "search_provider": "Brave Search" if cfg.search_api_key else "Wikipedia",
            "embedding_model": cfg.embedding_model}


@app.get("/api/integrations/google/connect")
def google_connect(request: Request, user=Depends(authenticate)):
    if user.demo or not google_available():
        raise HTTPException(403, "Google OAuth configuration is required.")
    nonce = uid()
    expires = int(datetime.now(timezone.utc).timestamp()) + 600
    value = f"{nonce}.{expires}.{digest('oauth', user.id, nonce, expires)}"
    url = GOOGLE_AUTH + "?" + urlencode({"client_id": cfg.google_client_id, "redirect_uri": cfg.google_redirect_uri,
        "response_type": "code", "scope": SCOPES, "state": value, "access_type": "offline", "prompt": "consent"})
    response = RedirectResponse(url, status_code=303)
    response.set_cookie("nexus_google_state", value, max_age=600, httponly=True,
                        secure=cfg.environment == "production", samesite="lax", path="/")
    return response


@app.get("/api/integrations/google/callback")
async def google_callback(request: Request, state: str, code: str, user=Depends(authenticate)):
    import hmac

    valid = False
    parts = state.split(".")
    if len(parts) == 3 and parts[1].isdigit() and len(parts[1]) < 12:
        nonce, expiry, signature = parts
        valid = int(expiry) >= datetime.now(timezone.utc).timestamp() and hmac.compare_digest(
            signature, digest("oauth", user.id, nonce, int(expiry)))
    if user.demo or not google_available() or not valid or state != request.cookies.get("nexus_google_state"):
        raise HTTPException(403, "Invalid or expired OAuth state.")
    try:
        grant = await google_exchange({"grant_type": "authorization_code", "code": code,
                                      "redirect_uri": cfg.google_redirect_uri})
    except httpx.HTTPError:
        raise HTTPException(502, "Google could not complete OAuth.") from None
    refresh = grant.get("refresh_token")
    if not refresh:
        raise HTTPException(502, "Google did not issue an offline grant.")
    put_grant(user.id, {"refresh_token": refresh, "scope": grant.get("scope", "")})
    response = RedirectResponse(cfg.frontend_url + "/workspace?view=settings", status_code=303)
    response.delete_cookie("nexus_google_state")
    return response


@app.delete("/api/integrations/google", status_code=204)
def google_disconnect(user=Depends(authenticate)):
    with Session.begin() as db:
        db.execute(delete(Integration).where(Integration.owner_id == user.id, Integration.provider == "google"))
