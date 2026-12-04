@echo off
cd /d "%~dp0"
title Job App - reading adverts (close this window to stop)
if not exist "venv\Scripts\python.exe" (echo Run Install.bat first. & pause & exit /b 1)
venv\Scripts\python.exe -m app.reader
