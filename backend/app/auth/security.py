from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import bcrypt
import jwt

from app.config import get_settings

# Exported for backwards-compatible imports; runtime helpers always consult get_settings().
_initial = get_settings()
JWT_SECRET = _initial.jwt_secret
JWT_ALGORITHM = _initial.jwt_algorithm
ACCESS_TOKEN_EXPIRE_MINUTES = _initial.access_token_expire_minutes
COLLAB_TOKEN_EXPIRE_SECONDS = _initial.collab_token_expire_seconds


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt with a random salt."""
    salt = bcrypt.gensalt(rounds=get_settings().bcrypt_rounds)
    hashed = bcrypt.hashpw(password.encode("utf-8"), salt)
    return hashed.decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Constant-time verification of a plaintext password against its bcrypt hash."""
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def hash_guest_token(raw_token: str) -> str:
    """SHA-256 hex digest of a raw high-entropy guest invite token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_high_entropy_token(num_bytes: int = 16) -> str:
    """Generate a >=128-bit cryptographically secure random hex token (>=32 chars)."""
    return secrets.token_hex(num_bytes)


def create_access_token(
    user_id: str,
    email: str,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """Mint a signed JWT bearer token for an authenticated interviewer."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.access_token_expire_minutes))
    payload: Dict[str, Any] = {
        "sub": user_id,
        "email": email,
        "typ": "interviewer",
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "jti": secrets.token_hex(8),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    """Decode and validate an interviewer JWT bearer token. Returns None if invalid/expired."""
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        return None
    if payload.get("typ") != "interviewer" or not payload.get("sub"):
        return None
    return payload
