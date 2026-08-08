@echo off
REM ===================================================================
REM  FaceAttend - ONE-TIME SETUP.  Double-click this once.
REM  Needs: Python 3.10 or 3.11 installed and on PATH, and internet
REM  (only for this setup - the app itself runs offline afterwards).
REM ===================================================================
title FaceAttend Setup
cd /d "%~dp0"

echo.
echo  ========================================
echo    FaceAttend - one-time setup
echo  ========================================
echo.

python --version >nul 2>&1
if errorlevel 1 (
  echo  [X] Python not found. Install Python 3.10 or 3.11 from python.org
  echo      and tick "Add python.exe to PATH", then run this again.
  echo.
  pause & exit /b 1
)

echo  [1/3] Creating virtual environment (.venv)...
if not exist ".venv" ( python -m venv .venv )

echo  [2/3] Installing packages (a few minutes the first time)...
call ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
call ".venv\Scripts\python.exe" -m pip install -r "backend\requirements.txt"
if errorlevel 1 (
  echo  [X] Package install failed. See messages above.
  pause & exit /b 1
)

echo  [3/3] Downloading face models (one time, ~300 MB)...
call ".venv\Scripts\python.exe" "backend\setup_models.py"

echo.
echo  ========================================
echo    Setup complete!  Now double-click:  run.bat
echo  ========================================
echo.
pause
