@echo off
setlocal EnableExtensions
cd /d "%~dp0"
echo ================================================================
echo   Sashova - Windows Setup
echo ================================================================

set "PY="
where py >nul 2>nul
if %errorlevel%==0 (
  py -3.12 -c "import sys" >nul 2>nul && set "PY=py -3.12"
  if not defined PY py -3.13 -c "import sys" >nul 2>nul && set "PY=py -3.13"
  if not defined PY py -3.11 -c "import sys" >nul 2>nul && set "PY=py -3.11"
  if not defined PY set "PY=py"
) else (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo ERROR: Python 3.11+ was not found in PATH.
  pause
  exit /b 1
)

echo Using: %PY%
if not exist ".venv\Scripts\python.exe" (
  %PY% -m venv .venv
  if errorlevel 1 goto :fail
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
if errorlevel 1 goto :fail
python -m pip install -r requirements.txt
if errorlevel 1 goto :fail

echo.
echo Core Python dependencies installed.
echo Installing optional conversion/security engines one-by-one...
python -m pip install "pdf2docx>=0.5.8,<1" >nul 2>nul
if errorlevel 1 echo NOTE: pdf2docx unavailable; editable/visual PDF-to-Word fallback will be used.
python -m pip install "msoffcrypto-tool>=5.4,<6" >nul 2>nul
if errorlevel 1 echo NOTE: Office password removal engine unavailable on this Python build.
python -m pip install "pyzipper>=0.3.6,<1" >nul 2>nul
if errorlevel 1 echo NOTE: AES ZIP password removal engine unavailable on this Python build.
python -m pip install "py7zr>=0.22,<1" >nul 2>nul
if errorlevel 1 echo NOTE: 7z password removal engine unavailable on this Python build.

python -c "import fastapi,uvicorn,pymupdf,PIL,pypdf,imageio_ffmpeg,reportlab,multipart,docx,cryptography,pptx,openpyxl,bs4; print('Core dependencies OK')"
if errorlevel 1 goto :fail

if not exist logs mkdir logs
if not exist .env copy /y .env.example .env >nul
echo.
echo Setup complete.
echo - App port: 3462
echo - Video: bundled FFmpeg CPU fallback plus verified GPU encoder when available.
echo - Word/Excel/PowerPoint to PDF: Microsoft Office is preferred on Windows.
echo - LibreOffice is used as automatic fallback when installed.
echo - PDF to Word uses pdf2docx when available and keeps editable/visual fallbacks.
echo - OCR PDF requires Tesseract OCR installed.
echo - PDF/A requires Ghostscript installed.
echo - Known-password removal supports PDF, DOCX/XLSX/PPTX, ZIP and 7z.
echo.
echo Next: copy .env.example to .env, edit it, then run launch_studio.bat
pause
exit /b 0

:fail
echo.
echo Installation failed. Review the error above.
pause
exit /b 1
