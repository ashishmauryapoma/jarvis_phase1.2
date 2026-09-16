# JARVIS Protected Baseline Setup

**Status:** ✅ WORKING - Phase 6 Complete (Browser Automation)

**Last Verified:** 2026-09-15

This document describes the CURRENT WORKING configuration. **Do not change these components without explicit approval.**

---

## System Environment

| Component | Version | Notes |
|-----------|---------|-------|
| **OS** | Windows 11 | AMD64 |
| **System Python** | 3.14.5 | Use this, NOT venv (see critical rule below) |
| **Node.js** | v24.16.0 | Frontend build/dev |
| **npm** | 11.13.0 | Frontend package manager |

---

## Critical Rule: System Python vs venv

### ❌ DO NOT use `.venv\Scripts\uvicorn`

```powershell
# THIS WILL FAIL:
cd jarvis\backend
.\.venv\Scripts\uvicorn app.main:app --reload
# Error: DLL load failed while importing _greenlet (Application Control policy blocks it)
```

### ✅ MUST use system Python

```powershell
# THIS WORKS:
cd jarvis\backend
python -m uvicorn app.main:app --reload
# Backend starts successfully, Playwright works
```

**Why?** Windows Application Control policy blocks the venv's greenlet DLL. System Python is NOT admin-restricted and has Playwright working.

---

## Backend: Python Dependencies

**Location:** `jarvis/backend/pyproject.toml`

**All versions as of 2026-09-15:**

```
fastapi                 0.141.1
uvicorn[standard]       0.52.4
pydantic-settings       2.6.0
python-dotenv           1.0.1
google-genai            2.23.0
playwright              1.62.0
requests                2.34.2
beautifulsoup4          4.15.0
```

### Installation

```powershell
# System Python only (not venv)
cd jarvis\backend

# Install dependencies (system Python)
pip install -r <(pip freeze)  # or manually install above versions

# Install Playwright Chromium
python -m playwright install chromium
```

### NO venv for backend

The backend's `.venv/` exists for historical reasons but is NOT used. All backend work uses system Python.

---

## Backend: FastAPI Application

**Root:** `jarvis/backend/`

**Entry point:** `app/main.py`

**Key startup code:**

```python
# Windows asyncio/Playwright compatibility
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
```

**IMPORTANT:** This line is REQUIRED for Playwright to work on Windows. Do NOT remove or modify.

### CORS Configuration

**File:** `app/config.py`

```python
frontend_origin: str = "http://localhost:5173"  # Vite dev server
```

Allows frontend at localhost:5173 to call backend.

### Uvicorn Startup

**Command (ALWAYS use this):**

```powershell
python -m uvicorn app.main:app --reload
```

**Backend runs at:** `http://127.0.0.1:8000`

**Important flags:**
- `--reload` — Auto-restart on file changes (development only)
- Default port: 8000 (do NOT change without updating frontend config)

### Configuration

**File:** `jarvis/backend/.env`

```
GEMINI_API_KEY=<your-key-here>
GEMINI_MODEL=gemini-3.1-flash-live-preview
DEBUG_MODE=false
```

Required for Gemini integration. Not in git (security).

---

## Backend: Gemini Live Integration

**Files:**
- `app/services/gemini.py` — GeminiSession (persistent Live session)
- `app/services/tools.py` — Tool schemas + dispatch registry
- `app/services/browser.py` — BrowserManager (real Playwright)

### GeminiSession Architecture

- **One session per WebSocket connection** — survives multiple turns
- **Persistent state** — conversation history, model reasoning across turns
- **Tool calling** — Gemini calls tools, dispatcher executes, results fed back to model
- **Async** — runs in asyncio event loop

### BrowserManager

- **Singleton instance** — `browser_service` in `browser.py`
- **Persistent browser** — One Chromium window (visible, not headless)
- **Real automation** — `page.goto()`, `page.click()`, `page.type()`, etc.
- **State persistence** — Browser/context/pages survive across tool calls
- **Multiple tabs** — Full tab management

### Protected Tool System

- **20+ tools registered** — See `app/services/tools.py`
- **Whitelist-based dispatch** — Only registered tools can execute
- **Security:** No injection risk, explicit mapping of args
- **Do NOT add arbitrary tools** — Must be registered with schema

---

## Backend: WebSocket Architecture

**Endpoint:** `/ws/session`

**Protocol:**

