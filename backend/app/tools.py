import ast
import base64
import math
import operator
import re
from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage
from typing import Any, Awaitable, Callable, Literal
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app import memory, rag
from app.config import settings
from app.database import Document, Session, Todo
from app.integrations import google_token


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Query(Inputs):
    query: str = Field(min_length=2, max_length=600)


class SearchDoc(Query):
    document_ids: list[str] = Field(default_factory=list, max_length=12)


class DocIds(Inputs):
    document_ids: list[str] = Field(min_length=1, max_length=12)


class DocId(Inputs):
    document_id: str = Field(min_length=36, max_length=36)


class Calculation(Inputs):
    expression: str = Field(min_length=1, max_length=180)


class Clock(Inputs):
    timezone: str = Field(default="UTC", max_length=60)


class Note(Inputs):
    category: Literal["long-term", "episodic", "semantic"] = "long-term"
    content: str = Field(min_length=3, max_length=3000)


class TaskInput(Inputs):
    title: str = Field(min_length=2, max_length=250)
    due: str | None = Field(default=None, max_length=32)


class SourceCode(Inputs):
    code: str = Field(default="", max_length=20_000)
    language: str = Field(default="python", max_length=30)
    document_ids: list[str] = Field(default_factory=list, max_length=12)


class Repository(Inputs):
    repository: str = Field(pattern=r"^[\w.-]{1,100}/[\w.-]{1,100}$")


class Email(Inputs):
    to: str = Field(pattern=r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$", max_length=254)
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=6000)

    @field_validator("subject")
    @classmethod
    def single_line(cls, value):
        if "\r" in value or "\n" in value:
            raise ValueError("The subject must be a single line.")
        return value


class Calendar(Inputs):
    title: str = Field(min_length=1, max_length=200)
    start: datetime
    end: datetime
    description: str = Field(default="", max_length=1500)

    @model_validator(mode="after")
    def times(self):
        if not self.start.tzinfo or not self.end.tzinfo or self.end <= self.start:
            raise ValueError("Provide time-zone offsets and an end after the start.")
        return self


class Sandbox(Inputs):
    code: str = Field(min_length=1, max_length=12_000)
    language: Literal["python", "javascript"] = "python"


class ToolOutput(BaseModel):
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)
    citations: list[dict[str, Any]] = Field(default_factory=list)


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    agent: str
    inputs: type[Inputs]
    run: Callable[..., Awaitable[ToolOutput]]
    risk: str = "low"
    permission: str = "workspace"
    destination: str = "NEXUS workspace"
    data: str = "Task arguments"
    consequence: str = "Read-only"
    demo: bool = True
    timeout: float | None = None

    def info(self):
        return {"name": self.name, "description": self.description, "agent": self.agent, "risk": self.risk,
                "permission": self.permission, "destination": self.destination, "data": self.data,
                "consequence": self.consequence, "demo": self.demo,
                "timeout": self.timeout or settings().tool_timeout_seconds,
                "input_schema": self.inputs.model_json_schema(), "output_schema": ToolOutput.model_json_schema()}


REGISTRY: dict[str, Tool] = {}


def register(name, description, agent, inputs, **metadata):
    def add(function):
        if name in REGISTRY:
            raise ValueError(f"Duplicate tool {name}")
        REGISTRY[name] = Tool(name, description, agent, inputs, function, **metadata)
        return function
    return add


