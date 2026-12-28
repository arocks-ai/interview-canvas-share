from __future__ import annotations

import hashlib
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import bcrypt
import jwt

JWT_SECRET = os.environ.get("SYSDESIGN_JWT_SECRET", "dev-insecure-secret-change-in-production-32b")
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.environ.get("SYSDESIGN_TOKEN_TTL_MINUTES", "480"))
COLLAB_TOKEN_EXPIRE_SECONDS = int(os.environ.get("SYSDESIGN_COLLAB_TTL_SECONDS", "3600"))


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt with a random salt."""
    rounds = int(os.environ.get("SYSDESIGN_BCRYPT_ROUNDS", "12"))
    salt = bcrypt.gensalt(rounds=rounds)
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
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    payload: Dict[str, Any] = {
        "sub": user_id,
        "email": email,
        "typ": "interviewer",
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "jti": secrets.token_hex(8),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    """Decode and validate an interviewer JWT bearer token. Returns None if invalid/expired."""
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError:
        return None
    if payload.get("typ") != "interviewer" or not payload.get("sub"):
        return None
    return payload
