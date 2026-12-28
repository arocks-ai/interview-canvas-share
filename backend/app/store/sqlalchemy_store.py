from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from pydantic import TypeAdapter
from sqlalchemy import Engine, delete, func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from app.auth.security import (
    generate_high_entropy_token,
    hash_guest_token,
    hash_password,
    verify_password,
)
from app.config import get_settings
from app.errors import APIError
from app.models.domain import (
    AddStrokePayload,
    AuditAction,
    AuditEvent,
    CanvasOperation,
    CanvasOpPayload,
    CanvasSnapshot,
    CanvasState,
    ClearCanvasPayload,
    CollabCredentials,
    DeleteConnectorPayload,
    DeleteNodePayload,
    DeleteStrokePayload,
    DocumentUpdateEvent,
    GuestLink,
    InterviewSession,
    Participant,
    PermissionChangedEvent,
    SessionEndedEvent,
    UpsertConnectorPayload,
    UpsertNodePayload,
    User,
)
from app.models.schemas import (
    CanvasAccessResponse,
    CanvasExportResponse,
    CanvasExportSessionInfo,
    CreateGuestLinkRequest,
    CreateSessionRequest,
    EndSessionResponse,
    GuestLinkCreated,
    GuestTokenInspection,
    JoinGuestLinkResponse,
    SessionSummary,
    UpdateSessionRequest,
)
from app.store.database import (
    AuditEventORM,
    CanvasOperationORM,
    CanvasSnapshotORM,
    CollabTokenORM,
    GuestLinkORM,
    InterviewSessionORM,
    ParticipantORM,
    UserORM,
    create_db_engine,
    init_db,
)
from app.store.rooms import RoomManager
from app.store.seed import (
    DEMO_OWNER_EMAIL,
    DEMO_OWNER_ID,
    DEMO_OWNER_NAME,
    DEMO_OWNER_PASSWORD,
    DEMO_SHORTENER_SESSION_ID,
    DEMO_VIDEO_SESSION_ID,
    create_empty_canvas,
    create_url_shortener_template,
    create_video_streaming_template,
)

PARTICIPANT_COLORS = ["#2563eb", "#9333ea", "#d97706", "#059669", "#dc2626", "#0891b2"]
_PAYLOAD_ADAPTER: TypeAdapter[CanvasOpPayload] = TypeAdapter(CanvasOpPayload)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_now() -> str:
    return utc_now().isoformat().replace("+00:00", "Z")


def uid(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(6)}"


def sanitize_text(text: str, max_len: int = 2000) -> str:
    return text.replace("<", "&lt;").replace(">", "&gt;").strip()[:max_len]


def apply_operation_to_state(state: CanvasState, payload: CanvasOpPayload) -> CanvasState:
    """Apply a single CanvasOpPayload deterministically using per-object LWW semantics."""
    nodes = dict(state.nodes)
    connectors = dict(state.connectors)
    strokes = dict(state.strokes)

    if isinstance(payload, UpsertNodePayload):
        existing = nodes.get(payload.node.id)
        if existing is None or payload.node.updatedAt >= existing.updatedAt:
            sanitized_node = payload.node.model_copy(
                update={
                    "label": sanitize_text(payload.node.label, 400),
                    "description": (
                        sanitize_text(payload.node.description, 1000)
                        if payload.node.description is not None
                        else None
                    ),
                }
            )
            nodes[sanitized_node.id] = sanitized_node
    elif isinstance(payload, DeleteNodePayload):
        nodes.pop(payload.nodeId, None)
        connectors = {
            cid: conn
            for cid, conn in connectors.items()
            if conn.fromNodeId != payload.nodeId and conn.toNodeId != payload.nodeId
        }
    elif isinstance(payload, UpsertConnectorPayload):
        existing_conn = connectors.get(payload.connector.id)
        if existing_conn is None or payload.connector.updatedAt >= existing_conn.updatedAt:
            sanitized_conn = payload.connector.model_copy(
                update={"label": sanitize_text(payload.connector.label, 120)}
            )
            connectors[sanitized_conn.id] = sanitized_conn
    elif isinstance(payload, DeleteConnectorPayload):
        connectors.pop(payload.connectorId, None)
    elif isinstance(payload, AddStrokePayload):
        strokes[payload.stroke.id] = payload.stroke
    elif isinstance(payload, DeleteStrokePayload):
        strokes.pop(payload.strokeId, None)
    elif isinstance(payload, ClearCanvasPayload):
        nodes = {}
        connectors = {}
        strokes = {}

    return CanvasState(
        schema_version=state.schema_version,
        nodes=nodes,
        connectors=connectors,
        strokes=strokes,
    )


# -----------------------------------------------------------------------------
# ORM <-> Pydantic Mappers
# -----------------------------------------------------------------------------
def _to_user(row: UserORM) -> User:
    return User(
        id=row.id,
        email=row.email,
        display_name=row.display_name,
        organization_id=row.organization_id,
        created_at=row.created_at,
    )


