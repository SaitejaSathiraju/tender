@echo off
title TenderCheck AI
echo.
echo  ==========================================
echo   TenderCheck AI - Local Compliance Tool
echo  ==========================================
echo.

cd /d "%~dp0"

:: Check venv exists
if not exist "venv\Scripts\uvicorn.exe" (
    echo  ERROR: venv not found. Run this first:
    echo.
    echo    python -m venv venv
    echo    venv\Scripts\pip install -r backend\requirements.txt
    echo.
    pause & exit /b 1
)

:: Check Ollama
echo [1/2] Checking Ollama...
ollama list >nul 2>&1
if errorlevel 1 (
    echo.
    echo  WARNING: Ollama not running.
    echo  Start Ollama Desktop or run "ollama serve" in another terminal.
    echo.
    pause
)

echo [2/2] Starting server...
echo.
echo  UI    ^>  http://localhost:8000/ui
echo  Logs  ^>  logs\server.log  (also shown below)
echo  Debug ^>  http://localhost:8000/api/debug/^<job_id^>
echo  Jobs  ^>  http://localhost:8000/api/jobs
echo  Docs  ^>  http://localhost:8000/docs
echo.
echo  Press Ctrl+C to stop.
echo.

if not exist "logs" mkdir logs

:: Open browser after 3 s
start /B cmd /C "timeout /t 3 /nobreak >nul && start http://localhost:8000/ui"

:: Run server — logs go to console AND to file via PowerShell tee
cd backend
powershell -NoProfile -Command ^
  "& '..\venv\Scripts\uvicorn.exe' main:app --host 0.0.0.0 --port 8000 --log-level info 2>&1 | Tee-Object -FilePath '..\logs\server.log'"
