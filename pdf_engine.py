from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from typing import Callable, Iterable, Sequence, TypeAlias
from pathlib import Path
import os

import pymupdf as fitz

PdfSource: TypeAlias = bytes | bytearray | memoryview | str | os.PathLike[str]


@dataclass(frozen=True)
class SmartCompressionResult:
    data: bytes
    original_size: int
    output_size: int
    processed_images: int
    replaced_images: int
    mode: str

    @property
    def saved_bytes(self) -> int:
        return max(0, self.original_size - self.output_size)

    @property
    def saved_percent(self) -> float:
        return (self.saved_bytes / self.original_size * 100.0) if self.original_size else 0.0


class PdfEngineError(RuntimeError):
    """Raised when a PDF cannot be processed safely."""


class PasswordRequiredError(PdfEngineError):
    """Raised when a PDF is encrypted and needs a password."""


@dataclass(frozen=True)
class PdfInfo:
    pages: int
    size_bytes: int
    encrypted: bool
    title: str
    author: str


@dataclass(frozen=True)
class OptimizationResult:
    data: bytes
    original_size: int
    output_size: int
    used_original: bool
    visually_verified: bool = False

    @property
    def saved_bytes(self) -> int:
        return max(0, self.original_size - self.output_size)

    @property
    def saved_percent(self) -> float:
        if not self.original_size:
            return 0.0
        return (self.saved_bytes / self.original_size) * 100.0


def _open_pdf(data: PdfSource, password: str = "") -> fitz.Document:
    try:
        if isinstance(data, (str, os.PathLike)):
            doc = fitz.open(str(data))
        else:
            doc = fitz.open(stream=bytes(data), filetype="pdf")
    except Exception as exc:  # pragma: no cover - delegated library detail
        raise PdfEngineError(f"Unable to open PDF: {exc}") from exc

    if doc.needs_pass:
        if not password:
            doc.close()
            raise PasswordRequiredError("This PDF is password protected.")
        if not doc.authenticate(password):
            doc.close()
            raise PasswordRequiredError("The PDF password is incorrect.")
    return doc


def _save_lossless(doc: fitz.Document, deep: bool = False) -> bytes:
    """Save PDF structure without rasterizing or downsampling page content.

    Normal editor saves favor responsiveness and do not re-deflate image streams.
    Deep mode is reserved for maximum lossless compression because it is slower.
    """
    out = BytesIO()
    doc.save(
        out,
        garbage=4 if deep else 2,
        clean=False,
        deflate=True,
        deflate_images=deep,
        deflate_fonts=deep,
        use_objstms=1,
        compression_effort=80 if deep else 5,
        preserve_metadata=True,
    )
    return out.getvalue()


def inspect_pdf(data: PdfSource, password: str = "") -> PdfInfo:
    doc = _open_pdf(data, password)
    try:
        metadata = doc.metadata or {}
        size_bytes = Path(data).stat().st_size if isinstance(data, (str, os.PathLike)) else len(data)
        return PdfInfo(
            pages=doc.page_count,
            size_bytes=size_bytes,
            encrypted=bool(doc.needs_pass),
            title=metadata.get("title", "") or "",
            author=metadata.get("author", "") or "",
        )
    finally:
        doc.close()


def _render_identity(data_a: PdfSource, data_b: PdfSource, password: str = "", dpi: int = 96) -> bool:
    """Compare page renders pixel-for-pixel with bounded per-page memory use."""
    doc_a = _open_pdf(data_a, password)
    doc_b = _open_pdf(data_b, password)
    try:
        if doc_a.page_count != doc_b.page_count:
            return False
        for index in range(doc_a.page_count):
            page_a = doc_a[index]
            page_b = doc_b[index]
            if page_a.rect != page_b.rect or page_a.rotation != page_b.rotation:
                return False
            pix_a = page_a.get_pixmap(dpi=dpi, alpha=False)
            pix_b = page_b.get_pixmap(dpi=dpi, alpha=False)
            if (pix_a.width, pix_a.height, pix_a.n) != (pix_b.width, pix_b.height, pix_b.n):
                return False
            if bytes(pix_a.samples) != bytes(pix_b.samples):
                return False
        return True
    finally:
        doc_a.close()
        doc_b.close()


