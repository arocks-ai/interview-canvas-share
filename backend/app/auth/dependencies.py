from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Optional

from fastapi import Depends, Header, Query, Request

from app.auth.security import decode_access_token
from app.errors import APIError
from app.models.domain import CollabCredentials, ParticipantRole, User
from app.store.sqlalchemy_store import DatabaseStore


@dataclass(frozen=True)
class ActorContext:
    """Resolved authenticated caller (either interviewer JWT or short-lived collab token)."""

    kind: Literal["interviewer", "collab"]
    actor_id: str  # user_id for interviewer; participant_id for collab
    user: Optional[User] = None
    credentials: Optional[CollabCredentials] = None

    @property
    def role(self) -> Optional[ParticipantRole]:
        return self.credentials.role if self.credentials else None


def get_store(request: Request) -> DatabaseStore:
    return request.app.state.store


def _extract_bearer_token(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


def require_interviewer(
    authorization: Optional[str] = Header(default=None),
    store: DatabaseStore = Depends(get_store),
) -> User:
    """Enforce `interviewerAuth` (Bearer JWT). Rejects missing, invalid, or guest tokens."""
    token = _extract_bearer_token(authorization)
    if not token:
        raise APIError(401, "UNAUTHORIZED", "Authentication required.")

    payload = decode_access_token(token)
    if payload is not None:
        user = store.get_user(str(payload["sub"]))
        if user is None:
            raise APIError(401, "UNAUTHORIZED", "Invalid authentication credentials.")
        return user

    # If the caller presented a valid collab token on an owner-only endpoint, return 403.
    if store.verify_collab_token(token) is not None:
        raise APIError(403, "FORBIDDEN", "Only an authenticated interviewer can perform this action.")

    raise APIError(401, "UNAUTHORIZED", "Invalid or expired authentication token.")


def require_actor(
    authorization: Optional[str] = Header(default=None),
    store: DatabaseStore = Depends(get_store),
) -> ActorContext:
    """Accept either `interviewerAuth` (Bearer JWT) or `collabTokenAuth` (short-lived token)."""
    token = _extract_bearer_token(authorization)
    if not token:
        raise APIError(401, "UNAUTHORIZED", "Authentication required.")

    # 1. Try interviewer JWT
    payload = decode_access_token(token)
    if payload is not None:
        user = store.get_user(str(payload["sub"]))
        if user is None:
            raise APIError(401, "UNAUTHORIZED", "Invalid authentication credentials.")
        return ActorContext(kind="interviewer", actor_id=user.id, user=user)

    # 2. Try short-lived collaboration token
    creds = store.verify_collab_token(token)
    if creds is not None:
        return ActorContext(
            kind="collab",
            actor_id=creds.participant_id,
            credentials=creds,
        )

    raise APIError(401, "UNAUTHORIZED", "Invalid or expired authentication token.")


def require_collab_credentials(
    authorization: Optional[str] = Header(default=None),
    token_query: Optional[str] = Query(default=None, alias="token"),
    store: DatabaseStore = Depends(get_store),
) -> CollabCredentials:
    """Enforce `collabTokenAuth` (Bearer header or `?token=` query parameter)."""
    token = _extract_bearer_token(authorization) or (token_query.strip() if token_query else None)
    if not token:
        raise APIError(401, "UNAUTHORIZED", "Collaboration token required.")

    creds = store.verify_collab_token(token)
    if creds is None:
        raise APIError(401, "UNAUTHORIZED", "Invalid or expired collaboration token.")
    return creds
