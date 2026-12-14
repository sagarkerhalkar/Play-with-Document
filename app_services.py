from __future__ import annotations

import functools
import io
import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import time
from pathlib import Path
from typing import BinaryIO, Callable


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
    raise ToolUnavailableError("LibreOffice was not found.")


def _powershell_exe() -> str | None:
    return shutil.which("powershell") or shutil.which("pwsh")


def _office_extension_family(path: Path) -> str | None:
    ext = path.suffix.lower()
    if ext in {".doc", ".docx", ".rtf"}:
        return "word"
    if ext in {".xls", ".xlsx", ".xlsm", ".csv"}:
        return "excel"
    if ext in {".ppt", ".pptx", ".pptm"}:
        return "powerpoint"
    return None


def _convert_with_microsoft_office(input_path: Path, output_pdf: Path, timeout: int = 300) -> Path:
    """Use installed desktop Microsoft Office via COM for highest-fidelity Windows conversion."""
    family = _office_extension_family(input_path)
    ps = _powershell_exe()
    if os.name != "nt" or not family or not ps:
        raise ToolUnavailableError("Microsoft Office automation is unavailable on this system.")

    script = r'''
param([string]$InputPath, [string]$OutputPath, [string]$Family)
$ErrorActionPreference = 'Stop'
if ($Family -eq 'word') {
  $app = New-Object -ComObject Word.Application
  try {
    $app.Visible = $false
    $app.DisplayAlerts = 0
    $app.AutomationSecurity = 3
    $doc = $app.Documents.Open($InputPath, $false, $true)
    try { $doc.ExportAsFixedFormat($OutputPath, 17) } finally { $doc.Close($false) }
  } finally { $app.Quit() }
}
elseif ($Family -eq 'excel') {
  $app = New-Object -ComObject Excel.Application
  try {
    $app.Visible = $false
    $app.DisplayAlerts = $false
    $app.AutomationSecurity = 3
    $app.EnableEvents = $false
    $book = $app.Workbooks.Open($InputPath, 0, $true)
    try { $book.ExportAsFixedFormat(0, $OutputPath) } finally { $book.Close($false) }
  } finally { $app.Quit() }
}
elseif ($Family -eq 'powerpoint') {
  $app = New-Object -ComObject PowerPoint.Application
  try {
    $app.AutomationSecurity = 3
    $pres = $app.Presentations.Open($InputPath, $true, $false, $false)
    try { $pres.SaveAs($OutputPath, 32) } finally { $pres.Close() }
  } finally { $app.Quit() }
}
else { throw "Unsupported Microsoft Office family: $Family" }
'''
    with tempfile.TemporaryDirectory(prefix="nexttopper_office_") as td:
        ps1 = Path(td) / "convert.ps1"
        ps1.write_text(script, encoding="utf-8-sig")
        output_pdf.parent.mkdir(parents=True, exist_ok=True)
        output_pdf.unlink(missing_ok=True)
        result = subprocess.run(
            [
                ps,
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(ps1),
                "-InputPath",
                str(input_path.resolve()),
                "-OutputPath",
                str(output_pdf.resolve()),
                "-Family",
                family,
            ],
            capture_output=True,
            text=True,
            errors="ignore",
            timeout=timeout,
        )
    if result.returncode != 0 or not output_pdf.exists() or output_pdf.stat().st_size == 0:
        detail = (result.stderr or result.stdout or "Microsoft Office conversion failed").strip()
        raise RuntimeError(detail[-4000:])
    return output_pdf


def _convert_with_libreoffice(input_path: Path, output_dir: Path, timeout: int = 300) -> Path:
    soffice = find_libreoffice()
    output_dir.mkdir(parents=True, exist_ok=True)
    expected = output_dir / f"{input_path.stem}.pdf"
    expected.unlink(missing_ok=True)
    result = subprocess.run(
        [soffice, "--headless", "--nologo", "--nodefault", "--nolockcheck", "--convert-to", "pdf", "--outdir", str(output_dir), str(input_path)],
        capture_output=True,
        text=True,
        errors="ignore",
        timeout=timeout,
    )
    if result.returncode != 0 or not expected.exists() or expected.stat().st_size == 0:
        detail = (result.stderr or result.stdout or "LibreOffice conversion failed").strip()
        raise RuntimeError(detail[-4000:])
    return expected




