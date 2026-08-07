from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from typing import Iterable, Sequence

import pymupdf as fitz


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


def _open_pdf(data: bytes, password: str = "") -> fitz.Document:
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise PdfEngineError(f"Unable to open PDF: {exc}") from exc

    if doc.needs_pass:
        if not password:
            doc.close()
            raise PasswordRequiredError("This PDF is password protected.")
        if not doc.authenticate(password):
            doc.close()
            raise PasswordRequiredError("The PDF password is incorrect.")
    return doc


def _save_lossless(doc: fitz.Document) -> bytes:
    """
    Save without rasterizing pages or intentionally downsampling/re-encoding images.

    garbage=4 removes unreachable/duplicate objects; deflate* compresses eligible
    uncompressed streams; object streams reduce structural overhead. These are
    structural optimizations rather than visual-quality reductions.
    """
    out = BytesIO()
    doc.save(
        out,
        garbage=4,
        clean=False,
        deflate=True,
        deflate_images=True,
        deflate_fonts=True,
        use_objstms=1,
        compression_effort=100,
        preserve_metadata=True,
    )
    return out.getvalue()


def inspect_pdf(data: bytes, password: str = "") -> PdfInfo:
    doc = _open_pdf(data, password)
    try:
        metadata = doc.metadata or {}
        return PdfInfo(
            pages=doc.page_count,
            size_bytes=len(data),
            encrypted=bool(doc.needs_pass),
            title=metadata.get("title", "") or "",
            author=metadata.get("author", "") or "",
        )
    finally:
        doc.close()


def _render_identity(data_a: bytes, data_b: bytes, password: str = "", dpi: int = 96) -> bool:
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


def lossless_optimize_pdf(
    data: bytes,
    password: str = "",
    verify_visual: bool = True,
    verify_dpi: int = 96,
) -> OptimizationResult:
    """Optimize PDF structure while preserving page content quality."""
    doc = _open_pdf(data, password)
    try:
        optimized = _save_lossless(doc)
    finally:
        doc.close()

    if len(optimized) >= len(data):
        return OptimizationResult(
            data=data,
            original_size=len(data),
            output_size=len(data),
            used_original=True,
            visually_verified=True,
        )

    visually_verified = True
    if verify_visual:
        visually_verified = _render_identity(data, optimized, password=password, dpi=verify_dpi)
        if not visually_verified:
            return OptimizationResult(
                data=data,
                original_size=len(data),
                output_size=len(data),
                used_original=True,
                visually_verified=False,
            )

    return OptimizationResult(
        data=optimized,
        original_size=len(data),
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


def select_pages(data: bytes, page_indexes: Sequence[int], password: str = "") -> bytes:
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


def rotate_pages(data: bytes, page_indexes: Iterable[int], degrees: int, password: str = "") -> bytes:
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
    data: bytes,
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
    data: bytes,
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


def highlight_text(data: bytes, search_text: str, pages: Sequence[int] | None = None, password: str = "") -> tuple[bytes, int]:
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


def redact_text(data: bytes, search_text: str, pages: Sequence[int] | None = None, password: str = "") -> tuple[bytes, int]:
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
                page.add_redact_annot(rect, fill=(1, 1, 1))
                match_count += 1
                matched_pages.add(index)
        for index in matched_pages:
            doc[index].apply_redactions()
        if match_count == 0:
            return data, 0
        return _save_lossless(doc), match_count
    finally:
        doc.close()


def replace_text(
    data: bytes,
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
                page.add_redact_annot(rect, fill=(1, 1, 1))
            page.apply_redactions()
            if replacement:
                for rect in rects:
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
    data: bytes,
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


def render_page_png(data: bytes, page_index: int, dpi: int = 120, password: str = "") -> bytes:
    doc = _open_pdf(data, password)
    try:
        if page_index < 0 or page_index >= doc.page_count:
            raise PdfEngineError("Selected page is outside the PDF page range.")
        page = doc[page_index]
        pix = page.get_pixmap(dpi=dpi, alpha=False)
        return pix.tobytes("png")
    finally:
        doc.close()


def page_dimensions(data: bytes, page_index: int, password: str = "") -> tuple[float, float]:
    doc = _open_pdf(data, password)
    try:
        if page_index < 0 or page_index >= doc.page_count:
            raise PdfEngineError("Selected page is outside the PDF page range.")
        rect = doc[page_index].rect
        return float(rect.width), float(rect.height)
    finally:
        doc.close()
