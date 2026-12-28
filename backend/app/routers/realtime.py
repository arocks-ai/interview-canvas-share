from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import TypeAdapter, ValidationError

from app.errors import APIError
from app.models.domain import (
    ClientSendOperationMessage,
    ClientSendPresenceMessage,
    ClientSocketMessage,
    PresenceUpdateEvent,
    RoomJoinedEvent,
    SocketErrorEvent,
)
from app.store.memory import InMemoryStore

router = APIRouter(prefix="/api/v1/sessions", tags=["Realtime"])

_CLIENT_MSG_ADAPTER: TypeAdapter[ClientSocketMessage] = TypeAdapter(ClientSocketMessage)


def _extract_ws_token(websocket: WebSocket) -> Optional[str]:
    auth_header = websocket.headers.get("authorization")
    if auth_header:
        parts = auth_header.split(" ", 1)
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
            return parts[1].strip()
    token_param = websocket.query_params.get("token")
    if token_param and token_param.strip():
        return token_param.strip()
    return None


@router.websocket("/{sessionId}/realtime")
async def connect_realtime(websocket: WebSocket, sessionId: str) -> None:
    store: InMemoryStore = websocket.app.state.store
    token = _extract_ws_token(websocket)
    if not token:
        await websocket.close(code=4401, reason="UNAUTHORIZED_SOCKET: Missing collaboration token.")
        return

    creds = store.verify_collab_token(token)
    if creds is None:
        await websocket.close(code=4401, reason="UNAUTHORIZED_SOCKET: Invalid collaboration credentials.")
        return

    if creds.session_id != sessionId:
        await websocket.close(code=4403, reason="FORBIDDEN: Token is not authorized for this session.")
        return

    participant = store.participants.get(creds.participant_id)
    if participant is None or participant.left_at is not None or sessionId not in store.sessions:
        await websocket.close(code=4403, reason="FORBIDDEN: Participant is no longer active in this session.")
        return

    await websocket.accept()
    presence = await store.rooms.join(sessionId, participant, websocket)

    try:
        snapshot, operations, _ = store.compute_current_state(sessionId)
        joined_event = RoomJoinedEvent(
            session_id=sessionId,
            snapshot=snapshot,
            operations=operations,
            presence=presence,
        )
        await websocket.send_json(joined_event.model_dump(mode="json"))

        await store.rooms.broadcast(
            sessionId,
            PresenceUpdateEvent(session_id=sessionId, presence=presence),
        )

        while True:
            try:
                raw_data = await websocket.receive_json()
            except ValueError:
                err_evt = SocketErrorEvent(code="INVALID_MESSAGE", message="Malformed JSON frame.")
                await websocket.send_json(err_evt.model_dump(mode="json"))
                continue

            try:
                message = _CLIENT_MSG_ADAPTER.validate_python(raw_data)
            except ValidationError as exc:
                err_evt = SocketErrorEvent(
                    code="INVALID_MESSAGE",
                    message=f"Invalid socket message: {exc.errors()[0].get('msg', 'validation error')}",
                )
                await websocket.send_json(err_evt.model_dump(mode="json"))
                continue

            if isinstance(message, ClientSendOperationMessage):
                try:
                    await store.submit_operation(
                        session_id=sessionId,
                        credentials=creds,
                        client_operation_id=message.client_operation_id,
                        payload=message.payload,
                    )
                except APIError as err:
                    err_evt = SocketErrorEvent(
                        code=err.code,
                        message=err.message,
                        correlation_id=err.correlation_id,
                    )
                    await websocket.send_json(err_evt.model_dump(mode="json"))
            elif isinstance(message, ClientSendPresenceMessage):
                await store.rooms.update_presence(
                    session_id=sessionId,
                    participant_id=participant.id,
                    cursor=message.cursor,
                    selected_ids=message.selected_ids,
                )
    except WebSocketDisconnect:
        pass
    finally:
        await store.rooms.leave(sessionId, participant.id, websocket)