def _convert_docx_to_pdf_builtin(input_path: Path, output_pdf: Path) -> Path:
    """Always-available DOCX -> PDF fallback for common business documents.

    This is not a replacement for Microsoft Word/LibreOffice fidelity, but it keeps
    text, headings, tables and inline images usable when neither desktop engine is
    available.
    """
    from docx import Document as DocxDocument
    from docx.table import Table as DocxTable
    from docx.text.paragraph import Paragraph as DocxParagraph
    from docx.oxml.ns import qn
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Image as RLImage, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    input_path = Path(input_path)
    output_pdf = Path(output_pdf)
    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    docx = DocxDocument(str(input_path))
    styles = getSampleStyleSheet()
    body_style = ParagraphStyle('DocxBody', parent=styles['BodyText'], fontName='Helvetica', fontSize=10.5, leading=14, spaceAfter=4)
    h1 = ParagraphStyle('DocxH1', parent=styles['Heading1'], fontName='Helvetica-Bold', fontSize=18, leading=22, spaceAfter=8)
    h2 = ParagraphStyle('DocxH2', parent=styles['Heading2'], fontName='Helvetica-Bold', fontSize=15, leading=19, spaceAfter=7)
    h3 = ParagraphStyle('DocxH3', parent=styles['Heading3'], fontName='Helvetica-Bold', fontSize=13, leading=17, spaceAfter=6)
    story = []

    def esc(txt: str) -> str:
        return (txt or '').replace('&','&amp;').replace('<','&lt;').replace('>','&gt;').replace('\n','<br/>')

    def add_inline_images(paragraph):
        for run in paragraph.runs:
            try:
                blips = run._r.xpath('.//a:blip')
            except Exception:
                blips = []
            for blip in blips:
                rid = blip.get(qn('r:embed'))
                if not rid:
                    continue
                part = docx.part.related_parts.get(rid)
                if not part:
                    continue
                try:
                    bio = io.BytesIO(part.blob)
                    img = RLImage(bio)
                    max_w, max_h = 165*mm, 210*mm
                    scale = min(1.0, max_w/max(1.0,img.imageWidth), max_h/max(1.0,img.imageHeight))
                    img.drawWidth *= scale; img.drawHeight *= scale
                    story.append(img); story.append(Spacer(1, 3*mm))
                except Exception:
                    pass

    def paragraph_style(par):
        name = (getattr(par.style, 'name', '') or '').lower()
        if 'heading 1' in name or name == 'title': return h1
        if 'heading 2' in name: return h2
        if 'heading 3' in name: return h3
        st = body_style.clone('DocxBodyLocal')
        a = getattr(par.paragraph_format, 'alignment', None)
        if a == 1: st.alignment = TA_CENTER
        elif a == 2: st.alignment = TA_RIGHT
        elif a == 3: st.alignment = TA_JUSTIFY
        else: st.alignment = TA_LEFT
        return st

    body = docx.element.body
    for child in body.iterchildren():
        tag = child.tag.rsplit('}',1)[-1]
        if tag == 'p':
            par = DocxParagraph(child, docx)
            text = par.text or ''
            if text.strip():
                story.append(Paragraph(esc(text), paragraph_style(par)))
            add_inline_images(par)
            if not text.strip():
                story.append(Spacer(1, 2.5*mm))
        elif tag == 'tbl':
            tbl = DocxTable(child, docx)
            data = [[Paragraph(esc(cell.text), body_style) for cell in row.cells] for row in tbl.rows]
            if data:
                t = Table(data, repeatRows=1, hAlign='LEFT')
                t.setStyle(TableStyle([('GRID',(0,0),(-1,-1),0.35,colors.HexColor('#cbd5e1')),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),5),('RIGHTPADDING',(0,0),(-1,-1),5),('TOPPADDING',(0,0),(-1,-1),4),('BOTTOMPADDING',(0,0),(-1,-1),4)]))
                story.append(t); story.append(Spacer(1, 4*mm))

    if not story:
        story.append(Paragraph(' ', body_style))
    pdf = SimpleDocTemplate(str(output_pdf), pagesize=A4, rightMargin=16*mm, leftMargin=16*mm, topMargin=15*mm, bottomMargin=15*mm, title=input_path.stem)
    pdf.build(story)
    if not output_pdf.exists() or output_pdf.stat().st_size == 0:
        raise RuntimeError('Built-in DOCX conversion did not create a PDF.')
    return output_pdf

