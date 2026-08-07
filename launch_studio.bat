@echo off
setlocal EnableExtensions
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo V5 environment is not installed.
  echo Run INSTALL_WINDOWS.bat first.
  pause
  exit /b 1
)
if not exist logs mkdir logs
set "NEXTTOPPER_PORT=3462"

rem If V5 is already running, simply open it.
powershell -NoProfile -Command "$ErrorActionPreference='SilentlyContinue'; $h=Invoke-RestMethod -Uri 'http://127.0.0.1:3462/api/health' -TimeoutSec 2; if($h.version -eq '5.0'){exit 0}else{exit 1}" >nul 2>nul
if %errorlevel%==0 (
  echo Next Topper Studio V5 is already running on port 3462.
  start "" http://localhost:3462
  exit /b 0
)

rem Do not get trapped in a restart loop when an old app owns port 3462.
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":3462 .*LISTENING"') do set "PORTPID=%%P"
if defined PORTPID (
  echo ================================================================
  echo   Port 3462 is already in use by PID %PORTPID%.
  echo ================================================================
  echo An older Play-with-Document build or another application is running.
  echo Close that application first, or run STOP_PORT_3462.bat if you intend
  echo to stop the current process using this port.
  pause
  exit /b 2
)

echo ================================================================
echo   Next Topper Studio 5.0
echo   http://localhost:3462
echo   FastAPI professional workspace - no Streamlit
echo ================================================================
start "" cmd /c "timeout /t 2 /nobreak >nul & start http://localhost:3462"

:run
.venv\Scripts\python.exe server.py
set "RC=%errorlevel%"
if "%RC%"=="0" goto :done

echo [%date% %time%] Server exited unexpectedly with code %RC%.>> logs\launcher_crash.log
echo.
echo The server exited unexpectedly with code %RC%.
echo A crash entry was written to logs\launcher_crash.log

rem If something else grabbed the port after a crash, do not loop forever.
set "PORTPID="
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":3462 .*LISTENING"') do set "PORTPID=%%P"
if defined PORTPID (
  echo Port 3462 is now occupied by PID %PORTPID%. Automatic restart stopped.
  pause
  exit /b %RC%
)

echo Restarting in 3 seconds. Press Ctrl+C to stop.
timeout /t 3 /nobreak >nul
goto :run

:done
echo Server stopped normally.
pause
exit /b 0
