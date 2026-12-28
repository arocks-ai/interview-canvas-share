from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
DEFAULT_ENV_FILE = ".env"
DEFAULT_FRONTEND_DIST_DIR = REPO_ROOT / "frontend" / "dist"

DEFAULT_DATABASE_URL = "sqlite:///./sysdesign_live.db"
DEFAULT_JWT_SECRET = "dev-insecure-secret-change-in-production-32b"
DEFAULT_CORS_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"
DEFAULT_JOIN_BASE_URL = "https://sysdesign.live/join"


def normalize_database_url(url: str) -> str:
    """Normalize legacy dialect prefixes (e.g., Heroku-style `postgres://`) for SQLAlchemy 2."""
    trimmed = url.strip()
    if trimmed.startswith("postgres://"):
        return "postgresql://" + trimmed[len("postgres://") :]
    return trimmed


def resolve_env_file(env_file: Optional[str | Path] = None) -> Path:
    """Resolve an env file path relative to `backend/` (unless already absolute)."""
    raw = env_file if env_file is not None else (os.environ.get("ENV_FILE") or DEFAULT_ENV_FILE)
    candidate = Path(raw)
    if candidate.is_absolute():
        return candidate
    return BACKEND_DIR / candidate


def load_env_file(
    env_file: Optional[str | Path] = None,
    *,
    override: bool = False,
) -> Path:
    """Load environment variables from the configured `.env` file under `backend/`.

    Raises FileNotFoundError with the exact missing path if the file does not exist.
    Existing process environment variables take precedence when `override=False`.
    """
    path = resolve_env_file(env_file)
    if not path.is_file():
        raise FileNotFoundError(
            f"Environment file not found: '{path}'. "
            f"Expected env file under '{BACKEND_DIR}' (set via ENV_FILE or --env-file)."
        )
    load_dotenv(dotenv_path=path, override=override)
    return path


@dataclass(frozen=True)
class Settings:
    database_url: str
    jwt_secret: str
    jwt_algorithm: str
    access_token_expire_minutes: int
    collab_token_expire_seconds: int
    bcrypt_rounds: int
    cors_origins: List[str]
    join_base_url: str
    frontend_dist_dir: Path


def get_settings() -> Settings:
    raw_db_url = os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL
    cors_raw = os.environ.get("CORS_ORIGINS", DEFAULT_CORS_ORIGINS)
    cors_origins = [origin.strip() for origin in cors_raw.split(",") if origin.strip()]
    raw_dist = os.environ.get("FRONTEND_DIST_DIR")
    frontend_dist_dir = Path(raw_dist) if raw_dist else DEFAULT_FRONTEND_DIST_DIR

    return Settings(
        database_url=normalize_database_url(raw_db_url),
        jwt_secret=os.environ.get("SYSDESIGN_JWT_SECRET") or DEFAULT_JWT_SECRET,
        jwt_algorithm=os.environ.get("SYSDESIGN_JWT_ALGORITHM") or "HS256",
        access_token_expire_minutes=int(os.environ.get("SYSDESIGN_TOKEN_TTL_MINUTES", "480")),
        collab_token_expire_seconds=int(os.environ.get("SYSDESIGN_COLLAB_TTL_SECONDS", "3600")),
        bcrypt_rounds=int(os.environ.get("SYSDESIGN_BCRYPT_ROUNDS", "12")),
        cors_origins=cors_origins,
        join_base_url=(os.environ.get("SYSDESIGN_JOIN_BASE_URL") or DEFAULT_JOIN_BASE_URL).rstrip("/"),
        frontend_dist_dir=frontend_dist_dir,
    )


# Automatically load the configured `.env` file under `backend/` on module import.
load_env_file()