def convert_office_to_pdf(
    input_path: str | Path,
    output_dir: str | Path,
    timeout: int = 300,
    engine: str = "auto",
) -> tuple[Path, str]:
    """Convert Office/OpenDocument to PDF using the strongest local engine available.

    auto order: Microsoft Office -> LibreOffice -> built-in DOCX fallback.
    """
    input_path = Path(input_path)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / f"{input_path.stem}.pdf"
    errors: list[str] = []

    if engine in {"auto", "microsoft"} and _office_extension_family(input_path):
        try:
            return _convert_with_microsoft_office(input_path, target, timeout=timeout), "Microsoft Office"
        except Exception as exc:
            errors.append(f"Microsoft Office: {exc}")
            if engine == "microsoft":
                raise RuntimeError(errors[-1]) from exc

    if engine in {"auto", "libreoffice"}:
        try:
            out = _convert_with_libreoffice(input_path, output_dir, timeout=timeout)
            if out.resolve() != target.resolve():
                shutil.copy2(out, target)
            return target, "LibreOffice"
        except Exception as exc:
            errors.append(f"LibreOffice: {exc}")
            if engine == "libreoffice":
                raise RuntimeError(errors[-1]) from exc

    if engine in {"auto", "builtin"} and input_path.suffix.lower() == ".docx":
        try:
            return _convert_docx_to_pdf_builtin(input_path, target), "Built-in DOCX engine"
        except Exception as exc:
            errors.append(f"Built-in DOCX: {exc}")
            if engine == "builtin":
                raise RuntimeError(errors[-1]) from exc

    detail = " | ".join(errors) if errors else "No compatible local Office converter was found."
    raise ToolUnavailableError(
        "Office→PDF could not convert this file. DOCX always has a built-in fallback; "
        "legacy DOC/XLS/PPT need Microsoft Office or LibreOffice. " + detail
    )


def convert_pdf_to_docx_fallback(input_pdf: str | Path, output_docx: str | Path) -> dict:
    """Always-available PDF→Word fallback using PyMuPDF + python-docx.

    This focuses on editability and robustness, not pixel-perfect reconstruction.
    """
    import pymupdf as fitz
    from docx import Document
    from docx.shared import Inches, Pt

    input_pdf = Path(input_pdf)
    output_docx = Path(output_docx)
    output_docx.parent.mkdir(parents=True, exist_ok=True)
    pdf = fitz.open(str(input_pdf))
    doc = Document()
    scanned_pages = 0
    image_count = 0
    try:
        for page_index, page in enumerate(pdf):
            blocks = page.get_text("dict").get("blocks", [])
            text_blocks = [b for b in blocks if b.get("type") == 0]
            text_char_count = sum(len(span.get("text", "")) for b in text_blocks for line in b.get("lines", []) for span in line.get("spans", []))
            if text_char_count < 5:
                scanned_pages += 1

            # Sort block order top-to-bottom, then left-to-right.
            blocks = sorted(blocks, key=lambda b: (b.get("bbox", [0, 0, 0, 0])[1], b.get("bbox", [0, 0, 0, 0])[0]))
            for block in blocks:
                if block.get("type") == 0:
                    for line in block.get("lines", []):
                        spans = line.get("spans", [])
                        if not spans:
                            continue
                        p = doc.add_paragraph()
                        for span in spans:
                            txt = span.get("text", "")
                            if not txt:
                                continue
                            run = p.add_run(txt)
                            try:
                                size = float(span.get("size", 11) or 11)
                                run.font.size = Pt(max(6, min(48, size)))
                            except Exception:
                                pass
                            fname = str(span.get("font", "")).lower()
                            if "bold" in fname or "black" in fname:
                                run.bold = True
                            if "italic" in fname or "oblique" in fname:
                                run.italic = True
                elif block.get("type") == 1 and block.get("image"):
                    image_count += 1
                    raw = block["image"]
                    ext = block.get("ext", "png")
                    bio = io.BytesIO(raw)
                    try:
                        # fit image to printable Word width; python-docx infers aspect ratio.
                        doc.add_picture(bio, width=Inches(6.2))
                    except Exception:
                        pass
            if page_index < len(pdf) - 1:
                doc.add_page_break()
        doc.save(str(output_docx))
    finally:
        pdf.close()
    return {"engine": "Editable fallback", "scanned_pages": scanned_pages, "images": image_count}