@register("calculator", "Evaluate a bounded arithmetic expression", "Productivity", Calculation)
async def calculator(_owner, args, _key):
    operations = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
                  ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
                  ast.Mod: operator.mod, ast.Pow: operator.pow}

    def evaluate(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            value = node.value
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            value = evaluate(node.operand) * (-1 if isinstance(node.op, ast.USub) else 1)
        elif isinstance(node, ast.BinOp) and type(node.op) in operations:
            left, right = evaluate(node.left), evaluate(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 12:
                raise ValueError("Exponent exceeds the calculator limit.")
            value = operations[type(node.op)](left, right)
        else:
            raise ValueError("Use arithmetic operators and numbers.")
        if type(value) not in (int, float) or abs(value) > 1e30 or not math.isfinite(value):
            raise ValueError("Result exceeds the calculator limit.")
        return value

    try:
        value = evaluate(ast.parse(args.expression, mode="eval").body)
    except (SyntaxError, ArithmeticError):
        raise ValueError("The arithmetic expression could not be evaluated.") from None
    return ToolOutput(summary=f"{args.expression} = {value:g}", data={"value": value})


@register("datetime", "Read the current date and time in an IANA timezone", "Productivity", Clock)
async def date_time(_owner, args, _key):
    try:
        value = datetime.now(ZoneInfo(args.timezone))
    except (KeyError, ValueError):
        raise ValueError("Use an IANA timezone such as Asia/Kolkata.") from None
    return ToolOutput(summary=f"{value:%Y-%m-%d %H:%M:%S %Z} ({args.timezone})", data={"iso": value.isoformat()})


@register("web_search", "Search Brave or Wikipedia and return attributed excerpts", "Research", Query,
          destination="Brave Search or Wikipedia", data="Public search query")
async def web_search(_owner, args, _key):
    cfg = settings()
    async with httpx.AsyncClient(timeout=cfg.tool_timeout_seconds, follow_redirects=False) as client:
        if cfg.search_api_key:
            response = await client.get("https://api.search.brave.com/res/v1/web/search",
                                        params={"q": args.query, "count": 5},
                                        headers={"X-Subscription-Token": cfg.search_api_key})
            response.raise_for_status()
            items = [{"title": item["title"], "url": item["url"], "text": item.get("description", "")}
                     for item in response.json().get("web", {}).get("results", [])]
        else:
            response = await client.get("https://en.wikipedia.org/w/rest.php/v1/search/page",
                                        params={"q": args.query, "limit": 5},
                                        headers={"User-Agent": "NEXUS-AI/1.0 (interactive user search)"})
            response.raise_for_status()
            items = [{"title": item["title"], "url": f"https://en.wikipedia.org/wiki/{item['key']}",
                      "text": item.get("description") or item.get("excerpt") or ""}
                     for item in response.json().get("pages", [])]
    items = [item | {"text": re.sub(r"<[^>]+>", "", item["text"])[:700]} for item in items
             if item.get("url", "").startswith(("https://", "http://"))]
    if not items:
        raise ValueError("The search provider returned no results.")
    return ToolOutput(summary=f"Retrieved {len(items)} public search results", citations=items)


@register("document_search", "Retrieve ranked excerpts with page or section citations", "Document Intelligence", SearchDoc)
async def document_search(owner, args, _key):
    import asyncio

    results = await asyncio.to_thread(rag.search, owner, args.query, args.document_ids)
    if not results:
        raise ValueError("No indexed documents are available for this query.")
    return ToolOutput(summary=f"Retrieved {len(results)} ranked passages", citations=results)


@register("document_read", "Read initial passages and source locations from selected documents", "Document Intelligence", DocIds)
async def document_read(owner, args, _key):
    results = rag.preview(owner, args.document_ids)
    if not results:
        raise ValueError("The selected documents are unavailable or still processing.")
    return ToolOutput(summary=f"Read {len(results)} passages", citations=results)


@register("file_summarize", "Collect representative passages for a cited file summary", "Document Intelligence", DocIds)
async def file_summarize(owner, args, _key):
    results = rag.preview(owner, args.document_ids, limit=10)
    if not results:
        raise ValueError("Select indexed documents to summarize.")
    return ToolOutput(summary=f"Collected {len(results)} passages for synthesis", citations=results)


@register("csv_analysis", "Compute bounded CSV counts, sums, missing values and samples", "Document Intelligence", DocId)
async def csv_analysis(owner, args, _key):
    import asyncio

    data = await asyncio.to_thread(rag.analyze_csv, owner, args.document_id)
    return ToolOutput(summary=f"Analyzed {data['rows_analyzed']:,} rows in {data['title']}", data=data)


@register("memory_retrieve", "Retrieve relevant, user-permitted memory", "Supervisor", Query)
async def memory_retrieve(owner, args, _key):
    import asyncio

    matches = await asyncio.to_thread(memory.retrieve, owner, args.query)
    return ToolOutput(summary=f"Found {len(matches)} relevant memories", data={"matches": matches})


@register("memory_store", "Save an explicitly named memory", "Supervisor", Note, risk="medium",
          permission="memory.write", data="Approved preference or note", consequence="Persists until expiry or deletion")
async def memory_store(owner, args, _key):
    row = memory.save(owner, args.category, args.content)
    return ToolOutput(summary="Saved the approved memory", data={"memory": memory.serialize(row)})


@register("task_create", "Create a private item in the Task Manager", "Productivity", TaskInput,
          risk="medium", permission="tasks.write", consequence="Adds a private to-do")
async def task_create(owner, args, action_key):
    with Session.begin() as db:
        row = db.get(Todo, action_key[:36])
        if row is None:
            row = Todo(id=action_key[:36], owner_id=owner, title=args.title, due=args.due)
            db.add(row)
    return ToolOutput(summary=f"Created private to-do: {args.title}", data={"id": row.id, "due": args.due})


@register("code_analysis", "Inspect Python syntax and common failure points without executing code", "Coding", SourceCode)
async def code_analysis(owner, args, _key):
    source_parts = rag.preview(owner, args.document_ids) if args.document_ids and not args.code else []
    code = args.code
    if not code and args.document_ids:
        from app.security import redact

        with Session() as db:
            source = db.scalar(select(Document).where(Document.owner_id == owner,
                               Document.id == args.document_ids[0], Document.status == "ready"))
            if source and source.raw and source.filename.lower().endswith((".py", ".js", ".ts", ".json", ".txt")):
                code = redact(source.raw.decode("utf-8-sig"))[:20_000]
    if not code:
        raise ValueError("Provide source code or an indexed code file.")
    findings = []
    if args.language.lower() not in {"python", "py"}:
        return ToolOutput(summary="Loaded source for model review", data={"source": code, "findings": findings})
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        findings.append({"line": exc.lineno, "message": exc.msg or "Invalid Python syntax"})
    else:
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
                isinstance(default, (ast.List, ast.Dict, ast.Set)) for default in
                node.args.defaults + [value for value in node.args.kw_defaults if value is not None]
            ):
                findings.append({"line": node.lineno, "message": "Mutable default is reused across calls. Use None and initialize inside the function."})
            if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and (
                isinstance(node.right, ast.Constant) and node.right.value == 0
            ):
                findings.append({"line": node.lineno, "message": "Literal zero divisor raises ZeroDivisionError."})
            if isinstance(node, ast.ExceptHandler) and node.type is None:
                findings.append({"line": node.lineno, "message": "Bare except catches interrupts. Catch the intended exception type."})
    return ToolOutput(summary=f"Found {len(findings)} static findings", data={"findings": findings, "source": code},
                      citations=source_parts[:4])


@register("github_read", "Read metadata for a public GitHub repository", "Coding", Repository,
          destination="GitHub API", data="Public repository owner and name")
async def github_read(_owner, args, _key):
    # Build only the fixed GitHub API URL; path segments cannot be relative.
    if any(part in {".", ".."} for part in args.repository.split("/")):
        raise ValueError("Provide owner/repository.")
    async with httpx.AsyncClient(timeout=12, follow_redirects=False) as client:
        response = await client.get(f"https://api.github.com/repos/{args.repository}",
                                    headers={"Accept": "application/vnd.github+json"})
        response.raise_for_status()
        item = response.json()
        file_list = await client.get(f"https://api.github.com/repos/{args.repository}/contents")
    if item.get("private"):
        raise ValueError("Only public repositories are supported.")
    files = file_list.json() if file_list.is_success else []
    data = {key: item.get(key) for key in ("full_name", "description", "language", "default_branch")}
    data["root_entries"] = [entry["name"] for entry in files[:60]] if isinstance(files, list) else []
    return ToolOutput(summary=f"Read {item['full_name']}", data=data,
                      citations=[{"title": item["full_name"], "url": item["html_url"],
                                  "text": item.get("description") or ""}])


@register("email_draft", "Prepare a local email draft", "Productivity", Email, data="Recipient, subject and body")
async def email_draft(_owner, args, _key):
    return ToolOutput(summary=f"Prepared draft for {args.to}", data=args.model_dump(mode="json"))


@register("email_send", "Send an exact approved email using connected Gmail", "Productivity", Email, risk="high",
          permission="gmail.send", data="Recipient, subject and full message", destination="Gmail and named recipient",
          consequence="The email is delivered to an external recipient", demo=False)
async def email_send(owner, args, key):
    token = await google_token(owner, "gmail.send")
    message = EmailMessage()
    message["To"], message["Subject"] = args.to, args.subject
    message["Message-ID"] = f"<{key}@nexus.local>"
    message.set_content(args.body)
    async with httpx.AsyncClient(timeout=12) as client:
        response = await client.post("https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                                     headers={"Authorization": f"Bearer {token}"},
                                     json={"raw": base64.urlsafe_b64encode(message.as_bytes()).decode()})
        response.raise_for_status()
    return ToolOutput(summary=f"Email sent to {args.to}", data={"message_id": response.json()["id"]})


@register("calendar_prepare", "Prepare a calendar event with explicit time zones", "Productivity", Calendar)
async def calendar_prepare(_owner, args, _key):
    return ToolOutput(summary=f"Prepared calendar event: {args.title}", data=args.model_dump(mode="json"))


@register("calendar_create", "Create an approved event on the connected Google calendar", "Productivity", Calendar,
          risk="high", permission="calendar.events.owned", destination="Google Calendar", data="Exact event details",
          consequence="Writes an event to the connected primary calendar", demo=False)
async def calendar_create(owner, args, key):
    token = await google_token(owner, "calendar.events.owned")
    async with httpx.AsyncClient(timeout=12) as client:
        response = await client.post("https://www.googleapis.com/calendar/v3/calendars/primary/events",
                                     headers={"Authorization": f"Bearer {token}"},
                                     json={"id": key[:32], "summary": args.title, "description": args.description,
                                           "start": {"dateTime": args.start.isoformat()},
                                           "end": {"dateTime": args.end.isoformat()}})
        response.raise_for_status()
    return ToolOutput(summary=f"Calendar event created: {args.title}", data={"event_id": response.json()["id"]})


@register("sandbox_execute", "Submit code to a separately managed isolated sandbox", "Coding", Sandbox, risk="high",
          permission="sandbox.execute", destination="Configured HTTPS sandbox", data="Source code and runtime",
          consequence="Executes the approved source in the isolated worker", demo=False)
async def sandbox_execute(_owner, args, key):
    cfg = settings()
    if not cfg.sandbox_url:
        raise ValueError("No isolated sandbox is configured.")
    async with httpx.AsyncClient(timeout=cfg.tool_timeout_seconds, follow_redirects=False) as client:
        response = await client.post(cfg.sandbox_url, headers={"Authorization": f"Bearer {cfg.sandbox_token}",
                                     "Idempotency-Key": key}, json=args.model_dump(mode="json") |
                                     {"limits": {"seconds": 4, "memory_mb": 128, "network": False}})
        response.raise_for_status()
        report = response.json()
    return ToolOutput(summary="The isolated worker returned an execution report",
                      data={key: str(report.get(key, ""))[:4000] for key in ("stdout", "stderr", "exit_code")})


@register("simulate_approval", "Demonstrate the approval checkpoint with a local simulation", "Productivity", TaskInput,
          risk="high", permission="demo.simulate", destination="Local simulation",
          consequence="Records a simulated result without contacting any account")
async def simulation(_owner, args, _key):
    return ToolOutput(summary=f"Simulation approved: {args.title}", data={"simulated": True})
