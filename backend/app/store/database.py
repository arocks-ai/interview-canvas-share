from __future__ import annotations

import os
from typing import Any, Dict, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    Engine,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    event,
)
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.pool import StaticPool

DEFAULT_DATABASE_URL = "sqlite:///./sysdesign_live.db"


def normalize_database_url(url: str) -> str:
    """Normalize legacy dialect prefixes (e.g., Heroku-style `postgres://`) for SQLAlchemy 2."""
    trimmed = url.strip()
    if trimmed.startswith("postgres://"):
        return "postgresql://" + trimmed[len("postgres://") :]
    return trimmed


def get_database_url() -> str:
    """Resolve the database connection string from `DATABASE_URL` (default: local SQLite)."""
    raw = os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL
    return normalize_database_url(raw)


def build_engine_kwargs(database_url: str) -> Dict[str, Any]:
    """Build dialect-appropriate SQLAlchemy engine options while keeping models DB-agnostic."""
    parsed = make_url(database_url)
    backend = parsed.get_backend_name()

    if backend == "sqlite":
        kwargs: Dict[str, Any] = {
            "connect_args": {"check_same_thread": False},
            "future": True,
        }
        # Share a single connection across threads/sessions for in-memory SQLite databases.
        if parsed.database in (None, "", ":memory:"):
            kwargs["poolclass"] = StaticPool
        return kwargs

    # Non-SQLite RDBMS (PostgreSQL, MySQL, etc.): use standard pooling + pre-ping health checks.
    return {
        "pool_pre_ping": True,
        "future": True,
    }


def create_db_engine(database_url: Optional[str] = None) -> Engine:
    """Create a configured SQLAlchemy Engine for the given or environment-configured URL."""
    url = normalize_database_url(database_url) if database_url else get_database_url()
    kwargs = build_engine_kwargs(url)
    engine = create_engine(url, **kwargs)

    if make_url(url).get_backend_name() == "sqlite":
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


class Base(DeclarativeBase):
    """Portable SQLAlchemy 2.0 declarative base (no dialect-specific column types)."""


class UserORM(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(160), unique=True, index=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    organization_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class InterviewSessionORM(Base):
    __tablename__ = "interview_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    candidate_editing_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    max_participants: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=45)
    scheduled_at: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    started_at: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    ended_at: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), index=True, nullable=False)


class GuestLinkORM(Base):
    __tablename__ = "guest_links"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("interview_sessions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    role_granted: Mapped[str] = mapped_column(String(32), nullable=False)
    expires_at: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    max_uses: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    use_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    revoked_at: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class ParticipantORM(Base):
    __tablename__ = "participants"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("interview_sessions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    color: Mapped[str] = mapped_column(String(32), nullable=False)
    joined_at: Mapped[str] = mapped_column(String(64), nullable=False)
    left_at: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)


class CanvasSnapshotORM(Base):
    __tablename__ = "canvas_snapshots"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("interview_sessions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    canvas_document_id: Mapped[str] = mapped_column(String(80), nullable=False)
    operation_cursor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    state_json: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    checksum: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class CanvasOperationORM(Base):
    __tablename__ = "canvas_operations"
    __table_args__ = (
        UniqueConstraint("session_id", "client_operation_id", name="uq_session_client_op"),
        UniqueConstraint("session_id", "cursor", name="uq_session_cursor"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("interview_sessions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    canvas_document_id: Mapped[str] = mapped_column(String(80), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    client_operation_id: Mapped[str] = mapped_column(String(128), nullable=False)
    payload_json: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    server_received_at: Mapped[str] = mapped_column(String(64), nullable=False)
    cursor: Mapped[int] = mapped_column(Integer, nullable=False)


class AuditEventORM(Base):
    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("interview_sessions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    timestamp: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)


class CollabTokenORM(Base):
    __tablename__ = "collab_tokens"

    short_lived_token: Mapped[str] = mapped_column(String(128), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("interview_sessions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    participant_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("participants.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    expires_at: Mapped[str] = mapped_column(String(64), nullable=False)


def init_db(engine: Engine) -> None:
    """Create all database tables if they do not already exist."""
    Base.metadata.create_all(bind=engine)