```
Client → Server:
  - Binary frames: PCM16LE mono 16 kHz audio
  - {"type": "user_text", "text": "..."}
  - {"type": "interrupt"}

Server → Client:
  - {"type": "status", "state": "...", "detail": "..."}
  - {"type": "assistant_text", "text": "...", "done": bool}
  - {"type": "audio_chunk", "data": "<base64 PCM16 24kHz>"}
  - {"type": "turn_complete"}
  - {"type": "error", "detail": "..."}
```

**Concurrency:** Three async tasks run simultaneously:
1. `receive_from_client()` — Reads WebSocket frames, routes to Gemini
2. `receive_from_gemini()` — Drains message queue, sends to client
3. `GeminiSession.receive_loop()` — Listens to Gemini API, queues messages

**Do NOT change this architecture** — it handles the complex state machine for interruption (barge-in), streaming audio, and multi-turn conversation.

---

## Frontend: React + Vite + TypeScript

**Root:** `jarvis/frontend/`

**Key files:**
- `src/App.tsx` — Main UI (orb, chat bubbles, input)
- `src/main.tsx` — React entry point
- `vite.config.ts` — Build config
- `tailwind.config.js` — Styling
- `package.json` — Dependencies

### Dev Server

```powershell
cd jarvis\frontend
npm run dev
```

**Frontend runs at:** `http://localhost:5173`

### Build

```powershell
npm run build
# Outputs to: dist/
```

### Dependencies

**React 19** (via CDN in older versions, now npm):
- `react@^18.3.1`
- `react-dom@^18.3.1`

**DevDependencies:**
- Vite 5.4.10 (fast bundler)
- TypeScript 5.6.3 (type checking)
- Tailwind 3.4.14 (CSS framework)
- PostCSS 8.4.47 (CSS processing)

### Frontend ↔ Backend Communication

**WebSocket:** `ws://127.0.0.1:8000/ws/session`

**HTTP:** `http://127.0.0.1:8000/api/health` (optional health checks)

**CORS:** Configured in backend, allows localhost:5173

**Do NOT change these URLs** without updating both frontend and backend.

---

## Project Structure

```
jarvis/
├── backend/
│   ├── app/
│   │   ├── main.py                 ← FastAPI app (Windows asyncio policy set here)
│   │   ├── config.py               ← Settings (.env reading)
│   │   ├── services/
│   │   │   ├── gemini.py           ← GeminiSession (persistent Live)
│   │   │   ├── tools.py            ← Tool schemas + dispatch
│   │   │   ├── browser.py          ← BrowserManager (real Playwright)
│   │   │   └── __init__.py
│   │   ├── websocket/
│   │   │   ├── routes.py           ← /ws/session endpoint
│   │   │   ├── connection_manager.py
│   │   │   └── __init__.py
│   │   └── __init__.py
│   ├── .env                        ← GEMINI_API_KEY (NOT in git)
│   ├── .env.example                ← Template
│   ├── pyproject.toml              ← Dependencies + Python version
│   ├── test_browser_real.py        ← Playwright verification script
│   └── BROWSER_FIX.md              ← Browser automation documentation
├── frontend/
│   ├── src/
│   │   ├── App.tsx                 ← Main UI
│   │   ├── main.tsx                ← React entry
│   │   ├── index.css               ← Global styles
│   │   └── hooks/
│   │       ├── useBackendConnection.ts  ← WebSocket + audio
│   │       └── useMicrophone.ts         ← Mic input + VAD
│   ├── vite.config.ts              ← Build config
│   ├── tailwind.config.js          ← CSS
│   ├── package.json                ← npm dependencies
│   └── tsconfig.json               ← TypeScript config
└── README.md
```

---

## Startup Checklist

**Before running JARVIS:**

- [ ] System Python 3.14+ installed (NOT in venv)
- [ ] `pip install playwright`
- [ ] `python -m playwright install chromium`
- [ ] Backend dependencies installed (see pyproject.toml)
- [ ] Frontend: `npm install`
- [ ] `.env` file with `GEMINI_API_KEY`
- [ ] Node.js 24+ installed

**To start JARVIS:**

```powershell
# Terminal 1 — Backend
cd jarvis\backend
python -m uvicorn app.main:app --reload
# Backend running at http://127.0.0.1:8000

# Terminal 2 — Frontend
cd jarvis\frontend
npm run dev
# Frontend running at http://localhost:5173

# Open browser to: http://localhost:5173
```

---

## Protected Components (DO NOT CHANGE)

### Critical