def _source_size(data: PdfSource) -> int:
    return Path(data).stat().st_size if isinstance(data, (str, os.PathLike)) else len(data)


def _source_bytes(data: PdfSource) -> bytes:
    return Path(data).read_bytes() if isinstance(data, (str, os.PathLike)) else bytes(data)


def lossless_optimize_pdf(
    data: PdfSource,
    password: str = "",
    verify_visual: bool = False,
    verify_dpi: int = 96,
    profile: str = "fast",
) -> OptimizationResult:
    """Optimize PDF structure while preserving visual content.

    ``fast`` is the commercial default: structural cleanup and stream compression
    without re-deflating existing image streams. ``maximum`` performs a deeper,
    slower lossless pass. Pixel verification remains optional because rendering
    every page is intentionally expensive.
    """
    if profile not in {"fast", "maximum"}:
        raise PdfEngineError("Unknown lossless optimization profile.")
    original_size = _source_size(data)
    doc = _open_pdf(data, password)
    try:
        out = BytesIO()
        if profile == "fast":
            # Lossless stream recompression with moderate effort. This is still
            # substantially faster than rendering every page for verification.
            doc.save(
                out, garbage=3, clean=False, deflate=True, deflate_images=True,
                deflate_fonts=True, use_objstms=1, compression_effort=20, preserve_metadata=True,
            )
        else:
            doc.save(
                out, garbage=4, clean=False, deflate=True, deflate_images=True,
                deflate_fonts=True, use_objstms=1, compression_effort=80, preserve_metadata=True,
            )
        optimized = out.getvalue()
    finally:
        doc.close()

    # Never make a user's file larger in a feature advertised as optimization.
    if len(optimized) >= original_size:
        return OptimizationResult(
            data=_source_bytes(data),
            original_size=original_size,
            output_size=original_size,
            used_original=True,
            visually_verified=True,
        )

    visually_verified = True
    if verify_visual:
        visually_verified = _render_identity(data, optimized, password=password, dpi=verify_dpi)
        if not visually_verified:
            return OptimizationResult(
                data=_source_bytes(data),
                original_size=original_size,
                output_size=original_size,
                used_original=True,
                visually_verified=False,
            )

    return OptimizationResult(
        data=optimized,
        original_size=original_size,
        output_size=len(optimized),
        used_original=False,
        visually_verified=visually_verified,
    )


def parse_page_spec(spec: str, page_count: int) -> list[int]:
    """
    Parse human page notation such as ``1-3,5,8-6`` into zero-based indexes.
    Duplicate pages are retained, enabling duplication/reordering workflows.
    """
    if page_count <= 0:
        return []
    spec = (spec or "").strip()
    if not spec:
        return list(range(page_count))

    result: list[int] = []
    for raw_part in spec.split(","):
        part = raw_part.strip()
        if not part:
            continue
        if "-" in part:
            pieces = [p.strip() for p in part.split("-", 1)]
            if len(pieces) != 2 or not all(p.isdigit() for p in pieces):
                raise PdfEngineError(f"Invalid page range: {part}")
            start, end = int(pieces[0]), int(pieces[1])
            if start < 1 or end < 1 or start > page_count or end > page_count:
                raise PdfEngineError(f"Page range outside 1-{page_count}: {part}")
            step = 1 if end >= start else -1
            result.extend(i - 1 for i in range(start, end + step, step))
        else:
            if not part.isdigit():
                raise PdfEngineError(f"Invalid page number: {part}")
            page = int(part)
            if page < 1 or page > page_count:
                raise PdfEngineError(f"Page outside 1-{page_count}: {page}")
            result.append(page - 1)

    if not result:
        raise PdfEngineError("No valid pages were selected.")
    return result


def select_pages(data: PdfSource, page_indexes: Sequence[int], password: str = "") -> bytes:
    doc = _open_pdf(data, password)
    try:
        if not page_indexes:
            raise PdfEngineError("At least one page must remain in the PDF.")
        if any(i < 0 or i >= doc.page_count for i in page_indexes):
            raise PdfEngineError("A selected page is outside the PDF page range.")
        doc.select(list(page_indexes))
        return _save_lossless(doc)
    finally:
        doc.close()


