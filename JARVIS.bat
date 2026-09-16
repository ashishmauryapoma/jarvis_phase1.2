@echo off
title JARVIS

echo ========================================
echo              JARVIS AI
echo ========================================
echo.

echo [1/2] Starting Backend...

start "JARVIS Backend" cmd /k "cd /d C:\Users\ashis\Library\jarvis\jarvis-phase4\jarvis\backend && C:\Users\ashis\Library\jarvis\jarvis-phase4\jarvis\backend\.venv\Scripts\python.exe -m uvicorn app.main:app"

timeout /t 3 /nobreak >nul

echo [2/2] Starting Frontend...

start "JARVIS Frontend" cmd /k "cd /d C:\Users\ashis\Library\jarvis\jarvis-phase4\jarvis\frontend && pnpm dev"

echo.
echo ========================================
echo JARVIS is starting...
echo ========================================
echo.

exit