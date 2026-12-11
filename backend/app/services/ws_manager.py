"""WebSocket connection manager for real-time ORBIT state, voice events, and HUD updates."""
from __future__ import annotations

from typing import Any

from fastapi import WebSocket


class WebSocketManager:
    def __init__(self):
        self._connections: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections.add(websocket)

    async def disconnect(self, websocket: WebSocket) -> None:
        self._connections.discard(websocket)

    async def broadcast(self, event_type: str, payload: dict[str, Any]) -> None:
        targets = list(self._connections)
        dead: list[WebSocket] = []
        message = {"type": event_type, "payload": payload}
        for ws in targets:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._connections.discard(ws)

    async def close_all(self) -> None:
        targets = list(self._connections)
        self._connections.clear()
        for ws in targets:
            try:
                await ws.close()
            except Exception:
                pass
