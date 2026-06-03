@echo off
title TenderCrawler
echo.
echo  ==========================================
echo   TenderCrawler - Govt Tender Discovery
echo  ==========================================
echo.

cd /d "%~dp0"

if not exist "..\venv\Scripts\uvicorn.exe" (
    echo ERROR: venv not found. Run setup from TenderRFP root first.
    pause & exit /b 1
)

echo Installing dependencies...
..\venv\Scripts\pip install playwright httpx beautifulsoup4 lxml -q

echo Installing Playwright browsers (first time only)...
..\venv\Scripts\python.exe -m playwright install chromium

echo.
echo  Starting crawler server on http://localhost:8002/ui
echo  Browser windows will open automatically when searching (for CAPTCHA).
echo  Press Ctrl+C to stop.
echo.

start /B cmd /C "timeout /t 3 /nobreak >nul && start http://localhost:8002/ui"

..\venv\Scripts\uvicorn.exe main:app --host 0.0.0.0 --port 8002 --log-level info
