@echo off
setlocal EnableExtensions
set "PORTPID="
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":3462 .*LISTENING"') do set "PORTPID=%%P"
if not defined PORTPID (
  echo Port 3462 is free. Nothing to stop.
  pause
  exit /b 0
)
echo Port 3462 is currently used by PID %PORTPID%.
tasklist /FI "PID eq %PORTPID%"
echo.
choice /M "Stop this process so Sashova can use port 3462"
if errorlevel 2 exit /b 0
taskkill /PID %PORTPID% /T /F
if errorlevel 1 (
  echo Could not stop PID %PORTPID%. Run this file as Administrator if required.
  pause
  exit /b 1
)
echo Port 3462 process stopped.
pause