def convert_pdf_to_docx_visual(input_pdf: str | Path, output_docx: str | Path, dpi: int = 180) -> dict:
    """Visual-fidelity PDF -> DOCX fallback. Every page is inserted as a sharp page image.

    This works for scanned/image-only PDFs and preserves appearance, but the page content
    is not fully editable.
    """
    import pymupdf as fitz
    from docx import Document
    from docx.shared import Inches

    input_pdf = Path(input_pdf)
    output_docx = Path(output_docx)
    output_docx.parent.mkdir(parents=True, exist_ok=True)
    pdf = fitz.open(str(input_pdf))
    doc = Document()
    section = doc.sections[0]
    section.top_margin = Inches(0.15); section.bottom_margin = Inches(0.15)
    section.left_margin = Inches(0.15); section.right_margin = Inches(0.15)
    try:
        for page_index, page in enumerate(pdf):
            rect = page.rect
            width_in = max(1.0, rect.width / 72.0)
            height_in = max(1.0, rect.height / 72.0)
            if page_index == 0:
                section.page_width = Inches(width_in)
                section.page_height = Inches(height_in)
            scale = max(1.0, dpi / 72.0)
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
            raw = pix.tobytes('png')
            usable = max(1.0, width_in - 0.30)
            doc.add_picture(io.BytesIO(raw), width=Inches(usable))
            if page_index < len(pdf)-1:
                doc.add_page_break()
        doc.save(str(output_docx))
    finally:
        pdf.close()
    return {"engine": "Visual fidelity", "scanned_pages": None, "images": None, "editable": False}


def convert_pdf_to_docx(
    input_pdf: str | Path,
    output_docx: str | Path,
    mode: str = "auto",
    timeout: int = 1800,
) -> dict:
    """PDF→Word with layout, editable and visual-fidelity fallbacks.

    auto: layout reconstruction -> editable extraction for text PDFs -> visual fidelity
    for scanned/image-only PDFs.
    """
    input_pdf = Path(input_pdf)
    output_docx = Path(output_docx)
    errors: list[str] = []

    if mode in {"auto", "layout"}:
        try:
            script = (
                "from pdf2docx import Converter; import sys; "
                "cv=Converter(sys.argv[1]); cv.convert(sys.argv[2]); cv.close()"
            )
            result = subprocess.run(
                [os.fspath(Path(os.sys.executable)), "-c", script, str(input_pdf), str(output_docx)],
                capture_output=True, text=True, errors="ignore", timeout=timeout,
            )
            if result.returncode == 0 and output_docx.exists() and output_docx.stat().st_size > 0:
                return {"engine": "Layout reconstruction", "scanned_pages": 0, "images": None, "editable": True}
            errors.append((result.stderr or result.stdout or "pdf2docx layout conversion failed")[-2500:])
        except Exception as exc:
            errors.append(str(exc))
        if mode == "layout":
            raise RuntimeError("Layout PDF→Word failed. " + " | ".join(errors))

    if mode == "visual":
        return convert_pdf_to_docx_visual(input_pdf, output_docx)

    if mode in {"auto", "editable"}:
        fallback = convert_pdf_to_docx_fallback(input_pdf, output_docx)
        fallback["editable"] = True
        if mode == "editable":
            if errors:
                fallback["layout_warning"] = "Layout engine unavailable; editable fallback was used."
            return fallback
        # Auto mode: scanned/image-only documents are more useful as a visual Word file
        # than as a nearly empty editable document.
        if fallback.get("scanned_pages", 0):
            try:
                output_docx.unlink(missing_ok=True)
                visual = convert_pdf_to_docx_visual(input_pdf, output_docx)
                visual["layout_warning"] = "Scanned/image-only pages detected; visual-fidelity Word output was used."
                return visual
            except Exception:
                pass
        if errors:
            fallback["layout_warning"] = "Layout engine unavailable; editable fallback was used."
        return fallback

    raise RuntimeError("Unknown PDF→Word mode.")


