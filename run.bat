@echo off
REM ===================================================================
REM  FaceAttend - START THE APP.  Double-click this every time.
REM  Opens the attendance system in your browser at localhost:8000.
REM ===================================================================
title FaceAttend
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo  Setup not done yet. Double-click setup.bat first.
  echo.
  pause & exit /b 1
)

echo.
echo   FaceAttend is starting...
echo   Your browser will open at  http://localhost:8000
echo   (Keep this window open. Close it to stop the app.)
echo.

REM open the browser a moment after the server starts
start "" /b cmd /c "timeout /t 4 >nul & start http://localhost:8000"

call ".venv\Scripts\python.exe" -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
pause
