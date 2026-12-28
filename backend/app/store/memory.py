from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import WebSocket

from app.auth.security import (
    COLLAB_TOKEN_EXPIRE_SECONDS,
    generate_high_entropy_token,
    hash_guest_token,
    hash_password,
    verify_password,
)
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
    Point2D,
    PresenceState,
    PresenceUpdateEvent,
    ServerSocketEvent,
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


class RoomManager:
    """Manages active WebSocket connections and ephemeral presence per session."""

    def __init__(self) -> None:
        self._sockets: Dict[str, Dict[str, WebSocket]] = {}
        self._presence: Dict[str, Dict[str, PresenceState]] = {}

    def get_presence(self, session_id: str) -> List[PresenceState]:
        return list(self._presence.get(session_id, {}).values())

    async def join(
        self,
        session_id: str,
        participant: Participant,
        websocket: WebSocket,
    ) -> List[PresenceState]:
        room_sockets = self._sockets.setdefault(session_id, {})
        room_presence = self._presence.setdefault(session_id, {})

        room_sockets[participant.id] = websocket
        room_presence[participant.id] = PresenceState(
            participant_id=participant.id,
            display_name=participant.display_name,
            role=participant.role,
            color=participant.color,
            connection_state="connected",
            cursor=None,
            selected_ids=[],
        )
        return list(room_presence.values())

    async def leave(
        self,
        session_id: str,
        participant_id: str,
        websocket: Optional[WebSocket] = None,
    ) -> None:
        room_sockets = self._sockets.get(session_id)
        room_presence = self._presence.get(session_id)
        if room_sockets is None or room_presence is None:
            return
        if websocket is not None and room_sockets.get(participant_id) is not websocket:
            return
        room_sockets.pop(participant_id, None)
        room_presence.pop(participant_id, None)
        await self.broadcast(
            session_id,
            PresenceUpdateEvent(
                session_id=session_id,
                presence=list(room_presence.values()),
            ),
        )

    async def kick_participant(self, session_id: str, participant_id: str) -> None:
        room_sockets = self._sockets.get(session_id)
        room_presence = self._presence.get(session_id)
        ws = room_sockets.pop(participant_id, None) if room_sockets else None
        if room_presence is not None:
            room_presence.pop(participant_id, None)
        if ws is not None:
            try:
                await ws.close(code=4403, reason="Participant removed from session.")
            except Exception:
                pass
        if room_presence is not None:
            await self.broadcast(
                session_id,
                PresenceUpdateEvent(
                    session_id=session_id,
                    presence=list(room_presence.values()),
                ),
            )

    async def update_presence(
        self,
        session_id: str,
        participant_id: str,
        cursor: Optional[Point2D],
        selected_ids: List[str],
    ) -> None:
        room_presence = self._presence.get(session_id)
        if not room_presence or participant_id not in room_presence:
            return
        current = room_presence[participant_id]
        room_presence[participant_id] = current.model_copy(
            update={"cursor": cursor, "selected_ids": selected_ids}
        )
        await self.broadcast(
            session_id,
            PresenceUpdateEvent(
                session_id=session_id,
                presence=list(room_presence.values()),
            ),
        )

    async def broadcast(self, session_id: str, event: ServerSocketEvent) -> None:
        room_sockets = self._sockets.get(session_id)
        if not room_sockets:
            return
        payload = event.model_dump(mode="json")
        stale_ids: List[str] = []
        for pid, ws in list(room_sockets.items()):
            try:
                await ws.send_json(payload)
            except Exception:
                stale_ids.append(pid)
        for pid in stale_ids:
            room_sockets.pop(pid, None)
            if session_id in self._presence:
                self._presence[session_id].pop(pid, None)