def ffmpeg_candidates() -> list[str]:
    candidates: list[str] = []
    system = shutil.which("ffmpeg")
    if system:
        candidates.append(system)
    try:
        import imageio_ffmpeg
        bundled = imageio_ffmpeg.get_ffmpeg_exe()
        if bundled and bundled not in candidates:
            candidates.append(bundled)
    except Exception:
        pass
    return candidates


def find_ffmpeg() -> str:
    candidates = ffmpeg_candidates()
    if not candidates:
        raise ToolUnavailableError("FFmpeg was not found. Run INSTALL_WINDOWS.bat again.")
    return candidates[0]


def probe_video(input_path: str | Path, ffmpeg: str | None = None) -> dict:
    ffmpeg = ffmpeg or find_ffmpeg()
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(input_path)],
        capture_output=True,
        text=True,
        errors="ignore",
        timeout=60,
    )
    text = result.stderr or result.stdout
    duration = 0.0
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if m:
        duration = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    bitrate = 0
    m = re.search(r"bitrate:\s*(\d+)\s*kb/s", text)
    if m:
        bitrate = int(m.group(1)) * 1000
    width = height = 0
    m = re.search(r"Video:.*?\s(\d{2,5})x(\d{2,5})(?:[ ,])", text)
    if m:
        width, height = int(m.group(1)), int(m.group(2))
    codec = ""
    m = re.search(r"Video:\s*([^,\s]+)", text)
    if m:
        codec = m.group(1)
    if duration <= 0:
        raise RuntimeError("Could not read the video duration. The file may be damaged or unsupported.")
    return {"duration": duration, "bitrate": bitrate, "width": width, "height": height, "codec": codec, "raw": text}


def available_encoders(ffmpeg: str | None = None) -> set[str]:
    ffmpeg = ffmpeg or find_ffmpeg()
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True, errors="ignore", timeout=30
    )
    text = result.stdout + "\n" + result.stderr
    names: set[str] = set()
    for line in text.splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and len(parts[0]) >= 6 and parts[0][0] == "V":
            names.add(parts[1])
    return names


@functools.lru_cache(maxsize=32)
def encoder_works(ffmpeg: str, encoder: str, args_key: tuple[str, ...]) -> bool:
    """Actually initialize the encoder before using it on a user file.

    FFmpeg can list QSV/NVENC/AMF even if the machine/driver cannot initialize it.
    """
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=160x90:r=25",
        "-t",
        "0.12",
        "-an",
        "-c:v",
        encoder,
        *list(args_key),
        "-pix_fmt",
        "yuv420p",
        "-f",
        "null",
        "-",
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, errors="ignore", timeout=12)
        return result.returncode == 0
    except Exception:
        return False


