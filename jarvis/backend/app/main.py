"""
JARVIS backend — Phase 1

Minimal FastAPI app. Purpose of this phase:
  - Confirm the backend boots cleanly.
  - Expose a health check endpoint the frontend can poll.
  - Nothing else. No Gemini, no WebSocket, no audio, no auth.
"""

import sys
import asyncio

# Playwright on Windows needs an event loop that supports subprocesses.
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.websocket.routes import router as websocket_router

settings = get_settings()

logging.basicConfig(
    level=logging.DEBUG if settings.debug_mode else logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s %(message)s",
)

app = FastAPI(title="JARVIS Backend", version="0.1.0")
app.include_router(websocket_router)

# Allow the local Vite dev server to call this API during development.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health_check() -> dict:
    """Simple liveness check. Frontend polls this to show connection status."""
    return {"status": "ok"}


@app.get("/")
async def root() -> dict:
    return {"service": "jarvis-backend", "phase": 4}