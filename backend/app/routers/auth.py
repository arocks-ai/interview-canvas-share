from __future__ import annotations

from fastapi import APIRouter, Depends, status

from app.auth.dependencies import get_store, require_interviewer
from app.auth.security import create_access_token
from app.models.domain import User
from app.models.schemas import (
    AuthResponse,
    LoginRequest,
    MagicLinkSignInRequest,
    RegisterRequest,
)
from app.store.sqlalchemy_store import DatabaseStore

router = APIRouter(prefix="/api/v1/auth", tags=["Auth"])


@router.get("/me", response_model=User)
def get_current_user(current_user: User = Depends(require_interviewer)) -> User:
    return current_user


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(
    body: RegisterRequest,
    store: DatabaseStore = Depends(get_store),
) -> AuthResponse:
    user = store.register_user(
        email=str(body.email),
        password=body.password,
        display_name=body.display_name,
    )
    token = create_access_token(user_id=user.id, email=str(user.email))
    return AuthResponse(user=user, access_token=token)


@router.post("/login", response_model=AuthResponse)
def login(
    body: LoginRequest,
    store: DatabaseStore = Depends(get_store),
) -> AuthResponse:
    user = store.authenticate_user(email=str(body.email), password=body.password)
    token = create_access_token(user_id=user.id, email=str(user.email))
    return AuthResponse(user=user, access_token=token)


@router.post("/magic-link", response_model=AuthResponse)
def sign_in_with_magic_link(
    body: MagicLinkSignInRequest,
    store: DatabaseStore = Depends(get_store),
) -> AuthResponse:
    user = store.sign_in_with_magic_link(
        email=str(body.email),
        display_name=body.display_name,
        password=body.password,
    )
    token = create_access_token(user_id=user.id, email=str(user.email))
    return AuthResponse(user=user, access_token=token)
