from __future__ import annotations

import os
import time
from typing import Any, Dict

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

# Use minimal bcrypt cost in tests while still exercising real bcrypt hashing.
os.environ.setdefault("SYSDESIGN_BCRYPT_ROUNDS", "4")

from app.main import create_app  # noqa: E402
from app.store.memory import InMemoryStore  # noqa: E402
from app.store.seed import DEMO_OWNER_EMAIL, DEMO_OWNER_PASSWORD  # noqa: E402


@pytest.fixture()
def store() -> InMemoryStore:
    return InMemoryStore(seed=True)


@pytest.fixture()
def app(store: InMemoryStore) -> FastAPI:
    return create_app(store=store)


@pytest.fixture()
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


@pytest.fixture()
def owner_auth(client: TestClient) -> Dict[str, Any]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": DEMO_OWNER_EMAIL, "password": DEMO_OWNER_PASSWORD},
    )
    assert resp.status_code == 200
    return resp.json()


@pytest.fixture()
def owner_headers(owner_auth: Dict[str, Any]) -> Dict[str, str]:
    return {"Authorization": f"Bearer {owner_auth['access_token']}"}


def make_node(
    node_id: str,
    label: str,
    updated_by: str,
    updated_at: int | None = None,
) -> Dict[str, Any]:
    return {
        "id": node_id,
        "kind": "component",
        "componentType": "service",
        "category": "General",
        "label": label,
        "x": 100,
        "y": 120,
        "width": 150,
        "height": 72,
        "zIndex": 1,
        "updatedAt": updated_at if updated_at is not None else int(time.time() * 1000),
        "updatedBy": updated_by,
    }
