from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends

from app.auth.dependencies import (
    ActorContext,
    get_store,
    require_actor,
    require_collab_credentials,
    require_interviewer,
)
from app.models.domain import AuditEvent, CanvasOperation, CollabCredentials, User
from app.models.schemas import (
    CanvasAccessResponse,
    CanvasExportResponse,
    SubmitCanvasOperationRequest,
)
from app.store.sqlalchemy_store import DatabaseStore

router = APIRouter(prefix="/api/v1/sessions/{sessionId}", tags=["Canvas"])


@router.get("/canvas-access", response_model=CanvasAccessResponse)
def get_canvas_access(
    sessionId: str,
    actor: ActorContext = Depends(require_actor),
    store: DatabaseStore = Depends(get_store),
) -> CanvasAccessResponse:
    return store.get_canvas_access(
        session_id=sessionId,
        actor_kind=actor.kind,
        actor_id=actor.actor_id,
        collab_creds=actor.credentials,
    )


@router.post("/canvas/operations", response_model=CanvasOperation)
async def submit_canvas_operation(
    sessionId: str,
    body: SubmitCanvasOperationRequest,
    credentials: CollabCredentials = Depends(require_collab_credentials),
    store: DatabaseStore = Depends(get_store),
) -> CanvasOperation:
    return await store.submit_operation(
        session_id=sessionId,
        credentials=credentials,
        client_operation_id=body.client_operation_id,
        payload=body.payload,
    )


@router.get("/canvas/export", response_model=CanvasExportResponse)
def export_canvas_json(
    sessionId: str,
    actor: ActorContext = Depends(require_actor),
    store: DatabaseStore = Depends(get_store),
) -> CanvasExportResponse:
    return store.export_canvas_json(
        session_id=sessionId,
        actor_kind=actor.kind,
        actor_id=actor.actor_id,
        collab_creds=actor.credentials,
    )


@router.get("/audit-events", response_model=List[AuditEvent])
def get_audit_events(
    sessionId: str,
    current_user: User = Depends(require_interviewer),
    store: DatabaseStore = Depends(get_store),
) -> List[AuditEvent]:
    return store.get_audit_events(current_user.id, sessionId)
