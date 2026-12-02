import uuid
from datetime import datetime, timezone
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from app.config import settings


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def uid():
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSON}


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    demo: Mapped[bool] = mapped_column(Boolean, default=False)
    preferences: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = mapped_column(default=now)


class Owned:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=now)


class Task(Owned, Base):
    __tablename__ = "tasks"
    objective: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), index=True, default="queued")
    inputs: Mapped[dict[str, Any]] = mapped_column(default=dict)
    plan: Mapped[list] = mapped_column(JSON, default=list)
    answer: Mapped[str | None] = mapped_column(Text, default=None)
    citations: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[str | None] = mapped_column(Text, default=None)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(default=now)


class Event(Base):
    __tablename__ = "execution_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    data: Mapped[dict[str, Any]]
    created_at: Mapped[datetime] = mapped_column(default=now)


class Approval(Owned, Base):
    __tablename__ = "approvals"
    __table_args__ = (UniqueConstraint("task_id", "step"),)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    step: Mapped[int]
    tool: Mapped[str] = mapped_column(String(50))
    risk: Mapped[str] = mapped_column(String(10))
    args: Mapped[dict[str, Any]]
    binding: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)


class Action(Base):
    __tablename__ = "executed_actions"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    tool: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20))
    result: Mapped[dict[str, Any]]


class Memory(Owned, Base):
    __tablename__ = "memory"
    __table_args__ = (UniqueConstraint("owner_id", "fingerprint"),)
    category: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    fingerprint: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(index=True)


class Document(Owned, Base):
    __tablename__ = "documents"
    filename: Mapped[str] = mapped_column(String(255))
    media_type: Mapped[str] = mapped_column(String(120))
    size: Mapped[int]
    status: Mapped[str] = mapped_column(String(20), default="queued")
    progress: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None] = mapped_column(Text, default=None)
    raw: Mapped[bytes | None]
    embedding_model: Mapped[str | None] = mapped_column(String(200))


class Chunk(Base):
    __tablename__ = "document_chunks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    ordinal: Mapped[int]
    locator: Mapped[str] = mapped_column(String(160))
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list] = mapped_column(Vector().with_variant(JSON(), "sqlite"))


class Todo(Owned, Base):
    __tablename__ = "todos"
    title: Mapped[str] = mapped_column(Text)
    due: Mapped[str | None] = mapped_column(String(32))
    done: Mapped[bool] = mapped_column(default=False)


class Integration(Owned, Base):
    __tablename__ = "integrations"
    __table_args__ = (UniqueConstraint("owner_id", "provider"),)
    provider: Mapped[str] = mapped_column(String(32))
    encrypted: Mapped[str] = mapped_column(Text)


class Quota(Base):
    __tablename__ = "quotas"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    count: Mapped[int] = mapped_column(default=0)
    expires_at: Mapped[datetime] = mapped_column(index=True)


Index("ix_tasks_owner_created", Task.owner_id, Task.created_at)
Index("ix_memory_owner_expiry", Memory.owner_id, Memory.expires_at)

cfg = settings()
engine = create_engine(
    cfg.sqlalchemy_url, pool_pre_ping=True,
    connect_args={"timeout": 20, "check_same_thread": False} if not cfg.postgres else {},
)
if not cfg.postgres:
    @event.listens_for(engine, "connect")
    def enable_sqlite_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")
        if ":memory:" not in cfg.database_url:
            connection.execute("PRAGMA journal_mode=WAL")

Session = sessionmaker(bind=engine, expire_on_commit=False)


def record(db, task_id, kind, **data):
    db.add(Event(task_id=task_id, kind=kind, data=data))
