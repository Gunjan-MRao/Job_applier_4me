@echo off
cd /d "%~dp0"
echo Setting up Job App (one time only)...
set "PY="
if exist "C:\Python315\python.exe" set "PY=C:\Python315\python.exe"
if not defined PY for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do if exist "%%D\python.exe" set "PY=%%D\python.exe"
if not defined PY for /d %%D in ("C:\Python3*") do if exist "%%D\python.exe" set "PY=%%D\python.exe"
if not defined PY if exist "%USERPROFILE%\anaconda3\python.exe" set "PY=%USERPROFILE%\anaconda3\python.exe"
if not defined PY (
  echo Could not find Python. Install it from python.org, tick "Add to PATH", then run this again.
  pause & exit /b 1
)
echo Using Python at %PY%
if not exist "venv\Scripts\python.exe" "%PY%" -m venv venv
if not exist "venv\Scripts\python.exe" (
  echo.
  echo Could not create the app's Python environment. Take a photo of this window and send it to Claude.
  pause & exit /b 1
)
venv\Scripts\python.exe -m pip install --upgrade pip
venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo Installing the add-ons failed. Take a photo of this window and send it to Claude.
  pause & exit /b 1
)
if not exist data mkdir data
echo.
echo Done. Next:
echo   1. Double-click Start_JobApp.bat and paste your Reed key in Settings
echo   2. Optional: double-click Setup_Daily_Scan.bat for an automatic 6am scan
pause
