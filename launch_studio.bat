@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"
title Sashova

if not exist ".venv\Scripts\python.exe" (
  echo ERROR: The app is not installed yet. Run INSTALL_WINDOWS.bat first.
  exit /b 1
)
if not exist logs mkdir logs
if not exist .env if exist .env.example copy /y .env.example .env >nul

REM Keep log files small (rotate at about 5 MB).
for %%L in (launcher_crash.log server.log) do (
  if exist "logs\%%L" for %%S in ("logs\%%L") do if %%~zS GTR 5000000 move /y "logs\%%L" "logs\%%L.old" >nul
)

REM Read PORT from .env (default 3462).
set "PORT=3462"
if exist .env for /f "usebackq tokens=1,* delims==" %%A in (".env") do if /i "%%A"=="PORT" set "PORT=%%B"

REM 1) Already running and healthy? Then do nothing. A busy server can be slow,
REM    so allow 10 seconds and try 3 times before deciding it is not healthy.
call :health
if !HEALTHY!==1 (
  echo Sashova is already running on port %PORT%.
  exit /b 0
)

REM 2) Something else holds the port but does not answer. Never kill it
REM    automatically - it may be busy. Ask the operator to use STOP_PORT_3462.bat.
call :portpid
if defined PORTPID (
  echo [%date% %time%] Port %PORT% is used by PID !PORTPID! which did not answer the health check. Not starting a second copy.>> "logs\launcher_crash.log"
  echo Port %PORT% is used by another program ^(PID !PORTPID!^). Stop it with STOP_PORT_3462.bat, then start Sashova again.
  exit /b 2
)

echo ================================================================
echo   Sashova - port %PORT%
echo   Logs: %~dp0logs\server.log
echo ================================================================

set /a FAST_CRASHES=0
:run
set "STARTED=%time%"
"%~dp0.venv\Scripts\python.exe" "%~dp0server.py" >> "logs\server.log" 2>&1
set "RC=%errorlevel%"
if "%RC%"=="0" exit /b 0
echo [%date% %time%] Server stopped with code %RC%. See logs\server.log>> "logs\launcher_crash.log"

REM If another copy took the port meanwhile, let that one run.
timeout /t 5 /nobreak >nul
call :portpid
if defined PORTPID exit /b %RC%

set /a FAST_CRASHES+=1
if !FAST_CRASHES! GEQ 5 (
  echo [%date% %time%] Server crashed 5 times in a row. Giving up. Check logs\server.log>> "logs\launcher_crash.log"
  exit /b %RC%
)
timeout /t 10 /nobreak >nul
goto :run

:health
set "HEALTHY=0"
for /l %%i in (1,1,3) do (
  if !HEALTHY!==0 (
    powershell -NoProfile -Command "try { $h=Invoke-RestMethod -Uri 'http://127.0.0.1:%PORT%/api/health' -TimeoutSec 10; if($h.ok -and $h.app -eq 'Sashova'){exit 0}else{exit 1} } catch { exit 1 }" >nul 2>nul
    if !errorlevel!==0 (set "HEALTHY=1") else (timeout /t 2 /nobreak >nul)
  )
)
exit /b 0

:portpid
set "PORTPID="
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":%PORT% .*LISTENING"') do set "PORTPID=%%P"
exit /b 0
