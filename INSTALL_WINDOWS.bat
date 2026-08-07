@echo off
setlocal
cd /d "%~dp0"

echo ================================================================
echo   Next Topper Studio - Windows Setup
echo ================================================================

where py >nul 2>nul
if %errorlevel%==0 (
    set "PY=py"
) else (
    where python >nul 2>nul
    if errorlevel 1 (
        echo ERROR: Python 3.11 or newer was not found in PATH.
        pause
        exit /b 1
    )
    set "PY=python"
)

%PY% -m pip install --upgrade pip
if errorlevel 1 goto :fail
%PY% -m pip install -r requirements.txt
if errorlevel 1 goto :fail

%PY% -c "import streamlit,pymupdf,pypdf,PIL,reportlab,pdfplumber,imageio_ffmpeg; print('Core Python dependencies OK')"
if errorlevel 1 goto :fail

echo.
echo Setup complete.
echo Optional external tools:
echo   - LibreOffice: required for Word/Office to PDF
echo   - Ghostscript: only required for optional lossy PDF compression
echo.
echo Run launch_studio.bat to start the app.
pause
exit /b 0

:fail
echo.
echo Installation failed. Review the error above.
pause
exit /b 1
