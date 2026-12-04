@echo off
cd /d "%~dp0"
title Job App (close this window to stop)
if not exist "venv\Scripts\python.exe" (
  echo Job App isn't set up yet. Double-click Install.bat first.
  pause & exit /b 1
)
venv\Scripts\python.exe -m app.server
pause
