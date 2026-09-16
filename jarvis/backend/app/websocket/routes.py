"""
Phase 5 — /ws/session WebSocket endpoint.

Protocol (client → server)
──────────────────────────
  Binary frame            raw PCM16LE mono 16 kHz audio chunk from mic
  {"type": "user_text",  "text": "..."}    typed message
  {"type": "interrupt"}                    frontend barge-in signal
  {"type": "ping"}                         keepalive (ignored, reply omitted)

Protocol (server → client)
──────────────────────────
  {"type": "status",          "state": "...", "detail": "..."}
  {"type": "assistant_text",  "text": "...", "done": bool}
  {"type": "audio_chunk",     "data": "<base64 PCM16 24kHz>"}
  {"type": "input_transcript","text": "..."}
  {"type": "turn_complete"}
  {"type": "interrupted"}
  {"type": "error",           "detail": "..."}

Architecture
────────────
Three asyncio tasks run concurrently for the lifetime of the connection:

  1. receive_from_client  — reads WebSocket frames, routes them to Gemini
  2. receive_from_gemini  — drains the GeminiSession queue, writes to WS
  3. GeminiSession.receive_loop  — runs inside GeminiSession, puts msgs on queue

receive_from_client and receive_from_gemini are gathered; either completing
(or raising) tears down the whole session cleanly.
"""

from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.config import get_settings
from app.services.gemini import GeminiConnectionError, GeminiSession
from app.websocket.connection_manager import manager

logger = logging.getLogger("jarvis.websocket")

router = APIRouter()


@router.websocket("/ws/session")
async def session_endpoint(websocket: WebSocket) -> None:
    settings = get_settings()
    await manager.connect(websocket)

    gemini = GeminiSession(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
    )

    # Open the persistent Gemini Live session before accepting user input.
    try:
        await gemini.start()
    except GeminiConnectionError as exc:
        logger.error("Gemini session failed to start: %s", exc)
        await websocket.send_json({"type": "error", "detail": f"Gemini unavailable: {exc}"})
        await websocket.close()
        manager.disconnect(websocket)
        return

    await manager.send_status(websocket, "connected", "Session established")

    # Queue that GeminiSession.receive_loop posts messages onto.
    gemini_queue: asyncio.Queue[dict] = asyncio.Queue()

    # Start the Gemini receive loop as a background task.
    gemini_recv_task = asyncio.create_task(
        gemini.receive_loop(gemini_queue),
        name="gemini_recv_loop",
    )

    # ------------------------------------------------------------------ #
    #  Task 1 — read frames from the browser WebSocket                    #
    # ------------------------------------------------------------------ #
    async def receive_from_client() -> None:
        audio_chunks = 0
        audio_bytes_total = 0

        try:
            while True:
                raw = await websocket.receive()

                if raw["type"] == "websocket.disconnect":
                    raise WebSocketDisconnect()

                # ── binary: microphone audio ──────────────────────────
                if (audio_bytes := raw.get("bytes")) is not None:
                    audio_chunks += 1
                    audio_bytes_total += len(audio_bytes)
                    await gemini.send_audio(audio_bytes)

                    if settings.debug_mode:
                        logger.debug(
                            "[VOICE] chunk #%d  %d B  (%.1f KB total)",
                            audio_chunks,
                            len(audio_bytes),
                            audio_bytes_total / 1024,
                        )
                    elif audio_chunks % 50 == 0:
                        logger.info(
                            "[VOICE] %d chunks forwarded to Gemini (%.1f KB)",
                            audio_chunks,
                            audio_bytes_total / 1024,
                        )
                    continue

                # ── text / control JSON ───────────────────────────────
                raw_text = raw.get("text")
                if raw_text is None:
                    continue

                try:
                    message = json.loads(raw_text)
                except json.JSONDecodeError:
                    logger.warning("Non-JSON message ignored: %.120s", raw_text)
                    continue

                msg_type = message.get("type")

                if msg_type == "user_text":
                    text = (message.get("text") or "").strip()
                    if not text:
                        continue
                    logger.info("[TEXT] Received from client: %s", text)
                    await gemini.send_text(text)

                elif msg_type == "interrupt":
                    logger.info("[BARGE-IN] Interrupt requested by client")
                    await gemini.interrupt()

                elif msg_type == "ping":
                    pass  # keepalive, no reply needed

                else:
                    logger.debug("Unknown message type ignored: %s", msg_type)

        except WebSocketDisconnect:
            logger.info("Client disconnected (receive_from_client)")
        except Exception:
            logger.exception("Error in receive_from_client")

    # ------------------------------------------------------------------ #
    #  Task 2 — forward Gemini messages to the browser                    #
    # ------------------------------------------------------------------ #
    async def receive_from_gemini() -> None:
        try:
            while True:
                msg = await gemini_queue.get()

                if msg["type"] == "error":
                    logger.error("[GEMINI] Error: %s", msg.get("detail"))
                    await websocket.send_json(msg)
                    # Don't tear down on a single error; keep listening.
                    continue

                if msg["type"] == "tool_status":
                    state = msg.get("state", "")
                    tool = msg.get("tool", "")
                    if state == "calling":
                        logger.info("[Browser] Executing %s", tool)
                    elif state == "done":
                        logger.info("[Browser] %s completed", tool)
                    elif state == "error":
                        logger.error("[Browser] %s failed: %s", tool, msg.get("detail", ""))

                try:
                    await websocket.send_json(msg)
                except Exception:
                    # WebSocket already closed — stop silently.
                    logger.debug("WebSocket send failed, stopping receive_from_gemini")
                    return

        except asyncio.CancelledError:
            logger.debug("receive_from_gemini cancelled")
        except Exception:
            logger.exception("Error in receive_from_gemini")

    # ------------------------------------------------------------------ #
    #  Run both tasks; clean up when either finishes                      #
    # ------------------------------------------------------------------ #
    try:
        client_task = asyncio.create_task(receive_from_client(), name="client_recv")
        gemini_fwd_task = asyncio.create_task(receive_from_gemini(), name="gemini_fwd")

        # Wait for the client to disconnect (receive_from_client returns).
        await client_task

    except Exception:
        logger.exception("Unexpected error in session_endpoint")
    finally:
        # Cancel background tasks.
        gemini_fwd_task.cancel()
        gemini_recv_task.cancel()
        await asyncio.gather(gemini_fwd_task, gemini_recv_task, return_exceptions=True)

        # Close the Gemini session.
        await gemini.close()
        manager.disconnect(websocket)
        logger.info("Session fully cleaned up")
