"""
Phase 2 — connection management only.

This manager tracks the single active WebSocket session and gives us one
place to plug in Gemini forwarding later (Phase 3+) without touching the
WebSocket route itself. No audio, no Gemini calls happen here yet.
"""

from __future__ import annotations

import logging

from fastapi import WebSocket

logger = logging.getLogger("jarvis.websocket")


class ConnectionManager:
    def __init__(self) -> None:
        self._active: WebSocket | None = None

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        if self._active is not None:
            # Phase 2 supports one session at a time. A second tab connecting
            # replaces the first rather than silently failing.
            logger.warning("New connection replacing existing active session")
        self._active = websocket
        logger.info("Client connected")

    def disconnect(self, websocket: WebSocket) -> None:
        if self._active is websocket:
            self._active = None
        logger.info("Client disconnected")

    async def send_status(self, websocket: WebSocket, state: str, detail: str = "") -> None:
        await websocket.send_json({"type": "status", "state": state, "detail": detail})


manager = ConnectionManager()