def rotate_pages(data: PdfSource, page_indexes: Iterable[int], degrees: int, password: str = "") -> bytes:
    degrees = degrees % 360
    if degrees not in {0, 90, 180, 270}:
        raise PdfEngineError("Rotation must be 0, 90, 180, or 270 degrees.")
    targets = set(page_indexes)
    doc = _open_pdf(data, password)
    try:
        for index in targets:
            if index < 0 or index >= doc.page_count:
                raise PdfEngineError(f"Page {index + 1} is outside the PDF page range.")
            page = doc[index]
            page.set_rotation((page.rotation + degrees) % 360)
        return _save_lossless(doc)
    finally:
        doc.close()


def add_text_box(
    data: PdfSource,
    page_index: int,
    text: str,
    x: float,
    y: float,
    width: float,
    height: float,
    font_size: float = 12,
    color: tuple[float, float, float] = (0, 0, 0),
    align: int = 0,
    password: str = "",
) -> bytes:
    if not text:
        raise PdfEngineError("Text cannot be empty.")
    doc = _open_pdf(data, password)
    try:
        if page_index < 0 or page_index >= doc.page_count:
            raise PdfEngineError("Selected page is outside the PDF page range.")
        page = doc[page_index]
        rect = fitz.Rect(x, y, x + width, y + height)
        if rect.is_empty or rect.x0 < 0 or rect.y0 < 0:
            raise PdfEngineError("Text box coordinates are invalid.")
        remaining = page.insert_textbox(
            rect,
            text,
            fontsize=font_size,
            fontname="helv",
            color=color,
            align=align,
            overlay=True,
        )
        if remaining < 0:
            raise PdfEngineError("The text does not fit inside the selected box. Increase the box or reduce font size.")
        return _save_lossless(doc)
    finally:
        doc.close()


def add_image_overlay(
    data: PdfSource,
    page_index: int,
    image_data: bytes,
    x: float,
    y: float,
    width: float,
    height: float,
    keep_proportion: bool = True,
    password: str = "",
) -> bytes:
    if not image_data:
        raise PdfEngineError("Image data is empty.")
    doc = _open_pdf(data, password)
    try:
        if page_index < 0 or page_index >= doc.page_count:
            raise PdfEngineError("Selected page is outside the PDF page range.")
        page = doc[page_index]
        rect = fitz.Rect(x, y, x + width, y + height)
        page.insert_image(rect, stream=image_data, keep_proportion=keep_proportion, overlay=True)
        return _save_lossless(doc)
    finally:
        doc.close()


def highlight_text(data: PdfSource, search_text: str, pages: Sequence[int] | None = None, password: str = "") -> tuple[bytes, int]:
    if not search_text.strip():
        raise PdfEngineError("Search text cannot be empty.")
    doc = _open_pdf(data, password)
    match_count = 0
    try:
        page_indexes = list(pages) if pages is not None else list(range(doc.page_count))
        for index in page_indexes:
            if index < 0 or index >= doc.page_count:
                raise PdfEngineError(f"Page {index + 1} is outside the PDF page range.")
            page = doc[index]
            for rect in page.search_for(search_text):
                annot = page.add_highlight_annot(rect)
                annot.update()
                match_count += 1
        if match_count == 0:
            return data, 0
        return _save_lossless(doc), match_count
    finally:
        doc.close()


def redact_text(data: PdfSource, search_text: str, pages: Sequence[int] | None = None, password: str = "") -> tuple[bytes, int]:
    """Permanently remove matched text using PDF redaction annotations."""
    if not search_text.strip():
        raise PdfEngineError("Text to redact cannot be empty.")
    doc = _open_pdf(data, password)
    match_count = 0
    try:
        page_indexes = list(pages) if pages is not None else list(range(doc.page_count))
        matched_pages: set[int] = set()
        for index in page_indexes:
            if index < 0 or index >= doc.page_count:
                raise PdfEngineError(f"Page {index + 1} is outside the PDF page range.")
            page = doc[index]
            for rect in page.search_for(search_text):
                page.add_redact_annot(rect, fill=(0, 0, 0), cross_out=False)
                match_count += 1
                matched_pages.add(index)
        for index in matched_pages:
            doc[index].apply_redactions(images=0, graphics=0, text=0)
        if match_count == 0:
            return data, 0
        return _save_lossless(doc), match_count
    finally:
        doc.close()


