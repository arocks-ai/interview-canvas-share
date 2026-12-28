from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.pool import StaticPool

from app.config import get_settings, load_env_file
from app.main import create_app
from app.store.database import (
    DEFAULT_DATABASE_URL,
    build_engine_kwargs,
    get_database_url,
    normalize_database_url,
)
from app.store.seed import DEMO_OWNER_EMAIL, DEMO_OWNER_PASSWORD
from app.store.sqlalchemy_store import DatabaseStore
from tests.conftest import make_node


def test_database_url_env_var_and_normalization(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert get_database_url() == DEFAULT_DATABASE_URL

    monkeypatch.setenv("DATABASE_URL", "postgres://user:pass@db.example.com:5432/sysdesign")
    assert get_database_url() == "postgresql://user:pass@db.example.com:5432/sysdesign"
    assert normalize_database_url("sqlite:///./custom.db") == "sqlite:///./custom.db"


def test_database_agnostic_engine_kwargs() -> None:
    mem_kwargs = build_engine_kwargs("sqlite:///:memory:")
    assert mem_kwargs["connect_args"] == {"check_same_thread": False}
    assert mem_kwargs["poolclass"] is StaticPool

    file_kwargs = build_engine_kwargs("sqlite:///./local.db")
    assert file_kwargs["connect_args"] == {"check_same_thread": False}
    assert "poolclass" not in file_kwargs

    pg_kwargs = build_engine_kwargs("postgresql+psycopg://user:pass@localhost:5432/sysdesign")
    assert pg_kwargs["pool_pre_ping"] is True
    assert "connect_args" not in pg_kwargs
    assert "poolclass" not in pg_kwargs


def test_sqlite_enforces_foreign_keys(store: DatabaseStore) -> None:
    with store.engine.connect() as conn:
        fk_enabled = conn.execute(text("PRAGMA foreign_keys")).scalar_one()
    assert fk_enabled == 1


def test_file_backed_sqlite_persistence_across_restarts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "persisted.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    # First server instance: register user, create session, join guest, add node
    app1 = create_app()
    with TestClient(app1) as client1:
        reg = client1.post(
            "/api/v1/auth/register",
            json={
                "email": "persist@company.com",
                "password": "PersistPassword123!",
                "display_name": "Morgan Persist",
            },
        )
        assert reg.status_code == 201
        token = reg.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        ses = client1.post(
            "/api/v1/sessions",
            headers=headers,
            json={"title": "Persisted Design", "prompt": "Survive restarts"},
        ).json()
        sid = ses["id"]
        client1.post(f"/api/v1/sessions/{sid}/start", headers=headers)

        link = client1.post(f"/api/v1/sessions/{sid}/guest-links", headers=headers).json()
        joined = client1.post(
            f"/api/v1/guest-links/{link['raw_token']}/join",
            json={"display_name": "Guest Survivor"},
        ).json()
        guest_token = joined["credentials"]["short_lived_token"]
        guest_pid = joined["participant"]["id"]

        op = client1.post(
            f"/api/v1/sessions/{sid}/canvas/operations",
            headers={"Authorization": f"Bearer {guest_token}"},
            json={
                "client_operation_id": "persist_op_1",
                "payload": {"type": "upsert_node", "node": make_node("n_persist", "Saved DB Node", guest_pid)},
            },
        )
        assert op.status_code == 200

    assert db_file.exists()

    # Second server instance pointing at the exact same DATABASE_URL
    app2 = create_app()
    with TestClient(app2) as client2:
        # Registered user logs in with hashed password after restart
        login = client2.post(
            "/api/v1/auth/login",
            json={"email": "persist@company.com", "password": "PersistPassword123!"},
        )
        assert login.status_code == 200
        headers2 = {"Authorization": f"Bearer {login.json()['access_token']}"}

        # Seeded demo owner still works and wasn't duplicated
        demo_login = client2.post(
            "/api/v1/auth/login",
            json={"email": DEMO_OWNER_EMAIL, "password": DEMO_OWNER_PASSWORD},
        )
        assert demo_login.status_code == 200
        demo_sessions = client2.get(
            "/api/v1/sessions",
            headers={"Authorization": f"Bearer {demo_login.json()['access_token']}"},
        ).json()
        assert len(demo_sessions) == 2

        # Persisted session, canvas node, and guest collab token all survive restart
        exported = client2.get(
            f"/api/v1/sessions/{sid}/canvas/export",
            headers={"Authorization": f"Bearer {guest_token}"},
        )
        assert exported.status_code == 200
        assert exported.json()["canvas"]["nodes"]["n_persist"]["label"] == "Saved DB Node"

        audit = client2.get(f"/api/v1/sessions/{sid}/audit-events", headers=headers2).json()
        assert [e["action"] for e in audit] == ["session_created", "session_started", "link_created"]


def test_dotenv_file_loading_and_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    staging_env = tmp_path / ".env.staging"
    staging_env.write_text(
        "DATABASE_URL=sqlite:///./staging_only.db\n"
        "SYSDESIGN_JWT_SECRET=staging-secret-value-at-least-32-bytes\n"
        "CORS_ORIGINS=http://example.com,http://localhost:5173\n"
        "SYSDESIGN_JOIN_BASE_URL=https://from-file.example.com/join\n",
        encoding="utf-8",
    )

    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("SYSDESIGN_JWT_SECRET", raising=False)
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    # Explicit process env var must not be overridden by .env file
    monkeypatch.setenv("SYSDESIGN_JOIN_BASE_URL", "https://custom.example.com/join")
    monkeypatch.setenv("ENV_FILE", str(staging_env))

    loaded = load_env_file(override=False)
    assert loaded == staging_env

    settings = get_settings()
    assert settings.database_url == "sqlite:///./staging_only.db"
    assert settings.jwt_secret == "staging-secret-value-at-least-32-bytes"
    assert settings.cors_origins == ["http://example.com", "http://localhost:5173"]
    assert settings.join_base_url == "https://custom.example.com/join"


def test_missing_env_file_raises_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENV_FILE", ".env.nonexistent")
    with pytest.raises(FileNotFoundError, match=r"\.env\.nonexistent"):
        load_env_file()