class InMemoryStore:
    """In-memory data store implementing the full SysDesignLive backend domain."""

    def __init__(self, *, seed: bool = True, join_base_url: str = "https://sysdesign.live/join") -> None:
        self.join_base_url = join_base_url.rstrip("/")
        self.users: Dict[str, User] = {}
        self.password_hashes: Dict[str, str] = {}
        self.sessions: Dict[str, InterviewSession] = {}
        self.links: Dict[str, GuestLink] = {}
        self.participants: Dict[str, Participant] = {}
        self.snapshots: Dict[str, List[CanvasSnapshot]] = {}
        self.operations: Dict[str, List[CanvasOperation]] = {}
        self.audit: List[AuditEvent] = []
        self.collab_tokens: Dict[str, CollabCredentials] = {}
        self.rooms = RoomManager()

        if seed:
            self._seed_demo_data()

    def _seed_demo_data(self) -> None:
        now = iso_now()
        owner = User(
            id=DEMO_OWNER_ID,
            email=DEMO_OWNER_EMAIL,
            display_name=DEMO_OWNER_NAME,
            organization_id="org_1",
            created_at=now,
        )
        self.users[owner.id] = owner
        self.password_hashes[owner.id] = hash_password(DEMO_OWNER_PASSWORD)

        # 1. Live demo session: Video Streaming Platform
        video_session = InterviewSession(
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
        self.sessions[video_session.id] = video_session

        owner_part_video = Participant(
            id="part_owner_demo",
            session_id=video_session.id,
            user_id=owner.id,
            display_name=owner.display_name,
            role="owner",
            color=PARTICIPANT_COLORS[1],
            joined_at=now,
            left_at=None,
        )
        self.participants[owner_part_video.id] = owner_part_video
        self.snapshots[video_session.id] = [
            CanvasSnapshot(
                id="snap_demo_0",
                canvas_document_id=f"doc_{video_session.id}",
                operation_cursor=0,
                state=create_video_streaming_template(owner_part_video.id),
                checksum="seed_v1",
                created_at=now,
            )
        ]
        self.operations[video_session.id] = []
        self._record_audit(video_session.id, owner.id, "session_created")
        self._record_audit(video_session.id, owner.id, "session_started")

        # 2. Draft demo session: Distributed URL Shortener
        earlier = (utc_now() - timedelta(minutes=15)).isoformat().replace("+00:00", "Z")
        shortener_session = InterviewSession(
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
        self.sessions[shortener_session.id] = shortener_session

        owner_part_shortener = Participant(
            id="part_owner_shortener",
            session_id=shortener_session.id,
            user_id=owner.id,
            display_name=owner.display_name,
            role="owner",
            color=PARTICIPANT_COLORS[1],
            joined_at=earlier,
            left_at=None,
        )
        self.participants[owner_part_shortener.id] = owner_part_shortener
        self.snapshots[shortener_session.id] = [
            CanvasSnapshot(
                id="snap_shortener_0",
                canvas_document_id=f"doc_{shortener_session.id}",
                operation_cursor=0,
                state=create_url_shortener_template(owner_part_shortener.id),
                checksum="seed_shortener_v1",
                created_at=earlier,
            )
        ]
        self.operations[shortener_session.id] = []
        self._record_audit(shortener_session.id, owner.id, "session_created")

    # -------------------------------------------------------------------------
    # Internal Helpers
    # -------------------------------------------------------------------------
    def _record_audit(
        self,
        session_id: str,
        actor_id: str,
        action: AuditAction,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.audit.append(
            AuditEvent(
                id=uid("aud"),
                session_id=session_id,
                actor_id=actor_id,
                action=action,
                timestamp=iso_now(),
                metadata=metadata,
            )
        )

    def _get_participant_for_actor(self, session_id: str, actor_id: str) -> Optional[Participant]:
        for p in self.participants.values():
            if p.session_id == session_id and p.left_at is None and (p.id == actor_id or p.user_id == actor_id):
                return p
        return None

    def _assert_owner(self, session_id: str, user_id: str) -> InterviewSession:
        session = self.sessions.get(session_id)
        if session is None:
            raise APIError(404, "SESSION_NOT_FOUND", "Session does not exist.")
        if session.owner_user_id != user_id:
            raise APIError(403, "FORBIDDEN", "Only the session owner can perform this action.")
        return session

    def _assert_session_access(
        self,
        session_id: str,
        actor_kind: str,
        actor_id: str,
        collab_creds: Optional[CollabCredentials] = None,
    ) -> Tuple[InterviewSession, Optional[Participant]]:
        session = self.sessions.get(session_id)
        if session is None:
            raise APIError(404, "SESSION_NOT_FOUND", "Session not found.")

        if actor_kind == "collab":
            if collab_creds is None or collab_creds.session_id != session_id:
                raise APIError(403, "FORBIDDEN", "You do not have access to this session.")
            participant = self.participants.get(collab_creds.participant_id)
            if participant is None or participant.session_id != session_id or participant.left_at is not None:
                raise APIError(403, "FORBIDDEN", "Participant is no longer active in this session.")
            return session, participant

        participant = self._get_participant_for_actor(session_id, actor_id)
        if participant is None and session.owner_user_id != actor_id:
            raise APIError(403, "FORBIDDEN", "You do not have access to this session.")
        return session, participant

    def compute_current_state(
        self, session_id: str
    ) -> Tuple[CanvasSnapshot, List[CanvasOperation], CanvasState]:
        snaps = self.snapshots.get(session_id, [])
        latest = snaps[-1]
        trailing_ops = [
            op for op in self.operations.get(session_id, []) if op.cursor > latest.operation_cursor
        ]
        state = latest.state
        for op in trailing_ops:
            state = apply_operation_to_state(state, op.payload)
        return latest, trailing_ops, state

    def _create_snapshot(self, session_id: str) -> CanvasSnapshot:
        _, _, state = self.compute_current_state(session_id)
        all_ops = self.operations.get(session_id, [])
        cursor = all_ops[-1].cursor if all_ops else 0
        snap = CanvasSnapshot(
            id=uid("snap"),
            canvas_document_id=f"doc_{session_id}",
            operation_cursor=cursor,
            state=state.model_copy(deep=True),
            checksum=f"chk_{cursor}_{len(state.nodes)}",
            created_at=iso_now(),
        )
        self.snapshots.setdefault(session_id, []).append(snap)
        return snap

    def _mint_collab_credentials(self, participant: Participant) -> CollabCredentials:
        expires_at = (
            (utc_now() + timedelta(seconds=COLLAB_TOKEN_EXPIRE_SECONDS))
            .isoformat()
            .replace("+00:00", "Z")
        )
        creds = CollabCredentials(
            session_id=participant.session_id,
            participant_id=participant.id,
            role=participant.role,
            short_lived_token=f"ctok_{secrets.token_urlsafe(24)}",
            expires_at=expires_at,
        )
        self.collab_tokens[creds.short_lived_token] = creds
        return creds

    def verify_collab_token(self, token: str) -> Optional[CollabCredentials]:
        creds = self.collab_tokens.get(token)
        if creds is None:
            return None
        expires = datetime.fromisoformat(creds.expires_at.replace("Z", "+00:00"))
        if expires <= utc_now():
            self.collab_tokens.pop(token, None)
            return None
        participant = self.participants.get(creds.participant_id)
        if participant is None or participant.left_at is not None:
            return None
        return creds

    # -------------------------------------------------------------------------
    # Users & Authentication
    # -------------------------------------------------------------------------
    def get_user(self, user_id: str) -> Optional[User]:
        return self.users.get(user_id)

    def get_user_by_email(self, email: str) -> Optional[User]:
        normalized = email.strip().lower()
        for user in self.users.values():
            if user.email.lower() == normalized:
                return user
        return None

    def register_user(self, email: str, password: str, display_name: Optional[str] = None) -> User:
        normalized_email = sanitize_text(email, 160).lower()
        if self.get_user_by_email(normalized_email) is not None:
            raise APIError(409, "EMAIL_ALREADY_EXISTS", "An account with this email already exists.")
        name = sanitize_text(display_name or normalized_email.split("@")[0], 80) or "Interviewer"
        user = User(
            id=uid("usr"),
            email=normalized_email,
            display_name=name,
            organization_id="org_1",
            created_at=iso_now(),
        )
        self.users[user.id] = user
        self.password_hashes[user.id] = hash_password(password)
        return user

    def authenticate_user(self, email: str, password: str) -> User:
        user = self.get_user_by_email(email)
        if user is None:
            raise APIError(401, "INVALID_CREDENTIALS", "Invalid email or password.")
        stored_hash = self.password_hashes.get(user.id)
        if not stored_hash or not verify_password(password, stored_hash):
            raise APIError(401, "INVALID_CREDENTIALS", "Invalid email or password.")
        return user

    def sign_in_with_magic_link(
        self,
        email: str,
        display_name: Optional[str] = None,
        password: Optional[str] = None,
    ) -> User:
        existing = self.get_user_by_email(email)
        if existing is not None:
            if password is not None:
                stored_hash = self.password_hashes.get(existing.id)
                if not stored_hash or not verify_password(password, stored_hash):
                    raise APIError(401, "INVALID_CREDENTIALS", "Invalid email or password.")
            return existing
        initial_password = password or secrets.token_urlsafe(24)
        return self.register_user(email=email, password=initial_password, display_name=display_name)

    # -------------------------------------------------------------------------
    # Sessions
    # -------------------------------------------------------------------------
    def create_session(self, owner_user_id: str, data: CreateSessionRequest) -> InterviewSession:
        user = self.users.get(owner_user_id)
        if user is None:
            raise APIError(401, "UNAUTHORIZED", "Authenticated interviewer required.")
        now = iso_now()
        title = sanitize_text(data.title, 160) or "Untitled System Design Interview"
        prompt = sanitize_text(data.prompt, 4000)

        session = InterviewSession(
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
        self.sessions[session.id] = session

        owner_part = Participant(
            id=uid("part"),
            session_id=session.id,
            user_id=owner_user_id,
            display_name=user.display_name,
            role="owner",
            color=PARTICIPANT_COLORS[1],
            joined_at=now,
            left_at=None,
        )
        self.participants[owner_part.id] = owner_part

        initial_state = (
            create_video_streaming_template(owner_part.id)
            if data.template == "video-streaming"
            else create_empty_canvas()
        )
        self.snapshots[session.id] = [
            CanvasSnapshot(
                id=uid("snap"),
                canvas_document_id=f"doc_{session.id}",
                operation_cursor=0,
                state=initial_state,
                checksum="init",
                created_at=now,
            )
        ]
        self.operations[session.id] = []
        self._record_audit(session.id, owner_user_id, "session_created")
        return session

    def list_sessions(self, owner_user_id: str) -> List[SessionSummary]:
        owned = [s for s in self.sessions.values() if s.owner_user_id == owner_user_id]
        owned.sort(key=lambda s: s.updated_at, reverse=True)
        summaries: List[SessionSummary] = []
        for s in owned:
            names = [
                p.display_name
                for p in self.participants.values()
                if p.session_id == s.id and p.left_at is None
            ]
            active_link = next(
                (l for l in self.links.values() if l.session_id == s.id and l.revoked_at is None),
                None,
            )
            summaries.append(
                SessionSummary(
                    **s.model_dump(),
                    participant_names=names,
                    active_link=active_link,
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
        session, _ = self._assert_session_access(session_id, actor_kind, actor_id, collab_creds)
        return session

    async def update_session(
        self, owner_user_id: str, session_id: str, patch: UpdateSessionRequest
    ) -> InterviewSession:
        session = self._assert_owner(session_id, owner_user_id)
        prev_editing = session.candidate_editing_enabled

        updated = session.model_copy(
            update={
                "title": sanitize_text(patch.title, 160) if patch.title is not None else session.title,
                "prompt": sanitize_text(patch.prompt, 4000) if patch.prompt is not None else session.prompt,
                "candidate_editing_enabled": (
                    patch.candidate_editing_enabled
                    if patch.candidate_editing_enabled is not None
                    else session.candidate_editing_enabled
                ),
                "state": patch.state if patch.state is not None else session.state,
                "updated_at": iso_now(),
            }
        )
        self.sessions[session_id] = updated

        if prev_editing != updated.candidate_editing_enabled:
            self._record_audit(
                session_id,
                owner_user_id,
                "permission_changed",
                {"candidate_editing_enabled": updated.candidate_editing_enabled},
            )
            await self.rooms.broadcast(
                session_id,
                PermissionChangedEvent(
                    session_id=session_id,
                    candidate_editing_enabled=updated.candidate_editing_enabled,
                ),
            )
        return updated

    def start_session(self, owner_user_id: str, session_id: str) -> InterviewSession:
        session = self._assert_owner(session_id, owner_user_id)
        now = iso_now()
        updated = session.model_copy(
            update={
                "state": "live",
                "started_at": session.started_at or now,
                "updated_at": now,
            }
        )
        self.sessions[session_id] = updated
        self._record_audit(session_id, owner_user_id, "session_started")
        return updated

    async def end_session(self, owner_user_id: str, session_id: str) -> EndSessionResponse:
        session = self._assert_owner(session_id, owner_user_id)
        now = iso_now()
        updated = session.model_copy(
            update={
                "state": "ended",
                "candidate_editing_enabled": False,
                "ended_at": now,
                "updated_at": now,
            }
        )
        self.sessions[session_id] = updated
        final_snapshot = self._create_snapshot(session_id)
        self._record_audit(session_id, owner_user_id, "session_ended", {"snapshot_id": final_snapshot.id})
        await self.rooms.broadcast(
            session_id,
            SessionEndedEvent(
                session_id=session_id,
                final_snapshot=final_snapshot,
            ),
        )
        return EndSessionResponse(session=updated, finalSnapshot=final_snapshot)

    def duplicate_session(self, owner_user_id: str, session_id: str) -> InterviewSession:
        source = self._assert_owner(session_id, owner_user_id)
        _, _, current_state = self.compute_current_state(session_id)
        copy = self.create_session(
            owner_user_id,
            CreateSessionRequest(
                title=f"{source.title} (Copy)"[:160],
                prompt=source.prompt,
                duration_minutes=source.duration_minutes,
                max_participants=source.max_participants,
                template="blank",
            ),
        )
        self.snapshots[copy.id][0] = self.snapshots[copy.id][0].model_copy(
            update={"state": current_state.model_copy(deep=True)}
        )
        return copy

    def archive_session(self, owner_user_id: str, session_id: str) -> InterviewSession:
        session = self._assert_owner(session_id, owner_user_id)
        updated = session.model_copy(update={"state": "archived", "updated_at": iso_now()})
        self.sessions[session_id] = updated
        return updated

    # -------------------------------------------------------------------------
    # Guest Links & Candidate Lobby
    # -------------------------------------------------------------------------
    def create_guest_link(
        self,
        owner_user_id: str,
        session_id: str,
        options: Optional[CreateGuestLinkRequest] = None,
    ) -> GuestLinkCreated:
        self._assert_owner(session_id, owner_user_id)
        opts = options or CreateGuestLinkRequest()
        now_dt = utc_now()
        now_iso = now_dt.isoformat().replace("+00:00", "Z")

        if opts.rotate_existing:
            for lid, existing in list(self.links.items()):
                if existing.session_id == session_id and existing.revoked_at is None:
                    self.links[lid] = existing.model_copy(update={"revoked_at": now_iso})

        raw_token = generate_high_entropy_token(16)
        token_hash = hash_guest_token(raw_token)
        expires_at = (
            (now_dt + timedelta(minutes=opts.expires_in_minutes)).isoformat().replace("+00:00", "Z")
            if opts.expires_in_minutes is not None
            else None
        )
        link = GuestLink(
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
        self.links[link.id] = link
        self._record_audit(session_id, owner_user_id, "link_created", {"link_id": link.id})
        return GuestLinkCreated(
            link=link,
            raw_token=raw_token,
            url=f"{self.join_base_url}/{raw_token}",
        )

    def revoke_guest_link(self, owner_user_id: str, session_id: str, link_id: str) -> None:
        self._assert_owner(session_id, owner_user_id)
        link = self.links.get(link_id)
        if link is None or link.session_id != session_id:
            raise APIError(404, "LINK_NOT_FOUND", "Guest link not found.")
        self.links[link_id] = link.model_copy(update={"revoked_at": iso_now()})
        self._record_audit(session_id, owner_user_id, "link_revoked", {"link_id": link_id})

    def _resolve_link(self, raw_token: str) -> Tuple[GuestLink, InterviewSession]:
        digest = hash_guest_token(raw_token)
        link = next((l for l in self.links.values() if l.token_hash == digest), None)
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

        session = self.sessions.get(link.session_id)
        if session is None or session.state == "archived":
            raise APIError(410, "SESSION_UNAVAILABLE", "This interview session is no longer available.")
        if session.state == "ended":
            raise APIError(409, "SESSION_ENDED", "This interview session has already ended.")

        active_count = sum(
            1 for p in self.participants.values() if p.session_id == session.id and p.left_at is None
        )
        if active_count >= session.max_participants:
            raise APIError(409, "SESSION_FULL", "This session has reached its maximum capacity.")
        return link, session

    def inspect_guest_token(self, raw_token: str) -> GuestTokenInspection:
        try:
            _, session = self._resolve_link(raw_token)
            return GuestTokenInspection(
                session_id=session.id,
                title=session.title,
                state=session.state,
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
        link, session = self._resolve_link(raw_token)
        self.links[link.id] = link.model_copy(update={"use_count": link.use_count + 1})

        existing_count = sum(1 for p in self.participants.values() if p.session_id == session.id)
        participant = Participant(
            id=uid("guest"),
            session_id=session.id,
            user_id=None,
            display_name=clean_name,
            role=link.role_granted,
            color=PARTICIPANT_COLORS[existing_count % len(PARTICIPANT_COLORS)],
            joined_at=iso_now(),
            left_at=None,
        )
        self.participants[participant.id] = participant
        credentials = self._mint_collab_credentials(participant)
        return JoinGuestLinkResponse(
            session=session,
            participant=participant,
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
        self._assert_session_access(session_id, actor_kind, actor_id, collab_creds)
        return [
            p
            for p in self.participants.values()
            if p.session_id == session_id and p.left_at is None
        ]

    async def remove_participant(
        self, owner_user_id: str, session_id: str, participant_id: str
    ) -> None:
        self._assert_owner(session_id, owner_user_id)
        participant = self.participants.get(participant_id)
        if participant is None or participant.session_id != session_id:
            raise APIError(404, "PARTICIPANT_NOT_FOUND", "Participant not found.")
        self.participants[participant_id] = participant.model_copy(update={"left_at": iso_now()})
        # Invalidate any short-lived tokens belonging to this removed participant
        for tok, creds in list(self.collab_tokens.items()):
            if creds.participant_id == participant_id:
                self.collab_tokens.pop(tok, None)
        await self.rooms.kick_participant(session_id, participant_id)
        self._record_audit(
            session_id,
            owner_user_id,
            "participant_removed",
            {"participant_id": participant_id},
        )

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
        _, participant = self._assert_session_access(session_id, actor_kind, actor_id, collab_creds)
        if participant is None:
            raise APIError(403, "FORBIDDEN", "Participant not authorized for this canvas.")
        snapshot, operations, _ = self.compute_current_state(session_id)
        credentials = self._mint_collab_credentials(participant)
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

        session = self.sessions.get(session_id)
        if session is None:
            raise APIError(404, "SESSION_NOT_FOUND", "Session does not exist.")

        participant = self.participants.get(credentials.participant_id)
        if participant is None or participant.session_id != session_id or participant.left_at is not None:
            raise APIError(403, "FORBIDDEN", "Not authorized to edit this session.")

        if participant.role == "observer":
            raise APIError(403, "READ_ONLY", "Observers cannot edit the canvas.")
        if session.state in ("ended", "archived"):
            raise APIError(409, "SESSION_ENDED", "Session has ended and is read-only.")
        if participant.role == "candidate" and not session.candidate_editing_enabled:
            raise APIError(403, "EDITING_LOCKED", "Candidate editing is currently locked.")
        if isinstance(payload, ClearCanvasPayload) and participant.role != "owner":
            raise APIError(403, "FORBIDDEN", "Only the owner can clear the canvas.")

        room_ops = self.operations.setdefault(session_id, [])
        for existing in room_ops:
            if existing.client_operation_id == client_operation_id:
                return existing

        if isinstance(payload, ClearCanvasPayload):
            self._create_snapshot(session_id)
            self._record_audit(session_id, participant.id, "canvas_cleared")

        next_cursor = room_ops[-1].cursor + 1 if room_ops else 1
        now = iso_now()
        operation = CanvasOperation(
            id=uid("op"),
            canvas_document_id=f"doc_{session_id}",
            actor_id=participant.id,
            client_operation_id=client_operation_id,
            payload=payload,
            server_received_at=now,
            cursor=next_cursor,
        )
        room_ops.append(operation)
        self.sessions[session_id] = session.model_copy(update={"updated_at": now})

        if next_cursor % 25 == 0:
            self._create_snapshot(session_id)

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
        session, _ = self._assert_session_access(session_id, actor_kind, actor_id, collab_creds)
        _, _, state = self.compute_current_state(session_id)
        return CanvasExportResponse(
            exported_at=iso_now(),
            session=CanvasExportSessionInfo(id=session.id, title=session.title, state=session.state),
            canvas=state,
        )

    def get_audit_events(self, owner_user_id: str, session_id: str) -> List[AuditEvent]:
        self._assert_owner(session_id, owner_user_id)
        return [e for e in self.audit if e.session_id == session_id]
