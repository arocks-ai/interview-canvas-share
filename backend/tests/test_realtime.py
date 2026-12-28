from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tests.conftest import make_node


def test_websocket_rejects_unauthenticated_and_wrong_session_tokens(
    client: TestClient, owner_headers: dict[str, str]
) -> None:
    s1 = client.post(
        "/api/v1/sessions", headers=owner_headers, json={"title": "WS 1", "prompt": ""}
    ).json()
    s2 = client.post(
        "/api/v1/sessions", headers=owner_headers, json={"title": "WS 2", "prompt": ""}
    ).json()

    # Missing token -> closed with 4401
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect(f"/api/v1/sessions/{s1['id']}/realtime"):
            pass
    assert exc_info.value.code == 4401

    # Invalid token -> closed with 4401
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect(f"/api/v1/sessions/{s1['id']}/realtime?token=bad"):
            pass
    assert exc_info.value.code == 4401

    # Valid token for s1 used on s2 -> closed with 4403
    access = client.get(f"/api/v1/sessions/{s1['id']}/canvas-access", headers=owner_headers).json()
    tok = access["credentials"]["short_lived_token"]
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect(f"/api/v1/sessions/{s2['id']}/realtime?token={tok}"):
            pass
    assert exc_info.value.code == 4403


def test_websocket_collab_broadcast_presence_locks_and_session_end(
    client: TestClient, owner_headers: dict[str, str]
) -> None:
    session = client.post(
        "/api/v1/sessions",
        headers=owner_headers,
        json={"title": "Realtime Room", "prompt": ""},
    ).json()
    sid = session["id"]
    client.post(f"/api/v1/sessions/{sid}/start", headers=owner_headers)

    owner_access = client.get(
        f"/api/v1/sessions/{sid}/canvas-access", headers=owner_headers
    ).json()
    owner_tok = owner_access["credentials"]["short_lived_token"]

    link = client.post(f"/api/v1/sessions/{sid}/guest-links", headers=owner_headers).json()
    cand = client.post(
        f"/api/v1/guest-links/{link['raw_token']}/join",
        json={"display_name": "Alex Candidate"},
    ).json()
    cand_tok = cand["credentials"]["short_lived_token"]
    cand_pid = cand["participant"]["id"]

    # Owner connects via Authorization header; candidate connects via ?token= query param
    with client.websocket_connect(
        f"/api/v1/sessions/{sid}/realtime",
        headers={"Authorization": f"Bearer {owner_tok}"},
    ) as ws_owner:
        owner_joined = ws_owner.receive_json()
        assert owner_joined["type"] == "room_joined"
        assert owner_joined["protocol"] == "v1"
        assert owner_joined["session_id"] == sid
        # Initial presence_update broadcast to self
        owner_pres_1 = ws_owner.receive_json()
        assert owner_pres_1["type"] == "presence_update"
        assert len(owner_pres_1["presence"]) == 1

        with client.websocket_connect(
            f"/api/v1/sessions/{sid}/realtime?token={cand_tok}"
        ) as ws_cand:
            cand_joined = ws_cand.receive_json()
            assert cand_joined["type"] == "room_joined"
            assert len(cand_joined["presence"]) == 2

            # Both receive presence_update showing 2 connected participants
            assert ws_cand.receive_json()["type"] == "presence_update"
            owner_sees_cand = ws_owner.receive_json()
            assert owner_sees_cand["type"] == "presence_update"
            assert len(owner_sees_cand["presence"]) == 2

            # Candidate sends a canvas operation over WebSocket
            ws_cand.send_json(
                {
                    "protocol": "v1",
                    "type": "send_operation",
                    "client_operation_id": "ws_op_1",
                    "payload": {
                        "type": "upsert_node",
                        "node": make_node("n_ws", "Kafka Broker", cand_pid),
                    },
                }
            )
            evt_owner = ws_owner.receive_json()
            evt_cand = ws_cand.receive_json()
            assert evt_owner["type"] == "document_update"
            assert evt_owner["operation"]["payload"]["node"]["label"] == "Kafka Broker"
            assert evt_cand["type"] == "document_update"
            assert evt_cand["operation"]["id"] == evt_owner["operation"]["id"]

            # Candidate sends presence cursor update
            ws_cand.send_json(
                {
                    "protocol": "v1",
                    "type": "send_presence",
                    "cursor": {"x": 250, "y": 180},
                    "selected_ids": ["n_ws"],
                }
            )
            pres_owner = ws_owner.receive_json()
            assert pres_owner["type"] == "presence_update"
            cand_p = next(p for p in pres_owner["presence"] if p["participant_id"] == cand_pid)
            assert cand_p["cursor"] == {"x": 250.0, "y": 180.0}
            assert cand_p["selected_ids"] == ["n_ws"]
            assert ws_cand.receive_json()["type"] == "presence_update"

            # Owner locks candidate editing via REST -> broadcasts permission_changed over WS
            client.patch(
                f"/api/v1/sessions/{sid}",
                headers=owner_headers,
                json={"candidate_editing_enabled": False},
            )
            perm_owner = ws_owner.receive_json()
            perm_cand = ws_cand.receive_json()
            assert perm_owner["type"] == "permission_changed"
            assert perm_owner["candidate_editing_enabled"] is False
            assert perm_cand["type"] == "permission_changed"

            # Candidate attempts to edit while locked -> receives SocketErrorEvent
            ws_cand.send_json(
                {
                    "protocol": "v1",
                    "type": "send_operation",
                    "client_operation_id": "ws_op_locked",
                    "payload": {
                        "type": "upsert_node",
                        "node": make_node("n_fail", "Blocked", cand_pid),
                    },
                }
            )
            err_evt = ws_cand.receive_json()
            assert err_evt["type"] == "error"
            assert err_evt["code"] == "EDITING_LOCKED"

            # Owner ends session via REST -> broadcasts session_ended with final_snapshot
            client.post(f"/api/v1/sessions/{sid}/end", headers=owner_headers)
            end_owner = ws_owner.receive_json()
            end_cand = ws_cand.receive_json()
            assert end_owner["type"] == "session_ended"
            assert "n_ws" in end_owner["final_snapshot"]["state"]["nodes"]
            assert end_cand["type"] == "session_ended"

        # After candidate disconnects, owner receives presence_update with 1 participant
        after_leave = ws_owner.receive_json()
        assert after_leave["type"] == "presence_update"
        assert len(after_leave["presence"]) == 1
