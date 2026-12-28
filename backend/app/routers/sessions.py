from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, status

from app.auth.dependencies import ActorContext, get_store, require_actor, require_interviewer
from app.models.domain import InterviewSession, User
from app.models.schemas import (
    CreateSessionRequest,
    EndSessionResponse,
    SessionSummary,
    UpdateSessionRequest,
)
from app.store.sqlalchemy_store import DatabaseStore

router = APIRouter(prefix="/api/v1/sessions", tags=["Sessions"])


@router.post("", response_model=InterviewSession, status_code=status.HTTP_201_CREATED)
def create_session(
    body: CreateSessionRequest,
    current_user: User = Depends(require_interviewer),
    store: DatabaseStore = Depends(get_store),
) -> InterviewSession:
    return store.create_session(current_user.id, body)


@router.get("", response_model=List[SessionSummary])
def list_sessions(
    current_user: User = Depends(require_interviewer),
    store: DatabaseStore = Depends(get_store),
) -> List[SessionSummary]:
    return store.list_sessions(current_user.id)


@router.get("/{sessionId}", response_model=InterviewSession)
def get_session(
    sessionId: str,
    actor: ActorContext = Depends(require_actor),
    store: DatabaseStore = Depends(get_store),
) -> InterviewSession:
    return store.get_session(
        session_id=sessionId,
        actor_kind=actor.kind,
        actor_id=actor.actor_id,
        collab_creds=actor.credentials,
    )


@router.patch("/{sessionId}", response_model=InterviewSession)
async def update_session(
    sessionId: str,
    body: UpdateSessionRequest,
    current_user: User = Depends(require_interviewer),
    store: DatabaseStore = Depends(get_store),
) -> InterviewSession:
    return await store.update_session(current_user.id, sessionId, body)


@router.post("/{sessionId}/start", response_model=InterviewSession)
def start_session(
    sessionId: str,
    current_user: User = Depends(require_interviewer),
    store: DatabaseStore = Depends(get_store),
) -> InterviewSession:
    return store.start_session(current_user.id, sessionId)


@router.post("/{sessionId}/end", response_model=EndSessionResponse)
async def end_session(
    sessionId: str,
    current_user: User = Depends(require_interviewer),
    store: DatabaseStore = Depends(get_store),
) -> EndSessionResponse:
    return await store.end_session(current_user.id, sessionId)


@router.post("/{sessionId}/duplicate", response_model=InterviewSession, status_code=status.HTTP_201_CREATED)
def duplicate_session(
    sessionId: str,
    current_user: User = Depends(require_interviewer),
    store: DatabaseStore = Depends(get_store),
) -> InterviewSession:
    return store.duplicate_session(current_user.id, sessionId)


@router.post("/{sessionId}/archive", response_model=InterviewSession)
def archive_session(
    sessionId: str,
    current_user: User = Depends(require_interviewer),
    store: DatabaseStore = Depends(get_store),
) -> InterviewSession:
    return store.archive_session(current_user.id, sessionId)
