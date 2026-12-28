from __future__ import annotations

from fastapi.testclient import TestClient

from app.store.sqlalchemy_store import DatabaseStore
from tests.conftest import make_node


def test_canvas_convergence_idempotency_locks_and_ended_readonly(
    client: TestClient, owner_headers: dict[str, str]
) -> None:
    session = client.post(
        "/api/v1/sessions",
        headers=owner_headers,
        json={"title": "Collab Test", "prompt": ""},
    ).json()
    sid = session["id"]
    client.post(f"/api/v1/sessions/{sid}/start", headers=owner_headers)

    owner_access = client.get(
        f"/api/v1/sessions/{sid}/canvas-access", headers=owner_headers
    ).json()
    owner_collab_headers = {
        "Authorization": f"Bearer {owner_access['credentials']['short_lived_token']}"
    }
    owner_pid = owner_access["credentials"]["participant_id"]

    link = client.post(f"/api/v1/sessions/{sid}/guest-links", headers=owner_headers).json()
    cand = client.post(
        f"/api/v1/guest-links/{link['raw_token']}/join",
        json={"display_name": "Candidate 1"},
    ).json()
    cand_headers = {"Authorization": f"Bearer {cand['credentials']['short_lived_token']}"}
    cand_pid = cand["participant"]["id"]

    # Candidate adds node 1, owner adds node 2 + connector
    op1 = client.post(
        f"/api/v1/sessions/{sid}/canvas/operations",
        headers=cand_headers,
        json={
            "client_operation_id": "dup_op_1",
            "payload": {"type": "upsert_node", "node": make_node("n_1", "API <Gateway>", cand_pid, 1000)},
        },
    )
    assert op1.status_code == 200
    # Idempotent deduplication returns exact same operation
    op1_dup = client.post(
        f"/api/v1/sessions/{sid}/canvas/operations",
        headers=cand_headers,
        json={
            "client_operation_id": "dup_op_1",
            "payload": {"type": "upsert_node", "node": make_node("n_1", "API <Gateway>", cand_pid, 1000)},
        },
    )
    assert op1_dup.status_code == 200
    assert op1_dup.json()["id"] == op1.json()["id"]
    assert op1_dup.json()["cursor"] == 1

    op2 = client.post(
        f"/api/v1/sessions/{sid}/canvas/operations",
        headers=owner_collab_headers,
        json={
            "client_operation_id": "op_owner_2",
            "payload": {"type": "upsert_node", "node": make_node("n_2", "Redis Cache", owner_pid, 1000)},
        },
    )
    assert op2.status_code == 200
    assert op2.json()["cursor"] == 2

    # Stale LWW update (older updatedAt) does not overwrite newer node
    client.post(
        f"/api/v1/sessions/{sid}/canvas/operations",
        headers=cand_headers,
        json={
            "client_operation_id": "op_stale",
            "payload": {"type": "upsert_node", "node": make_node("n_1", "Stale Label", cand_pid, 500)},
        },
    )

    # Candidate cannot clear canvas -> 403 FORBIDDEN
    cand_clear = client.post(
        f"/api/v1/sessions/{sid}/canvas/operations",
        headers=cand_headers,
        json={"client_operation_id": "op_cand_clear", "payload": {"type": "clear_canvas"}},
    )
    assert cand_clear.status_code == 403
    assert cand_clear.json()["code"] == "FORBIDDEN"

    # Lock candidate editing: candidate blocked, owner allowed
    client.patch(
        f"/api/v1/sessions/{sid}",
        headers=owner_headers,
        json={"candidate_editing_enabled": False},
    )
    blocked = client.post(
        f"/api/v1/sessions/{sid}/canvas/operations",
        headers=cand_headers,
        json={
            "client_operation_id": "op_blocked",
            "payload": {"type": "upsert_node", "node": make_node("n_blocked", "Fail", cand_pid)},
        },
    )
    assert blocked.status_code == 403
    assert blocked.json()["code"] == "EDITING_LOCKED"

    owner_ok = client.post(
        f"/api/v1/sessions/{sid}/canvas/operations",
        headers=owner_collab_headers,
        json={
            "client_operation_id": "op_owner_ok",
            "payload": {"type": "upsert_node", "node": make_node("n_3", "Postgres", owner_pid)},
        },
    )
    assert owner_ok.status_code == 200

    # Candidate can still resync via canvas-access and export JSON
    resync = client.get(f"/api/v1/sessions/{sid}/canvas-access", headers=cand_headers)
    assert resync.status_code == 200
    assert len(resync.json()["operations"]) >= 3

    exported = client.get(f"/api/v1/sessions/{sid}/canvas/export", headers=cand_headers).json()
    assert set(exported["canvas"]["nodes"].keys()) == {"n_1", "n_2", "n_3"}
    assert exported["canvas"]["nodes"]["n_1"]["label"] == "API &lt;Gateway&gt;"

    # End session -> read-only for everyone (409 SESSION_ENDED)
    ended = client.post(f"/api/v1/sessions/{sid}/end", headers=owner_headers).json()
    assert set(ended["finalSnapshot"]["state"]["nodes"].keys()) == {"n_1", "n_2", "n_3"}

    after_end = client.post(
        f"/api/v1/sessions/{sid}/canvas/operations",
        headers=owner_collab_headers,
        json={
            "client_operation_id": "op_after_end",
            "payload": {"type": "upsert_node", "node": make_node("n_4", "Blocked", owner_pid)},
        },
    )
    assert after_end.status_code == 409
    assert after_end.json()["code"] == "SESSION_ENDED"


