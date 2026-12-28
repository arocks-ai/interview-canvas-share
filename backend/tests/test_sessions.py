from __future__ import annotations

from fastapi.testclient import TestClient

from app.store.seed import DEMO_SHORTENER_SESSION_ID, DEMO_VIDEO_SESSION_ID


def test_seeded_sessions_are_visible_to_owner(
    client: TestClient, owner_headers: dict[str, str]
) -> None:
    resp = client.get("/api/v1/sessions", headers=owner_headers)
    assert resp.status_code == 200
    sessions = resp.json()
    ids = [s["id"] for s in sessions]
    assert DEMO_VIDEO_SESSION_ID in ids
    assert DEMO_SHORTENER_SESSION_ID in ids

    video = next(s for s in sessions if s["id"] == DEMO_VIDEO_SESSION_ID)
    assert video["state"] == "live"
    assert "Sarah Miller" in video["participant_names"]

    # Export seeded video canvas to verify rich template nodes & connectors
    exported = client.get(
        f"/api/v1/sessions/{DEMO_VIDEO_SESSION_ID}/canvas/export",
        headers=owner_headers,
    )
    assert exported.status_code == 200
    canvas = exported.json()["canvas"]
    assert len(canvas["nodes"]) == 12
    assert len(canvas["connectors"]) == 10


def test_session_full_lifecycle(client: TestClient, owner_headers: dict[str, str]) -> None:
    # Create session with template
    create_resp = client.post(
        "/api/v1/sessions",
        headers=owner_headers,
        json={
            "title": "Design <Rate Limiter>",
            "prompt": "Handle 100k RPS",
            "duration_minutes": 60,
            "max_participants": 5,
            "template": "video-streaming",
        },
    )
    assert create_resp.status_code == 201
    session = create_resp.json()
    sid = session["id"]
    assert session["state"] == "draft"
    assert session["title"] == "Design &lt;Rate Limiter&gt;"
    assert session["duration_minutes"] == 60
    assert session["max_participants"] == 5

    # Start session
    start_resp = client.post(f"/api/v1/sessions/{sid}/start", headers=owner_headers)
    assert start_resp.status_code == 200
    assert start_resp.json()["state"] == "live"
    assert start_resp.json()["started_at"] is not None

    # Update session (toggle candidate editing)
    patch_resp = client.patch(
        f"/api/v1/sessions/{sid}",
        headers=owner_headers,
        json={"candidate_editing_enabled": False, "title": "Updated Title"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["candidate_editing_enabled"] is False
    assert patch_resp.json()["title"] == "Updated Title"

    # Duplicate session copies canvas state
    dup_resp = client.post(f"/api/v1/sessions/{sid}/duplicate", headers=owner_headers)
    assert dup_resp.status_code == 201
    dup = dup_resp.json()
    assert dup["id"] != sid
    assert dup["title"] == "Updated Title (Copy)"
    assert dup["state"] == "draft"
    dup_export = client.get(
        f"/api/v1/sessions/{dup['id']}/canvas/export", headers=owner_headers
    ).json()
    assert len(dup_export["canvas"]["nodes"]) == 12

    # End session
    end_resp = client.post(f"/api/v1/sessions/{sid}/end", headers=owner_headers)
    assert end_resp.status_code == 200
    end_data = end_resp.json()
    assert end_data["session"]["state"] == "ended"
    assert end_data["session"]["candidate_editing_enabled"] is False
    assert end_data["session"]["ended_at"] is not None
    assert end_data["finalSnapshot"]["canvas_document_id"] == f"doc_{sid}"

    # Archive session
    arch_resp = client.post(f"/api/v1/sessions/{sid}/archive", headers=owner_headers)
    assert arch_resp.status_code == 200
    assert arch_resp.json()["state"] == "archived"


def test_session_isolation_between_interviewers_and_guests(
    client: TestClient, owner_headers: dict[str, str]
) -> None:
    s1 = client.post(
        "/api/v1/sessions",
        headers=owner_headers,
        json={"title": "Session 1", "prompt": "Secret 1"},
    ).json()
    s2 = client.post(
        "/api/v1/sessions",
        headers=owner_headers,
        json={"title": "Session 2", "prompt": "Secret 2"},
    ).json()

    # Guest joins s1
    link = client.post(
        f"/api/v1/sessions/{s1['id']}/guest-links", headers=owner_headers
    ).json()
    joined = client.post(
        f"/api/v1/guest-links/{link['raw_token']}/join",
        json={"display_name": "Candidate A"},
    ).json()
    guest_headers = {"Authorization": f"Bearer {joined['credentials']['short_lived_token']}"}

    # Guest can read s1, cannot read s2
    assert client.get(f"/api/v1/sessions/{s1['id']}", headers=guest_headers).status_code == 200
    s2_resp = client.get(f"/api/v1/sessions/{s2['id']}", headers=guest_headers)
    assert s2_resp.status_code == 403
    assert s2_resp.json()["code"] == "FORBIDDEN"

    # Guest cannot perform owner-only actions on s1
    for method, path in [
        ("PATCH", f"/api/v1/sessions/{s1['id']}"),
        ("POST", f"/api/v1/sessions/{s1['id']}/start"),
        ("POST", f"/api/v1/sessions/{s1['id']}/end"),
        ("POST", f"/api/v1/sessions/{s1['id']}/duplicate"),
        ("POST", f"/api/v1/sessions/{s1['id']}/archive"),
    ]:
        kwargs = {"json": {"title": "Hacked"}} if method == "PATCH" else {}
        r = client.request(method, path, headers=guest_headers, **kwargs)
        assert r.status_code == 403

    # Second interviewer cannot access or mutate s1
    other = client.post(
        "/api/v1/auth/register",
        json={"email": "other@company.com", "password": "Password123!"},
    ).json()
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}
    assert client.get(f"/api/v1/sessions/{s1['id']}", headers=other_headers).status_code == 403
    assert client.post(f"/api/v1/sessions/{s1['id']}/end", headers=other_headers).status_code == 403
    assert client.get("/api/v1/sessions", headers=other_headers).json() == []