def _candidate_encoders(mode: str) -> list[tuple[str, str, list[str]]]:
    # High/Balanced favor H.264 for broad playback compatibility. Smaller favors HEVC.
    if mode in {"fast", "high"}:
        return [
            ("h264_nvenc", "NVIDIA H.264", ["-preset", "p3"]),
            ("h264_qsv", "Intel Quick Sync H.264", ["-preset", "veryfast"]),
            ("h264_amf", "AMD H.264", ["-quality", "speed"]),
            ("libx264", "CPU H.264", ["-preset", "veryfast"]),
        ]
    if mode == "smaller":
        return [
            ("hevc_nvenc", "NVIDIA HEVC", ["-preset", "p4"]),
            ("hevc_qsv", "Intel Quick Sync HEVC", ["-preset", "veryfast"]),
            ("hevc_amf", "AMD HEVC", ["-quality", "quality"]),
            ("libx265", "CPU H.265", ["-preset", "faster"]),
            ("h264_nvenc", "NVIDIA H.264", ["-preset", "p4"]),
            ("libx264", "CPU H.264", ["-preset", "veryfast"]),
        ]
    return [
        ("h264_nvenc", "NVIDIA H.264", ["-preset", "p4"]),
        ("h264_qsv", "Intel Quick Sync H.264", ["-preset", "veryfast"]),
        ("h264_amf", "AMD H.264", ["-quality", "balanced"]),
        ("libx264", "CPU H.264", ["-preset", "veryfast"]),
        ("hevc_nvenc", "NVIDIA HEVC", ["-preset", "p4"]),
        ("libx265", "CPU H.265", ["-preset", "faster"]),
    ]


def choose_video_encoder(ffmpeg: str, mode: str) -> tuple[str, list[str], str]:
    listed = available_encoders(ffmpeg)
    for encoder, label, args in _candidate_encoders(mode):
        if encoder in listed and encoder_works(ffmpeg, encoder, tuple(args)):
            return encoder, args, label
    raise ToolUnavailableError(
        "FFmpeg is installed, but no usable H.264/H.265 encoder could initialize. "
        "Update the GPU driver or reinstall the app so the bundled CPU FFmpeg fallback is available."
    )


def _parse_out_time(value: str) -> float:
    try:
        h, m, s = value.strip().split(":")
        return int(h) * 3600 + int(m) * 60 + float(s)
    except Exception:
        return 0.0


def _eta_from_progress(start: float, pct: int) -> float | None:
    if pct <= 2:
        return None
    elapsed = max(0.001, time.time() - start)
    return max(0.0, elapsed * (100 - pct) / pct)


def _emit_progress(progress, pct: int, stage: str, eta: float | None = None) -> None:
    if not progress:
        return
    try:
        progress(pct, stage, eta)
    except TypeError:
        progress(pct, stage)


def _scaled_dimensions(width: int, height: int, max_height: int | None) -> tuple[int, int] | None:
    if not max_height or width <= 0 or height <= 0 or height <= max_height:
        return None
    new_h = int(max_height)
    new_w = max(2, int(round(width * new_h / height)))
    if new_w % 2:
        new_w -= 1
    if new_h % 2:
        new_h -= 1
    return max(2, new_w), max(2, new_h)


