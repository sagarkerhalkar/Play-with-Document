@echo off
setlocal
cd /d "%~dp0"
echo ================================================================
echo   Next Topper Studio 5.0 - Windows Setup - Port 3462
echo ================================================================
where py >nul 2>nul
if %errorlevel%==0 (set "PY=py") else (where python >nul 2>nul && set "PY=python")
if "%PY%"=="" (
  echo ERROR: Python 3.11 or newer was not found in PATH.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  %PY% -m venv .venv
  if errorlevel 1 goto :fail
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
if errorlevel 1 goto :fail
python -m pip install -r requirements.txt
if errorlevel 1 goto :fail
python -c "import fastapi,uvicorn,pymupdf,PIL,pypdf,imageio_ffmpeg,reportlab,pdf2docx,multipart; print('All core dependencies OK')"
if errorlevel 1 goto :fail
if not exist logs mkdir logs
echo.
echo Setup complete.
echo - App port: 3462
echo - FFmpeg software fallback is included through imageio-ffmpeg.
echo - A full system FFmpeg in PATH enables NVIDIA / Intel / AMD hardware encoders when supported.
echo - LibreOffice is optional and required only for Office-to-PDF conversion.
echo.
echo Run launch_studio.bat
pause
exit /b 0
:fail
echo.
echo Installation failed. Review the error above.
pause
exit /b 1
