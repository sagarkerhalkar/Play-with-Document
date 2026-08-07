from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import BinaryIO


class ToolUnavailableError(RuntimeError):
    pass


def format_bytes(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.2f} {unit}"
        value /= 1024
    return f"{value:.2f} TB"


def stream_to_path(uploaded_file: BinaryIO, destination: str | Path, chunk_size: int = 8 * 1024 * 1024) -> Path:
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        uploaded_file.seek(0)
    except Exception:
        pass
    with destination.open("wb") as handle:
        while True:
            chunk = uploaded_file.read(chunk_size)
            if not chunk:
                break
            handle.write(chunk)
    return destination


def find_libreoffice() -> str:
    candidates = [
        shutil.which("soffice"),
        shutil.which("libreoffice"),
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    ]
    for candidate in candidates:
        if candidate and os.path.exists(candidate):
            return candidate
    raise ToolUnavailableError("LibreOffice was not found. Install LibreOffice or add soffice to PATH.")


def find_ghostscript() -> str:
    for name in ("gswin64c", "gswin32c", "gs"):
        executable = shutil.which(name)
        if executable:
            return executable
    base = Path(r"C:\Program Files\gs")
    if base.exists():
        for path in sorted(base.glob("gs*/bin/gswin64c.exe"), reverse=True):
            if path.exists():
                return str(path)
    raise ToolUnavailableError("Ghostscript was not found. Install Ghostscript or add it to PATH.")


def convert_office_to_pdf(input_path: str | Path, output_dir: str | Path, timeout: int = 300) -> Path:
    soffice = find_libreoffice()
    input_path = Path(input_path)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    expected = output_dir / f"{input_path.stem}.pdf"
    if expected.exists():
        expected.unlink()
    result = subprocess.run(
        [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(output_dir), str(input_path)],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if result.returncode != 0 or not expected.exists() or expected.stat().st_size == 0:
        detail = (result.stderr or result.stdout or "Unknown LibreOffice error").strip()
        raise RuntimeError(f"Office conversion failed: {detail}")
    return expected


def ghostscript_balanced_compress(input_path: str | Path, output_path: str | Path, timeout: int = 600) -> Path:
    """Explicit optional lossy compression. Never used for the lossless mode."""
    gs = find_ghostscript()
    input_path = Path(input_path)
    output_path = Path(output_path)
    if output_path.exists():
        output_path.unlink()
    command = [
        gs,
        "-sDEVICE=pdfwrite",
        "-dCompatibilityLevel=1.7",
        "-dPDFSETTINGS=/prepress",
        "-dNOPAUSE",
        "-dBATCH",
        "-dQUIET",
        f"-sOutputFile={output_path}",
        str(input_path),
    ]
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0 or not output_path.exists() or output_path.stat().st_size == 0:
        detail = (result.stderr or result.stdout or "Unknown Ghostscript error").strip()
        raise RuntimeError(f"Ghostscript compression failed: {detail}")
    return output_path


def session_temp_dir(prefix: str = "nexttopper_") -> tempfile.TemporaryDirectory:
    return tempfile.TemporaryDirectory(prefix=prefix)
