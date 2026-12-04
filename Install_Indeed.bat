@echo off
cd /d "%~dp0"
echo Adding Indeed search (JobSpy). This is optional and takes a minute...
if not exist "venv\Scripts\python.exe" (echo Run Install.bat first. & pause & exit /b 1)
venv\Scripts\python.exe -m pip install python-jobspy
if errorlevel 1 (
  echo.
  echo JobSpy could not be installed on this Python version yet. Everything else in Job App still works.
  pause & exit /b 1
)
echo.
echo Done. Turn on "Search Indeed in each scan" in Job App Settings.
pause
