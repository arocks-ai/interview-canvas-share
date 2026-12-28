from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.store.database import GuestLinkORM
from app.store.sqlalchemy_store import DatabaseStore
from tests.conftest import make_node


def test_guest_link_creation_inspection_join_and_revocation(
    client: TestClient, owner_headers: dict[str, str]
) -> None:
    session = client.post(
        "/api/v1/sessions",
        headers=owner_headers,
        json={"title": "Design URL Shortener", "prompt": "Handle 10k RPS"},
    ).json()
    sid = session["id"]
    client.post(f"/api/v1/sessions/{sid}/start", headers=owner_headers)

    created_resp = client.post(f"/api/v1/sessions/{sid}/guest-links", headers=owner_headers)
    assert created_resp.status_code == 201
    created = created_resp.json()
    raw_token = created["raw_token"]
    assert len(raw_token) >= 32
    assert created["link"]["token_hash"] != raw_token
    assert raw_token in created["url"]

    # Public lobby inspection (no auth header)
    inspect_resp = client.get(f"/api/v1/guest-links/{raw_token}")
    assert inspect_resp.status_code == 200
    insp = inspect_resp.json()
    assert insp["joinable"] is True
    assert insp["session_id"] == sid
    assert insp["title"] == "Design URL Shortener"

    # Join as guest candidate (no auth header)
    join_resp = client.post(
        f"/api/v1/guest-links/{raw_token}/join",
        json={"display_name": "Alex Chen"},
    )
    assert join_resp.status_code == 201
    joined = join_resp.json()
    assert joined["participant"]["role"] == "candidate"
    assert joined["credentials"]["session_id"] == sid

    # Revoke link: blocks new joins without disconnecting existing participant
    revoke_resp = client.delete(
        f"/api/v1/sessions/{sid}/guest-links/{created['link']['id']}",
        headers=owner_headers,
    )
    assert revoke_resp.status_code == 204

    # Inspection now says joinable=False
    insp_after = client.get(f"/api/v1/guest-links/{raw_token}").json()
    assert insp_after["joinable"] is False
    assert "revoked" in insp_after["reason"].lower()

    # New joiner is rejected with 410 LINK_REVOKED
    late_join = client.post(
        f"/api/v1/guest-links/{raw_token}/join",
        json={"display_name": "Late Joiner"},
    )
    assert late_join.status_code == 410
    assert late_join.json()["code"] == "LINK_REVOKED"

    # Existing participant can still submit canvas operations
    cand_headers = {"Authorization": f"Bearer {joined['credentials']['short_lived_token']}"}
    op_resp = client.post(
        f"/api/v1/sessions/{sid}/canvas/operations",
        headers=cand_headers,
        json={
            "client_operation_id": "op_still_in",
            "payload": {
                "type": "upsert_node",
                "node": make_node("n_still", "Still Connected", joined["participant"]["id"]),
            },
        },
    )
    assert op_resp.status_code == 200


def test_guest_link_rotation_max_uses_expiry_and_capacity(
    client: TestClient, owner_headers: dict[str, str], store: DatabaseStore
) -> None:
    session = client.post(
        "/api/v1/sessions",
        headers=owner_headers,
        json={"title": "Capacity Test", "prompt": "", "max_participants": 2},
    ).json()
    sid = session["id"]

    # Create first link then rotate by creating second link
    link1 = client.post(f"/api/v1/sessions/{sid}/guest-links", headers=owner_headers).json()
    link2 = client.post(
        f"/api/v1/sessions/{sid}/guest-links",
        headers=owner_headers,
        json={"max_uses": 1, "role_granted": "observer"},
    ).json()

    # First link was rotated (revoked)
    assert client.post(
        f"/api/v1/guest-links/{link1['raw_token']}/join",
        json={"display_name": "Bob"},
    ).status_code == 410

    # Blank display name -> 400 INVALID_NAME
    blank = client.post(
        f"/api/v1/guest-links/{link2['raw_token']}/join",
        json={"display_name": "   "},
    )
    assert blank.status_code == 400
    assert blank.json()["code"] == "INVALID_NAME"

    # First valid join succeeds (observer role; session now at max_participants=2 with owner + guest)
    ok = client.post(
        f"/api/v1/guest-links/{link2['raw_token']}/join",
        json={"display_name": "Observer One"},
    )
    assert ok.status_code == 201
    assert ok.json()["participant"]["role"] == "observer"

    # Second join fails on max_uses (409 LINK_MAX_USES)
    maxed = client.post(
        f"/api/v1/guest-links/{link2['raw_token']}/join",
        json={"display_name": "Observer Two"},
    )
    assert maxed.status_code == 409
    assert maxed.json()["code"] == "LINK_MAX_USES"

    # Unlimited link still hits session capacity (409 SESSION_FULL)
    link3 = client.post(
        f"/api/v1/sessions/{sid}/guest-links",
        headers=owner_headers,
        json={"rotate_existing": False},
    ).json()
    full = client.post(
        f"/api/v1/guest-links/{link3['raw_token']}/join",
        json={"display_name": "Overflow"},
    )
    assert full.status_code == 409
    assert full.json()["code"] == "SESSION_FULL"

    # Expired link returns 410 LINK_EXPIRED
    link4 = client.post(
        f"/api/v1/sessions/{sid}/guest-links",
        headers=owner_headers,
        json={"expires_in_minutes": 10},
    ).json()
    past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
    with store.session_factory() as db:
        row = db.get(GuestLinkORM, link4["link"]["id"])
        assert row is not None
        row.expires_at = past
        db.commit()
    exp = client.post(
        f"/api/v1/guest-links/{link4['raw_token']}/join",
        json={"display_name": "Late"},
    )
    assert exp.status_code == 410
    assert exp.json()["code"] == "LINK_EXPIRED"

    # Unknown token returns 404 INVALID_TOKEN
    unknown = client.post(
        "/api/v1/guest-links/" + ("a" * 32) + "/join",
        json={"display_name": "Ghost"},
    )
    assert unknown.status_code == 404
    assert unknown.json()["code"] == "INVALID_TOKEN"
