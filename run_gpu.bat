@echo off
title TenderCheck AI — GPU Fast
echo.
echo  ==========================================
echo   TenderCheck AI  [GPU / Parallel Mode]
echo  ==========================================
echo.

cd /d "%~dp0"

if not exist "venv\Scripts\uvicorn.exe" (
    echo ERROR: venv not found.
    pause & exit /b 1
)

echo [1/3] Installing sentence-transformers if missing...
venv\Scripts\pip install sentence-transformers -q
echo done.
echo.

echo [2/3] Checking Ollama...
ollama list >nul 2>&1
if errorlevel 1 (
    echo  WARNING: Ollama not running. Start it before continuing.
    pause
)

echo [3/3] Starting GPU server on port 8001
echo.
echo  UI    ^>  http://localhost:8001/ui
echo  Logs  ^>  printed below  (all parallel steps visible)
echo  Jobs  ^>  http://localhost:8001/api/jobs
echo  Docs  ^>  http://localhost:8001/docs
echo.
echo  IMPORTANT: Close LM Studio first to free VRAM for qwen3.6 on GPU
echo.
echo  Press Ctrl+C to stop.
echo.

if not exist "logs" mkdir logs

start /B cmd /C "timeout /t 3 /nobreak >nul && start http://localhost:8001/ui"

cd backend_gpu
powershell -NoProfile -Command ^
  "& '..\venv\Scripts\uvicorn.exe' main:app --host 0.0.0.0 --port 8001 --log-level info 2>&1 | Tee-Object -FilePath '..\logs\server_gpu.log'"