def _to_session(row: InterviewSessionORM) -> InterviewSession:
    return InterviewSession(
        id=row.id,
        owner_user_id=row.owner_user_id,
        title=row.title,
        prompt=row.prompt,
        state=row.state,  # type: ignore[arg-type]
        candidate_editing_enabled=row.candidate_editing_enabled,
        max_participants=row.max_participants,
        duration_minutes=row.duration_minutes,
        scheduled_at=row.scheduled_at,
        started_at=row.started_at,
        ended_at=row.ended_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_guest_link(row: GuestLinkORM) -> GuestLink:
    return GuestLink(
        id=row.id,
        session_id=row.session_id,
        token_hash=row.token_hash,
        role_granted=row.role_granted,  # type: ignore[arg-type]
        expires_at=row.expires_at,
        max_uses=row.max_uses,
        use_count=row.use_count,
        revoked_at=row.revoked_at,
        created_at=row.created_at,
    )


def _to_participant(row: ParticipantORM) -> Participant:
    return Participant(
        id=row.id,
        session_id=row.session_id,
        user_id=row.user_id,
        display_name=row.display_name,
        role=row.role,  # type: ignore[arg-type]
        color=row.color,
        joined_at=row.joined_at,
        left_at=row.left_at,
    )


def _to_snapshot(row: CanvasSnapshotORM) -> CanvasSnapshot:
    return CanvasSnapshot(
        id=row.id,
        canvas_document_id=row.canvas_document_id,
        operation_cursor=row.operation_cursor,
        state=CanvasState.model_validate(row.state_json),
        checksum=row.checksum,
        created_at=row.created_at,
    )


def _to_operation(row: CanvasOperationORM) -> CanvasOperation:
    return CanvasOperation(
        id=row.id,
        canvas_document_id=row.canvas_document_id,
        actor_id=row.actor_id,
        client_operation_id=row.client_operation_id,
        payload=_PAYLOAD_ADAPTER.validate_python(row.payload_json),
        server_received_at=row.server_received_at,
        cursor=row.cursor,
    )


def _to_audit_event(row: AuditEventORM) -> AuditEvent:
    return AuditEvent(
        id=row.id,
        session_id=row.session_id,
        actor_id=row.actor_id,
        action=row.action,  # type: ignore[arg-type]
        timestamp=row.timestamp,
        metadata=row.metadata_json,
    )


def _to_collab_credentials(row: CollabTokenORM) -> CollabCredentials:
    return CollabCredentials(
        session_id=row.session_id,
        participant_id=row.participant_id,
        role=row.role,  # type: ignore[arg-type]
        short_lived_token=row.short_lived_token,
        expires_at=row.expires_at,
    )


class DatabaseStore:
    """Database-agnostic SQLAlchemy store implementing the SysDesignLive backend domain."""

    def __init__(
        self,
        *,
        database_url: Optional[str] = None,
        engine: Optional[Engine] = None,
        seed: bool = True,
        join_base_url: Optional[str] = None,
    ) -> None:
        self.join_base_url = (join_base_url or get_settings().join_base_url).rstrip("/")
        self.engine: Engine = engine if engine is not None else create_db_engine(database_url)
        self.session_factory = sessionmaker(
            bind=self.engine,
            autoflush=False,
            expire_on_commit=False,
        )
        self.rooms = RoomManager()

        init_db(self.engine)
        if seed:
            self._seed_demo_data_if_empty()

    def dispose(self) -> None:
        """Close pooled database connections cleanly."""
        self.engine.dispose()

    def _seed_demo_data_if_empty(self) -> None:
        with self.session_factory() as db:
            user_count = db.scalar(select(func.count(UserORM.id))) or 0
            if user_count > 0:
                return

            now = iso_now()
            owner = UserORM(
                id=DEMO_OWNER_ID,
                email=DEMO_OWNER_EMAIL,
                display_name=DEMO_OWNER_NAME,
                organization_id="org_1",
                password_hash=hash_password(DEMO_OWNER_PASSWORD),
                created_at=now,
            )
            db.add(owner)
            db.flush()

            # 1. Live demo session: Video Streaming Platform
            video_session = InterviewSessionORM(
                id=DEMO_VIDEO_SESSION_ID,
                owner_user_id=owner.id,
                title="Live Interview: Alex Chen — Design a Scalable Video Streaming Platform",
                prompt=(
                    "Design a scalable video streaming platform (e.g., YouTube / Netflix).\n\n"
                    "Functional: Video upload, global playback, transcoding.\n"
                    "Non-Functional: Low latency (<200ms), high availability, 50M DAU, 100TB/day storage."
                ),
                state="live",
                candidate_editing_enabled=True,
                max_participants=10,
                duration_minutes=45,
                scheduled_at=now,
                started_at=now,
                ended_at=None,
                created_at=now,
                updated_at=now,
            )
            db.add(video_session)
            db.flush()

            owner_part_video = ParticipantORM(
                id="part_owner_demo",
                session_id=video_session.id,
                user_id=owner.id,
                display_name=owner.display_name,
                role="owner",
                color=PARTICIPANT_COLORS[1],
                joined_at=now,
                left_at=None,
            )
            db.add(owner_part_video)
            db.add(
                CanvasSnapshotORM(
                    id="snap_demo_0",
                    session_id=video_session.id,
                    canvas_document_id=f"doc_{video_session.id}",
                    operation_cursor=0,
                    state_json=create_video_streaming_template(owner_part_video.id).model_dump(mode="json"),
                    checksum="seed_v1",
                    created_at=now,
                )
            )
            self._add_audit(db, video_session.id, owner.id, "session_created")
            self._add_audit(db, video_session.id, owner.id, "session_started")

            # 2. Draft demo session: Distributed URL Shortener
            earlier = (utc_now() - timedelta(minutes=15)).isoformat().replace("+00:00", "Z")
            shortener_session = InterviewSessionORM(
                id=DEMO_SHORTENER_SESSION_ID,
                owner_user_id=owner.id,
                title="Design a Distributed URL Shortener",
                prompt=(
                    "Design a URL shortening service like bit.ly.\n\n"
                    "Functional: Create short alias, redirect to long URL, custom aliases, expiration.\n"
                    "Non-Functional: 100M writes/day, 10:1 read/write ratio, <50ms p99 redirect latency."
                ),
                state="draft",
                candidate_editing_enabled=True,
                max_participants=6,
                duration_minutes=45,
                scheduled_at=None,
                started_at=None,
                ended_at=None,
                created_at=earlier,
                updated_at=earlier,
            )
            db.add(shortener_session)
            db.flush()

            owner_part_shortener = ParticipantORM(
                id="part_owner_shortener",
                session_id=shortener_session.id,
                user_id=owner.id,
                display_name=owner.display_name,
                role="owner",
                color=PARTICIPANT_COLORS[1],
                joined_at=earlier,
                left_at=None,
            )
            db.add(owner_part_shortener)
            db.add(
                CanvasSnapshotORM(
                    id="snap_shortener_0",
                    session_id=shortener_session.id,
                    canvas_document_id=f"doc_{shortener_session.id}",
                    operation_cursor=0,
                    state_json=create_url_shortener_template(owner_part_shortener.id).model_dump(mode="json"),
                    checksum="seed_shortener_v1",
                    created_at=earlier,
                )
            )
            self._add_audit(db, shortener_session.id, owner.id, "session_created")
            db.commit()

    # -------------------------------------------------------------------------
    # Internal DB Helpers (all execute within caller's Session)
    # -------------------------------------------------------------------------
    def _add_audit(
        self,
        db: Session,
        session_id: str,
        actor_id: str,
        action: AuditAction,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        db.add(
            AuditEventORM(
                id=uid("aud"),
                session_id=session_id,
                actor_id=actor_id,
                action=action,
                timestamp=iso_now(),
                metadata_json=metadata,
            )
        )

    def _get_participant_for_actor(
        self, db: Session, session_id: str, actor_id: str
    ) -> Optional[ParticipantORM]:
        stmt = select(ParticipantORM).where(
            ParticipantORM.session_id == session_id,
            ParticipantORM.left_at.is_(None),
            or_(ParticipantORM.id == actor_id, ParticipantORM.user_id == actor_id),
        )
        return db.scalars(stmt).first()

    def _assert_owner(self, db: Session, session_id: str, user_id: str) -> InterviewSessionORM:
        session = db.get(InterviewSessionORM, session_id)
        if session is None:
            raise APIError(404, "SESSION_NOT_FOUND", "Session does not exist.")
        if session.owner_user_id != user_id:
            raise APIError(403, "FORBIDDEN", "Only the session owner can perform this action.")
        return session

    def _assert_session_access(
        self,
        db: Session,
        session_id: str,
        actor_kind: str,
        actor_id: str,
        collab_creds: Optional[CollabCredentials] = None,
    ) -> Tuple[InterviewSessionORM, Optional[ParticipantORM]]:
        session = db.get(InterviewSessionORM, session_id)
        if session is None:
            raise APIError(404, "SESSION_NOT_FOUND", "Session not found.")

        if actor_kind == "collab":
            if collab_creds is None or collab_creds.session_id != session_id:
                raise APIError(403, "FORBIDDEN", "You do not have access to this session.")
            participant = db.get(ParticipantORM, collab_creds.participant_id)
            if participant is None or participant.session_id != session_id or participant.left_at is not None:
                raise APIError(403, "FORBIDDEN", "Participant is no longer active in this session.")
            return session, participant

        participant = self._get_participant_for_actor(db, session_id, actor_id)
        if participant is None and session.owner_user_id != actor_id:
            raise APIError(403, "FORBIDDEN", "You do not have access to this session.")
        return session, participant

    def _compute_state_in_tx(
        self, db: Session, session_id: str
    ) -> Tuple[CanvasSnapshot, List[CanvasOperation], CanvasState]:
        latest_row = db.scalars(
            select(CanvasSnapshotORM)
            .where(CanvasSnapshotORM.session_id == session_id)
            .order_by(CanvasSnapshotORM.operation_cursor.desc(), CanvasSnapshotORM.created_at.desc())
        ).first()
        if latest_row is None:
            raise APIError(404, "SESSION_NOT_FOUND", "Canvas snapshot not found.")

        latest = _to_snapshot(latest_row)
        op_rows = db.scalars(
            select(CanvasOperationORM)
            .where(
                CanvasOperationORM.session_id == session_id,
                CanvasOperationORM.cursor > latest.operation_cursor,
            )
            .order_by(CanvasOperationORM.cursor.asc())
        ).all()
        trailing_ops = [_to_operation(r) for r in op_rows]

        state = latest.state
        for op in trailing_ops:
            state = apply_operation_to_state(state, op.payload)
        return latest, trailing_ops, state

    def _create_snapshot_in_tx(self, db: Session, session_id: str) -> CanvasSnapshot:
        _, _, state = self._compute_state_in_tx(db, session_id)
        max_cursor = db.scalar(
            select(func.max(CanvasOperationORM.cursor)).where(
                CanvasOperationORM.session_id == session_id
            )
        )
        cursor = int(max_cursor) if max_cursor is not None else 0
        snap_row = CanvasSnapshotORM(
            id=uid("snap"),
            session_id=session_id,
            canvas_document_id=f"doc_{session_id}",
            operation_cursor=cursor,
            state_json=state.model_dump(mode="json"),
            checksum=f"chk_{cursor}_{len(state.nodes)}",
            created_at=iso_now(),
        )
        db.add(snap_row)
        return _to_snapshot(snap_row)

    def _mint_collab_credentials_in_tx(
        self, db: Session, participant: ParticipantORM
    ) -> CollabCredentials:
        expires_at = (
            (utc_now() + timedelta(seconds=get_settings().collab_token_expire_seconds))
            .isoformat()
            .replace("+00:00", "Z")
        )
        row = CollabTokenORM(
            short_lived_token=f"ctok_{secrets.token_urlsafe(24)}",
            session_id=participant.session_id,
            participant_id=participant.id,
            role=participant.role,
            expires_at=expires_at,
        )
        db.add(row)
        return _to_collab_credentials(row)

    # -------------------------------------------------------------------------
    # Public Read Helpers
    # -------------------------------------------------------------------------
    def session_exists(self, session_id: str) -> bool:
        with self.session_factory() as db:
            return db.get(InterviewSessionORM, session_id) is not None

    def get_active_participant(self, session_id: str, participant_id: str) -> Optional[Participant]:
        with self.session_factory() as db:
            row = db.get(ParticipantORM, participant_id)
            if row is None or row.session_id != session_id or row.left_at is not None:
                return None
            return _to_participant(row)

    def get_password_hash(self, user_id: str) -> Optional[str]:
        with self.session_factory() as db:
            row = db.get(UserORM, user_id)
            return row.password_hash if row is not None else None

    def compute_current_state(
        self, session_id: str
    ) -> Tuple[CanvasSnapshot, List[CanvasOperation], CanvasState]:
        with self.session_factory() as db:
            return self._compute_state_in_tx(db, session_id)

    def verify_collab_token(self, token: str) -> Optional[CollabCredentials]:
        with self.session_factory() as db:
            row = db.get(CollabTokenORM, token)
            if row is None:
                return None
            expires = datetime.fromisoformat(row.expires_at.replace("Z", "+00:00"))
            if expires <= utc_now():
                db.delete(row)
                db.commit()
                return None
            participant = db.get(ParticipantORM, row.participant_id)
            if participant is None or participant.left_at is not None:
                return None
            return _to_collab_credentials(row)

    # -------------------------------------------------------------------------
    # Users & Authentication
    # -------------------------------------------------------------------------
    def get_user(self, user_id: str) -> Optional[User]:
        with self.session_factory() as db:
            row = db.get(UserORM, user_id)
            return _to_user(row) if row is not None else None

    def get_user_by_email(self, email: str) -> Optional[User]:
        normalized = email.strip().lower()
        with self.session_factory() as db:
            row = db.scalars(
                select(UserORM).where(func.lower(UserORM.email) == normalized)
            ).first()
            return _to_user(row) if row is not None else None

    def register_user(self, email: str, password: str, display_name: Optional[str] = None) -> User:
        normalized_email = sanitize_text(email, 160).lower()
        name = sanitize_text(display_name or normalized_email.split("@")[0], 80) or "Interviewer"
        with self.session_factory() as db:
            existing = db.scalars(
                select(UserORM).where(func.lower(UserORM.email) == normalized_email)
            ).first()
            if existing is not None:
                raise APIError(409, "EMAIL_ALREADY_EXISTS", "An account with this email already exists.")
            row = UserORM(
                id=uid("usr"),
                email=normalized_email,
                display_name=name,
                organization_id="org_1",
                password_hash=hash_password(password),
                created_at=iso_now(),
            )
            db.add(row)
            db.commit()
            return _to_user(row)

    def authenticate_user(self, email: str, password: str) -> User:
        normalized = email.strip().lower()
        with self.session_factory() as db:
            row = db.scalars(
                select(UserORM).where(func.lower(UserORM.email) == normalized)
            ).first()
            if row is None or not verify_password(password, row.password_hash):
                raise APIError(401, "INVALID_CREDENTIALS", "Invalid email or password.")
            return _to_user(row)

    def sign_in_with_magic_link(
        self,
        email: str,
        display_name: Optional[str] = None,
        password: Optional[str] = None,
    ) -> User:
        normalized = email.strip().lower()
        with self.session_factory() as db:
            existing = db.scalars(
                select(UserORM).where(func.lower(UserORM.email) == normalized)
            ).first()
            if existing is not None:
                if password is not None and not verify_password(password, existing.password_hash):
                    raise APIError(401, "INVALID_CREDENTIALS", "Invalid email or password.")
                return _to_user(existing)
        initial_password = password or secrets.token_urlsafe(24)
        return self.register_user(email=email, password=initial_password, display_name=display_name)

    # -------------------------------------------------------------------------
    # Sessions
    # -------------------------------------------------------------------------
    def create_session(self, owner_user_id: str, data: CreateSessionRequest) -> InterviewSession:
        with self.session_factory() as db:
            user = db.get(UserORM, owner_user_id)
            if user is None:
                raise APIError(401, "UNAUTHORIZED", "Authenticated interviewer required.")
            now = iso_now()
            title = sanitize_text(data.title, 160) or "Untitled System Design Interview"
            prompt = sanitize_text(data.prompt, 4000)

            session_row = InterviewSessionORM(
                id=uid("ses"),
                owner_user_id=owner_user_id,
                title=title,
                prompt=prompt,
                state="draft",
                candidate_editing_enabled=True,
                max_participants=data.max_participants,
                duration_minutes=data.duration_minutes,
                scheduled_at=None,
                started_at=None,
                ended_at=None,
                created_at=now,
                updated_at=now,
            )
            db.add(session_row)
            db.flush()

            owner_part = ParticipantORM(
                id=uid("part"),
                session_id=session_row.id,
                user_id=owner_user_id,
                display_name=user.display_name,
                role="owner",
                color=PARTICIPANT_COLORS[1],
                joined_at=now,
                left_at=None,
            )
            db.add(owner_part)

            initial_state = (
                create_video_streaming_template(owner_part.id)
                if data.template == "video-streaming"
                else create_empty_canvas()
            )
            db.add(
                CanvasSnapshotORM(
                    id=uid("snap"),
                    session_id=session_row.id,
                    canvas_document_id=f"doc_{session_row.id}",
                    operation_cursor=0,
                    state_json=initial_state.model_dump(mode="json"),
                    checksum="init",
                    created_at=now,
                )
            )
            self._add_audit(db, session_row.id, owner_user_id, "session_created")
            db.commit()
            return _to_session(session_row)

    def list_sessions(self, owner_user_id: str) -> List[SessionSummary]:
        with self.session_factory() as db:
            session_rows = db.scalars(
                select(InterviewSessionORM)
                .where(InterviewSessionORM.owner_user_id == owner_user_id)
                .order_by(InterviewSessionORM.updated_at.desc())
            ).all()

            summaries: List[SessionSummary] = []
            for s_row in session_rows:
                part_rows = db.scalars(
                    select(ParticipantORM).where(
                        ParticipantORM.session_id == s_row.id,
                        ParticipantORM.left_at.is_(None),
                    )
                ).all()
                link_row = db.scalars(
                    select(GuestLinkORM).where(
                        GuestLinkORM.session_id == s_row.id,
                        GuestLinkORM.revoked_at.is_(None),
                    )
                ).first()
                s_model = _to_session(s_row)
                summaries.append(
                    SessionSummary(
                        **s_model.model_dump(),
                        participant_names=[p.display_name for p in part_rows],
                        active_link=_to_guest_link(link_row) if link_row is not None else None,
                    )
                )
            return summaries

    def get_session(
        self,
        session_id: str,
        actor_kind: str,
        actor_id: str,
        collab_creds: Optional[CollabCredentials] = None,
    ) -> InterviewSession:
        with self.session_factory() as db:
            session_row, _ = self._assert_session_access(
                db, session_id, actor_kind, actor_id, collab_creds
            )
            return _to_session(session_row)

    async def update_session(
        self, owner_user_id: str, session_id: str, patch: UpdateSessionRequest
    ) -> InterviewSession:
        permission_changed = False
        new_editing_enabled = True
        with self.session_factory() as db:
            session_row = self._assert_owner(db, session_id, owner_user_id)
            prev_editing = session_row.candidate_editing_enabled

            if patch.title is not None:
                session_row.title = sanitize_text(patch.title, 160)
            if patch.prompt is not None:
                session_row.prompt = sanitize_text(patch.prompt, 4000)
            if patch.candidate_editing_enabled is not None:
                session_row.candidate_editing_enabled = patch.candidate_editing_enabled
            if patch.state is not None:
                session_row.state = patch.state
            session_row.updated_at = iso_now()

            if prev_editing != session_row.candidate_editing_enabled:
                permission_changed = True
                new_editing_enabled = session_row.candidate_editing_enabled
                self._add_audit(
                    db,
                    session_id,
                    owner_user_id,
                    "permission_changed",
                    {"candidate_editing_enabled": new_editing_enabled},
                )
            db.commit()
            updated = _to_session(session_row)

        if permission_changed:
            await self.rooms.broadcast(
                session_id,
                PermissionChangedEvent(
                    session_id=session_id,
                    candidate_editing_enabled=new_editing_enabled,
                ),
            )
        return updated

    def start_session(self, owner_user_id: str, session_id: str) -> InterviewSession:
        with self.session_factory() as db:
            session_row = self._assert_owner(db, session_id, owner_user_id)
            now = iso_now()
            session_row.state = "live"
            session_row.started_at = session_row.started_at or now
            session_row.updated_at = now
            self._add_audit(db, session_id, owner_user_id, "session_started")
            db.commit()
            return _to_session(session_row)

    async def end_session(self, owner_user_id: str, session_id: str) -> EndSessionResponse:
        with self.session_factory() as db:
            session_row = self._assert_owner(db, session_id, owner_user_id)
            now = iso_now()
            session_row.state = "ended"
            session_row.candidate_editing_enabled = False
            session_row.ended_at = now
            session_row.updated_at = now
            final_snapshot = self._create_snapshot_in_tx(db, session_id)
            self._add_audit(
                db,
                session_id,
                owner_user_id,
                "session_ended",
                {"snapshot_id": final_snapshot.id},
            )
            db.commit()
            updated = _to_session(session_row)

        await self.rooms.broadcast(
            session_id,
            SessionEndedEvent(
                session_id=session_id,
                final_snapshot=final_snapshot,
            ),
        )
        return EndSessionResponse(session=updated, finalSnapshot=final_snapshot)

    def duplicate_session(self, owner_user_id: str, session_id: str) -> InterviewSession:
        with self.session_factory() as db:
            source = self._assert_owner(db, session_id, owner_user_id)
            _, _, current_state = self._compute_state_in_tx(db, session_id)
            source_title = source.title
            source_prompt = source.prompt
            source_duration = source.duration_minutes
            source_max = source.max_participants

        copy = self.create_session(
            owner_user_id,
            CreateSessionRequest(
                title=f"{source_title} (Copy)"[:160],
                prompt=source_prompt,
                duration_minutes=source_duration,
                max_participants=source_max,
                template="blank",
            ),
        )
        with self.session_factory() as db:
            snap_row = db.scalars(
                select(CanvasSnapshotORM).where(CanvasSnapshotORM.session_id == copy.id)
            ).first()
            if snap_row is not None:
                snap_row.state_json = current_state.model_dump(mode="json")
            db.commit()
        return copy

    def archive_session(self, owner_user_id: str, session_id: str) -> InterviewSession:
        with self.session_factory() as db:
            session_row = self._assert_owner(db, session_id, owner_user_id)
            session_row.state = "archived"
            session_row.updated_at = iso_now()
            db.commit()
            return _to_session(session_row)

    # -------------------------------------------------------------------------
    # Guest Links & Candidate Lobby
    # -------------------------------------------------------------------------
    def create_guest_link(
        self,
        owner_user_id: str,
        session_id: str,
        options: Optional[CreateGuestLinkRequest] = None,
    ) -> GuestLinkCreated:
        opts = options or CreateGuestLinkRequest()
        with self.session_factory() as db:
            self._assert_owner(db, session_id, owner_user_id)
            now_dt = utc_now()
            now_iso = now_dt.isoformat().replace("+00:00", "Z")

            if opts.rotate_existing:
                active_links = db.scalars(
                    select(GuestLinkORM).where(
                        GuestLinkORM.session_id == session_id,
                        GuestLinkORM.revoked_at.is_(None),
                    )
                ).all()
                for existing in active_links:
                    existing.revoked_at = now_iso

            raw_token = generate_high_entropy_token(16)
            token_hash = hash_guest_token(raw_token)
            expires_at = (
                (now_dt + timedelta(minutes=opts.expires_in_minutes))
                .isoformat()
                .replace("+00:00", "Z")
                if opts.expires_in_minutes is not None
                else None
            )
            link_row = GuestLinkORM(
                id=uid("lnk"),
                session_id=session_id,
                token_hash=token_hash,
                role_granted=opts.role_granted,
                expires_at=expires_at,
                max_uses=opts.max_uses,
                use_count=0,
                revoked_at=None,
                created_at=now_iso,
            )
            db.add(link_row)
            self._add_audit(db, session_id, owner_user_id, "link_created", {"link_id": link_row.id})
            db.commit()
            return GuestLinkCreated(
                link=_to_guest_link(link_row),
                raw_token=raw_token,
                url=f"{self.join_base_url}/{raw_token}",
            )

    def revoke_guest_link(self, owner_user_id: str, session_id: str, link_id: str) -> None:
        with self.session_factory() as db:
            self._assert_owner(db, session_id, owner_user_id)
            link_row = db.get(GuestLinkORM, link_id)
            if link_row is None or link_row.session_id != session_id:
                raise APIError(404, "LINK_NOT_FOUND", "Guest link not found.")
            link_row.revoked_at = iso_now()
            self._add_audit(db, session_id, owner_user_id, "link_revoked", {"link_id": link_id})
            db.commit()

    def _resolve_link_in_tx(
        self, db: Session, raw_token: str
    ) -> Tuple[GuestLinkORM, InterviewSessionORM]:
        digest = hash_guest_token(raw_token)
        link = db.scalars(select(GuestLinkORM).where(GuestLinkORM.token_hash == digest)).first()
        if link is None:
            raise APIError(404, "INVALID_TOKEN", "This invite link is invalid.")
        if link.revoked_at is not None:
            raise APIError(410, "LINK_REVOKED", "This invite link has been revoked.")
        if link.expires_at is not None:
            exp = datetime.fromisoformat(link.expires_at.replace("Z", "+00:00"))
            if exp < utc_now():
                raise APIError(410, "LINK_EXPIRED", "This invite link has expired.")
        if link.max_uses is not None and link.use_count >= link.max_uses:
            raise APIError(409, "LINK_MAX_USES", "This invite link has reached its usage limit.")

        session = db.get(InterviewSessionORM, link.session_id)
        if session is None or session.state == "archived":
            raise APIError(410, "SESSION_UNAVAILABLE", "This interview session is no longer available.")
        if session.state == "ended":
            raise APIError(409, "SESSION_ENDED", "This interview session has already ended.")

        active_count = (
            db.scalar(
                select(func.count(ParticipantORM.id)).where(
                    ParticipantORM.session_id == session.id,
                    ParticipantORM.left_at.is_(None),
                )
            )
            or 0
        )
        if active_count >= session.max_participants:
            raise APIError(409, "SESSION_FULL", "This session has reached its maximum capacity.")
        return link, session

    def inspect_guest_token(self, raw_token: str) -> GuestTokenInspection:
        with self.session_factory() as db:
            try:
                _, session = self._resolve_link_in_tx(db, raw_token)
                return GuestTokenInspection(
                    session_id=session.id,
                    title=session.title,
                    state=session.state,  # type: ignore[arg-type]
                    joinable=True,
                )
            except APIError as err:
                return GuestTokenInspection(
                    session_id="",
                    title="Interview Session",
                    state="ended",
                    joinable=False,
                    reason=err.message,
                )

    def join_with_guest_token(self, raw_token: str, display_name: str) -> JoinGuestLinkResponse:
        clean_name = sanitize_text(display_name, 60)
        if not clean_name:
            raise APIError(400, "INVALID_NAME", "Display name is required.")

        with self.session_factory() as db:
            link, session = self._resolve_link_in_tx(db, raw_token)
            link.use_count += 1

            total_count = (
                db.scalar(
                    select(func.count(ParticipantORM.id)).where(
                        ParticipantORM.session_id == session.id
                    )
                )
                or 0
            )
            participant_row = ParticipantORM(
                id=uid("guest"),
                session_id=session.id,
                user_id=None,
                display_name=clean_name,
                role=link.role_granted,
                color=PARTICIPANT_COLORS[int(total_count) % len(PARTICIPANT_COLORS)],
                joined_at=iso_now(),
                left_at=None,
            )
            db.add(participant_row)
            db.flush()
            credentials = self._mint_collab_credentials_in_tx(db, participant_row)
            db.commit()
            return JoinGuestLinkResponse(
                session=_to_session(session),
                participant=_to_participant(participant_row),
                credentials=credentials,
            )

    # -------------------------------------------------------------------------
    # Participants
    # -------------------------------------------------------------------------
    def list_participants(
        self,
        session_id: str,
        actor_kind: str,
        actor_id: str,
        collab_creds: Optional[CollabCredentials] = None,
    ) -> List[Participant]:
        with self.session_factory() as db:
            self._assert_session_access(db, session_id, actor_kind, actor_id, collab_creds)
            rows = db.scalars(
                select(ParticipantORM).where(
                    ParticipantORM.session_id == session_id,
                    ParticipantORM.left_at.is_(None),
                )
            ).all()
            return [_to_participant(r) for r in rows]

    async def remove_participant(
        self, owner_user_id: str, session_id: str, participant_id: str
    ) -> None:
        with self.session_factory() as db:
            self._assert_owner(db, session_id, owner_user_id)
            participant = db.get(ParticipantORM, participant_id)
            if participant is None or participant.session_id != session_id:
                raise APIError(404, "PARTICIPANT_NOT_FOUND", "Participant not found.")
            participant.left_at = iso_now()
            db.execute(
                delete(CollabTokenORM).where(CollabTokenORM.participant_id == participant_id)
            )
            self._add_audit(
                db,
                session_id,
                owner_user_id,
                "participant_removed",
                {"participant_id": participant_id},
            )
            db.commit()

        await self.rooms.kick_participant(session_id, participant_id)

    # -------------------------------------------------------------------------
    # Canvas, Operations, Export & Audit
    # -------------------------------------------------------------------------
    def get_canvas_access(
        self,
        session_id: str,
        actor_kind: str,
        actor_id: str,
        collab_creds: Optional[CollabCredentials] = None,
    ) -> CanvasAccessResponse:
        with self.session_factory() as db:
            _, participant = self._assert_session_access(
                db, session_id, actor_kind, actor_id, collab_creds
            )
            if participant is None:
                raise APIError(403, "FORBIDDEN", "Participant not authorized for this canvas.")
            snapshot, operations, _ = self._compute_state_in_tx(db, session_id)
            credentials = self._mint_collab_credentials_in_tx(db, participant)
            db.commit()
            return CanvasAccessResponse(
                snapshot=snapshot,
                operations=operations,
                credentials=credentials,
            )

    async def submit_operation(
        self,
        session_id: str,
        credentials: CollabCredentials,
        client_operation_id: str,
        payload: CanvasOpPayload,
    ) -> CanvasOperation:
        if credentials.session_id != session_id:
            raise APIError(403, "FORBIDDEN", "Not authorized to edit this session.")

        with self.session_factory() as db:
            session = db.get(InterviewSessionORM, session_id)
            if session is None:
                raise APIError(404, "SESSION_NOT_FOUND", "Session does not exist.")

            participant = db.get(ParticipantORM, credentials.participant_id)
            if (
                participant is None
                or participant.session_id != session_id
                or participant.left_at is not None
            ):
                raise APIError(403, "FORBIDDEN", "Not authorized to edit this session.")

            if participant.role == "observer":
                raise APIError(403, "READ_ONLY", "Observers cannot edit the canvas.")
            if session.state in ("ended", "archived"):
                raise APIError(409, "SESSION_ENDED", "Session has ended and is read-only.")
            if participant.role == "candidate" and not session.candidate_editing_enabled:
                raise APIError(403, "EDITING_LOCKED", "Candidate editing is currently locked.")
            if isinstance(payload, ClearCanvasPayload) and participant.role != "owner":
                raise APIError(403, "FORBIDDEN", "Only the owner can clear the canvas.")

            existing_op = db.scalars(
                select(CanvasOperationORM).where(
                    CanvasOperationORM.session_id == session_id,
                    CanvasOperationORM.client_operation_id == client_operation_id,
                )
            ).first()
            if existing_op is not None:
                return _to_operation(existing_op)

            if isinstance(payload, ClearCanvasPayload):
                self._create_snapshot_in_tx(db, session_id)
                self._add_audit(db, session_id, participant.id, "canvas_cleared")

            max_cursor = db.scalar(
                select(func.max(CanvasOperationORM.cursor)).where(
                    CanvasOperationORM.session_id == session_id
                )
            )
            next_cursor = (int(max_cursor) + 1) if max_cursor is not None else 1
            now = iso_now()

            op_row = CanvasOperationORM(
                id=uid("op"),
                session_id=session_id,
                canvas_document_id=f"doc_{session_id}",
                actor_id=participant.id,
                client_operation_id=client_operation_id,
                payload_json=payload.model_dump(mode="json"),
                server_received_at=now,
                cursor=next_cursor,
            )
            db.add(op_row)
            session.updated_at = now
            db.flush()

            if next_cursor % 25 == 0:
                self._create_snapshot_in_tx(db, session_id)

            db.commit()
            operation = _to_operation(op_row)

        await self.rooms.broadcast(
            session_id,
            DocumentUpdateEvent(session_id=session_id, operation=operation),
        )
        return operation

    def export_canvas_json(
        self,
        session_id: str,
        actor_kind: str,
        actor_id: str,
        collab_creds: Optional[CollabCredentials] = None,
    ) -> CanvasExportResponse:
        with self.session_factory() as db:
            session_row, _ = self._assert_session_access(
                db, session_id, actor_kind, actor_id, collab_creds
            )
            _, _, state = self._compute_state_in_tx(db, session_id)
            return CanvasExportResponse(
                exported_at=iso_now(),
                session=CanvasExportSessionInfo(
                    id=session_row.id,
                    title=session_row.title,
                    state=session_row.state,  # type: ignore[arg-type]
                ),
                canvas=state,
            )

    def get_audit_events(self, owner_user_id: str, session_id: str) -> List[AuditEvent]:
        with self.session_factory() as db:
            self._assert_owner(db, session_id, owner_user_id)
            rows = db.scalars(
                select(AuditEventORM)
                .where(AuditEventORM.session_id == session_id)
                .order_by(AuditEventORM.timestamp.asc())
            ).all()
            return [_to_audit_event(r) for r in rows]