def test_observer_readonly_periodic_snapshots_participants_and_audit(
    client: TestClient, owner_headers: dict[str, str], store: DatabaseStore
) -> None:
    session = client.post(
        "/api/v1/sessions",
        headers=owner_headers,
        json={"title": "Observer & Snapshots", "prompt": ""},
    ).json()
    sid = session["id"]

    # Observer joins
    obs_link = client.post(
        f"/api/v1/sessions/{sid}/guest-links",
        headers=owner_headers,
        json={"role_granted": "observer"},
    ).json()
    obs = client.post(
        f"/api/v1/guest-links/{obs_link['raw_token']}/join",
        json={"display_name": "Hiring Manager"},
    ).json()
    obs_headers = {"Authorization": f"Bearer {obs['credentials']['short_lived_token']}"}
    obs_pid = obs["participant"]["id"]

    # Observer cannot edit -> 403 READ_ONLY
    obs_edit = client.post(
        f"/api/v1/sessions/{sid}/canvas/operations",
        headers=obs_headers,
        json={
            "client_operation_id": "obs_op",
            "payload": {"type": "upsert_node", "node": make_node("n_obs", "No", obs_pid)},
        },
    )
    assert obs_edit.status_code == 403
    assert obs_edit.json()["code"] == "READ_ONLY"

    # Both owner and observer can list participants
    parts_obs = client.get(f"/api/v1/sessions/{sid}/participants", headers=obs_headers)
    assert parts_obs.status_code == 200
    assert len(parts_obs.json()) == 2

    # Remove observer participant (owner-only)
    assert client.delete(
        f"/api/v1/sessions/{sid}/participants/{obs_pid}", headers=obs_headers
    ).status_code == 403
    del_resp = client.delete(
        f"/api/v1/sessions/{sid}/participants/{obs_pid}", headers=owner_headers
    )
    assert del_resp.status_code == 204

    # Removed participant's token is now rejected
    assert client.get(f"/api/v1/sessions/{sid}", headers=obs_headers).status_code == 401

    # Submit 25 operations by owner -> triggers automatic periodic snapshot at cursor 25
    owner_access = client.get(
        f"/api/v1/sessions/{sid}/canvas-access", headers=owner_headers
    ).json()
    owner_collab_headers = {
        "Authorization": f"Bearer {owner_access['credentials']['short_lived_token']}"
    }
    owner_pid = owner_access["credentials"]["participant_id"]

    for i in range(1, 26):
        r = client.post(
            f"/api/v1/sessions/{sid}/canvas/operations",
            headers=owner_collab_headers,
            json={
                "client_operation_id": f"batch_{i}",
                "payload": {"type": "upsert_node", "node": make_node(f"n_{i}", f"Node {i}", owner_pid)},
            },
        )
        assert r.status_code == 200
    latest_snapshot, _, _ = store.compute_current_state(sid)
    assert latest_snapshot.operation_cursor == 25

    # Owner clears canvas -> creates pre-clear snapshot and records canvas_cleared audit event
    clear_r = client.post(
        f"/api/v1/sessions/{sid}/canvas/operations",
        headers=owner_collab_headers,
        json={"client_operation_id": "clear_1", "payload": {"type": "clear_canvas"}},
    )
    assert clear_r.status_code == 200
    exported = client.get(f"/api/v1/sessions/{sid}/canvas/export", headers=owner_headers).json()
    assert exported["canvas"]["nodes"] == {}

    # Audit events are owner-only and record all actions
    audit_resp = client.get(f"/api/v1/sessions/{sid}/audit-events", headers=owner_headers)
    assert audit_resp.status_code == 200
    actions = [e["action"] for e in audit_resp.json()]
    assert "session_created" in actions
    assert "link_created" in actions
    assert "participant_removed" in actions
    assert "canvas_cleared" in actions