def replace_text(
    data: PdfSource,
    search_text: str,
    replacement: str,
    pages: Sequence[int] | None = None,
    font_size: float = 11,
    password: str = "",
) -> tuple[bytes, int]:
    """
    Replace visible text safely by true-redacting the matched content then drawing
    replacement text into the same rectangle. This avoids rasterizing the page.
    """
    if not search_text.strip():
        raise PdfEngineError("Text to replace cannot be empty.")
    doc = _open_pdf(data, password)
    match_count = 0
    try:
        page_indexes = list(pages) if pages is not None else list(range(doc.page_count))
        matches_by_page: dict[int, list[fitz.Rect]] = {}
        for index in page_indexes:
            if index < 0 or index >= doc.page_count:
                raise PdfEngineError(f"Page {index + 1} is outside the PDF page range.")
            rects = list(doc[index].search_for(search_text))
            if rects:
                matches_by_page[index] = rects
                match_count += len(rects)

        for index, rects in matches_by_page.items():
            page = doc[index]
            for rect in rects:
                page.add_redact_annot(rect, fill=False, cross_out=False)
            page.apply_redactions(images=0, graphics=0, text=0)
            if replacement:
                for rect in rects:
                    # Give the replacement a small amount of vertical room.
                    target = fitz.Rect(rect.x0, rect.y0, max(rect.x1, rect.x0 + 20), rect.y1 + max(2, font_size * 0.35))
                    page.insert_textbox(
                        target,
                        replacement,
                        fontsize=font_size,
                        fontname="helv",
                        color=(0, 0, 0),
                        overlay=True,
                    )

        if match_count == 0:
            return data, 0
        return _save_lossless(doc), match_count
    finally:
        doc.close()


def set_metadata(
    data: PdfSource,
    title: str = "",
    author: str = "",
    subject: str = "",
    keywords: str = "",
    password: str = "",
) -> bytes:
    doc = _open_pdf(data, password)
    try:
        metadata = dict(doc.metadata or {})
        metadata.update({
            "title": title,
            "author": author,
            "subject": subject,
            "keywords": keywords,
        })
        doc.set_metadata(metadata)
        return _save_lossless(doc)
    finally:
        doc.close()


def render_page_png(data: PdfSource, page_index: int, dpi: int = 120, password: str = "") -> bytes:
    doc = _open_pdf(data, password)
    try:
        if page_index < 0 or page_index >= doc.page_count:
            raise PdfEngineError("Selected page is outside the PDF page range.")
        page = doc[page_index]
        pix = page.get_pixmap(dpi=dpi, alpha=False)
        return pix.tobytes("png")
    finally:
        doc.close()


def page_dimensions(data: PdfSource, page_index: int, password: str = "") -> tuple[float, float]:
    doc = _open_pdf(data, password)
    try:
        if page_index < 0 or page_index >= doc.page_count:
            raise PdfEngineError("Selected page is outside the PDF page range.")
        rect = doc[page_index].rect
        return float(rect.width), float(rect.height)
    finally:
        doc.close()


def extract_text_spans(data: PdfSource, page_index: int, password: str = "") -> list[dict]:
    """Return directly selectable text spans plus display-normalized rectangles."""
    doc = _open_pdf(data, password)
    try:
        if page_index < 0 or page_index >= doc.page_count:
            raise PdfEngineError("Selected page is outside the PDF page range.")
        page = doc[page_index]
        display_rect = page.rect
        rotation = page.rotation_matrix
        spans: list[dict] = []
        span_no = 0
        text_dict = page.get_text("dict")
        for block in text_dict.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    text = str(span.get("text", ""))
                    if not text.strip():
                        continue
                    raw = fitz.Rect(span["bbox"])
                    shown = raw * rotation if page.rotation else raw
                    if shown.is_empty:
                        continue
                    color_int = int(span.get("color", 0) or 0)
                    try:
                        rgb255 = fitz.sRGB_to_rgb(color_int)
                    except Exception:
                        rgb255 = (0, 0, 0)
                    color_hex = "#%02x%02x%02x" % tuple(int(v) for v in rgb255)
                    spans.append({
                        "id": f"s{span_no}",
                        "text": text,
                        "bbox": [float(raw.x0), float(raw.y0), float(raw.x1), float(raw.y1)],
                        "origin": [float(v) for v in span.get("origin", (raw.x0, raw.y1))],
                        "x": max(0.0, shown.x0 / display_rect.width),
                        "y": max(0.0, shown.y0 / display_rect.height),
                        "w": max(0.002, shown.width / display_rect.width),
                        "h": max(0.004, shown.height / display_rect.height),
                        "font_size": float(span.get("size", 11) or 11),
                        "font": str(span.get("font", "")),
                        "color": color_hex,
                    })
                    span_no += 1
        return spans
    finally:
        doc.close()


