from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient

from app.auth.security import create_access_token
from app.store.sqlalchemy_store import DatabaseStore
from app.store.seed import (
    DEMO_OWNER_EMAIL,
    DEMO_OWNER_ID,
    DEMO_OWNER_PASSWORD,
    DEMO_VIDEO_SESSION_ID,
)


def test_seeded_owner_password_is_bcrypt_hashed_and_not_leaked(
    client: TestClient, store: DatabaseStore
) -> None:
    stored_hash = store.get_password_hash(DEMO_OWNER_ID)
    assert stored_hash is not None
    assert stored_hash != DEMO_OWNER_PASSWORD
    assert stored_hash.startswith("$2")

    resp = client.post(
        "/api/v1/auth/login",
        json={"email": DEMO_OWNER_EMAIL, "password": DEMO_OWNER_PASSWORD},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["user"]["id"] == DEMO_OWNER_ID
    assert body["user"]["email"] == DEMO_OWNER_EMAIL
    assert "password" not in body["user"]
    assert "password_hash" not in body["user"]
    assert body["access_token"]


def test_login_rejects_wrong_password_and_unknown_email(client: TestClient) -> None:
    bad_pw = client.post(
        "/api/v1/auth/login",
        json={"email": DEMO_OWNER_EMAIL, "password": "wrong-password"},
    )
    assert bad_pw.status_code == 401
    assert bad_pw.json()["code"] == "INVALID_CREDENTIALS"

    unknown = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@company.com", "password": "somepassword123"},
    )
    assert unknown.status_code == 401
    assert unknown.json()["code"] == "INVALID_CREDENTIALS"


def test_register_hashes_password_and_prevents_duplicates(
    client: TestClient, store: DatabaseStore
) -> None:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": "new.interviewer@company.com",
            "password": "StrongPassword123!",
            "display_name": "Jordan Lee",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    uid = data["user"]["id"]
    assert data["user"]["display_name"] == "Jordan Lee"
    stored_hash = store.get_password_hash(uid)
    assert stored_hash is not None
    assert stored_hash.startswith("$2")
    assert stored_hash != "StrongPassword123!"

    # Subsequent login with the registered password succeeds
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "new.interviewer@company.com", "password": "StrongPassword123!"},
    )
    assert login_resp.status_code == 200

    # Duplicate email returns 409
    dup_resp = client.post(
        "/api/v1/auth/register",
        json={"email": "new.interviewer@company.com", "password": "AnotherPassword123!"},
    )
    assert dup_resp.status_code == 409
    assert dup_resp.json()["code"] == "EMAIL_ALREADY_EXISTS"


def test_magic_link_sign_in_returns_existing_or_creates_user(client: TestClient) -> None:
    existing = client.post(
        "/api/v1/auth/magic-link",
        json={"email": DEMO_OWNER_EMAIL},
    )
    assert existing.status_code == 200
    assert existing.json()["user"]["id"] == DEMO_OWNER_ID

    created = client.post(
        "/api/v1/auth/magic-link",
        json={"email": "magic@company.com", "display_name": "Magic User"},
    )
    assert created.status_code == 200
    assert created.json()["user"]["display_name"] == "Magic User"
    token = created.json()["access_token"]

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "magic@company.com"


def test_auth_me_requires_valid_interviewer_bearer_token(
    client: TestClient, owner_headers: dict[str, str]
) -> None:
    # Missing header
    assert client.get("/api/v1/auth/me").status_code == 401

    # Invalid token
    bad = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert bad.status_code == 401
    assert bad.json()["code"] == "UNAUTHORIZED"

    # Expired token
    expired = create_access_token(
        user_id=DEMO_OWNER_ID,
        email=DEMO_OWNER_EMAIL,
        expires_delta=timedelta(seconds=-5),
    )
    exp_resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert exp_resp.status_code == 401

    # Guest collab token cannot access interviewer /auth/me -> 403
    link_resp = client.post(
        f"/api/v1/sessions/{DEMO_VIDEO_SESSION_ID}/guest-links",
        headers=owner_headers,
    )
    raw_token = link_resp.json()["raw_token"]
    joined = client.post(
        f"/api/v1/guest-links/{raw_token}/join",
        json={"display_name": "Guest Candidate"},
    ).json()
    guest_headers = {"Authorization": f"Bearer {joined['credentials']['short_lived_token']}"}
    guest_me = client.get("/api/v1/auth/me", headers=guest_headers)
    assert guest_me.status_code == 403
    assert guest_me.json()["code"] == "FORBIDDEN"

    # Valid owner token succeeds
    ok = client.get("/api/v1/auth/me", headers=owner_headers)
    assert ok.status_code == 200
    assert ok.json()["id"] == DEMO_OWNER_ID
