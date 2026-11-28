@echo off
setlocal
title Lumen LMS setup
echo.
echo  Lumen LMS - setup and start
echo  ===========================
echo.

where node >nul 2>nul || (echo Node.js was not found. Install Node.js 20+ from https://nodejs.org and run this again.& goto :fail)
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
%PY% --version >nul 2>nul || (echo Python was not found. Install Python 3.11+ from https://python.org ^(tick "Add to PATH"^) and run this again.& goto :fail)

cd /d "%~dp0backend"
if not exist .venv (
  echo [1/5] Creating Python environment...
  %PY% -m venv .venv || goto :fail
)
echo [2/5] Installing backend packages...
.venv\Scripts\python -m pip install --disable-pip-version-check -q -r requirements.txt || goto :fail
if not exist .env copy .env.example .env >nul

set "FIRSTRUN=0"
if not exist data\lms.db set "FIRSTRUN=1"
echo [3/5] Preparing database...
.venv\Scripts\python -m app.cli init-db || goto :fail
if "%FIRSTRUN%"=="1" (
  .venv\Scripts\python -m app.cli seed-demo > data\demo-accounts.txt || goto :fail
)

cd /d "%~dp0frontend"
if not exist node_modules (
  echo [4/5] Installing frontend packages ^(first run takes a minute^)...
  call npm install --no-audit --no-fund || goto :fail
)

echo [5/5] Starting servers...
start "Lumen backend (keep open)" /d "%~dp0backend" cmd /k ".venv\Scripts\python -m uvicorn app.main:app --port 8000"
start "Lumen frontend (keep open)" /d "%~dp0frontend" cmd /k "npm run dev"
timeout /t 8 /nobreak >nul
start "" http://localhost:5173

echo.
echo  Lumen is running at http://localhost:5173
echo  Close the two server windows to stop it.
echo.
if exist "%~dp0backend\data\demo-accounts.txt" (
  echo  Demo accounts ^(also saved in backend\data\demo-accounts.txt^):
  type "%~dp0backend\data\demo-accounts.txt"
)
echo.
pause
exit /b 0

:fail
echo.
echo  Setup stopped because of the error above.
pause
exit /b 1
