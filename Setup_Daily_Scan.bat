@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$a = New-ScheduledTaskAction -Execute '%~dp0Run_Scan.bat' -WorkingDirectory '%~dp0';" ^
  "$t = New-ScheduledTaskTrigger -Daily -At 6am;" ^
  "$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -DontStopIfGoingOnBatteries -AllowStartIfOnBatteries;" ^
  "Register-ScheduledTask -TaskName 'JobApp Morning Scan' -Action $a -Trigger $t -Settings $s -Force | Out-Null"
echo The scan will now run every day at 6am (or as soon as the laptop is next on).
pause