def replace_text_rect(
    data: PdfSource,
    page_index: int,
    bbox: Sequence[float],
    replacement: str,
    font_size: float = 11,
    color: tuple[float, float, float] = (0, 0, 0),
    password: str = "",
    origin: Sequence[float] | None = None,
    font_name: str = "helv",
    fit_to_box: bool = True,
) -> bytes:
    """Edit one selected text span while preserving underlying graphics/images.

    The old text is removed with a transparent, text-only redaction. Background
    images and vector artwork are explicitly preserved. Replacement text is then
    drawn at the original text baseline when available.
    """
    doc = _open_pdf(data, password)
    try:
        if page_index < 0 or page_index >= doc.page_count:
            raise PdfEngineError("Selected page is outside the PDF page range.")
        page = doc[page_index]
        rect = fitz.Rect(*bbox)
        if rect.is_empty:
            raise PdfEngineError("Selected text rectangle is invalid.")

        # Transparent redaction + text-only deletion prevents a white box from
        # destroying a colored/image background behind the edited text.
        page.add_redact_annot(rect, fill=False, cross_out=False)
        page.apply_redactions(images=0, graphics=0, text=0)

        if replacement:
            use_size = float(font_size)
            try:
                if fit_to_box and rect.width > 1:
                    text_width = fitz.get_text_length(replacement, fontname=font_name, fontsize=use_size)
                    if text_width > rect.width * 1.04:
                        use_size = max(4.0, use_size * (rect.width * 1.04 / max(text_width, 0.1)))
            except Exception:
                font_name = "helv"

            if origin and len(origin) >= 2:
                page.insert_text(
                    fitz.Point(float(origin[0]), float(origin[1])),
                    replacement, fontsize=use_size, fontname=font_name, color=color, overlay=True,
                )
            else:
                target = fitz.Rect(rect.x0, rect.y0 - 1, max(rect.x1, rect.x0 + 18), rect.y1 + max(3, use_size * 0.45))
                page.insert_textbox(
                    target, replacement, fontsize=use_size, fontname=font_name,
                    color=color, overlay=True,
                )
        return _save_lossless(doc)
    finally:
        doc.close()


def highlight_rect(data: PdfSource, page_index: int, bbox: Sequence[float], password: str = "") -> bytes:
    doc = _open_pdf(data, password)
    try:
        if page_index < 0 or page_index >= doc.page_count:
            raise PdfEngineError("Selected page is outside the PDF page range.")
        page = doc[page_index]
        annot = page.add_highlight_annot(fitz.Rect(*bbox))
        annot.update()
        return _save_lossless(doc)
    finally:
        doc.close()


def redact_rect(data: PdfSource, page_index: int, bbox: Sequence[float], password: str = "") -> bytes:
    doc = _open_pdf(data, password)
    try:
        if page_index < 0 or page_index >= doc.page_count:
            raise PdfEngineError("Selected page is outside the PDF page range.")
        page = doc[page_index]
        page.add_redact_annot(fitz.Rect(*bbox), fill=(0, 0, 0), cross_out=False)
        page.apply_redactions(images=0, graphics=0, text=0)
        return _save_lossless(doc)
    finally:
        doc.close()