def compress_video_with_progress(
    input_path: str | Path,
    output_path: str | Path,
    mode: str = "balanced",
    progress: Callable[[int, str, float | None], None] | None = None,
    max_height: int | None = None,
) -> dict:
    """Robust video compression with verified encoder selection and real progress."""
    if mode not in {"fast", "high", "balanced", "smaller"}:
        raise RuntimeError("Unknown video compression mode.")
    if max_height not in {None, 480, 720, 1080, 1440, 2160}:
        raise RuntimeError("Unsupported output resolution.")

    input_path = Path(input_path)
    output_path = Path(output_path)
    started = time.time()
    _emit_progress(progress, 2, "Checking FFmpeg and video encoder", None)
    ffmpeg = None
    encoder = None
    encoder_args: list[str] = []
    encoder_label = ""
    meta = None
    errors: list[str] = []
    for candidate in ffmpeg_candidates():
        try:
            candidate_meta = probe_video(input_path, candidate)
            candidate_encoder, candidate_args, candidate_label = choose_video_encoder(candidate, mode)
            ffmpeg = candidate
            meta = candidate_meta
            encoder = candidate_encoder
            encoder_args = candidate_args
            encoder_label = candidate_label
            break
        except Exception as exc:
            errors.append(f"{Path(candidate).name}: {exc}")
    if not ffmpeg or meta is None or not encoder:
        raise ToolUnavailableError("No working FFmpeg encoder was found. " + " | ".join(errors[-3:]))
    duration = meta["duration"]
    source_size = input_path.stat().st_size
    derived_bitrate = int(source_size * 8 / max(duration, 0.1))
    source_bitrate = meta["bitrate"] or derived_bitrate
    ratio = {"fast": 0.84, "high": 0.84, "balanced": 0.70, "smaller": 0.52}[mode]
    target_total = max(500_000, int(source_bitrate * ratio))
    audio_bitrate = 160_000 if mode in {"fast", "high", "balanced"} else 128_000
    target_video = max(350_000, target_total - audio_bitrate)
    scale_to = _scaled_dimensions(meta["width"], meta["height"], max_height)

    def run(enc: str, enc_args: list[str], label: str) -> tuple[int, str]:
        output_path.unlink(missing_ok=True)
        cmd = [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(input_path),
            "-map",
            "0:v:0",
            "-map",
            "0:a?",
            "-map_metadata",
            "0",
        ]
        if scale_to:
            cmd += ["-vf", f"scale={scale_to[0]}:{scale_to[1]}:flags=lanczos"]
        cmd += [
            "-c:v",
            enc,
            *enc_args,
            "-pix_fmt",
            "yuv420p",
            "-b:v",
            str(target_video),
            "-maxrate",
            str(int(target_video * 1.18)),
            "-bufsize",
            str(int(target_video * 2)),
            "-c:a",
            "aac",
            "-b:a",
            str(audio_bitrate),
            "-movflags",
            "+faststart",
            "-progress",
            "pipe:1",
            "-nostats",
            str(output_path),
        ]
        _emit_progress(progress, 5, f"Encoding with {label}", None)
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="ignore",
            bufsize=1,
        )
        assert proc.stdout is not None
        last_pct = 5
        for line in proc.stdout:
            if line.startswith("out_time="):
                sec = _parse_out_time(line.split("=", 1)[1])
                pct = min(97, max(5, int(sec / duration * 97)))
                if pct > last_pct:
                    last_pct = pct
                    _emit_progress(progress, pct, f"Encoding · {sec:.0f}s / {duration:.0f}s", _eta_from_progress(started, pct))
        stderr = proc.stderr.read() if proc.stderr else ""
        code = proc.wait()
        try:
            if proc.stdout:
                proc.stdout.close()
            if proc.stderr:
                proc.stderr.close()
        except Exception:
            pass
        return code, stderr

    code, detail = run(encoder, encoder_args, encoder_label)
    if code != 0 and not encoder.startswith("libx"):
        # Guaranteed clean CPU fallback path: re-evaluate only CPU choices.
        cpu_candidates = [
            ("libx264", ["-preset", "veryfast"], "CPU H.264 fallback"),
            ("libx265", ["-preset", "faster"], "CPU H.265 fallback"),
        ]
        listed = available_encoders(ffmpeg)
        for fallback, args, label in cpu_candidates:
            if fallback in listed and encoder_works(ffmpeg, fallback, tuple(args)):
                code, detail = run(fallback, args, label)
                encoder_label = label
                if code == 0:
                    break

    if code != 0 or not output_path.exists() or output_path.stat().st_size == 0:
        raise RuntimeError((detail or "FFmpeg compression failed")[-4000:])

    _emit_progress(progress, 99, "Finalizing MP4", 0.0)
    output_size = output_path.stat().st_size
    _emit_progress(progress, 100, "Complete", 0.0)
    return {
        "duration": duration,
        "source_size": source_size,
        "output_size": output_size,
        "saved_percent": max(0.0, (source_size - output_size) / source_size * 100 if source_size else 0.0),
        "encoder": encoder_label,
        "target_ratio": ratio,
        "width": scale_to[0] if scale_to else meta["width"],
        "height": scale_to[1] if scale_to else meta["height"],
    }


def session_temp_dir(prefix: str = "nexttopper_") -> tempfile.TemporaryDirectory:
    return tempfile.TemporaryDirectory(prefix=prefix)
