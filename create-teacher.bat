@echo off
setlocal
title Lumen LMS - create teacher account
cd /d "%~dp0backend"
if not exist .venv\Scripts\python.exe (
  echo The backend is not set up yet. Run start-windows.bat once first.
  pause
  exit /b 1
)
echo.
echo  Create a teacher account
echo  ========================
echo  Only people with access to this computer and project folder can run this.
echo  The password is typed hidden and stored as an Argon2id hash.
echo.
.venv\Scripts\python -m app.cli init-db >nul
.venv\Scripts\python -m app.cli create-teacher
echo.
echo  Teachers sign in at http://localhost:5173/teacher/login
echo.
pause
