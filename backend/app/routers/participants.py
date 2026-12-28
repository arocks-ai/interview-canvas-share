from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, Response, status

from app.auth.dependencies import ActorContext, get_store, require_actor, require_interviewer
from app.models.domain import Participant, User
from app.store.sqlalchemy_store import DatabaseStore

router = APIRouter(prefix="/api/v1/sessions/{sessionId}/participants", tags=["Participants"])


@router.get("", response_model=List[Participant])
def list_participants(
    sessionId: str,
    actor: ActorContext = Depends(require_actor),
    store: DatabaseStore = Depends(get_store),
) -> List[Participant]:
    return store.list_participants(
        session_id=sessionId,
        actor_kind=actor.kind,
        actor_id=actor.actor_id,
        collab_creds=actor.credentials,
    )


@router.delete(
    "/{participantId}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def remove_participant(
    sessionId: str,
    participantId: str,
    current_user: User = Depends(require_interviewer),
    store: DatabaseStore = Depends(get_store),
) -> Response:
    await store.remove_participant(current_user.id, sessionId, participantId)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
