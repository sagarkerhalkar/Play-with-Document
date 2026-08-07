from __future__ import annotations

import hashlib
import io
import re
import subprocess
import sys
import tempfile
import uuid
import zipfile
from pathlib import Path

import pymupdf as fitz
import streamlit as st
from PIL import Image
from pypdf import PdfWriter

from app_services import (
    ToolUnavailableError,
    convert_office_to_pdf,
    format_bytes,
    ghostscript_balanced_compress,
    stream_to_path,
)
from pdf_engine import (
    PasswordRequiredError,
    PdfEngineError,
    add_image_overlay,
    add_text_box,
    highlight_text,
    inspect_pdf,
    lossless_optimize_pdf,
    page_dimensions,
    parse_page_spec,
    redact_text,
    render_page_png,
    replace_text,
    rotate_pages,
    select_pages,
    set_metadata,
)

APP_NAME = "Next Topper Studio"
APP_VERSION = "2.0 Commercial"

st.set_page_config(
    page_title=f"{APP_NAME} - Document & Media Tools",
    page_icon="📄",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
      .stApp { background: #f8fafc; }
      .block-container { padding-top: 1.4rem; padding-bottom: 3rem; max-width: 1500px; }
      [data-testid="stSidebar"] { background: #0f172a; }
      [data-testid="stSidebar"] * { color: #e2e8f0; }
      [data-testid="stMetric"] {
        background: white; border: 1px solid #e2e8f0; border-radius: 14px; padding: 12px 16px;
      }
      .hero {
        border-radius: 18px; padding: 22px 26px; margin-bottom: 18px;
        background: linear-gradient(135deg,#0f172a,#1e3a8a 62%,#2563eb);
        color: white; box-shadow: 0 8px 30px rgba(15,23,42,.16);
      }
      .hero h1 { margin:0; font-size: 2rem; }
      .hero p { margin:.35rem 0 0 0; color:#dbeafe; }
      .quality-badge {
        display:inline-block; padding:5px 10px; border-radius:999px; background:#dcfce7;
        color:#166534; font-weight:700; font-size:.82rem; margin: 2px 6px 8px 0;
      }
      .info-card {
        background:#fff; border:1px solid #e2e8f0; border-radius:14px; padding:14px 16px;
        margin:.25rem 0 1rem 0;
      }
      div.stButton > button, div.stDownloadButton > button { border-radius: 10px; font-weight: 650; }
    </style>
    """,
    unsafe_allow_html=True,
)

if "user_token" not in st.session_state:
    st.session_state.user_token = uuid.uuid4().hex[:12]


def _safe_name(name: str, default: str) -> str:
    name = Path(name or default).name
    return re.sub(r"[^A-Za-z0-9._ -]+", "_", name)[:120] or default


def _hex_to_rgb(value: str) -> tuple[float, float, float]:
    value = value.lstrip("#")
    if len(value) != 6:
        return (0, 0, 0)
    return tuple(int(value[i : i + 2], 16) / 255 for i in (0, 2, 4))


def _store_flash(message: str, kind: str = "success") -> None:
    st.session_state.editor_flash = (kind, message)


def _show_flash() -> None:
    item = st.session_state.pop("editor_flash", None)
    if not item:
        return
    kind, message = item
    getattr(st, kind, st.info)(message)


def _push_editor_history() -> None:
    current = st.session_state.get("editor_pdf")
    if current is None:
        return
    history = st.session_state.setdefault("editor_history", [])
    history.append(current)
    if len(history) > 5:
        del history[:-5]


def _apply_editor_bytes(new_data: bytes, message: str) -> None:
    _push_editor_history()
    st.session_state.editor_pdf = new_data
    _store_flash(message)
    st.rerun()


def _init_editor(uploaded_file, password: str) -> None:
    source = uploaded_file.getvalue()
    digest = hashlib.sha256(source).hexdigest()
    if digest != st.session_state.get("editor_source_hash"):
        inspect_pdf(source, password)
        st.session_state.editor_source_hash = digest
        st.session_state.editor_source = source
        st.session_state.editor_pdf = source
        st.session_state.editor_history = []
        st.session_state.editor_password = password
        st.session_state.editor_filename = _safe_name(uploaded_file.name, "document.pdf")


st.markdown(
    f"""
    <div class="hero">
      <h1>📄 {APP_NAME}</h1>
      <p>{APP_VERSION} · PDF editing, conversion, optimization and media utilities for local/VLAN use.</p>
    </div>
    """,
    unsafe_allow_html=True,
)
st.markdown(
    '<span class="quality-badge">PDF edits preserve original vectors & images</span>'
    '<span class="quality-badge">Lossless optimizer is the default</span>'
    '<span class="quality-badge">Per-session isolated workspace</span>',
    unsafe_allow_html=True,
)

TOOLS = [
    "PDF Editor",
    "PDF Compressor",
    "Word / Office to PDF",
    "PDF to Word",
    "Text to PDF",
    "Split PDF",
    "PDF to Images",
    "Merge PDFs",
    "Images to PDF",
    "Image Converter",
    "Video Compressor",
]

with st.sidebar:
    st.markdown("### Next Topper Studio")
    st.caption(f"Session {st.session_state.user_token}")
    tool = st.radio("Tools", TOOLS, index=0)
    st.divider()
    st.caption("Quality policy")
    st.write("PDF Editor never rasterizes whole pages. Lossy compression is always labeled explicitly.")

st.subheader(tool)

if tool == "PDF Editor":
    st.markdown(
        '<div class="info-card"><b>Commercial editor:</b> reorder/delete/duplicate pages, rotate pages, add text, add signatures/images, highlight, true-redact, replace visible text, and edit metadata. Existing page artwork is not rasterized.</div>',
        unsafe_allow_html=True,
    )
    uploaded = st.file_uploader("Open PDF", type=["pdf"], key="editor_upload")
    password = st.text_input("PDF password (only if protected)", type="password", key="editor_password_input")

    if uploaded:
        try:
            _init_editor(uploaded, password)
            _show_flash()
            current = st.session_state.editor_pdf
            info = inspect_pdf(current, st.session_state.get("editor_password", ""))

            m1, m2, m3 = st.columns(3)
            m1.metric("Pages", info.pages)
            m2.metric("Current size", format_bytes(len(current)))
            m3.metric("Undo steps", len(st.session_state.get("editor_history", [])))

            action1, action2, action3 = st.columns([1, 1, 2])
            if action1.button("↶ Undo", disabled=not st.session_state.get("editor_history"), use_container_width=True):
                history = st.session_state.editor_history
                st.session_state.editor_pdf = history.pop()
                _store_flash("Last edit undone.", "info")
                st.rerun()
            if action2.button("Reset original", use_container_width=True):
                st.session_state.editor_pdf = st.session_state.editor_source
                st.session_state.editor_history = []
                _store_flash("Editor reset to the uploaded original.", "info")
                st.rerun()
            output_name = f"{Path(st.session_state.editor_filename).stem}_edited.pdf"
            action3.download_button(
                "⬇ Download edited PDF",
                data=current,
                file_name=output_name,
                mime="application/pdf",
                use_container_width=True,
            )

            preview_col, edit_col = st.columns([0.42, 0.58], gap="large")
            with preview_col:
                st.markdown("#### Live preview")
                preview_page = st.number_input("Preview page", 1, max(1, info.pages), 1, step=1)
                preview_png = render_page_png(current, int(preview_page) - 1, dpi=130, password=st.session_state.get("editor_password", ""))
                st.image(preview_png, use_container_width=True)
                width_pt, height_pt = page_dimensions(current, int(preview_page) - 1, password=st.session_state.get("editor_password", ""))
                st.caption(f"Page size: {width_pt:.0f} × {height_pt:.0f} PDF points. Placement controls use percentages.")

            with edit_col:
                page_tab, text_tab, search_tab, image_tab, meta_tab = st.tabs(
                    ["Pages", "Add text", "Find / replace / redact", "Image / signature", "Metadata"]
                )

                with page_tab:
                    st.markdown("##### Reorder, delete or duplicate pages")
                    st.caption("Examples: `1-5` keeps pages 1 to 5; `3,1,2` reorders; `1,1,2-4` duplicates page 1.")
                    order_spec = st.text_input("Page order", value=f"1-{info.pages}", key="editor_order")
                    if st.button("Apply page order", key="apply_page_order"):
                        indexes = parse_page_spec(order_spec, info.pages)
                        new_data = select_pages(current, indexes, password=st.session_state.get("editor_password", ""))
                        _apply_editor_bytes(new_data, "Page order updated without rasterizing page content.")

                    st.divider()
                    st.markdown("##### Rotate pages")
                    r1, r2 = st.columns(2)
                    rotate_spec = r1.text_input("Pages to rotate", value="1", key="rotate_spec")
                    degrees = r2.selectbox("Rotate by", [90, 180, 270], key="rotate_deg")
                    if st.button("Rotate selected pages", key="rotate_pages_btn"):
                        indexes = parse_page_spec(rotate_spec, info.pages)
                        new_data = rotate_pages(current, indexes, int(degrees), password=st.session_state.get("editor_password", ""))
                        _apply_editor_bytes(new_data, "Selected pages rotated losslessly.")

                with text_tab:
                    st.markdown("##### Add a text box")
                    text_page = st.number_input("Page", 1, info.pages, 1, key="text_page")
                    text_value = st.text_area("Text", key="text_value", placeholder="Type the text to place on the PDF")
                    c1, c2 = st.columns(2)
                    font_size = c1.number_input("Font size", 6.0, 72.0, 12.0, 1.0)
                    text_color = c2.color_picker("Text color", "#000000")
                    p1, p2 = st.columns(2)
                    x_pct = p1.slider("Left position %", 0, 95, 8)
                    y_pct = p2.slider("Top position %", 0, 95, 8)
                    p3, p4 = st.columns(2)
                    w_pct = p3.slider("Box width %", 5, 100, 60)
                    h_pct = p4.slider("Box height %", 3, 100, 12)
                    alignment = st.selectbox("Alignment", ["Left", "Center", "Right"])
                    if st.button("Add text to PDF", key="add_text_btn"):
                        pw, ph = page_dimensions(current, int(text_page) - 1, password=st.session_state.get("editor_password", ""))
                        new_data = add_text_box(
                            current,
                            int(text_page) - 1,
                            text_value,
                            x=pw * x_pct / 100,
                            y=ph * y_pct / 100,
                            width=pw * w_pct / 100,
                            height=ph * h_pct / 100,
                            font_size=float(font_size),
                            color=_hex_to_rgb(text_color),
                            align={"Left": 0, "Center": 1, "Right": 2}[alignment],
                            password=st.session_state.get("editor_password", ""),
                        )
                        _apply_editor_bytes(new_data, "Text added. Original PDF graphics and images were kept in their native form.")

                with search_tab:
                    st.markdown("##### Search-based editing")
                    operation = st.selectbox("Action", ["Highlight", "Replace text", "Permanent redaction"])
                    search_text = st.text_input("Find this exact text", key="search_text")
                    all_pages = st.checkbox("All pages", value=True)
                    search_pages = "1"
                    if not all_pages:
                        search_pages = st.text_input("Pages", value="1", key="search_pages")
                    replacement = ""
                    replacement_size = 11.0
                    if operation == "Replace text":
                        replacement = st.text_input("Replacement text", key="replacement_text")
                        replacement_size = st.number_input("Replacement font size", 6.0, 48.0, 11.0, 1.0)
                    if operation == "Permanent redaction":
                        st.warning("Redaction permanently removes matched underlying PDF content. Undo is available in this editor session.")

                    if st.button("Apply search edit", key="search_edit_btn"):
                        pages = None if all_pages else parse_page_spec(search_pages, info.pages)
                        if operation == "Highlight":
                            new_data, count = highlight_text(current, search_text, pages=pages, password=st.session_state.get("editor_password", ""))
                        elif operation == "Replace text":
                            new_data, count = replace_text(
                                current,
                                search_text,
                                replacement,
                                pages=pages,
                                font_size=float(replacement_size),
                                password=st.session_state.get("editor_password", ""),
                            )
                        else:
                            new_data, count = redact_text(current, search_text, pages=pages, password=st.session_state.get("editor_password", ""))
                        if count == 0:
                            st.warning("No matching text was found. Scanned/image-only PDFs need OCR before text search can work.")
                        else:
                            _apply_editor_bytes(new_data, f"Applied {operation.lower()} to {count} match(es).")

                with image_tab:
                    st.markdown("##### Add logo, stamp, photo or signature")
                    image_file = st.file_uploader("Image", type=["png", "jpg", "jpeg", "webp"], key="editor_overlay_image")
                    image_page = st.number_input("Page", 1, info.pages, 1, key="image_page")
                    i1, i2 = st.columns(2)
                    ix = i1.slider("Left position %", 0, 95, 70, key="img_x")
                    iy = i2.slider("Top position %", 0, 95, 80, key="img_y")
                    i3, i4 = st.columns(2)
                    iw = i3.slider("Width %", 3, 100, 20, key="img_w")
                    ih = i4.slider("Height %", 3, 100, 15, key="img_h")
                    keep_ratio = st.checkbox("Keep image proportions", value=True)
                    if st.button("Add image", key="add_image_btn", disabled=image_file is None):
                        pw, ph = page_dimensions(current, int(image_page) - 1, password=st.session_state.get("editor_password", ""))
                        new_data = add_image_overlay(
                            current,
                            int(image_page) - 1,
                            image_file.getvalue(),
                            x=pw * ix / 100,
                            y=ph * iy / 100,
                            width=pw * iw / 100,
                            height=ph * ih / 100,
                            keep_proportion=keep_ratio,
                            password=st.session_state.get("editor_password", ""),
                        )
                        _apply_editor_bytes(new_data, "Image/signature added without rasterizing the PDF page.")

                with meta_tab:
                    st.markdown("##### Document properties")
                    title = st.text_input("Title", value=info.title)
                    author = st.text_input("Author", value=info.author)
                    subject = st.text_input("Subject")
                    keywords = st.text_input("Keywords")
                    if st.button("Save metadata", key="save_meta"):
                        new_data = set_metadata(
                            current,
                            title=title,
                            author=author,
                            subject=subject,
                            keywords=keywords,
                            password=st.session_state.get("editor_password", ""),
                        )
                        _apply_editor_bytes(new_data, "PDF metadata updated.")

        except PasswordRequiredError as exc:
            st.error(str(exc))
        except PdfEngineError as exc:
            st.error(str(exc))
        except Exception as exc:
            st.exception(exc)

elif tool == "PDF Compressor":
    st.markdown(
        '<div class="info-card"><b>Default mode is quality-preserving:</b> it removes duplicate/unreachable objects and compresses eligible PDF streams. It does not render pages to images or downsample existing artwork.</div>',
        unsafe_allow_html=True,
    )
    uploaded = st.file_uploader("Upload PDF", type=["pdf"], key="compress_pdf")
    password = st.text_input("PDF password (if protected)", type="password", key="compress_password")
    mode = st.radio(
        "Compression mode",
        ["Lossless structural optimization (recommended)", "Smaller file - Ghostscript prepress (may alter encoding)"],
    )
    if uploaded:
        source = uploaded.getvalue()
        c1, c2 = st.columns(2)
        c1.metric("Original size", format_bytes(len(source)))
        if st.button("Optimize PDF", type="primary"):
            try:
                if mode.startswith("Lossless"):
                    result = lossless_optimize_pdf(source, password=password)
                    c2.metric("Output size", format_bytes(result.output_size))
                    if result.used_original:
                        st.info("The PDF was already efficiently encoded. The original file is returned rather than making it larger.")
                    else:
                        st.success(f"Saved {format_bytes(result.saved_bytes)} ({result.saved_percent:.1f}%) with no intentional visual-quality reduction.")
                    st.download_button("Download optimized PDF", result.data, file_name=f"{Path(uploaded.name).stem}_lossless_optimized.pdf", mime="application/pdf")
                else:
                    st.warning("This mode can recompress/rewrite internal PDF content. Use it only when a smaller file matters more than strict lossless quality policy.")
                    with tempfile.TemporaryDirectory(prefix="nexttopper_gs_") as tmp:
                        in_path = Path(tmp) / "input.pdf"
                        out_path = Path(tmp) / "compressed.pdf"
                        in_path.write_bytes(source)
                        ghostscript_balanced_compress(in_path, out_path)
                        output = out_path.read_bytes()
                    c2.metric("Output size", format_bytes(len(output)))
                    st.download_button("Download compressed PDF", output, file_name=f"{Path(uploaded.name).stem}_compressed.pdf", mime="application/pdf")
            except Exception as exc:
                st.error(str(exc))

elif tool == "Word / Office to PDF":
    st.write("Convert DOCX, DOC, PPTX, PPT, XLSX, XLS, ODT, ODS and ODP through LibreOffice headless mode.")
    uploaded = st.file_uploader("Upload Office document", type=["docx", "doc", "pptx", "ppt", "xlsx", "xls", "odt", "ods", "odp"], key="office_upload")
    if uploaded and st.button("Convert to PDF", type="primary"):
        try:
            with tempfile.TemporaryDirectory(prefix="nexttopper_office_") as tmp:
                in_path = Path(tmp) / _safe_name(uploaded.name, "input.docx")
                stream_to_path(uploaded, in_path)
                output = convert_office_to_pdf(in_path, tmp)
                data = output.read_bytes()
            st.success("Conversion complete.")
            st.download_button("Download PDF", data, file_name=f"{Path(uploaded.name).stem}.pdf", mime="application/pdf")
        except ToolUnavailableError as exc:
            st.error(str(exc))
        except Exception as exc:
            st.error(str(exc))

elif tool == "PDF to Word":
    st.write("Convert PDF into editable DOCX using pdf2docx. Complex PDFs may need manual cleanup after conversion.")
    uploaded = st.file_uploader("Upload PDF", type=["pdf"], key="pdf_to_word")
    if uploaded and st.button("Convert to Word", type="primary"):
        try:
            with tempfile.TemporaryDirectory(prefix="nexttopper_pdf2docx_") as tmp:
                in_path = Path(tmp) / "input.pdf"
                out_path = Path(tmp) / "output.docx"
                stream_to_path(uploaded, in_path)
                script = "from pdf2docx import Converter; c=Converter(r'%s'); c.convert(r'%s'); c.close()" % (in_path, out_path)
                result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=900)
                if result.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
                    raise RuntimeError((result.stderr or result.stdout or "PDF to Word conversion failed").strip())
                data = out_path.read_bytes()
            st.success("Word document created.")
            st.download_button("Download DOCX", data, file_name=f"{Path(uploaded.name).stem}.docx", mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        except Exception as exc:
            st.error(str(exc))

elif tool == "Text to PDF":
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    typed = st.text_area("Text", height=280, placeholder="Paste or type text here...")
    if st.button("Create PDF", type="primary", disabled=not typed.strip()):
        packet = io.BytesIO()
        doc = SimpleDocTemplate(packet, pagesize=A4, rightMargin=48, leftMargin=48, topMargin=48, bottomMargin=48)
        styles = getSampleStyleSheet()
        story = []
        for paragraph in typed.split("\n"):
            if paragraph.strip():
                escaped = paragraph.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                story.append(Paragraph(escaped, styles["BodyText"]))
            else:
                story.append(Spacer(1, 8))
        doc.build(story)
        st.download_button("Download PDF", packet.getvalue(), file_name="NextTopper_Text.pdf", mime="application/pdf")

elif tool == "Split PDF":
    uploaded = st.file_uploader("Upload PDF", type=["pdf"], key="split_pdf")
    if uploaded:
        source = uploaded.getvalue()
        try:
            info = inspect_pdf(source)
            st.metric("Pages", info.pages)
            spec = st.text_input("Pages to extract", value="1", help="Supports mixed ranges: 1-3,5,8-6")
            if st.button("Create split PDF", type="primary"):
                indexes = parse_page_spec(spec, info.pages)
                output = select_pages(source, indexes)
                st.download_button("Download split PDF", output, file_name=f"{Path(uploaded.name).stem}_pages.pdf", mime="application/pdf")
        except Exception as exc:
            st.error(str(exc))

elif tool == "PDF to Images":
    uploaded = st.file_uploader("Upload PDF", type=["pdf"], key="pdf_images")
    dpi = st.select_slider("Export resolution (DPI)", options=[150, 200, 300, 450, 600], value=300)
    if uploaded and st.button("Export pages as PNG", type="primary"):
        try:
            source = uploaded.getvalue()
            info = inspect_pdf(source)
            zip_buffer = io.BytesIO()
            with zipfile.ZipFile(zip_buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for page_index in range(info.pages):
                    png = render_page_png(source, page_index, dpi=int(dpi))
                    archive.writestr(f"page_{page_index + 1:04d}.png", png)
            st.success(f"Exported {info.pages} page(s) at {dpi} DPI.")
            st.download_button("Download PNG ZIP", zip_buffer.getvalue(), file_name=f"{Path(uploaded.name).stem}_images.zip", mime="application/zip")
        except Exception as exc:
            st.error(str(exc))

elif tool == "Merge PDFs":
    uploads = st.file_uploader("Upload PDFs in merge order", type=["pdf"], accept_multiple_files=True, key="merge_pdfs")
    if uploads and st.button("Merge PDFs", type="primary"):
        try:
            writer = PdfWriter()
            for upload in uploads:
                writer.append(io.BytesIO(upload.getvalue()))
            out = io.BytesIO()
            writer.write(out)
            writer.close()
            st.success(f"Merged {len(uploads)} files.")
            st.download_button("Download merged PDF", out.getvalue(), file_name="NextTopper_Merged.pdf", mime="application/pdf")
        except Exception as exc:
            st.error(str(exc))

elif tool == "Images to PDF":
    uploads = st.file_uploader("Upload images in page order", type=["jpg", "jpeg", "png", "webp"], accept_multiple_files=True, key="images_pdf")
    if uploads and st.button("Create PDF", type="primary"):
        try:
            doc = fitz.open()
            for upload in uploads:
                image_bytes = upload.getvalue()
                with Image.open(io.BytesIO(image_bytes)) as img:
                    px_w, px_h = img.size
                    dpi_value = img.info.get("dpi", (96, 96))
                    dpi_x = float(dpi_value[0] or 96)
                    dpi_y = float(dpi_value[1] or 96)
                page_w = px_w * 72 / dpi_x
                page_h = px_h * 72 / dpi_y
                page = doc.new_page(width=page_w, height=page_h)
                page.insert_image(page.rect, stream=image_bytes, keep_proportion=True)
            out = io.BytesIO()
            doc.save(out, garbage=4, deflate=True, use_objstms=1)
            doc.close()
            st.download_button("Download PDF", out.getvalue(), file_name="NextTopper_Images.pdf", mime="application/pdf")
        except Exception as exc:
            st.error(str(exc))

elif tool == "Image Converter":
    uploaded = st.file_uploader("Upload image", type=["jpg", "jpeg", "png", "webp", "bmp", "jfif"], key="image_converter")
    target = st.selectbox("Output format", ["PNG", "JPEG", "WEBP", "BMP"])
    webp_lossless = st.checkbox("Lossless WEBP", value=True, disabled=target != "WEBP")
    if uploaded:
        st.image(uploaded, width=300)
        if st.button("Convert image", type="primary"):
            try:
                img = Image.open(uploaded)
                output = io.BytesIO()
                save_args = {}
                if target == "JPEG":
                    if img.mode not in ("RGB", "L"):
                        bg = Image.new("RGB", img.size, "white")
                        if img.mode == "RGBA":
                            bg.paste(img, mask=img.getchannel("A"))
                        else:
                            bg.paste(img.convert("RGB"))
                        img = bg
                    save_args.update(quality=100, subsampling=0, optimize=True)
                elif target == "WEBP":
                    save_args.update(lossless=webp_lossless, quality=100, method=6)
                img.save(output, format=target, **save_args)
                extension = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp", "BMP": "bmp"}[target]
                st.download_button("Download converted image", output.getvalue(), file_name=f"{Path(uploaded.name).stem}.{extension}")
            except Exception as exc:
                st.error(str(exc))

elif tool == "Video Compressor":
    st.write("High-fidelity H.265 compression. Resolution is preserved; no artificial file-size cutoff is used.")
    uploaded = st.file_uploader("Upload video", type=["mp4", "mov", "avi", "mkv"], key="video_compressor")
    profile = st.selectbox(
        "Quality profile",
        ["Visually transparent (CRF 18)", "High quality (CRF 20)", "Balanced (CRF 23)", "Smaller (CRF 28)"],
        index=1,
    )
    if uploaded:
        st.metric("Input size", format_bytes(uploaded.size))
        if st.button("Compress video", type="primary"):
            try:
                import imageio_ffmpeg

                crf = re.search(r"CRF (\d+)", profile).group(1)
                ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
                suffix = Path(uploaded.name).suffix.lower() or ".mp4"
                with tempfile.TemporaryDirectory(prefix="nexttopper_video_") as tmp:
                    in_path = Path(tmp) / f"input{suffix}"
                    out_path = Path(tmp) / "output.mp4"
                    stream_to_path(uploaded, in_path)
                    cmd = [
                        ffmpeg, "-y", "-i", str(in_path),
                        "-map", "0:v:0", "-map", "0:a?",
                        "-c:v", "libx265", "-crf", crf, "-preset", "medium", "-tag:v", "hvc1",
                        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out_path),
                    ]
                    result = subprocess.run(cmd, capture_output=True, text=True, errors="ignore", timeout=7200)
                    if result.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
                        raise RuntimeError((result.stderr or "FFmpeg compression failed")[-4000:])
                    output = out_path.read_bytes()
                st.metric("Output size", format_bytes(len(output)))
                if len(output) >= uploaded.size:
                    st.info("The source was already highly compressed; this encode did not reduce size. For strict quality preservation, keep the original.")
                st.download_button("Download compressed video", output, file_name=f"{Path(uploaded.name).stem}_H265.mp4", mime="video/mp4")
            except Exception as exc:
                st.error(str(exc))

st.divider()
st.caption("Next Topper Studio 2.0 · Local/VLAN processing · Files are processed in this server session and are not sent to an external cloud service by this application.")
