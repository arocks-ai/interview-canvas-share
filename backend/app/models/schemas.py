from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, EmailStr, Field

from app.models.domain import (
    CanvasOperation,
    CanvasOpPayload,
    CanvasSnapshot,
    CanvasState,
    CollabCredentials,
    GuestLink,
    GuestLinkRole,
    InterviewSession,
    Participant,
    SessionState,
    SessionTemplate,
    User,
)


# -----------------------------------------------------------------------------
# Auth DTOs
# -----------------------------------------------------------------------------
class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: Optional[str] = Field(default=None, max_length=80)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class MagicLinkSignInRequest(BaseModel):
    email: EmailStr
    display_name: Optional[str] = Field(default=None, max_length=80)
    password: Optional[str] = Field(default=None, min_length=8, max_length=128)


class AuthResponse(BaseModel):
    user: User
    access_token: str


# -----------------------------------------------------------------------------
# Session DTOs
# -----------------------------------------------------------------------------
class SessionSummary(InterviewSession):
    participant_names: List[str] = Field(default_factory=list)
    active_link: Optional[GuestLink] = None


class CreateSessionRequest(BaseModel):
    title: str = Field(default="", max_length=160)
    prompt: str = Field(default="", max_length=4000)
    duration_minutes: int = Field(default=45, ge=1)
    max_participants: int = Field(default=10, ge=1)
    template: SessionTemplate = "blank"


class UpdateSessionRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=160)
    prompt: Optional[str] = Field(default=None, max_length=4000)
    candidate_editing_enabled: Optional[bool] = None
    state: Optional[SessionState] = None


class EndSessionResponse(BaseModel):
    session: InterviewSession
    finalSnapshot: CanvasSnapshot


# -----------------------------------------------------------------------------
# Guest Link DTOs
# -----------------------------------------------------------------------------
class CreateGuestLinkRequest(BaseModel):
    role_granted: GuestLinkRole = "candidate"
    expires_in_minutes: Optional[int] = Field(default=None, ge=1)
    max_uses: Optional[int] = Field(default=None, ge=1)
    rotate_existing: bool = True


class GuestLinkCreated(BaseModel):
    link: GuestLink
    raw_token: str
    url: str


class GuestTokenInspection(BaseModel):
    session_id: str
    title: str
    state: SessionState
    joinable: bool
    reason: Optional[str] = None


class JoinGuestLinkRequest(BaseModel):
    display_name: str = Field(max_length=60)


class JoinGuestLinkResponse(BaseModel):
    session: InterviewSession
    participant: Participant
    credentials: CollabCredentials


# -----------------------------------------------------------------------------
# Canvas DTOs
# -----------------------------------------------------------------------------
class SubmitCanvasOperationRequest(BaseModel):
    client_operation_id: str = Field(min_length=1)
    payload: CanvasOpPayload


class CanvasAccessResponse(BaseModel):
    snapshot: CanvasSnapshot
    operations: List[CanvasOperation]
    credentials: CollabCredentials


class CanvasExportSessionInfo(BaseModel):
    id: str
    title: str
    state: SessionState


class CanvasExportResponse(BaseModel):
    exported_at: str
    session: CanvasExportSessionInfo
    canvas: CanvasState
