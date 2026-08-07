@echo off
setlocal
cd /d "%~dp0"

set "PORT=3462"
if not "%NEXTTOPPER_PORT%"=="" set "PORT=%NEXTTOPPER_PORT%"

where py >nul 2>nul
if %errorlevel%==0 (
    py -m streamlit run app.py --server.port %PORT% --server.address 0.0.0.0 --server.headless true
    goto :eof
)

where python >nul 2>nul
if %errorlevel%==0 (
    python -m streamlit run app.py --server.port %PORT% --server.address 0.0.0.0 --server.headless true
    goto :eof
)

echo Python was not found in PATH.
echo Install Python 3.11+ and run INSTALL_WINDOWS.bat first.
pause
