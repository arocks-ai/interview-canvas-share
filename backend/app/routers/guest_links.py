from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Body, Depends, Response, status

from app.auth.dependencies import get_store, require_interviewer
from app.models.domain import User
from app.models.schemas import (
    CreateGuestLinkRequest,
    GuestLinkCreated,
    GuestTokenInspection,
    JoinGuestLinkRequest,
    JoinGuestLinkResponse,
)
from app.store.sqlalchemy_store import DatabaseStore

router = APIRouter(prefix="/api/v1", tags=["Guest Links"])


@router.post(
    "/sessions/{sessionId}/guest-links",
    response_model=GuestLinkCreated,
    status_code=status.HTTP_201_CREATED,
)
def create_guest_link(
    sessionId: str,
    body: Optional[CreateGuestLinkRequest] = Body(default=None),
    current_user: User = Depends(require_interviewer),
    store: DatabaseStore = Depends(get_store),
) -> GuestLinkCreated:
    return store.create_guest_link(current_user.id, sessionId, body)


@router.delete(
    "/sessions/{sessionId}/guest-links/{linkId}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def revoke_guest_link(
    sessionId: str,
    linkId: str,
    current_user: User = Depends(require_interviewer),
    store: DatabaseStore = Depends(get_store),
) -> Response:
    store.revoke_guest_link(current_user.id, sessionId, linkId)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/guest-links/{token}", response_model=GuestTokenInspection)
def inspect_guest_token(
    token: str,
    store: DatabaseStore = Depends(get_store),
) -> GuestTokenInspection:
    return store.inspect_guest_token(token)


@router.post(
    "/guest-links/{token}/join",
    response_model=JoinGuestLinkResponse,
    status_code=status.HTTP_201_CREATED,
)
def join_with_guest_token(
    token: str,
    body: JoinGuestLinkRequest,
    store: DatabaseStore = Depends(get_store),
) -> JoinGuestLinkResponse:
    return store.join_with_guest_token(token, body.display_name)
