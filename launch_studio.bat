@echo off
setlocal EnableExtensions
cd /d "D:\play_with_document_v5"

REM If V5/V5.1 is already running, exit silently.
powershell -NoProfile -Command "$ErrorActionPreference='SilentlyContinue'; try { $h=Invoke-RestMethod -Uri 'http://127.0.0.1:3462/api/health' -TimeoutSec 2; if([string]$h.version -like '5.*'){exit 0}else{exit 1} } catch { exit 1 }" >nul 2>nul
if %errorlevel%==0 exit /b 0

REM Stop an older/different application using port 3462.
for /f "tokens=5" %%P in ('netstat -ano ^| findstr ":3462" ^| findstr "LISTENING"') do (
    taskkill /PID %%P /F >nul 2>nul
)

timeout /t 2 /nobreak >nul

REM Start only the V5 server. DO NOT open a browser window/tab here.
if not exist ".venv\Scripts\python.exe" (
    echo ERROR: D:\play_with_document_v5\.venv\Scripts\python.exe not found.
    echo Run INSTALL_WINDOWS.bat first.
    exit /b 1
)

"D:\play_with_document_v5\.venv\Scripts\python.exe" "D:\play_with_document_v5\server.py"
