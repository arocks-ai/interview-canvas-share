from __future__ import annotations

from typing import Dict, List, Optional

from fastapi import WebSocket

from app.models.domain import (
    Participant,
    Point2D,
    PresenceState,
    PresenceUpdateEvent,
    ServerSocketEvent,
)


class RoomManager:
    """Manages active WebSocket connections and ephemeral presence per session."""

    def __init__(self) -> None:
        self._sockets: Dict[str, Dict[str, WebSocket]] = {}
        self._presence: Dict[str, Dict[str, PresenceState]] = {}

    def get_presence(self, session_id: str) -> List[PresenceState]:
        return list(self._presence.get(session_id, {}).values())

    async def join(
        self,
        session_id: str,
        participant: Participant,
        websocket: WebSocket,
    ) -> List[PresenceState]:
        room_sockets = self._sockets.setdefault(session_id, {})
        room_presence = self._presence.setdefault(session_id, {})

        room_sockets[participant.id] = websocket
        room_presence[participant.id] = PresenceState(
            participant_id=participant.id,
            display_name=participant.display_name,
            role=participant.role,
            color=participant.color,
            connection_state="connected",
            cursor=None,
            selected_ids=[],
        )
        return list(room_presence.values())

    async def leave(
        self,
        session_id: str,
        participant_id: str,
        websocket: Optional[WebSocket] = None,
    ) -> None:
        room_sockets = self._sockets.get(session_id)
        room_presence = self._presence.get(session_id)
        if room_sockets is None or room_presence is None:
            return
        if websocket is not None and room_sockets.get(participant_id) is not websocket:
            return
        room_sockets.pop(participant_id, None)
        room_presence.pop(participant_id, None)
        await self.broadcast(
            session_id,
            PresenceUpdateEvent(
                session_id=session_id,
                presence=list(room_presence.values()),
            ),
        )

    async def kick_participant(self, session_id: str, participant_id: str) -> None:
        room_sockets = self._sockets.get(session_id)
        room_presence = self._presence.get(session_id)
        ws = room_sockets.pop(participant_id, None) if room_sockets else None
        if room_presence is not None:
            room_presence.pop(participant_id, None)
        if ws is not None:
            try:
                await ws.close(code=4403, reason="Participant removed from session.")
            except Exception:
                pass
        if room_presence is not None:
            await self.broadcast(
                session_id,
                PresenceUpdateEvent(
                    session_id=session_id,
                    presence=list(room_presence.values()),
                ),
            )

    async def update_presence(
        self,
        session_id: str,
        participant_id: str,
        cursor: Optional[Point2D],
        selected_ids: List[str],
    ) -> None:
        room_presence = self._presence.get(session_id)
        if not room_presence or participant_id not in room_presence:
            return
        current = room_presence[participant_id]
        room_presence[participant_id] = current.model_copy(
            update={"cursor": cursor, "selected_ids": selected_ids}
        )
        await self.broadcast(
            session_id,
            PresenceUpdateEvent(
                session_id=session_id,
                presence=list(room_presence.values()),
            ),
        )

    async def broadcast(self, session_id: str, event: ServerSocketEvent) -> None:
        room_sockets = self._sockets.get(session_id)
        if not room_sockets:
            return
        payload = event.model_dump(mode="json")
        stale_ids: List[str] = []
        for pid, ws in list(room_sockets.items()):
            try:
                await ws.send_json(payload)
            except Exception:
                stale_ids.append(pid)
        for pid in stale_ids:
            room_sockets.pop(pid, None)
            if session_id in self._presence:
                self._presence[session_id].pop(pid, None)