1. **Windows asyncio policy** (`app/main.py`, line 11-13) — Required for Playwright on Windows
2. **System Python vs venv** — Always use system Python for uvicorn
3. **WebSocket concurrency pattern** — Three tasks + queue-based communication
4. **GeminiSession persistence** — One session per connection, survives multiple turns
5. **BrowserManager singleton** — One browser instance shared across tool calls
6. **Tool dispatch whitelist** — Only registered tools can execute

### Important

7. **CORS origin** — `http://localhost:5173` (frontend)
8. **Gemini model** — `gemini-3.1-flash-live-preview`
9. **WebSocket URL** — `ws://127.0.0.1:8000/ws/session`
10. **Audio sample rates** — Frontend: 24 kHz output, 16 kHz input
11. **Uvicorn port** — 8000 (frontend hardcoded to this)
12. **Vite dev port** — 5173 (backend CORS allows this)

---

## What Is Working ✅

- [x] Voice input (microphone streaming, VAD, PCM16)
- [x] Text input (form submission)
- [x] Gemini Live (persistent session, multi-turn)
- [x] Audio output (TTS, PCM16 24 kHz playback)
- [x] Tool calling (20+ tools, whitelist dispatch)
- [x] Browser automation (real Playwright, visible browser)
- [x] Multiple tabs (full tab management)
- [x] Screenshots, JavaScript execution
- [x] Barge-in interruption (new input stops current audio)
- [x] Unified conversation (voice + text in same session)
- [x] Proper error handling (failures don't crash session)

---

## Common Changes (Safe)

These changes are generally safe and do NOT require prior approval:

- Adding new browser tools (extend `browser.py` + register in `tools.py`)
- Updating frontend UI (React/Tailwind changes in `src/`)
- Tweaking Gemini system prompt (in `gemini.py`)
- Adding new message types to WebSocket protocol (both frontend + backend)
- Performance optimizations (if tested thoroughly)

---

## Forbidden Changes (Requires Explicit Approval)

**Do NOT make these without asking first:**

1. Changing Python version
2. Switching to venv for backend
3. Replacing Playwright with another browser library
4. Replacing Gemini with another model/API
5. Changing FastAPI to Django/Flask/other
6. Removing Windows asyncio policy
7. Modifying WebSocket concurrency pattern
8. Changing uvicorn port (affects frontend hardcoded URL)
9. Enabling uvicorn `--reload` in production
10. Rewriting BrowserManager architecture

---

## Testing

**Quick smoke test:**

```powershell
# Backend
cd jarvis\backend
python test_browser_real.py
# Should print: ✓ ALL TESTS PASSED

# Frontend build
cd jarvis\frontend
npm run build
# Should complete without errors
```

**Integration test:**

```
1. Start backend: python -m uvicorn app.main:app --reload
2. Start frontend: npm run dev
3. Open http://localhost:5173
4. Try: "Open YouTube"
5. Expected: Visible browser opens, navigates to YouTube
```

---

## If Things Break

**Backend won't start:**
```
ModuleNotFoundError: DLL load failed while importing _greenlet
→ You used venv. Use system Python: python -m uvicorn app.main:app --reload

ModuleNotFoundError: No module named 'playwright'
→ Install Playwright: pip install playwright
→ Install Chromium: python -m playwright install chromium
```

**Frontend won't load:**
```
Cannot GET /
→ Frontend dev server not running: npm run dev

WebSocket connection refused
→ Backend not running: python -m uvicorn app.main:app --reload

Port already in use
→ Kill existing process or use: python -m uvicorn app.main:app --reload --port 8001
```

**Gemini errors:**
```
APIConnectionError
→ Check .env has GEMINI_API_KEY
→ Check API key is valid

Tool execution failed
→ Check browser is open: call browser_open first
→ Check browser logs for details
```

---

## Version History

| Date | Event | Status |
|------|-------|--------|
| 2026-09-15 | Phase 6 browser fix complete | ✅ Working |
| 2026-09-15 | Test suite added (30 tests, all passing) | ✅ Working |
| 2026-09-15 | Playw right real browser implemented | ✅ Working |
| (earlier) | Phases 1-5 completed | ✅ Working |

---

## Next Steps (Future)

Only implement when explicitly requested:

- Multi-user authentication
- Long-term memory / vector DB
- Email/calendar integration
- Smart home control
- Scheduled tasks
- Custom tool marketplace
- Production deployment (Docker, cloud)

**DO NOT implement these without asking first.**

---

**Remember:** This is a protected baseline. Changes to protected components require explicit approval. Read this file before making significant modifications.

**Questions?** Check this document first, then test with `test_browser_real.py`, then ask.