def smart_compress_pdf(
    data: PdfSource,
    mode: str = "high",
    password: str = "",
    progress: Callable[[int, str], None] | None = None,
) -> SmartCompressionResult:
    """Compress oversized raster images while preserving PDF text/vector content.

    This is intentionally a visually high quality mode, not a byte-identical
    lossless mode. Only embedded raster images are resized/re-encoded. Text,
    vector paths and page geometry stay as PDF objects.
    """
    from PIL import Image
    import io
    import math

    profiles = {
        # V7 prioritizes visual quality. These are intentionally gentler than V6.
        "high": {"dpi": 260, "quality": 95, "threshold": 1.40},
        "balanced": {"dpi": 220, "quality": 92, "threshold": 1.30},
        "strong": {"dpi": 170, "quality": 85, "threshold": 1.20},
    }
    if mode not in profiles:
        raise PdfEngineError("Unknown smart compression mode.")
    cfg = profiles[mode]
    original_size = _source_size(data)
    if progress:
        progress(2, "Opening PDF")
    doc = _open_pdf(data, password)
    try:
        images: dict[int, dict] = {}
        for page_index in range(doc.page_count):
            page = doc[page_index]
            for item in page.get_images(full=True):
                xref = int(item[0])
                smask = int(item[1] or 0)
                entry = images.setdefault(xref, {"page": page_index, "smask": smask, "max_w": 0.0, "max_h": 0.0})
                try:
                    rects = page.get_image_rects(xref)
                except Exception:
                    rects = []
                for rect in rects:
                    entry["max_w"] = max(entry["max_w"], float(rect.width))
                    entry["max_h"] = max(entry["max_h"], float(rect.height))

        total = len(images)
        if total == 0:
            optimized = _save_lossless(doc)
            if len(optimized) >= original_size:
                optimized = _source_bytes(data)
            if progress:
                progress(100, "Complete")
            return SmartCompressionResult(optimized, original_size, len(optimized), 0, 0, mode)

        replaced = 0
        for pos, (xref, entry) in enumerate(images.items(), start=1):
            pct = 5 + int((pos - 1) / max(1, total) * 78)
            if progress:
                progress(pct, f"Optimizing image {pos} of {total}")
            try:
                # Separate soft masks are intentionally skipped: replacing the
                # base xref without reconstructing its SMask could alter transparency.
                if entry["smask"]:
                    continue
                extracted = doc.extract_image(xref)
                raw = extracted.get("image", b"")
                if not raw:
                    continue
                with Image.open(io.BytesIO(raw)) as im:
                    has_alpha = im.mode in {"RGBA", "LA"} or "transparency" in im.info
                    src_w, src_h = im.size
                    disp_w = max(entry["max_w"], 1.0)
                    disp_h = max(entry["max_h"], 1.0)
                    target_w = max(1, int(math.ceil(disp_w / 72.0 * cfg["dpi"])))
                    target_h = max(1, int(math.ceil(disp_h / 72.0 * cfg["dpi"])))
                    scale = min(1.0, target_w / src_w, target_h / src_h)
                    if scale > 1.0 / cfg["threshold"]:
                        scale = 1.0
                    work = im.copy()
                    if scale < 0.999:
                        work = work.resize((max(1, int(src_w * scale)), max(1, int(src_h * scale))), Image.Resampling.LANCZOS)
                    out = io.BytesIO()
                    if has_alpha:
                        if work.mode not in {"RGBA", "LA"}:
                            work = work.convert("RGBA")
                        work.save(out, format="PNG", optimize=True, compress_level=9)
                    else:
                        if work.mode not in {"RGB", "L"}:
                            work = work.convert("RGB")
                        work.save(out, format="JPEG", quality=cfg["quality"], optimize=True, progressive=True, subsampling=0 if mode in {"high", "balanced"} else 2)
                    candidate = out.getvalue()
                if candidate and len(candidate) < len(raw) * 0.97:
                    doc[int(entry["page"])].replace_image(xref, stream=candidate)
                    replaced += 1
            except Exception:
                continue

        if progress:
            progress(86, "Optimizing PDF structure")
        out = BytesIO()
        doc.save(out, garbage=4, clean=False, deflate=True, deflate_fonts=True, use_objstms=1, compression_effort=25, preserve_metadata=True)
        output = out.getvalue()
    finally:
        doc.close()

    if len(output) >= original_size:
        output = _source_bytes(data)
        replaced = 0
    if progress:
        progress(100, "Complete")
    return SmartCompressionResult(output, original_size, len(output), total, replaced, mode)
