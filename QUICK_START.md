# JARVIS Quick Start

## Run JARVIS (the easy way)

```powershell
# Terminal 1
cd jarvis\backend
python -m uvicorn app.main:app --reload

# Terminal 2
cd jarvis\frontend
npm run dev

# Browser: http://localhost:5173
```

## Verify Everything Works

```powershell
cd jarvis\backend
python test_browser_real.py
```

Should print: `✓ ALL TESTS PASSED`

## Talk to JARVIS

Try these commands:

- "Open YouTube"
- "Search Google for JEE thermodynamics"
- "Open YouTube and search for thermodynamics"
- "Take a screenshot"
- "What's on this page?"
- "Open Google in a new tab"

## If Something Breaks

### Backend won't start

**Error:** `DLL load failed while importing _greenlet`

**Fix:** You used venv. Use system Python:

```powershell
# ❌ WRONG
.\.venv\Scripts\uvicorn app.main:app --reload

# ✓ CORRECT
python -m uvicorn app.main:app --reload
```

### Browser doesn't open

**Error:** Backend starts but no browser appears

**Fix:** Playwright not installed:

```powershell
pip install playwright
python -m playwright install chromium
```

### Frontend won't connect

**Error:** WebSocket connection refused

**Fix:** Backend not running. Start it:

```powershell
cd jarvis\backend
python -m uvicorn app.main:app --reload
```

### Port already in use

**Error:** Address already in use: 8000

**Fix:** Kill existing process or use different port:

```powershell
python -m uvicorn app.main:app --reload --port 8001
```

## Protected Components

**DO NOT CHANGE without asking:**

- Python version
- Uvicorn port (8000)
- Frontend port (5173)
- Windows asyncio policy
- Playwright installation
- WebSocket protocol
- Gemini API key location

See `JARVIS_PROTECTED_SETUP.md` for full details.

## Important Files

| File | Purpose |
|------|---------|
| `jarvis/backend/.env` | Gemini API key (required) |
| `jarvis/backend/app/main.py` | FastAPI entry point |
| `jarvis/backend/app/services/gemini.py` | Gemini integration |
| `jarvis/backend/app/services/browser.py` | Browser automation |
| `jarvis/frontend/src/App.tsx` | Main UI |
| `jarvis/frontend/src/hooks/useBackendConnection.ts` | WebSocket client |

## What Works

✅ Voice input
✅ Text input
✅ Browser automation (visible browser)
✅ Multiple tabs
✅ Screenshots
✅ JavaScript execution
✅ Form filling
✅ Google search
✅ Multi-turn conversation
✅ Barge-in (interrupt current response)
✅ Audio output (TTS)

## Common Tasks

**Add a new browser tool:**

1. Add method to `BrowserManager` in `app/services/browser.py`
2. Add `_decl(...)` in `app/services/tools.py`
3. Add to dispatch table in `app/services/tools.py`
4. Test it works: `python test_browser_real.py`

**Change frontend UI:**

1. Edit `src/App.tsx` or related files
2. Changes auto-reload in dev mode
3. Check `http://localhost:5173`

**Debug WebSocket issues:**

1. Check backend logs (printed to terminal)
2. Check browser console (F12 → Console)
3. Check that both backend and frontend are running
4. Check `.env` has valid `GEMINI_API_KEY`

## Getting Help

1. Check `JARVIS_PROTECTED_SETUP.md` for detailed docs
2. Run `python test_browser_real.py` to verify setup
3. Check backend logs for error messages
4. Check browser console (F12) for frontend errors

## Full Documentation

See `JARVIS_PROTECTED_SETUP.md` for:
- System requirements
- Architecture explanation
- Dependency versions
- Protected components
- Testing procedures
- Troubleshooting guide
