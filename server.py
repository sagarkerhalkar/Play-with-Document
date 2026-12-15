from __future__ import annotations

import collections
import contextvars
import io
import json
import secrets
import csv
import difflib
import html as html_lib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

import pymupdf as fitz
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from PIL import Image, ImageOps
from pypdf import PdfReader, PdfWriter

from app_services import (
    ToolUnavailableError,
    compress_video_with_progress,
    convert_office_to_pdf,
    convert_pdf_to_docx,
    format_bytes,
)
import accounts
import activity
import web
from urllib.parse import unquote
from site_config import settings
from pdf_engine import (
    PdfEngineError,
    add_image_overlay,
    add_text_box,
    extract_text_spans,
    highlight_rect,
    inspect_pdf,
    lossless_optimize_pdf,
    page_dimensions,
    parse_page_spec,
    redact_rect,
    redact_text,
    render_page_png,
    replace_text_rect,
    rotate_pages,
    select_pages,
    smart_compress_pdf,
)

APP_NAME = "Sashova"
APP_VERSION = "9.0"
PORT = settings.port
ROOT = Path(__file__).resolve().parent
DATA_ROOT = Path(tempfile.gettempdir()) / "sashova"
SESSIONS_ROOT = DATA_ROOT / "sessions"
JOBS_ROOT = DATA_ROOT / "jobs"
for p in (SESSIONS_ROOT, JOBS_ROOT):
    p.mkdir(parents=True, exist_ok=True)

_docs = {} if not settings.public_mode else {"docs_url": None, "redoc_url": None, "openapi_url": None}
app = FastAPI(title=APP_NAME, version=APP_VERSION, **_docs)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

@app.middleware("http")
async def commercial_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("Cache-Control", "no-store" if request.url.path.startswith("/api/") else "private")
    return response

_sessions: dict[str, dict[str, Any]] = {}
_jobs: dict[str, dict[str, Any]] = {}

# ------------------------------ PUBLIC SITE GUARD ------------------------------
VID_COOKIE = "sv_vid"
NAME_COOKIE = "sv_name"
SESSION_COOKIE = "sv_session"
_VID_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
_request_ctx: contextvars.ContextVar[dict] = contextvars.ContextVar("sv_request_ctx", default={})
_rate: dict[str, collections.deque] = {}
_rate_lock = threading.Lock()
JOB_CREATE_PREFIXES = ("/api/tools/", "/api/compress/")
_OWNED_RE = re.compile(r"^/api/(jobs|editor)/([A-Za-z0-9]{8,64})(?:/|$)")


def current_ctx() -> dict:
    ctx = _request_ctx.get()
    if not ctx:
        return {"vid": "", "user": None, "plan": settings.free_plan, "ip": ""}
    return ctx


def client_ip(request: Request) -> str:
    if settings.trust_proxy_headers:
        for h in ("cf-connecting-ip", "x-real-ip"):
            v = request.headers.get(h)
            if v:
                return v.strip()[:64]
        xff = request.headers.get("x-forwarded-for")
        if xff:
            return xff.split(",")[0].strip()[:64]
    return request.client.host if request.client else "unknown"


def _api_error(status: int, detail: str) -> JSONResponse:
    return JSONResponse({"detail": detail}, status_code=status, headers={"Cache-Control": "no-store"})


def _rate_check(key: str, limit: int, window: float = 3600.0) -> bool:
    now = time.time()
    with _rate_lock:
        q = _rate.setdefault(key, collections.deque())
        while q and q[0] < now - window:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        if len(_rate) > 50000:  # keep memory bounded
            for k in list(_rate)[:10000]:
                if not _rate[k]:
                    _rate.pop(k, None)
        return True


def _is_job_create(path: str, method: str) -> bool:
    return method == "POST" and (path.startswith(JOB_CREATE_PREFIXES) or path == "/api/editor/open")


def _same_origin(request: Request) -> bool:
    origin = request.headers.get("origin")
    if not origin:
        return True
    host = request.headers.get("host", "")
    return re.sub(r"^https?://", "", origin).rstrip("/").lower() == host.lower()


@app.middleware("http")
async def site_guard(request: Request, call_next):
    path = request.url.path
    if path.startswith("/static/"):
        return await call_next(request)
    vid = request.cookies.get(VID_COOKIE, "")
    new_vid = None
    if not _VID_RE.match(vid):
        vid = new_vid = secrets.token_urlsafe(18)
    user = accounts.user_from_session(request.cookies.get(SESSION_COOKIE))
    plan = accounts.plan_for(user)
    ip = client_ip(request)
    person = re.sub(r"[\x00-\x1f<>\"]", "", unquote(request.cookies.get(NAME_COOKIE, ""))).strip()[:40]
    tool_slug = request.headers.get("x-sashova-tool", "")[:60]
    ctx = {"vid": vid, "user": user, "plan": plan, "ip": ip, "uploads": 0, "jobs": [],
           "video": path == "/api/compress/video", "person": person,
           "browser": activity.short_browser(request.headers.get("user-agent", "")),
           "tool": web.tool_name(tool_slug)}
    token = _request_ctx.set(ctx)
    try:
        m = _OWNED_RE.match(path)
        if m and m.group(2) != "open":
            store = _jobs if m.group(1) == "jobs" else _sessions
            with _lock:
                item = store.get(m.group(2))
                owner = item.get("owner") if item else None
                if item is not None:
                    item["touched"] = time.time()
            if owner and owner != vid:
                return _api_error(404, "Not found. Files are only available in the browser that uploaded them.")
        if settings.inhouse_mode and (path.startswith("/api/auth/") or path.startswith("/api/billing/")):
            return _api_error(404, "Accounts are turned off on this site.")
        if request.method == "POST" and (path.startswith("/api/auth/") or (path.startswith("/api/billing/") and path != "/api/billing/webhook")):
            if not _same_origin(request):
                return _api_error(403, "Cross-site request blocked.")
            if settings.public_mode and not _rate_check(f"auth:{ip}", 20, 600):
                return _api_error(429, "Too many attempts. Please wait a few minutes and try again.")
        if _is_job_create(path, request.method):
            per_file = plan.max_video_mb if ctx["video"] else plan.max_file_mb
            cap = per_file * 1024 * 1024 * max(1, plan.max_files_per_job) + 2 * 1024 * 1024
            if settings.max_request_mb:
                cap = min(cap, settings.max_request_mb * 1024 * 1024)
            try:
                length = int(request.headers.get("content-length") or 0)
            except ValueError:
                length = 0
            if length > cap:
                return _api_error(413, f"Upload is too large for your plan (max {per_file} MB per file). Premium raises the limit.")
            if settings.public_mode:
                key = f"user:{user.id}" if user else f"ip:{ip}"
                if not _rate_check(f"jobs:{key}", plan.jobs_per_hour):
                    return _api_error(429, f"You have reached {plan.jobs_per_hour} tasks this hour. Please try again later" + ("." if user and user.is_premium else ", or go Premium for higher limits."))
                with _lock:
                    active = sum(1 for j in _jobs.values() if j.get("owner") == vid and j.get("state") in {"queued", "running"})
                if active >= plan.concurrent_jobs:
                    return _api_error(429, f"Please wait for your current {active} task(s) to finish before starting another.")
        response = await call_next(request)
        if ctx["jobs"] and response.status_code >= 400:
            # The request failed after a job was created (e.g. upload too large): don't leave it "queued".
            for jid in ctx["jobs"]:
                set_job(jid, state="error", stage="Failed", error="Upload rejected")
    finally:
        _request_ctx.reset(token)
    if new_vid:
        response.set_cookie(VID_COOKIE, new_vid, max_age=365 * 86400, httponly=True, samesite="lax", secure=settings.secure_cookies)
    return response
_lock = threading.RLock()
_executor = ThreadPoolExecutor(max_workers=max(2, min(4, (os.cpu_count() or 4) // 2 or 2)))


def _cleanup_stale(root: Path, older_than_hours: int = 18) -> None:
    cutoff = time.time() - older_than_hours * 3600
    for p in root.iterdir():
        try:
            if p.is_dir() and p.stat().st_mtime < cutoff:
                shutil.rmtree(p, ignore_errors=True)
        except Exception:
            pass


_cleanup_stale(SESSIONS_ROOT)
_cleanup_stale(JOBS_ROOT)


def safe_name(name: str, default: str) -> str:
    name = Path(name or default).name
    return re.sub(r"[^A-Za-z0-9._ -]+", "_", name)[:140] or default


def rgb_from_hex(value: str) -> tuple[float, float, float]:
    value = (value or "#000000").lstrip("#")
    try:
        return tuple(int(value[i:i+2], 16) / 255 for i in (0, 2, 4))
    except Exception:
        return (0, 0, 0)


def font_alias(source: str | None) -> str:
    name = (source or "").lower()
    bold = any(x in name for x in ("bold", "black", "semibold"))
    italic = any(x in name for x in ("italic", "oblique"))
    if "times" in name or "serif" in name:
        return "tibi" if bold and italic else "tibo" if bold else "tiit" if italic else "tiro"
    if "cour" in name or "mono" in name or "consol" in name:
        return "cobi" if bold and italic else "cobo" if bold else "coit" if italic else "cour"
    return "hebi" if bold and italic else "hebo" if bold else "heit" if italic else "helv"

def _open_pdf_doc(path: Path, password: str = "") -> fitz.Document:
    """Open a PDF and authenticate when required."""
    doc = fitz.open(str(path))
    if doc.needs_pass:
        if not password:
            doc.close()
            raise RuntimeError("This PDF is password protected. Enter the current PDF password.")
        if not doc.authenticate(password):
            doc.close()
            raise RuntimeError("The PDF password is incorrect.")
    return doc


def _reader_with_password(path: Path, password: str = "") -> PdfReader:
    reader = PdfReader(str(path))
    if reader.is_encrypted:
        if not password or reader.decrypt(password) == 0:
            raise RuntimeError("This PDF is password protected or the password is incorrect.")
    return reader


def _make_plain_pdf(src: Path, dst: Path, password: str = "") -> Path:
    """Create a decrypted working copy for third-party converters."""
    doc = _open_pdf_doc(src, password)
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(dst), garbage=3, deflate=True, use_objstms=1, encryption=fitz.PDF_ENCRYPT_NONE)
    finally:
        doc.close()
    return dst


async def _save_upload(file: UploadFile, dest: Path, chunk_size: int = 8 * 1024 * 1024) -> Path:
    ctx = current_ctx()
    plan = ctx.get("plan") or settings.free_plan
    ctx["uploads"] = ctx.get("uploads", 0) + 1
    if ctx["uploads"] > plan.max_files_per_job:
        await file.close()
        raise HTTPException(413, f"Too many files. Your plan allows {plan.max_files_per_job} files per task.")
    max_mb = plan.max_video_mb if ctx.get("video") else plan.max_file_mb
    limit = max_mb * 1024 * 1024
    written = 0
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        with dest.open("wb") as out:
            while True:
                chunk = await file.read(chunk_size)
                if not chunk:
                    break
                written += len(chunk)
                if written > limit:
                    raise HTTPException(413, f"{safe_name(file.filename, 'This file')} is larger than {max_mb} MB, the limit for your plan." + ("" if plan.name == "premium" else " Premium raises the limit."))
                out.write(chunk)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    finally:
        await file.close()
    return dest


def sdir(sid: str) -> Path:
    if sid not in _sessions:
        raise HTTPException(404, "Editor session not found. Re-open the PDF.")
    return Path(_sessions[sid]["dir"])


def current_pdf(sid: str) -> Path:
    return sdir(sid) / "current.pdf"


def source_pdf(sid: str) -> Path:
    return sdir(sid) / "source.pdf"


def _cache_dir(sid: str) -> Path:
    meta = _sessions[sid]
    d = sdir(sid) / "cache" / str(meta.get("version", 1))
    d.mkdir(parents=True, exist_ok=True)
    return d


def _bump_version(sid: str) -> int:
    meta = _sessions[sid]
    meta["version"] = int(meta.get("version", 1)) + 1
    cache_root = sdir(sid) / "cache"
    try:
        versions = sorted([p for p in cache_root.iterdir() if p.is_dir()], key=lambda p: p.stat().st_mtime)
        for old in versions[:-2]:
            shutil.rmtree(old, ignore_errors=True)
    except Exception:
        pass
    return meta["version"]


def snapshot(sid: str) -> None:
    d = sdir(sid)
    hist = d / "history"
    hist.mkdir(exist_ok=True)
    p = hist / f"{time.time_ns()}.pdf"
    shutil.copy2(current_pdf(sid), p)
    h = _sessions[sid].setdefault("history", [])
    h.append(str(p))
    while len(h) > 12:
        try:
            Path(h.pop(0)).unlink(missing_ok=True)
        except Exception:
            pass


def apply_bytes(sid: str, data: bytes) -> None:
    snapshot(sid)
    tmp = sdir(sid) / "current.next.pdf"
    tmp.write_bytes(data)
    os.replace(tmp, current_pdf(sid))
    _bump_version(sid)


def editor_info(sid: str) -> dict:
    meta = _sessions[sid]
    info = inspect_pdf(current_pdf(sid), meta.get("password", ""))
    return {
        "sid": sid,
        "filename": meta["filename"],
        "pages": info.pages,
        "size": info.size_bytes,
        "size_text": format_bytes(info.size_bytes),
        "undo": len(meta.get("history", [])),
        "version": int(meta.get("version", 1)),
    }


def set_job(job_id: str, **kwargs: Any) -> None:
    record = None
    with _lock:
        if job_id in _jobs:
            j = _jobs[job_id]
            j.update(kwargs)
            j["updated_at"] = time.time()
            if j.get("state") in {"done", "error"} and not j.get("logged"):
                j["logged"] = True
                record = dict(j)
    if record:
        _log_job(record)


def _dir_size(d: Path, exclude: str | None = None) -> int:
    total = 0
    for p in d.rglob("*"):
        try:
            if p.is_file() and str(p) != exclude:
                total += p.stat().st_size
        except OSError:
            pass
    return total


def _log_job(j: dict[str, Any]) -> None:
    out = j.get("output")
    in_bytes = j.get("original_size") or _dir_size(JOBS_ROOT / j["id"], exclude=out)
    activity.log(
        job_id=j["id"], person=j.get("person", ""), device=(j.get("owner") or "")[:8], ip=j.get("ip", ""),
        browser=j.get("browser", ""), tool=j.get("tool") or j.get("kind", ""), files=[j.get("filename", "")],
        in_bytes=in_bytes, out_bytes=j.get("output_size", 0) if j.get("state") == "done" else 0,
        seconds=time.time() - j.get("created_at", time.time()), status=j.get("state", "done"),
        error=j.get("error", "") or "", ts=j.get("created_at"),
    )


def new_job(kind: str, filename: str) -> tuple[str, Path]:
    jid = uuid.uuid4().hex
    d = JOBS_ROOT / jid
    d.mkdir(parents=True, exist_ok=True)
    with _lock:
        _jobs[jid] = {
            "id": jid,
            "kind": kind,
            "filename": filename,
            "state": "queued",
            "progress": 0,
            "stage": "Queued",
            "elapsed": 0.0,
            "eta": None,
            "created_at": time.time(),
            "updated_at": time.time(),
            "owner": current_ctx().get("vid", ""),
            "person": current_ctx().get("person", ""),
            "ip": current_ctx().get("ip", ""),
            "browser": current_ctx().get("browser", ""),
            "tool": current_ctx().get("tool", "") or kind,
        }
    current_ctx().setdefault("jobs", []).append(jid)
    return jid, d


def _job_progress(jid: str, started: float) -> Callable[[int, str, float | None], None]:
    def cb(pct: int, stage: str, eta: float | None = None) -> None:
        pct = max(0, min(100, int(pct)))
        if eta is None and 3 <= pct < 100:
            elapsed = max(0.01, time.time() - started)
            eta = max(0.0, elapsed * (100 - pct) / max(1, pct))
        set_job(jid, state="running", progress=pct, stage=stage, elapsed=round(time.time()-started, 1), eta=None if eta is None else round(eta, 1))
    return cb


def _finish_job(jid: str, started: float, output: Path, *, original_size: int | None = None, message: str = "Complete", download_name: str | None = None, media_type: str | None = None, **extra: Any) -> None:
    payload: dict[str, Any] = {
        "state": "done",
        "progress": 100,
        "stage": "Complete",
        "elapsed": round(time.time()-started, 1),
        "eta": 0.0,
        "output": str(output),
        "output_size": output.stat().st_size if output.exists() else 0,
        "message": message,
        "download_name": download_name or output.name,
        "media_type": media_type or "application/octet-stream",
    }
    if original_size is not None:
        payload["original_size"] = original_size
        payload["saved_bytes"] = max(0, original_size - payload["output_size"])
        payload["saved_percent"] = round(payload["saved_bytes"] / original_size * 100 if original_size else 0.0, 1)
    payload.update(extra)
    set_job(jid, **payload)


def _fail_job(jid: str, started: float, exc: Exception) -> None:
    set_job(jid, state="error", stage="Failed", error=str(exc), elapsed=round(time.time()-started, 1), eta=None)


def _submit(jid: str, fn: Callable[..., None], *args: Any) -> None:
    _executor.submit(fn, jid, *args)


# ------------------------------ PDF COMPRESSION ------------------------------
def run_pdf_job(jid: str, src: Path, dst: Path, mode: str, password: str) -> None:
    started = time.time()
    cb = _job_progress(jid, started)
    try:
        cb(2, "Reading PDF", None)
        if mode == "lossless":
            cb(10, "Lossless structural optimization", None)
            r = lossless_optimize_pdf(src, password=password, verify_visual=False, profile="fast")
            cb(92, "Writing optimized PDF", None)
            dst.write_bytes(r.data)
            replaced = 0
        else:
            # Smart modes preserve text/vectors and optimize embedded raster images.
            def smart_cb(p: int, stage: str) -> None:
                cb(p, stage, None)
            r = smart_compress_pdf(src, mode=mode, password=password, progress=smart_cb)
            dst.write_bytes(r.data)
            replaced = r.replaced_images
        original = src.stat().st_size
        output = dst.stat().st_size
        saved = max(0, original-output)
        saved_pct = saved / original * 100 if original else 0
        meaningful = saved >= 524288 or saved_pct >= 2.0
        message = "Compression completed." if meaningful else "This PDF is already efficiently encoded at this quality level. Try Balanced or Strong only if a smaller file is more important than preserving the current image quality."
        _finish_job(
            jid, started, dst, original_size=original, message=message,
            download_name=f"{src.stem}_compressed.pdf", media_type="application/pdf",
            meaningful=meaningful, replaced_images=replaced,
        )
    except Exception as exc:
        _fail_job(jid, started, exc)


def run_pdf_batch_job(jid: str, sources: list[Path], out_dir: Path, mode: str, password: str) -> None:
    started = time.time()
    cb = _job_progress(jid, started)
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        total = max(1, len(sources))
        total_original = sum(p.stat().st_size for p in sources)
        total_output = 0
        results: list[dict[str, Any]] = []
        used_names: set[str] = set()

        for idx, src in enumerate(sources, 1):
            start_pct = 3 + int((idx - 1) / total * 88)
            end_pct = 3 + int(idx / total * 88)
            span = max(1, end_pct - start_pct)
            cb(start_pct, f"PDF {idx}/{total}: reading {src.name}", None)

            if mode == "lossless":
                cb(start_pct + max(1, span // 5), f"PDF {idx}/{total}: lossless optimization", None)
                r = lossless_optimize_pdf(src, password=password, verify_visual=False, profile="fast")
                out_data = r.data
                replaced = 0
            else:
                def smart_cb(p: int, stage: str, *, _idx=idx, _start=start_pct, _span=span) -> None:
                    mapped = _start + int(max(0, min(100, p)) / 100 * _span)
                    cb(mapped, f"PDF {_idx}/{total}: {stage}", None)
                r = smart_compress_pdf(src, mode=mode, password=password, progress=smart_cb)
                out_data = r.data
                replaced = r.replaced_images

            base = f"{src.stem}_compressed.pdf"
            candidate = base
            n = 2
            while candidate.lower() in used_names:
                candidate = f"{src.stem}_compressed_{n}.pdf"
                n += 1
            used_names.add(candidate.lower())
            out_pdf = out_dir / candidate
            out_pdf.write_bytes(out_data)

            original = src.stat().st_size
            output = out_pdf.stat().st_size
            saved = max(0, original - output)
            saved_pct = saved / original * 100 if original else 0.0
            total_output += output
            item = {
                "name": src.name,
                "output_name": candidate,
                "original_size": original,
                "output_size": output,
                "saved_bytes": saved,
                "saved_percent": round(saved_pct, 1),
                "meaningful": bool(saved >= 524288 or saved_pct >= 2.0),
                "replaced_images": replaced,
            }
            results.append(item)
            set_job(jid, completed_files=idx, total_files=total, results=results)

        cb(93, "Packaging compressed PDFs", None)
        zip_path = out_dir.parent / "compressed_pdfs.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in sorted(out_dir.glob("*.pdf")):
                zf.write(p, arcname=p.name)

        saved_total = max(0, total_original - total_output)
        saved_pct_total = saved_total / total_original * 100 if total_original else 0.0
        meaningful = saved_total >= 524288 or saved_pct_total >= 2.0
        message = (
            f"Compressed {total} PDF files."
            if meaningful
            else f"Processed {total} PDFs, but the files are already efficiently encoded at this quality level."
        )
        _finish_job(
            jid, started, zip_path, original_size=total_original, message=message,
            download_name="compressed_pdfs.zip", media_type="application/zip",
            output_size=total_output, saved_bytes=saved_total, saved_percent=round(saved_pct_total, 1),
            meaningful=meaningful, results=results, total_files=total, completed_files=total,
            archive_size=zip_path.stat().st_size,
        )
    except Exception as exc:
        _fail_job(jid, started, exc)


# ------------------------------ VIDEO COMPRESSION ----------------------------
def run_video_job(jid: str, src: Path, dst: Path, mode: str, max_height: int | None = None) -> None:
    started = time.time()
    cb = _job_progress(jid, started)
    try:
        result = compress_video_with_progress(src, dst, mode=mode, progress=cb, max_height=max_height)
        original = result["source_size"]
        output = result["output_size"]
        meaningful = (original-output) >= 1024*1024 or result["saved_percent"] >= 5
        message = (
            "Video compression completed."
            if meaningful
            else "Video converted successfully, but this source was already highly compressed so the size saving is limited."
        )
        _finish_job(
            jid, started, dst, original_size=original, message=message,
            download_name=f"{src.stem}_compressed.mp4", media_type="video/mp4",
            encoder=result["encoder"], meaningful=meaningful,
            width=result.get("width", 0), height=result.get("height", 0),
        )
    except Exception as exc:
        _fail_job(jid, started, exc)


# ------------------------------ UTILITY JOBS --------------------------------
def run_split_job(jid: str, src: Path, dst: Path, spec: str) -> None:
    started = time.time(); cb = _job_progress(jid, started)
    try:
        cb(10, "Reading page map", None)
        info = inspect_pdf(src)
        pages = parse_page_spec(spec, info.pages)
        cb(45, f"Selecting {len(pages)} page(s)", None)
        dst.write_bytes(select_pages(src, pages))
        cb(95, "Finalizing PDF", 0.0)
        _finish_job(jid, started, dst, original_size=src.stat().st_size, download_name=f"{src.stem}_pages.pdf", media_type="application/pdf", message="Pages extracted successfully.")
    except Exception as exc:
        _fail_job(jid, started, exc)


def run_merge_job(jid: str, sources: list[Path], dst: Path) -> None:
    started = time.time(); cb = _job_progress(jid, started)
    try:
        writer = PdfWriter()
        total = max(1, len(sources))
        for i, p in enumerate(sources, 1):
            cb(5 + int(i/total*80), f"Adding PDF {i} of {total}", None)
            writer.append(str(p))
        with dst.open("wb") as out:
            writer.write(out)
        writer.close()
        cb(96, "Finalizing merged PDF", 0.0)
        _finish_job(jid, started, dst, original_size=sum(p.stat().st_size for p in sources), download_name="merged.pdf", media_type="application/pdf", message=f"Merged {len(sources)} PDF files.")
    except Exception as exc:
        _fail_job(jid, started, exc)


def run_remove_pages_job(jid: str, src: Path, dst: Path, spec: str) -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        info=inspect_pdf(src); remove=set(parse_page_spec(spec,info.pages)); keep=[i for i in range(info.pages) if i not in remove]
        if not keep: raise RuntimeError("At least one page must remain in the PDF.")
        cb(45,f"Removing {len(remove)} page(s)",None); dst.write_bytes(select_pages(src,keep)); cb(96,"Finalizing PDF",0.0)
        _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_pages_removed.pdf",media_type="application/pdf",message=f"Removed {len(remove)} page(s).")
    except Exception as exc:_fail_job(jid,started,exc)


def run_rotate_pdf_job(jid: str, src: Path, dst: Path, degrees: int, spec: str) -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        info=inspect_pdf(src); pages=parse_page_spec(spec,info.pages) if spec.strip() else list(range(info.pages))
        cb(40,f"Rotating {len(set(pages))} page(s)",None); dst.write_bytes(rotate_pages(src,pages,degrees)); cb(96,"Finalizing PDF",0.0)
        _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_rotated.pdf",media_type="application/pdf",message=f"Rotated {len(set(pages))} page(s) by {degrees}°.")
    except Exception as exc:_fail_job(jid,started,exc)


def run_page_numbers_job(jid: str, src: Path, dst: Path, position: str, start_number: int, font_size: int) -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        doc=fitz.open(str(src)); total=max(1,doc.page_count)
        try:
            for i,page in enumerate(doc):
                cb(5+int((i+1)/total*86),f"Adding page number {i+1}/{doc.page_count}",None)
                r=page.rect; margin=20; h=max(20,font_size*1.7)
                if position.startswith('top'): y0=margin
                else: y0=r.height-margin-h
                if position.endswith('left'): x0=margin; x1=r.width*.42; align=0
                elif position.endswith('right'): x0=r.width*.58; x1=r.width-margin; align=2
                else: x0=r.width*.30; x1=r.width*.70; align=1
                page.insert_textbox(fitz.Rect(x0,y0,x1,y0+h),str(start_number+i),fontsize=font_size,fontname='helv',color=(0.18,0.18,0.18),align=align,overlay=True)
            doc.save(str(dst),garbage=3,deflate=True,use_objstms=1)
        finally: doc.close()
        _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_numbered.pdf",media_type="application/pdf",message="Page numbers added successfully.")
    except Exception as exc:_fail_job(jid,started,exc)


def run_watermark_job(jid: str, src: Path, dst: Path, text: str, opacity: float, font_size: int) -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        if not text.strip(): raise RuntimeError("Watermark text cannot be empty.")
        opacity=max(0.05,min(float(opacity),1.0)); doc=fitz.open(str(src)); total=max(1,doc.page_count)
        try:
            for i,page in enumerate(doc):
                cb(5+int((i+1)/total*86),f"Watermarking page {i+1}/{doc.page_count}",None)
                r=page.rect; box=fitz.Rect(r.width*.08,r.height*.38,r.width*.92,r.height*.62)
                page.insert_textbox(box,text,fontsize=font_size,fontname='hebo',color=(0.45,0.45,0.45),align=1,rotate=0,overlay=True,fill_opacity=opacity,stroke_opacity=opacity)
            doc.save(str(dst),garbage=3,deflate=True,use_objstms=1)
        finally: doc.close()
        _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_watermarked.pdf",media_type="application/pdf",message="Watermark added successfully.")
    except Exception as exc:_fail_job(jid,started,exc)


def run_protect_pdf_job(jid: str, src: Path, dst: Path, password: str) -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        if not password: raise RuntimeError("Enter a password.")
        cb(30,"Encrypting PDF",None); reader=PdfReader(str(src)); writer=PdfWriter()
        for page in reader.pages: writer.add_page(page)
        writer.encrypt(password, algorithm="AES-256")
        with dst.open('wb') as f: writer.write(f)
        writer.close(); cb(96,"Finalizing encrypted PDF",0.0)
        _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_protected.pdf",media_type="application/pdf",message="PDF protected with AES-256 encryption.")
    except Exception as exc:_fail_job(jid,started,exc)


def run_unlock_pdf_job(jid: str, src: Path, dst: Path, password: str) -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        cb(25,"Opening protected PDF",None); reader=PdfReader(str(src))
        if reader.is_encrypted:
            if not password or reader.decrypt(password)==0: raise RuntimeError("The PDF password is incorrect.")
        writer=PdfWriter()
        for page in reader.pages: writer.add_page(page)
        with dst.open('wb') as f: writer.write(f)
        writer.close(); cb(96,"Finalizing unlocked PDF",0.0)
        _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_unlocked.pdf",media_type="application/pdf",message="PDF password protection removed.")
    except Exception as exc:_fail_job(jid,started,exc)


def run_repair_pdf_job(jid: str, src: Path, dst: Path) -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        cb(20,"Opening and validating PDF",None); doc=fitz.open(str(src))
        try:
            for i in range(doc.page_count): _=doc[i].rect
            cb(70,"Rebuilding PDF structure",None); doc.save(str(dst),garbage=4,clean=True,deflate=True,deflate_fonts=True,use_objstms=1)
        finally: doc.close()
        inspect_pdf(dst); cb(97,"Validating repaired PDF",0.0)
        _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_repaired.pdf",media_type="application/pdf",message="PDF structure rebuilt and validated.")
    except Exception as exc:_fail_job(jid,started,exc)


def run_pdf_images_job(
    jid: str, src: Path, dst: Path, dpi: int, image_format: str = "jpg", quality: int = 95, output_mode: str = "pages"
) -> None:
    started = time.time(); cb = _job_progress(jid, started)
    try:
        dpi = max(120, min(int(dpi), 600))
        quality = max(70, min(int(quality), 100))
        image_format = image_format.lower()
        if image_format not in {"jpg", "png"}:
            raise RuntimeError("PDF page image format must be JPG or PNG.")
        if output_mode not in {"pages", "extract"}:
            raise RuntimeError("Unknown PDF to image mode.")

        if output_mode == "extract":
            cb(5, "Scanning PDF for embedded images", None)
            doc = fitz.open(str(src))
            count = 0; seen = set()
            try:
                with zipfile.ZipFile(dst, "w", zipfile.ZIP_STORED) as z:
                    total_pages = max(1, doc.page_count)
                    for page_index, page in enumerate(doc):
                        cb(5 + int((page_index+1)/total_pages*88), f"Extracting images from page {page_index+1}/{doc.page_count}", None)
                        for img in page.get_images(full=True):
                            xref = int(img[0])
                            if xref in seen:
                                continue
                            seen.add(xref)
                            data = doc.extract_image(xref)
                            raw = data.get("image") or b""
                            ext = (data.get("ext") or "bin").lower()
                            if raw:
                                count += 1
                                z.writestr(f"image_{count:04d}.{ext}", raw)
            finally:
                doc.close()
            if count == 0:
                raise RuntimeError("No separately embedded images were found. Choose ‘Render PDF pages’ instead.")
            message = f"Extracted {count} original embedded image(s) without page re-rendering."
        else:
            info = inspect_pdf(src)
            doc = fitz.open(str(src))
            try:
                compression = zipfile.ZIP_DEFLATED if image_format == "png" else zipfile.ZIP_STORED
                with zipfile.ZipFile(dst, "w", compression) as z:
                    for i, page in enumerate(doc):
                        pct = 5 + int((i+1)/max(1, info.pages)*88)
                        cb(pct, f"Rendering page {i+1} of {info.pages} at {dpi} DPI", None)
                        scale = dpi / 72.0
                        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
                        if image_format == "png":
                            raw = pix.tobytes("png")
                            name = f"page_{i+1:04d}.png"
                        else:
                            im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                            bio = io.BytesIO(); im.save(bio, "JPEG", quality=quality, optimize=True, progressive=True, subsampling=0 if quality >= 92 else 2)
                            raw = bio.getvalue(); name = f"page_{i+1:04d}.jpg"
                        z.writestr(name, raw)
            finally:
                doc.close()
            message = f"Exported {info.pages} page(s) as {image_format.upper()} at {dpi} DPI."
        cb(97, "Finalizing ZIP", 0.0)
        _finish_job(jid, started, dst, original_size=src.stat().st_size, download_name=f"{src.stem}_images.zip", media_type="application/zip", message=message, dpi=dpi, image_format=image_format, quality=quality, output_mode=output_mode)
    except Exception as exc:
        _fail_job(jid, started, exc)


def run_office_pdf_job(jid: str, src: Path, dst: Path, engine: str = "auto") -> None:
    started = time.time(); cb = _job_progress(jid, started)
    try:
        cb(8, "Detecting best Office conversion engine", None)
        out, engine_label = convert_office_to_pdf(src, dst.parent, engine=engine)
        cb(90, f"Converted with {engine_label}", None)
        if out.resolve() != dst.resolve():
            shutil.copy2(out, dst)
        cb(98, "Validating output PDF", 0.0)
        inspect_pdf(dst)
        _finish_job(
            jid, started, dst, original_size=src.stat().st_size,
            download_name=f"{src.stem}.pdf", media_type="application/pdf",
            message=f"Office document converted successfully with {engine_label}.", engine=engine_label,
        )
    except Exception as exc:
        _fail_job(jid, started, exc)


def run_office_pdf_batch_job(jid: str, sources: list[Path], out_dir: Path, engine: str = "auto") -> None:
    started = time.time(); cb = _job_progress(jid, started)
    out_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    try:
        total = len(sources)
        for i, src in enumerate(sources, 1):
            base_pct = int((i-1) / max(1, total) * 90)
            cb(base_pct + 2, f"Document {i}/{total}: detecting converter", None)
            dst = out_dir / f"{_staged_original_stem(src)}.pdf"
            try:
                out, engine_label = convert_office_to_pdf(src, out_dir, engine=engine)
                if out.resolve() != dst.resolve():
                    shutil.copy2(out, dst)
                inspect_pdf(dst)
                results.append({"file": src.name, "output": dst.name, "state": "done", "engine": engine_label})
            except Exception as exc:
                results.append({"file": src.name, "state": "error", "error": str(exc)})
            set_job(jid, completed_files=i, results=results)
            cb(min(92, int(i/max(1,total)*90)), f"Converted {i} of {total} documents", None)
        good = [r for r in results if r["state"] == "done"]
        if not good:
            raise RuntimeError("None of the Office documents could be converted. Check Microsoft Office/LibreOffice installation.")
        zip_path = out_dir.parent / "office_to_pdf_results.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for r in good:
                zf.write(out_dir / r["output"], arcname=r["output"])
        _finish_job(
            jid, started, zip_path, original_size=sum(p.stat().st_size for p in sources),
            download_name="office_to_pdf_results.zip", media_type="application/zip",
            message=f"Converted {len(good)} of {total} Office documents.",
            results=results, total_files=total, completed_files=total,
        )
    except Exception as exc:
        _fail_job(jid, started, exc)


def run_pdf_word_job(jid: str, src: Path, dst: Path, mode: str = "auto") -> None:
    started = time.time(); cb = _job_progress(jid, started)
    try:
        cb(8, "Inspecting PDF", None)
        info = inspect_pdf(src)
        cb(18, f"Converting {info.pages} page(s) to Word", None)
        result = convert_pdf_to_docx(src, dst, mode=mode)
        if not dst.exists() or dst.stat().st_size == 0:
            raise RuntimeError("PDF→Word did not produce a Word file.")
        cb(96, "Validating Word output", 0.0)
        scanned = int(result.get("scanned_pages") or 0)
        note = ""
        if scanned:
            note = f" {scanned} page(s) appear scanned/image-only; OCR is needed for fully editable text on those pages."
        _finish_job(
            jid, started, dst, original_size=src.stat().st_size,
            download_name=f"{src.stem}.docx", media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            message=f"PDF converted to Word using {result.get('engine','local converter')}.{note}",
            engine=result.get("engine"), scanned_pages=scanned,
        )
    except Exception as exc:
        _fail_job(jid, started, exc)


def run_pdf_word_batch_job(jid: str, sources: list[Path], out_dir: Path, mode: str = "auto") -> None:
    started = time.time(); cb = _job_progress(jid, started)
    out_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    try:
        total = len(sources)
        for i, src in enumerate(sources, 1):
            cb(max(2, int((i-1)/max(1,total)*90)), f"PDF {i}/{total}: converting to Word", None)
            dst = out_dir / f"{_staged_original_stem(src)}.docx"
            try:
                result = convert_pdf_to_docx(src, dst, mode=mode)
                results.append({"file": src.name, "output": dst.name, "state": "done", "engine": result.get("engine"), "scanned_pages": result.get("scanned_pages", 0)})
            except Exception as exc:
                results.append({"file": src.name, "state": "error", "error": str(exc)})
            set_job(jid, completed_files=i, results=results)
            cb(min(92, int(i/max(1,total)*90)), f"Converted {i} of {total} PDFs", None)
        good = [r for r in results if r["state"] == "done"]
        if not good:
            raise RuntimeError("None of the PDFs could be converted to Word.")
        zip_path = out_dir.parent / "pdf_to_word_results.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for r in good:
                zf.write(out_dir / r["output"], arcname=r["output"])
        _finish_job(
            jid, started, zip_path, original_size=sum(p.stat().st_size for p in sources),
            download_name="pdf_to_word_results.zip", media_type="application/zip",
            message=f"Converted {len(good)} of {total} PDFs to Word.",
            results=results, total_files=total, completed_files=total,
        )
    except Exception as exc:
        _fail_job(jid, started, exc)


def run_text_pdf_job(jid: str, text: str, dst: Path) -> None:
    started = time.time(); cb = _job_progress(jid, started)
    try:
        cb(20, "Building document", None)
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
        from reportlab.lib.units import mm
        styles = getSampleStyleSheet()
        story = []
        lines = text.splitlines() or [""]
        for i, line in enumerate(lines):
            safe = (line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")) or "&nbsp;"
            story.append(Paragraph(safe, styles["BodyText"]))
            story.append(Spacer(1, 2*mm))
            if i % 20 == 0:
                cb(min(85, 20 + int((i+1)/max(1, len(lines))*65)), "Laying out text", None)
        doc = SimpleDocTemplate(str(dst), pagesize=A4, rightMargin=18*mm, leftMargin=18*mm, topMargin=18*mm, bottomMargin=18*mm)
        doc.build(story)
        cb(98, "Finalizing PDF", 0.0)
        _finish_job(jid, started, dst, message="Text converted to PDF.", download_name="text_document.pdf", media_type="application/pdf")
    except Exception as exc:
        _fail_job(jid, started, exc)


def _staged_original_stem(src: Path) -> str:
    name = re.sub(r"^\d{3}_", "", src.name)
    return Path(name).stem


def _image_pdf_bytes(src: Path, page_size: str, orientation: str, margin: str) -> bytes:
    with Image.open(src) as raw:
        im = ImageOps.exif_transpose(raw)
        w_px, h_px = im.size
        dpi = im.info.get("dpi", (96, 96))
        try:
            dpi_x, dpi_y = float(dpi[0] or 96), float(dpi[1] or 96)
        except Exception:
            dpi_x = dpi_y = 96.0
        if page_size == "a4":
            pw, ph = 595.276, 841.89
        elif page_size == "letter":
            pw, ph = 612.0, 792.0
        else:
            pw = max(72.0, w_px / max(1.0, dpi_x) * 72.0)
            ph = max(72.0, h_px / max(1.0, dpi_y) * 72.0)
        if orientation == "portrait" and pw > ph:
            pw, ph = ph, pw
        elif orientation == "landscape" and ph > pw:
            pw, ph = ph, pw
        elif orientation == "auto" and page_size in {"a4", "letter"}:
            want_landscape = w_px > h_px
            if want_landscape != (pw > ph):
                pw, ph = ph, pw
        margin_pt = {"none": 0.0, "small": 18.0, "big": 36.0}.get(margin, 0.0)
        target_w = max(12.0, pw - 2*margin_pt)
        target_h = max(12.0, ph - 2*margin_pt)
        scale = min(target_w / max(1,w_px), target_h / max(1,h_px))
        draw_w, draw_h = w_px * scale, h_px * scale
        x0 = (pw - draw_w) / 2
        y0 = (ph - draw_h) / 2
        original_bytes = src.read_bytes()
        fallback_bytes = None
        if im.mode not in {"RGB", "L"}:
            bio = io.BytesIO()
            if im.mode in ("RGBA", "LA"):
                im.save(bio, "PNG")
            else:
                im.convert("RGB").save(bio, "JPEG", quality=96)
            fallback_bytes = bio.getvalue()
    doc = fitz.open()
    page = doc.new_page(width=pw, height=ph)
    rect = fitz.Rect(x0, y0, x0+draw_w, y0+draw_h)
    try:
        page.insert_image(rect, stream=original_bytes, keep_proportion=True)
    except Exception:
        if fallback_bytes is None:
            with Image.open(src) as im2:
                bio = io.BytesIO(); im2.convert("RGB").save(bio, "JPEG", quality=96); fallback_bytes = bio.getvalue()
        page.insert_image(rect, stream=fallback_bytes, keep_proportion=True)
    out = io.BytesIO(); doc.save(out, deflate=True, garbage=3); doc.close(); return out.getvalue()


def run_images_pdf_job(
    jid: str,
    sources: list[Path],
    dst: Path,
    merge: bool = True,
    page_size: str = "fit",
    orientation: str = "auto",
    margin: str = "none",
    order: str = "selected",
) -> None:
    started = time.time(); cb = _job_progress(jid, started)
    try:
        if page_size not in {"fit", "a4", "letter"}:
            raise RuntimeError("Invalid page size.")
        if orientation not in {"auto", "portrait", "landscape"}:
            raise RuntimeError("Invalid orientation.")
        if margin not in {"none", "small", "big"}:
            raise RuntimeError("Invalid margin option.")
        if order not in {"selected", "name"}:
            raise RuntimeError("Invalid image ordering option.")
        if order == "name":
            sources = sorted(sources, key=lambda p: re.sub(r"^\d{3}_", "", p.name).lower())
        total = len(sources)
        pdfs: list[tuple[str, bytes]] = []
        for i, src in enumerate(sources, 1):
            cb(5 + int(i/max(1,total)*70), f"Image {i}/{total}: creating PDF page", None)
            pdfs.append((f"{_staged_original_stem(src)}.pdf", _image_pdf_bytes(src, page_size, orientation, margin)))
        cb(80, "Creating output", None)
        if merge:
            merged = fitz.open()
            try:
                for _, raw in pdfs:
                    part = fitz.open(stream=raw, filetype="pdf")
                    merged.insert_pdf(part); part.close()
                merged.save(dst, garbage=3, deflate=True, use_objstms=1)
            finally:
                merged.close()
            out_path = dst
            download_name = "images_combined.pdf"
            media = "application/pdf"
            message = f"Combined {total} image(s) into one PDF."
        else:
            out_path = dst.with_suffix(".zip")
            with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for name, raw in pdfs:
                    zf.writestr(name, raw)
            download_name = "individual_image_pdfs.zip"
            media = "application/zip"
            message = f"Created {total} separate PDF file(s)."
        cb(98, "Finalizing", 0.0)
        _finish_job(
            jid, started, out_path, original_size=sum(p.stat().st_size for p in sources),
            message=message, download_name=download_name, media_type=media,
            merge=merge, total_files=total, page_size=page_size, orientation=orientation, margin=margin, order=order,
        )
    except Exception as exc:
        _fail_job(jid, started, exc)


def run_image_convert_job(jid: str, src: Path, dst: Path, target: str, quality: int) -> None:
    started = time.time(); cb = _job_progress(jid, started)
    try:
        cb(20, "Reading image", None)
        with Image.open(src) as im0:
            im = ImageOps.exif_transpose(im0)
            target = target.upper()
            save_kwargs: dict[str, Any] = {}
            if target in {"JPEG", "JPG"}:
                target = "JPEG"
                if im.mode in ("RGBA", "LA"):
                    bg = Image.new("RGB", im.size, "white"); bg.paste(im.convert("RGB"), mask=im.getchannel("A")); im = bg
                elif im.mode != "RGB": im = im.convert("RGB")
                save_kwargs = {"quality": int(quality), "optimize": True, "subsampling": 0 if quality >= 92 else 2}
            elif target == "WEBP":
                save_kwargs = {"quality": int(quality), "method": 4}
            elif target == "PNG":
                save_kwargs = {"optimize": True, "compress_level": 7}
            elif target == "BMP":
                if im.mode not in {"RGB", "L"}: im = im.convert("RGB")
            else:
                raise RuntimeError("Unsupported output format.")
            cb(65, f"Encoding {target}", None)
            im.save(dst, format=target, **save_kwargs)
        cb(98, "Finalizing image", 0.0)
        mime = {"JPEG":"image/jpeg", "PNG":"image/png", "WEBP":"image/webp", "BMP":"image/bmp"}[target]
        _finish_job(jid, started, dst, original_size=src.stat().st_size, message=f"Image converted to {target}.", download_name=dst.name, media_type=mime)
    except Exception as exc:
        _fail_job(jid, started, exc)



# ------------------------------ V8 OVERRIDES --------------------------------
# These overrides make every PDF workflow password-aware and add the V8 tools
# that were requested for a broader commercial document workspace.

def run_split_job(jid: str, src: Path, dst: Path, spec: str, password: str = "") -> None:
    started = time.time(); cb = _job_progress(jid, started)
    try:
        cb(10, "Opening PDF", None)
        info = inspect_pdf(src, password)
        pages = parse_page_spec(spec, info.pages)
        cb(45, f"Selecting {len(pages)} page(s)", None)
        dst.write_bytes(select_pages(src, pages, password))
        cb(96, "Finalizing PDF", 0.0)
        _finish_job(jid, started, dst, original_size=src.stat().st_size,
                    download_name=f"{src.stem}_pages.pdf", media_type="application/pdf",
                    message="Pages extracted successfully.")
    except Exception as exc: _fail_job(jid, started, exc)


def run_merge_job(jid: str, sources: list[Path], dst: Path, password: str = "") -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        writer=PdfWriter(); total=max(1,len(sources))
        for i,p in enumerate(sources,1):
            cb(5+int(i/total*80),f"Adding PDF {i} of {total}",None)
            reader=_reader_with_password(p,password)
            for page in reader.pages: writer.add_page(page)
        with dst.open('wb') as out: writer.write(out)
        writer.close(); cb(96,"Finalizing merged PDF",0.0)
        _finish_job(jid,started,dst,original_size=sum(p.stat().st_size for p in sources),
                    download_name='merged.pdf',media_type='application/pdf',message=f"Merged {len(sources)} PDF files.")
    except Exception as exc: _fail_job(jid,started,exc)


def run_remove_pages_job(jid: str, src: Path, dst: Path, spec: str, password: str = "") -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        info=inspect_pdf(src,password); remove=set(parse_page_spec(spec,info.pages)); keep=[i for i in range(info.pages) if i not in remove]
        if not keep: raise RuntimeError("At least one page must remain in the PDF.")
        cb(45,f"Removing {len(remove)} page(s)",None); dst.write_bytes(select_pages(src,keep,password)); cb(96,"Finalizing PDF",0.0)
        _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_pages_removed.pdf",media_type='application/pdf',message=f"Removed {len(remove)} page(s).")
    except Exception as exc:_fail_job(jid,started,exc)


def run_rotate_pdf_job(jid: str, src: Path, dst: Path, degrees: int, spec: str, password: str = "") -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        info=inspect_pdf(src,password); pages=parse_page_spec(spec,info.pages) if spec.strip() else list(range(info.pages))
        cb(40,f"Rotating {len(set(pages))} page(s)",None); dst.write_bytes(rotate_pages(src,pages,degrees,password)); cb(96,"Finalizing PDF",0.0)
        _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_rotated.pdf",media_type='application/pdf',message=f"Rotated {len(set(pages))} page(s) by {degrees}°.")
    except Exception as exc:_fail_job(jid,started,exc)


def run_page_numbers_job(jid: str, src: Path, dst: Path, position: str, start_number: int, font_size: int, password: str = "") -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        doc=_open_pdf_doc(src,password); total=max(1,doc.page_count)
        try:
            for i,page in enumerate(doc):
                cb(5+int((i+1)/total*86),f"Adding page number {i+1}/{doc.page_count}",None)
                r=page.rect; margin=20; h=max(20,font_size*1.7)
                y0=margin if position.startswith('top') else r.height-margin-h
                if position.endswith('left'): x0=margin; x1=r.width*.42; align=0
                elif position.endswith('right'): x0=r.width*.58; x1=r.width-margin; align=2
                else: x0=r.width*.30; x1=r.width*.70; align=1
                page.insert_textbox(fitz.Rect(x0,y0,x1,y0+h),str(start_number+i),fontsize=font_size,fontname='helv',color=(0.18,0.18,0.18),align=align,overlay=True)
            doc.save(str(dst),garbage=3,deflate=True,use_objstms=1,encryption=fitz.PDF_ENCRYPT_NONE)
        finally: doc.close()
        _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_numbered.pdf",media_type='application/pdf',message="Page numbers added successfully.")
    except Exception as exc:_fail_job(jid,started,exc)


def run_watermark_job(jid: str, src: Path, dst: Path, text: str, opacity: float, font_size: int, password: str = "") -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        if not text.strip(): raise RuntimeError("Watermark text cannot be empty.")
        opacity=max(0.05,min(float(opacity),1.0)); doc=_open_pdf_doc(src,password); total=max(1,doc.page_count)
        try:
            for i,page in enumerate(doc):
                cb(5+int((i+1)/total*86),f"Watermarking page {i+1}/{doc.page_count}",None)
                r=page.rect; box=fitz.Rect(r.width*.08,r.height*.38,r.width*.92,r.height*.62)
                page.insert_textbox(box,text,fontsize=font_size,fontname='hebo',color=(0.45,0.45,0.45),align=1,rotate=0,overlay=True,fill_opacity=opacity,stroke_opacity=opacity)
            doc.save(str(dst),garbage=3,deflate=True,use_objstms=1,encryption=fitz.PDF_ENCRYPT_NONE)
        finally: doc.close()
        _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_watermarked.pdf",media_type='application/pdf',message="Watermark added successfully.")
    except Exception as exc:_fail_job(jid,started,exc)


def run_protect_pdf_job(jid: str, src: Path, dst: Path, new_password: str, current_password: str = "") -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        if not new_password: raise RuntimeError("Enter a new PDF password.")
        cb(25,"Opening PDF",None); reader=_reader_with_password(src,current_password); writer=PdfWriter()
        for page in reader.pages: writer.add_page(page)
        try:
            if getattr(reader,'metadata',None): writer.add_metadata(dict(reader.metadata))
        except Exception: pass
        cb(65,"Applying AES-256 password protection",None); writer.encrypt(new_password,algorithm='AES-256')
        with dst.open('wb') as f: writer.write(f)
        writer.close(); cb(96,"Finalizing encrypted PDF",0.0)
        _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_protected.pdf",media_type='application/pdf',message="PDF protected with AES-256 encryption.")
    except Exception as exc:_fail_job(jid,started,exc)


def run_unlock_pdf_job(jid: str, src: Path, dst: Path, password: str) -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        cb(25,"Opening protected PDF",None); reader=_reader_with_password(src,password); writer=PdfWriter()
        for page in reader.pages: writer.add_page(page)
        try:
            if getattr(reader,'metadata',None): writer.add_metadata(dict(reader.metadata))
        except Exception: pass
        with dst.open('wb') as f: writer.write(f)
        writer.close(); cb(96,"Removing password protection",0.0)
        _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_unlocked.pdf",media_type='application/pdf',message="PDF password protection removed.")
    except Exception as exc:_fail_job(jid,started,exc)


def run_repair_pdf_job(jid: str, src: Path, dst: Path, password: str = "") -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        cb(20,"Opening and validating PDF",None); doc=_open_pdf_doc(src,password)
        try:
            for i in range(doc.page_count): _=doc[i].rect
            cb(70,"Rebuilding PDF structure",None); doc.save(str(dst),garbage=4,clean=True,deflate=True,deflate_fonts=True,use_objstms=1,encryption=fitz.PDF_ENCRYPT_NONE)
        finally: doc.close()
        inspect_pdf(dst); cb(97,"Validating repaired PDF",0.0)
        _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_repaired.pdf",media_type='application/pdf',message="PDF structure rebuilt and validated.")
    except Exception as exc:_fail_job(jid,started,exc)


def run_pdf_images_job(jid: str, src: Path, dst: Path, dpi: int, image_format: str='jpg', quality: int=95, output_mode: str='pages', password: str='') -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        dpi=max(120,min(int(dpi),600)); quality=max(70,min(int(quality),100)); image_format=image_format.lower()
        if image_format not in {'jpg','png'}: raise RuntimeError('PDF page image format must be JPG or PNG.')
        if output_mode not in {'pages','extract'}: raise RuntimeError('Unknown PDF to image mode.')
        doc=_open_pdf_doc(src,password)
        try:
            if output_mode=='extract':
                cb(5,'Scanning PDF for embedded images',None); count=0; seen=set()
                with zipfile.ZipFile(dst,'w',zipfile.ZIP_STORED) as z:
                    total=max(1,doc.page_count)
                    for page_index,page in enumerate(doc):
                        cb(5+int((page_index+1)/total*88),f"Extracting images from page {page_index+1}/{doc.page_count}",None)
                        for img in page.get_images(full=True):
                            xref=int(img[0])
                            if xref in seen: continue
                            seen.add(xref); data=doc.extract_image(xref); raw=data.get('image') or b''; ext=(data.get('ext') or 'bin').lower()
                            if raw: count+=1; z.writestr(f"image_{count:04d}.{ext}",raw)
                if count==0: raise RuntimeError("No separately embedded images were found. Choose Render PDF pages instead.")
                message=f"Extracted {count} original embedded image(s) without re-encoding."
            else:
                total=max(1,doc.page_count)
                compression=zipfile.ZIP_DEFLATED if image_format=='png' else zipfile.ZIP_STORED
                with zipfile.ZipFile(dst,'w',compression) as z:
                    for i,page in enumerate(doc):
                        cb(5+int((i+1)/total*88),f"Rendering page {i+1} of {doc.page_count} at {dpi} DPI",None)
                        pix=page.get_pixmap(matrix=fitz.Matrix(dpi/72.0,dpi/72.0),alpha=False)
                        if image_format=='png': raw=pix.tobytes('png'); name=f"page_{i+1:04d}.png"
                        else:
                            im=Image.frombytes('RGB',(pix.width,pix.height),pix.samples); bio=io.BytesIO(); im.save(bio,'JPEG',quality=quality,optimize=True,progressive=True,subsampling=0 if quality>=92 else 2); raw=bio.getvalue(); name=f"page_{i+1:04d}.jpg"
                        z.writestr(name,raw)
                message=f"Exported {doc.page_count} page(s) as {image_format.upper()} at {dpi} DPI."
        finally: doc.close()
        cb(97,'Finalizing ZIP',0.0)
        _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_images.zip",media_type='application/zip',message=message,dpi=dpi,image_format=image_format,quality=quality,output_mode=output_mode)
    except Exception as exc:_fail_job(jid,started,exc)


def run_pdf_word_job(jid: str, src: Path, dst: Path, mode: str='auto', password: str='') -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        cb(8,'Inspecting PDF',None); info=inspect_pdf(src,password); work=src
        if info.encrypted:
            work=dst.parent/'_decrypted_work.pdf'; _make_plain_pdf(src,work,password)
        cb(18,f"Converting {info.pages} page(s) to Word",None); result=convert_pdf_to_docx(work,dst,mode=mode)
        if not dst.exists() or dst.stat().st_size==0: raise RuntimeError('PDF→Word did not produce a Word file.')
        cb(96,'Validating Word output',0.0); scanned=int(result.get('scanned_pages') or 0); note=''
        if scanned: note=f" {scanned} page(s) appear scanned/image-only; Visual mode preserves them and OCR can make them searchable."
        _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}.docx",media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',message=f"PDF converted to Word using {result.get('engine','local converter')}.{note}",engine=result.get('engine'),scanned_pages=scanned)
    except Exception as exc:_fail_job(jid,started,exc)


def run_pdf_word_batch_job(jid: str, sources: list[Path], out_dir: Path, mode: str='auto', password: str='') -> None:
    started=time.time(); cb=_job_progress(jid,started); out_dir.mkdir(parents=True,exist_ok=True); results=[]
    try:
        total=len(sources)
        for i,src in enumerate(sources,1):
            cb(max(2,int((i-1)/max(1,total)*90)),f"PDF {i}/{total}: converting to Word",None); dst=out_dir/f"{_staged_original_stem(src)}.docx"
            try:
                info=inspect_pdf(src,password); work=src
                if info.encrypted:
                    work=out_dir/f"_plain_{i:03d}.pdf"; _make_plain_pdf(src,work,password)
                result=convert_pdf_to_docx(work,dst,mode=mode); results.append({'file':src.name,'output':dst.name,'state':'done','engine':result.get('engine'),'scanned_pages':result.get('scanned_pages',0)})
            except Exception as exc: results.append({'file':src.name,'state':'error','error':str(exc)})
            set_job(jid,completed_files=i,results=results); cb(min(92,int(i/max(1,total)*90)),f"Converted {i} of {total} PDFs",None)
        good=[r for r in results if r['state']=='done']
        if not good: raise RuntimeError('None of the PDFs could be converted to Word. Check the password and source files.')
        zip_path=out_dir.parent/'pdf_to_word_results.zip'
        with zipfile.ZipFile(zip_path,'w',zipfile.ZIP_DEFLATED) as zf:
            for r in good: zf.write(out_dir/r['output'],arcname=r['output'])
        _finish_job(jid,started,zip_path,original_size=sum(p.stat().st_size for p in sources),download_name='pdf_to_word_results.zip',media_type='application/zip',message=f"Converted {len(good)} of {total} PDFs to Word.",results=results,total_files=total,completed_files=total)
    except Exception as exc:_fail_job(jid,started,exc)


def run_crop_pdf_job(jid: str, src: Path, dst: Path, left: float, top: float, right: float, bottom: float, spec: str='', password: str='') -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        for v in (left,top,right,bottom):
            if v<0 or v>=45: raise RuntimeError('Crop margins must be between 0 and 44 percent.')
        doc=_open_pdf_doc(src,password); pages=parse_page_spec(spec,doc.page_count) if spec.strip() else list(range(doc.page_count)); targets=set(pages)
        try:
            for i,page in enumerate(doc):
                if i not in targets: continue
                r=page.cropbox; nr=fitz.Rect(r.x0+r.width*left/100,r.y0+r.height*top/100,r.x1-r.width*right/100,r.y1-r.height*bottom/100)
                if nr.width<36 or nr.height<36: raise RuntimeError('Crop area is too small.')
                page.set_cropbox(nr); cb(10+int((i+1)/max(1,doc.page_count)*80),f"Cropping page {i+1}/{doc.page_count}",None)
            doc.save(str(dst),garbage=3,deflate=True,use_objstms=1,encryption=fitz.PDF_ENCRYPT_NONE)
        finally: doc.close()
        _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_cropped.pdf",media_type='application/pdf',message='PDF cropped successfully.')
    except Exception as exc:_fail_job(jid,started,exc)


def run_redact_text_job(jid: str, src: Path, dst: Path, text: str, password: str='') -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        cb(20,'Finding text to redact',None); data,count=redact_text(src,text,password=password)
        if count==0: raise RuntimeError('The requested text was not found in selectable PDF text.')
        dst.write_bytes(data); cb(96,'Finalizing permanent redaction',0.0)
        _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_redacted.pdf",media_type='application/pdf',message=f"Permanently redacted {count} text match(es).",matches=count)
    except Exception as exc:_fail_job(jid,started,exc)


def run_sign_text_job(jid: str, src: Path, dst: Path, signature: str, page_number: int, x_pct: float, y_pct: float, size: float, password: str='') -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        if not signature.strip(): raise RuntimeError('Enter signature text.')
        doc=_open_pdf_doc(src,password)
        try:
            idx=max(0,min(doc.page_count-1,page_number-1)); page=doc[idx]; r=page.rect; x=max(0,min(95,x_pct))/100*r.width; y=max(5,min(95,y_pct))/100*r.height
            cb(55,'Placing signature',None); page.insert_text((x,y),signature,fontsize=max(8,min(72,size)),fontname='heit',color=(0.05,0.05,0.08),overlay=True)
            doc.save(str(dst),garbage=3,deflate=True,use_objstms=1,encryption=fitz.PDF_ENCRYPT_NONE)
        finally: doc.close()
        _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_signed.pdf",media_type='application/pdf',message='Signature applied to PDF.')
    except Exception as exc:_fail_job(jid,started,exc)


def run_pdf_markdown_job(jid: str, src: Path, dst: Path, password: str='') -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        doc=_open_pdf_doc(src,password); parts=[f"# {src.stem}\n"]
        try:
            for i,page in enumerate(doc):
                cb(8+int((i+1)/max(1,doc.page_count)*82),f"Extracting page {i+1}/{doc.page_count}",None); text=page.get_text('text').strip(); parts.append(f"\n## Page {i+1}\n\n{text if text else '*No selectable text on this page.*'}\n")
        finally: doc.close()
        dst.write_text('\n'.join(parts),encoding='utf-8'); _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}.md",media_type='text/markdown',message='PDF converted to Markdown.')
    except Exception as exc:_fail_job(jid,started,exc)


def run_pdf_pptx_job(jid: str, src: Path, dst: Path, dpi: int=180, password: str='') -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        from pptx import Presentation
        from pptx.util import Inches
        doc=_open_pdf_doc(src,password); prs=Presentation(); prs.slide_width=Inches(13.333); prs.slide_height=Inches(7.5)
        try:
            blank=prs.slide_layouts[6]
            for i,page in enumerate(doc):
                cb(8+int((i+1)/max(1,doc.page_count)*82),f"Creating slide {i+1}/{doc.page_count}",None); pix=page.get_pixmap(matrix=fitz.Matrix(dpi/72,dpi/72),alpha=False); raw=io.BytesIO(pix.tobytes('png')); slide=prs.slides.add_slide(blank)
                # Fit page image inside slide without distortion.
                sw,sh=prs.slide_width,prs.slide_height; aspect=pix.width/max(1,pix.height); slide_aspect=sw/max(1,sh)
                if aspect>=slide_aspect: w=sw; h=int(sw/aspect); x=0; y=int((sh-h)/2)
                else: h=sh; w=int(sh*aspect); y=0; x=int((sw-w)/2)
                slide.shapes.add_picture(raw,x,y,width=w,height=h)
        finally: doc.close()
        prs.save(str(dst)); _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}.pptx",media_type='application/vnd.openxmlformats-officedocument.presentationml.presentation',message='PDF converted to PowerPoint with visual-fidelity slides.')
    except Exception as exc:_fail_job(jid,started,exc)


def run_pdf_excel_job(jid: str, src: Path, dst: Path, password: str='') -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        from openpyxl import Workbook
        doc=_open_pdf_doc(src,password); wb=Workbook(); wb.remove(wb.active)
        try:
            for i,page in enumerate(doc):
                cb(8+int((i+1)/max(1,doc.page_count)*82),f"Extracting page {i+1}/{doc.page_count}",None); ws=wb.create_sheet(f"Page {i+1}")
                rows=[]
                try:
                    finder=page.find_tables()
                    if finder and finder.tables:
                        for table in finder.tables:
                            rows.extend(table.extract()); rows.append([])
                except Exception: pass
                if not rows:
                    rows=[[line] for line in page.get_text('text').splitlines()]
                for row in rows: ws.append(list(row) if isinstance(row,(list,tuple)) else [row])
        finally: doc.close()
        wb.save(str(dst)); _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}.xlsx",media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',message='PDF content exported to Excel sheets.')
    except Exception as exc:_fail_job(jid,started,exc)


def run_compare_pdf_job(jid: str, left: Path, right: Path, dst: Path, password_left: str='', password_right: str='') -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        dl=_open_pdf_doc(left,password_left); dr=_open_pdf_doc(right,password_right)
        try:
            lt='\n'.join(p.get_text('text') for p in dl); rt='\n'.join(p.get_text('text') for p in dr); lp, rp = dl.page_count, dr.page_count
        finally: dl.close(); dr.close()
        cb(60,'Comparing extracted text',None); ratio=difflib.SequenceMatcher(None,lt,rt).ratio()*100
        diff='\n'.join(difflib.unified_diff(lt.splitlines(),rt.splitlines(),fromfile=left.name,tofile=right.name,lineterm=''))
        body=f"<html><meta charset='utf-8'><title>PDF Compare</title><style>body{{font-family:Segoe UI,Arial;margin:32px;max-width:1200px}}pre{{white-space:pre-wrap;background:#f6f7fb;padding:20px;border-radius:12px}}</style><h1>PDF comparison</h1><p><b>Similarity:</b> {ratio:.1f}% &nbsp; <b>Pages:</b> {lp} vs {rp}</p><pre>{html_lib.escape(diff[:2_000_000])}</pre></html>"
        dst.write_text(body,encoding='utf-8'); _finish_job(jid,started,dst,original_size=left.stat().st_size+right.stat().st_size,download_name='pdf_compare_report.html',media_type='text/html',message=f"Comparison complete · {ratio:.1f}% text similarity.",similarity=round(ratio,1))
    except Exception as exc:_fail_job(jid,started,exc)


def run_forms_job(jid: str, src: Path, dst: Path, values_json: str, password: str='') -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        try: values=json.loads(values_json or '{}')
        except Exception as exc: raise RuntimeError('Form values must be valid JSON, for example {"Name":"Sagar"}.') from exc
        if not isinstance(values,dict): raise RuntimeError('Form values must be a JSON object.')
        doc=_open_pdf_doc(src,password); found=0; filled=0; fields=[]
        try:
            for i,page in enumerate(doc):
                w=page.first_widget
                while w:
                    found+=1; name=w.field_name or f"field_{found}"; fields.append(name)
                    if name in values:
                        w.field_value=str(values[name]); w.update(); filled+=1
                    w=w.next
                cb(10+int((i+1)/max(1,doc.page_count)*80),f"Processing form page {i+1}/{doc.page_count}",None)
            doc.save(str(dst),garbage=3,deflate=True,use_objstms=1,encryption=fitz.PDF_ENCRYPT_NONE)
        finally: doc.close()
        _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_form.pdf",media_type='application/pdf',message=f"Found {found} form field(s); filled {filled}.",fields=fields,filled=filled)
    except Exception as exc:_fail_job(jid,started,exc)


def run_pdfa_job(jid: str, src: Path, dst: Path, level: str='2b', password: str='') -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        work=src
        if inspect_pdf(src,password).encrypted:
            work=dst.parent/'_plain_pdfa.pdf'; _make_plain_pdf(src,work,password)
        gs=shutil.which('gs') or shutil.which('gswin64c') or shutil.which('gswin32c')
        if not gs: raise ToolUnavailableError('Ghostscript is required for PDF/A. Install Ghostscript and restart the app.')
        pdfa='1' if level.startswith('1') else '2' if level.startswith('2') else '3'
        cb(20,f"Converting to PDF/A-{level.upper()}",None)
        cmd=[gs,'-dBATCH','-dNOPAUSE','-dSAFER',f'-dPDFA={pdfa}','-dPDFACompatibilityPolicy=1','-sDEVICE=pdfwrite','-sColorConversionStrategy=RGB','-dProcessColorModel=/DeviceRGB',f'-sOutputFile={dst}',str(work)]
        r=subprocess.run(cmd,capture_output=True,text=True,errors='ignore',timeout=600)
        if r.returncode!=0 or not dst.exists() or dst.stat().st_size==0: raise RuntimeError((r.stderr or r.stdout or 'Ghostscript PDF/A conversion failed')[-3000:])
        inspect_pdf(dst); _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_PDFA.pdf",media_type='application/pdf',message=f"Converted to PDF/A-{level.upper()} using Ghostscript.")
    except Exception as exc:_fail_job(jid,started,exc)


def run_ocr_pdf_job(jid: str, src: Path, dst: Path, language: str='eng', dpi: int=220, password: str='') -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        if not re.fullmatch(r"[a-z_]{3,10}(\+[a-z_]{3,10}){0,3}", language or ""):
            raise RuntimeError('Unsupported OCR language code.')
        tess=shutil.which('tesseract')
        if not tess: raise ToolUnavailableError('Tesseract OCR is required. Install Tesseract OCR and restart the app.')
        doc=_open_pdf_doc(src,password); dpi=max(150,min(400,int(dpi))); scale=dpi/72.0; words=0
        try:
            for i,page in enumerate(doc):
                cb(5+int(i/max(1,doc.page_count)*88),f"OCR page {i+1}/{doc.page_count}",None); pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False)
                img=dst.parent/f"_ocr_{i:04d}.png"; img.write_bytes(pix.tobytes('png'))
                r=subprocess.run([tess,str(img),'stdout','-l',language,'tsv'],capture_output=True,text=True,errors='ignore',timeout=180)
                if r.returncode!=0: raise RuntimeError((r.stderr or 'Tesseract OCR failed')[-2000:])
                reader=csv.DictReader(io.StringIO(r.stdout),delimiter='\t')
                for row in reader:
                    text=(row.get('text') or '').strip()
                    if not text: continue
                    try:
                        x=float(row['left'])/scale; y=float(row['top'])/scale; w=float(row['width'])/scale; h=float(row['height'])/scale
                    except Exception: continue
                    if w<=0 or h<=0: continue
                    fs=max(4,min(24,h*.78)); baseline=y+h*.82
                    try: page.insert_text((x,baseline),text,fontsize=fs,fontname='helv',render_mode=3,overlay=True)
                    except Exception: continue
                    words+=1
            doc.save(str(dst),garbage=3,deflate=True,use_objstms=1,encryption=fitz.PDF_ENCRYPT_NONE)
        finally: doc.close()
        _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_ocr.pdf",media_type='application/pdf',message=f"OCR complete · added searchable text for approximately {words} word(s).",ocr_words=words)
    except Exception as exc:_fail_job(jid,started,exc)


def run_html_pdf_job(jid: str, html_text: str, url: str, dst: Path) -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        target=''
        if url.strip() and settings.public_mode:
            raise RuntimeError('Web address to PDF is turned off on the public site. Paste the HTML code instead.')
        if url.strip():
            if not re.match(r'^https?://',url.strip(),re.I): raise RuntimeError('Web address must start with http:// or https://')
            target=url.strip()
        else:
            if not html_text.strip(): raise RuntimeError('Paste HTML or enter a web URL.')
            page=dst.parent/'source.html'; page.write_text(html_text,encoding='utf-8'); target=page.resolve().as_uri()
        browser=shutil.which('chromium') or shutil.which('chromium-browser') or shutil.which('google-chrome') or shutil.which('msedge')
        if os.name=='nt' and not browser:
            for c in [r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',r'C:\Program Files\Google\Chrome\Application\chrome.exe',r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe']:
                if Path(c).exists(): browser=c; break
        browser_error=''
        # On Windows, use the installed desktop browser for high-fidelity print output.
        # On non-Windows hosts, pasted HTML uses the deterministic built-in fallback
        # to avoid sandbox/headless browser hangs in server environments.
        if browser and os.name == 'nt' and not settings.public_mode:
            cb(25,'Rendering with browser engine',None)
            cmd=[browser,'--headless','--disable-gpu','--disable-dev-shm-usage','--no-first-run','--no-sandbox',f'--print-to-pdf={dst}',target]
            try:
                r=subprocess.run(cmd,capture_output=True,text=True,errors='ignore',timeout=35)
                if r.returncode==0 and dst.exists() and dst.stat().st_size>0:
                    _finish_job(jid,started,dst,download_name='webpage.pdf',media_type='application/pdf',message='HTML/Web page converted to PDF using the browser print engine.'); return
                browser_error=(r.stderr or r.stdout or 'browser print failed')[-1200:]
            except subprocess.TimeoutExpired:
                browser_error='browser print timed out'
        # compatibility fallback for pasted HTML only
        if url.strip(): raise ToolUnavailableError('URL → PDF requires Chrome/Edge/Chromium on the Windows server. '+browser_error)
        from bs4 import BeautifulSoup
        from reportlab.lib.pagesizes import A4
        from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer
        from reportlab.lib.styles import getSampleStyleSheet
        soup=BeautifulSoup(html_text,'html.parser'); styles=getSampleStyleSheet(); story=[]
        for line in soup.get_text('\n').splitlines():
            if line.strip(): story.append(Paragraph(html_lib.escape(line.strip()),styles['BodyText'])); story.append(Spacer(1,6))
        SimpleDocTemplate(str(dst),pagesize=A4).build(story or [Paragraph(' ',styles['BodyText'])]); _finish_job(jid,started,dst,download_name='html.pdf',media_type='application/pdf',message='HTML converted to PDF using compatibility renderer.')
    except Exception as exc:_fail_job(jid,started,exc)


MAX_ARCHIVE_UNPACKED = 4 * 1024 * 1024 * 1024


def run_remove_file_password_job(jid: str, src: Path, dst: Path, password: str) -> None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        if not password: raise RuntimeError('Enter the current file password.')
        ext=src.suffix.lower(); cb(20,'Opening encrypted file',None)
        if ext=='.pdf':
            reader=_reader_with_password(src,password); writer=PdfWriter()
            for page in reader.pages: writer.add_page(page)
            with dst.open('wb') as f: writer.write(f)
            writer.close(); message='PDF password removed.'
        elif ext in {'.docx','.xlsx','.pptx'}:
            try: import msoffcrypto
            except Exception as exc: raise ToolUnavailableError('Encrypted Office password removal requires msoffcrypto-tool. Run INSTALL_WINDOWS.bat.') from exc
            with src.open('rb') as f:
                office=msoffcrypto.OfficeFile(f); office.load_key(password=password)
                with dst.open('wb') as out: office.decrypt(out)
            message='Office file password removed.'
        elif ext=='.zip':
            try: import pyzipper
            except Exception as exc: raise ToolUnavailableError('Encrypted ZIP password removal requires pyzipper. Run INSTALL_WINDOWS.bat.') from exc
            tmp=dst.parent/'_zip_extract'; tmp.mkdir(exist_ok=True)
            with pyzipper.AESZipFile(src) as z:
                if sum(i.file_size for i in z.infolist()) > MAX_ARCHIVE_UNPACKED: raise RuntimeError('This archive is too large to unpack safely.')
                z.extractall(tmp,pwd=password.encode())
            with zipfile.ZipFile(dst,'w',zipfile.ZIP_DEFLATED) as z:
                for p in tmp.rglob('*'):
                    if p.is_file(): z.write(p,p.relative_to(tmp))
            message='ZIP password removed and a new unencrypted ZIP was created.'
        elif ext=='.7z':
            try: import py7zr
            except Exception as exc: raise ToolUnavailableError('7z password removal requires py7zr. Run INSTALL_WINDOWS.bat.') from exc
            tmp=dst.parent/'_7z_extract'; tmp.mkdir(exist_ok=True)
            with py7zr.SevenZipFile(src,mode='r',password=password) as z:
                if (z.archiveinfo().uncompressed or 0) > MAX_ARCHIVE_UNPACKED: raise RuntimeError('This archive is too large to unpack safely.')
                z.extractall(tmp)
            with py7zr.SevenZipFile(dst,mode='w') as z: z.writeall(tmp,arcname='')
            message='7z password removed and a new unencrypted archive was created.'
        else: raise RuntimeError('Password removal is supported for PDF, modern Office (.docx/.xlsx/.pptx), ZIP and 7z files.')
        if not dst.exists() or dst.stat().st_size==0: raise RuntimeError('Password removal did not create an output file.')
        _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_unlocked{src.suffix}",media_type='application/octet-stream',message=message)
    except Exception as exc:_fail_job(jid,started,exc)

# --------------------------------- ROUTES ------------------------------------
_caps_cache: dict[str, Any] = {"at": 0.0, "caps": {}}


def capabilities() -> dict:
    if time.time() - _caps_cache["at"] < 300 and _caps_cache["caps"]:
        return _caps_cache["caps"]
    caps = _compute_capabilities()
    _caps_cache.update(at=time.time(), caps=caps)
    return caps


@app.get("/api/health")
def health():
    return {"ok": True, "app": APP_NAME, "version": APP_VERSION, "port": PORT, "workers": _executor._max_workers,
            "public_mode": settings.public_mode, "capabilities": capabilities()}


def _compute_capabilities() -> dict:
    import importlib.util
    ffmpeg_ok = bool(shutil.which("ffmpeg"))
    try:
        import imageio_ffmpeg
        ffmpeg_ok = ffmpeg_ok or bool(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:
        pass
    return {
            "microsoft_office": bool(os.name == "nt" and (shutil.which("powershell") or shutil.which("pwsh"))),
            "libreoffice": bool(shutil.which("soffice") or shutil.which("libreoffice") or Path(r"C:\Program Files\LibreOffice\program\soffice.exe").exists()),
            "builtin_docx_pdf": True,
            "pdf_word_editable": True,
            "pdf_word_layout": bool(importlib.util.find_spec("pdf2docx")),
            "pdf_password": True,
            "crop_pdf": True,
            "redact_pdf": True,
            "sign_pdf": True,
            "compare_pdf": True,
            "pdf_forms": True,
            "pdf_markdown": True,
            "pdf_powerpoint": bool(importlib.util.find_spec("pptx")),
            "pdf_excel": bool(importlib.util.find_spec("openpyxl")),
            "html_pdf": True,
            "ocr": bool(shutil.which("tesseract")),
            "pdfa": bool(shutil.which("gs") or shutil.which("gswin64c") or shutil.which("gswin32c")),
            "office_password_remove": bool(importlib.util.find_spec("msoffcrypto")),
            "zip_password_remove": bool(importlib.util.find_spec("pyzipper")),
            "sevenzip_password_remove": bool(importlib.util.find_spec("py7zr")),
            "ffmpeg": ffmpeg_ok,
    }


@app.post("/api/editor/open")
async def editor_open(file: UploadFile = File(...), password: str = Form("")):
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(400, "Upload a PDF file.")
    sid = uuid.uuid4().hex
    d = SESSIONS_ROOT / sid
    d.mkdir(parents=True)
    source = d / "source.pdf"
    current = d / "current.pdf"
    await _save_upload(file, source)
    try:
        inspect_pdf(source, password)
    except Exception:
        shutil.rmtree(d, ignore_errors=True)
        raise
    shutil.copy2(source, current)
    _sessions[sid] = {"dir": str(d), "filename": safe_name(file.filename, "document.pdf"), "password": password, "history": [], "version": 1,
                      "owner": current_ctx().get("vid", ""), "touched": time.time(), "opened_at": time.time()}
    return editor_info(sid)


@app.get("/api/editor/{sid}/info")
def editor_get_info(sid: str):
    return editor_info(sid)


@app.get("/api/editor/{sid}/page/{page}")
def editor_page(sid: str, page: int, dpi: int = 128):
    meta = _sessions.get(sid)
    if not meta:
        raise HTTPException(404, "Editor session not found")
    dpi = max(90, min(int(dpi), 220))
    cache = _cache_dir(sid) / f"page_{page}_{dpi}.png"
    if not cache.exists():
        cache.write_bytes(render_page_png(current_pdf(sid), page-1, dpi=dpi, password=meta.get("password", "")))
    return FileResponse(cache, media_type="image/png", headers={"Cache-Control": "private, max-age=31536000, immutable"})


@app.get("/api/editor/{sid}/thumb/{page}")
def editor_thumb(sid: str, page: int):
    meta = _sessions.get(sid)
    if not meta:
        raise HTTPException(404, "Editor session not found")
    cache = _cache_dir(sid) / f"thumb_{page}.jpg"
    if not cache.exists():
        raw = render_page_png(current_pdf(sid), page-1, dpi=64, password=meta.get("password", ""))
        with Image.open(io.BytesIO(raw)) as im:
            im = im.convert("RGB")
            im.thumbnail((190, 250), Image.Resampling.LANCZOS)
            im.save(cache, "JPEG", quality=72, optimize=True)
    return FileResponse(cache, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=31536000, immutable"})


@app.get("/api/editor/{sid}/spans/{page}")
def editor_spans(sid: str, page: int):
    meta = _sessions.get(sid)
    if not meta:
        raise HTTPException(404, "Editor session not found")
    cache = _cache_dir(sid) / f"spans_{page}.json"
    if cache.exists():
        return JSONResponse(json.loads(cache.read_text("utf-8")))
    payload = {"spans": extract_text_spans(current_pdf(sid), page-1, meta.get("password", ""))}
    cache.write_text(json.dumps(payload, ensure_ascii=False), "utf-8")
    return JSONResponse(payload, headers={"Cache-Control": "private, max-age=31536000, immutable"})


class ReplaceReq(BaseModel):
    page: int
    bbox: list[float]
    text: str
    font_size: float = 12
    color: str = "#000000"
    font: str | None = None
    origin: list[float] | None = None


@app.post("/api/editor/{sid}/replace")
def editor_replace(sid: str, r: ReplaceReq):
    sdir(sid); m = _sessions[sid]
    data = replace_text_rect(current_pdf(sid), r.page-1, r.bbox, r.text, font_size=r.font_size, color=rgb_from_hex(r.color), font_name=font_alias(r.font), origin=r.origin, password=m.get("password", ""))
    apply_bytes(sid, data)
    return editor_info(sid)


class TextReq(BaseModel):
    page: int
    x: float
    y: float
    text: str
    font_size: float = 14
    color: str = "#111827"
    width_pct: float = 45
    height_pct: float = 10


@app.post("/api/editor/{sid}/add-text")
def editor_add_text(sid: str, r: TextReq):
    sdir(sid); m = _sessions[sid]
    pw, ph = page_dimensions(current_pdf(sid), r.page-1, m.get("password", ""))
    data = add_text_box(current_pdf(sid), r.page-1, r.text, r.x*pw, r.y*ph, max(30, pw*r.width_pct/100), max(16, ph*r.height_pct/100), font_size=r.font_size, color=rgb_from_hex(r.color), password=m.get("password", ""))
    apply_bytes(sid, data)
    return editor_info(sid)


@app.post("/api/editor/{sid}/add-image")
async def editor_add_image(sid: str, file: UploadFile = File(...), page: int = Form(...), x: float = Form(...), y: float = Form(...), width_pct: float = Form(25)):
    sdir(sid); m = _sessions[sid]
    raw = await file.read(); await file.close()
    pw, ph = page_dimensions(current_pdf(sid), page-1, m.get("password", ""))
    width = pw*max(3, min(90, width_pct))/100
    height = min(ph*0.8, width*0.75)
    data = add_image_overlay(current_pdf(sid), page-1, raw, x*pw, y*ph, width, height, True, m.get("password", ""))
    apply_bytes(sid, data)
    return editor_info(sid)


class RectReq(BaseModel):
    page: int
    bbox: list[float]


@app.post("/api/editor/{sid}/highlight")
def editor_highlight(sid: str, r: RectReq):
    sdir(sid); m = _sessions[sid]
    apply_bytes(sid, highlight_rect(current_pdf(sid), r.page-1, r.bbox, m.get("password", "")))
    return editor_info(sid)


@app.post("/api/editor/{sid}/redact")
def editor_redact(sid: str, r: RectReq):
    sdir(sid); m = _sessions[sid]
    apply_bytes(sid, redact_rect(current_pdf(sid), r.page-1, r.bbox, m.get("password", "")))
    return editor_info(sid)


class RotateReq(BaseModel):
    page: int
    degrees: int


@app.post("/api/editor/{sid}/rotate")
def editor_rotate(sid: str, r: RotateReq):
    sdir(sid); m = _sessions[sid]
    apply_bytes(sid, rotate_pages(current_pdf(sid), [r.page-1], r.degrees, m.get("password", "")))
    return editor_info(sid)


class ReorderReq(BaseModel):
    spec: str


@app.post("/api/editor/{sid}/reorder")
def editor_reorder(sid: str, r: ReorderReq):
    sdir(sid); m = _sessions[sid]
    info = inspect_pdf(current_pdf(sid), m.get("password", ""))
    apply_bytes(sid, select_pages(current_pdf(sid), parse_page_spec(r.spec, info.pages), m.get("password", "")))
    return editor_info(sid)


@app.post("/api/editor/{sid}/undo")
def editor_undo(sid: str):
    sdir(sid); h = _sessions[sid].get("history", [])
    if h:
        p = Path(h.pop())
        shutil.copy2(p, current_pdf(sid))
        p.unlink(missing_ok=True)
        _bump_version(sid)
    return editor_info(sid)


@app.post("/api/editor/{sid}/reset")
def editor_reset(sid: str):
    shutil.copy2(source_pdf(sid), current_pdf(sid))
    for p in _sessions[sid].get("history", []):
        Path(p).unlink(missing_ok=True)
    _sessions[sid]["history"] = []
    _bump_version(sid)
    return editor_info(sid)


@app.get("/api/editor/{sid}/download")
def editor_download(sid: str):
    sdir(sid); name = f"{Path(_sessions[sid]['filename']).stem}_edited.pdf"
    m = _sessions[sid]
    ctx = current_ctx()
    try:
        src, cur = Path(m["dir"]) / "source.pdf", current_pdf(sid)
        activity.log(job_id=sid, person=ctx.get("person", ""), device=(ctx.get("vid") or "")[:8], ip=ctx.get("ip", ""),
                     browser=ctx.get("browser", ""), tool="Edit PDF", files=[m["filename"]],
                     in_bytes=src.stat().st_size if src.exists() else 0, out_bytes=cur.stat().st_size if cur.exists() else 0,
                     seconds=time.time() - m.get("opened_at", time.time()), status="done", ts=m.get("opened_at"))
    except Exception:
        pass
    return FileResponse(current_pdf(sid), media_type="application/pdf", filename=name)


@app.post("/api/compress/pdf")
async def compress_pdf(file: UploadFile = File(...), mode: str = Form("balanced"), password: str = Form("")):
    if mode not in {"lossless", "high", "balanced", "strong"}:
        raise HTTPException(400, "Unknown compression mode")
    jid, d = new_job("pdf", safe_name(file.filename, "document.pdf"))
    src = d / safe_name(file.filename, "input.pdf")
    dst = d / "output.pdf"
    await _save_upload(file, src)
    _submit(jid, run_pdf_job, src, dst, mode, password)
    return {"job_id": jid}


@app.post("/api/compress/pdf-batch")
async def compress_pdf_batch(files: list[UploadFile] = File(...), mode: str = Form("balanced"), password: str = Form("")):
    if mode not in {"lossless", "high", "balanced", "strong"}:
        raise HTTPException(400, "Unknown compression mode")
    if not files:
        raise HTTPException(400, "Choose at least one PDF.")
    if len(files) > 100:
        raise HTTPException(400, "You can compress up to 100 PDFs in one batch.")
    jid, d = new_job("pdf-batch", f"{len(files)} PDFs")
    sources: list[Path] = []
    in_dir = d / "input"
    out_dir = d / "output"
    in_dir.mkdir(parents=True, exist_ok=True)
    for i, file in enumerate(files, 1):
        name = safe_name(file.filename, f"document_{i}.pdf")
        if not name.lower().endswith(".pdf"):
            raise HTTPException(400, f"{name} is not a PDF file.")
        src = in_dir / f"{i:03d}_{name}"
        await _save_upload(file, src)
        sources.append(src)
    set_job(jid, total_files=len(sources), completed_files=0, results=[])
    _submit(jid, run_pdf_batch_job, sources, out_dir, mode, password)
    return {"job_id": jid, "files": len(sources)}


@app.post("/api/compress/video")
async def compress_video(
    file: UploadFile = File(...),
    mode: str = Form("balanced"),
    resolution: str = Form("source"),
):
    if mode not in {"fast", "high", "balanced", "smaller"}:
        raise HTTPException(400, "Unknown video mode")
    height_map = {"source": None, "1080": 1080, "720": 720, "480": 480}
    if resolution not in height_map:
        raise HTTPException(400, "Unknown video resolution")
    jid, d = new_job("video", safe_name(file.filename, "video.mp4"))
    suffix = Path(file.filename or ".mp4").suffix or ".mp4"
    src = d / f"input{suffix}"
    dst = d / "output.mp4"
    await _save_upload(file, src)
    _check_video_file(src)
    _submit(jid, run_video_job, src, dst, mode, height_map[resolution])
    return {"job_id": jid}


@app.get("/api/jobs/{jid}")
def get_job(jid: str):
    with _lock:
        if jid not in _jobs:
            raise HTTPException(404, "Job not found")
        j = dict(_jobs[jid])
    j.pop("output", None)
    j.pop("owner", None)
    j.pop("touched", None)
    if "original_size" in j:
        j["original_size_text"] = format_bytes(j["original_size"])
    if "output_size" in j:
        j["output_size_text"] = format_bytes(j["output_size"])
    if "saved_bytes" in j:
        j["saved_text"] = format_bytes(j["saved_bytes"])
    return j


@app.get("/api/jobs/{jid}/download")
def download_job(jid: str):
    with _lock:
        j = _jobs.get(jid)
    if not j or j.get("state") != "done" or not j.get("output"):
        raise HTTPException(404, "Output not ready")
    return FileResponse(j["output"], media_type=j.get("media_type") or "application/octet-stream", filename=j.get("download_name", "output"))


# Long-running utility endpoints use the same non-blocking job system.
@app.post("/api/tools/split")
async def tool_split(file: UploadFile = File(...), spec: str = Form("1"), password: str = Form("")):
    jid, d = new_job("split", safe_name(file.filename, "document.pdf")); src = d/safe_name(file.filename, "input.pdf"); dst=d/"pages.pdf"
    await _save_upload(file, src); _submit(jid, run_split_job, src, dst, spec, password); return {"job_id": jid}


@app.post("/api/tools/merge")
async def tool_merge(files: list[UploadFile] = File(...), password: str = Form("")):
    if len(files) < 2: raise HTTPException(400, "Choose at least two PDFs.")
    jid, d = new_job("merge", "merged.pdf"); paths=[]
    for i, f in enumerate(files, 1):
        p=d/f"{i:03d}_{safe_name(f.filename, f'document_{i}.pdf')}"; await _save_upload(f,p); paths.append(p)
    dst=d/"merged.pdf"; _submit(jid, run_merge_job, paths, dst, password); return {"job_id": jid}


@app.post("/api/tools/pdf-images")
async def tool_pdf_images(
    file: UploadFile = File(...), dpi: int = Form(300), image_format: str = Form("jpg"), quality: int = Form(95), output_mode: str = Form("pages"), password: str = Form("")
):
    if image_format.lower() not in {"jpg", "png"}:
        raise HTTPException(400, "Image format must be JPG or PNG")
    if output_mode not in {"pages", "extract"}:
        raise HTTPException(400, "Unknown PDF to image mode")
    jid,d=new_job("pdf-images",safe_name(file.filename,"document.pdf")); src=d/safe_name(file.filename,"input.pdf"); dst=d/"pages.zip"
    await _save_upload(file,src); _submit(jid,run_pdf_images_job,src,dst,dpi,image_format,quality,output_mode,password); return {"job_id":jid}


OFFICE_EXTS = {".doc", ".docx", ".rtf", ".odt", ".xls", ".xlsx", ".ods", ".csv", ".ppt", ".pptx", ".odp"}
OFFICE_MACRO_EXTS = {".docm", ".dotm", ".xlsm", ".xltm", ".pptm", ".potm"}


def _check_office_name(name: str | None) -> None:
    ext = Path(name or "").suffix.lower()
    if ext in OFFICE_MACRO_EXTS:
        if settings.public_mode:
            raise HTTPException(400, "Macro-enabled Office files are not accepted. Save the file as .docx, .xlsx or .pptx and try again.")
        return
    if ext not in OFFICE_EXTS:
        raise HTTPException(400, f"{safe_name(name or '', 'This file')} is not a supported Word, Excel or PowerPoint file.")


_VIDEO_MAGIC = (b"\x1a\x45\xdf\xa3", b"RIFF", b"FLV", b"\x00\x00\x01\xba", b"\x30\x26\xb2\x75")


def _check_video_file(path: Path) -> None:
    with path.open("rb") as fh:
        head = fh.read(16)
    ok = head[4:8] in {b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip"} or head.startswith(_VIDEO_MAGIC) or (len(head) > 0 and head[0] == 0x47)
    if not ok:
        path.unlink(missing_ok=True)
        raise HTTPException(400, "This does not look like a supported video file (MP4, MOV, MKV, WEBM, AVI).")


@app.post("/api/tools/office-pdf")
async def tool_office_pdf(file: UploadFile = File(...), engine: str = Form("auto")):
    if engine not in {"auto", "microsoft", "libreoffice", "builtin"}:
        raise HTTPException(400, "Unknown Office conversion engine")
    _check_office_name(file.filename)
    jid,d=new_job("office-pdf",safe_name(file.filename,"document.docx")); src=d/safe_name(file.filename,"input.docx"); dst=d/f"{src.stem}.pdf"
    await _save_upload(file,src); _submit(jid,run_office_pdf_job,src,dst,engine); return {"job_id":jid}


@app.post("/api/tools/office-pdf-batch")
async def tool_office_pdf_batch(files: list[UploadFile] = File(...), engine: str = Form("auto")):
    if not files:
        raise HTTPException(400, "Choose one or more Office documents.")
    if len(files) > 50:
        raise HTTPException(400, "Maximum 50 Office documents per batch.")
    if engine not in {"auto", "microsoft", "libreoffice", "builtin"}:
        raise HTTPException(400, "Unknown Office conversion engine")
    for f in files:
        _check_office_name(f.filename)
    jid,d=new_job("office-pdf-batch",f"{len(files)} Office documents")
    in_dir=d/"input"; out_dir=d/"output"; in_dir.mkdir(parents=True,exist_ok=True)
    paths=[]
    for i,f in enumerate(files,1):
        p=in_dir/f"{i:03d}_{safe_name(f.filename,f'document_{i}.docx')}"; await _save_upload(f,p); paths.append(p)
    set_job(jid,total_files=len(paths),completed_files=0,results=[])
    _submit(jid,run_office_pdf_batch_job,paths,out_dir,engine); return {"job_id":jid}


@app.post("/api/tools/pdf-word")
async def tool_pdf_word(file: UploadFile = File(...), mode: str = Form("auto"), password: str = Form("")):
    if mode not in {"auto", "layout", "editable", "visual"}:
        raise HTTPException(400, "Unknown PDF to Word mode")
    jid,d=new_job("pdf-word",safe_name(file.filename,"document.pdf")); src=d/safe_name(file.filename,"input.pdf"); dst=d/f"{src.stem}.docx"
    await _save_upload(file,src); _submit(jid,run_pdf_word_job,src,dst,mode,password); return {"job_id":jid}


@app.post("/api/tools/pdf-word-batch")
async def tool_pdf_word_batch(files: list[UploadFile] = File(...), mode: str = Form("auto"), password: str = Form("")):
    if not files:
        raise HTTPException(400, "Choose one or more PDFs.")
    if len(files) > 50:
        raise HTTPException(400, "Maximum 50 PDFs per batch.")
    if mode not in {"auto", "layout", "editable", "visual"}:
        raise HTTPException(400, "Unknown PDF to Word mode")
    jid,d=new_job("pdf-word-batch",f"{len(files)} PDFs"); in_dir=d/"input"; out_dir=d/"output"; in_dir.mkdir(parents=True,exist_ok=True)
    paths=[]
    for i,f in enumerate(files,1):
        p=in_dir/f"{i:03d}_{safe_name(f.filename,f'document_{i}.pdf')}"; await _save_upload(f,p); paths.append(p)
    set_job(jid,total_files=len(paths),completed_files=0,results=[])
    _submit(jid,run_pdf_word_batch_job,paths,out_dir,mode,password); return {"job_id":jid}


@app.post("/api/tools/text-pdf")
async def tool_text_pdf(text: str = Form(...)):
    jid,d=new_job("text-pdf","text_document.pdf"); dst=d/"text_document.pdf"
    _submit(jid,run_text_pdf_job,text,dst); return {"job_id":jid}


@app.post("/api/tools/images-pdf")
async def tool_images_pdf(
    files: list[UploadFile] = File(...),
    merge: bool = Form(True),
    page_size: str = Form("fit"),
    orientation: str = Form("auto"),
    margin: str = Form("none"),
    order: str = Form("selected"),
):
    if not files:
        raise HTTPException(400,"Choose one or more images.")
    if len(files) > 200:
        raise HTTPException(400,"Maximum 200 images per batch.")
    if page_size not in {"fit","a4","letter"} or orientation not in {"auto","portrait","landscape"} or margin not in {"none","small","big"} or order not in {"selected","name"}:
        raise HTTPException(400,"Invalid Image to PDF option.")
    jid,d=new_job("images-pdf", "images_combined.pdf" if merge else f"{len(files)} image PDFs")
    paths=[]
    for i,f in enumerate(files,1):
        p=d/f"{i:03d}_{safe_name(f.filename,f'image_{i}.png')}"; await _save_upload(f,p); paths.append(p)
    dst=d/"images_combined.pdf"
    _submit(jid,run_images_pdf_job,paths,dst,merge,page_size,orientation,margin,order)
    return {"job_id":jid}


@app.post("/api/tools/remove-pages")
async def tool_remove_pages(file: UploadFile = File(...), spec: str = Form(...), password: str = Form("")):
    jid,d=new_job("remove-pages",safe_name(file.filename,"document.pdf"));src=d/safe_name(file.filename,"input.pdf");dst=d/"pages_removed.pdf"
    await _save_upload(file,src);_submit(jid,run_remove_pages_job,src,dst,spec,password);return {"job_id":jid}

@app.post("/api/tools/rotate-pdf")
async def tool_rotate_pdf(file: UploadFile = File(...), degrees: int = Form(90), spec: str = Form(""), password: str = Form("")):
    if degrees not in {90,180,270}: raise HTTPException(400,"Rotation must be 90, 180 or 270 degrees")
    jid,d=new_job("rotate-pdf",safe_name(file.filename,"document.pdf"));src=d/safe_name(file.filename,"input.pdf");dst=d/"rotated.pdf"
    await _save_upload(file,src);_submit(jid,run_rotate_pdf_job,src,dst,degrees,spec,password);return {"job_id":jid}

@app.post("/api/tools/page-numbers")
async def tool_page_numbers(file: UploadFile = File(...), position: str = Form("bottom-center"), start_number: int = Form(1), font_size: int = Form(11), password: str = Form("")):
    if position not in {"top-left","top-center","top-right","bottom-left","bottom-center","bottom-right"}: raise HTTPException(400,"Invalid page-number position")
    jid,d=new_job("page-numbers",safe_name(file.filename,"document.pdf"));src=d/safe_name(file.filename,"input.pdf");dst=d/"numbered.pdf"
    await _save_upload(file,src);_submit(jid,run_page_numbers_job,src,dst,position,start_number,max(7,min(font_size,32)),password);return {"job_id":jid}

@app.post("/api/tools/watermark")
async def tool_watermark(file: UploadFile = File(...), text: str = Form(...), opacity: float = Form(0.22), font_size: int = Form(42), password: str = Form("")):
    jid,d=new_job("watermark",safe_name(file.filename,"document.pdf"));src=d/safe_name(file.filename,"input.pdf");dst=d/"watermarked.pdf"
    await _save_upload(file,src);_submit(jid,run_watermark_job,src,dst,text,opacity,max(12,min(font_size,120)),password);return {"job_id":jid}

@app.post("/api/tools/protect-pdf")
async def tool_protect_pdf(file: UploadFile = File(...), password: str = Form(...), current_password: str = Form("")):
    jid,d=new_job("protect-pdf",safe_name(file.filename,"document.pdf"));src=d/safe_name(file.filename,"input.pdf");dst=d/"protected.pdf"
    await _save_upload(file,src);_submit(jid,run_protect_pdf_job,src,dst,password,current_password);return {"job_id":jid}

@app.post("/api/tools/unlock-pdf")
async def tool_unlock_pdf(file: UploadFile = File(...), password: str = Form("")):
    jid,d=new_job("unlock-pdf",safe_name(file.filename,"document.pdf"));src=d/safe_name(file.filename,"input.pdf");dst=d/"unlocked.pdf"
    await _save_upload(file,src);_submit(jid,run_unlock_pdf_job,src,dst,password);return {"job_id":jid}

@app.post("/api/tools/repair-pdf")
async def tool_repair_pdf(file: UploadFile = File(...), password: str = Form("")):
    jid,d=new_job("repair-pdf",safe_name(file.filename,"document.pdf"));src=d/safe_name(file.filename,"input.pdf");dst=d/"repaired.pdf"
    await _save_upload(file,src);_submit(jid,run_repair_pdf_job,src,dst,password);return {"job_id":jid}



@app.post("/api/tools/crop-pdf")
async def tool_crop_pdf(file: UploadFile = File(...), left: float = Form(0), top: float = Form(0), right: float = Form(0), bottom: float = Form(0), spec: str = Form(""), password: str = Form("")):
    jid,d=new_job("crop-pdf",safe_name(file.filename,"document.pdf")); src=d/safe_name(file.filename,"input.pdf"); dst=d/"cropped.pdf"
    await _save_upload(file,src); _submit(jid,run_crop_pdf_job,src,dst,left,top,right,bottom,spec,password); return {"job_id":jid}

@app.post("/api/tools/redact-text")
async def tool_redact_text(file: UploadFile = File(...), text: str = Form(...), password: str = Form("")):
    jid,d=new_job("redact-pdf",safe_name(file.filename,"document.pdf")); src=d/safe_name(file.filename,"input.pdf"); dst=d/"redacted.pdf"
    await _save_upload(file,src); _submit(jid,run_redact_text_job,src,dst,text,password); return {"job_id":jid}

@app.post("/api/tools/sign-text")
async def tool_sign_text(file: UploadFile = File(...), signature: str = Form(...), page: int = Form(1), x: float = Form(10), y: float = Form(90), size: float = Form(24), password: str = Form("")):
    jid,d=new_job("sign-pdf",safe_name(file.filename,"document.pdf")); src=d/safe_name(file.filename,"input.pdf"); dst=d/"signed.pdf"
    await _save_upload(file,src); _submit(jid,run_sign_text_job,src,dst,signature,page,x,y,size,password); return {"job_id":jid}

@app.post("/api/tools/pdf-markdown")
async def tool_pdf_markdown(file: UploadFile = File(...), password: str = Form("")):
    jid,d=new_job("pdf-markdown",safe_name(file.filename,"document.pdf")); src=d/safe_name(file.filename,"input.pdf"); dst=d/"document.md"
    await _save_upload(file,src); _submit(jid,run_pdf_markdown_job,src,dst,password); return {"job_id":jid}

@app.post("/api/tools/pdf-powerpoint")
async def tool_pdf_powerpoint(file: UploadFile = File(...), password: str = Form(""), dpi: int = Form(180)):
    jid,d=new_job("pdf-powerpoint",safe_name(file.filename,"document.pdf")); src=d/safe_name(file.filename,"input.pdf"); dst=d/"document.pptx"
    await _save_upload(file,src); _submit(jid,run_pdf_pptx_job,src,dst,max(120,min(300,dpi)),password); return {"job_id":jid}

@app.post("/api/tools/pdf-excel")
async def tool_pdf_excel(file: UploadFile = File(...), password: str = Form("")):
    jid,d=new_job("pdf-excel",safe_name(file.filename,"document.pdf")); src=d/safe_name(file.filename,"input.pdf"); dst=d/"document.xlsx"
    await _save_upload(file,src); _submit(jid,run_pdf_excel_job,src,dst,password); return {"job_id":jid}

@app.post("/api/tools/compare-pdf")
async def tool_compare_pdf(left: UploadFile = File(...), right: UploadFile = File(...), password_left: str = Form(""), password_right: str = Form("")):
    jid,d=new_job("compare-pdf","PDF comparison"); lp=d/f"left_{safe_name(left.filename,'left.pdf')}"; rp=d/f"right_{safe_name(right.filename,'right.pdf')}"; dst=d/"compare.html"
    await _save_upload(left,lp); await _save_upload(right,rp); _submit(jid,run_compare_pdf_job,lp,rp,dst,password_left,password_right); return {"job_id":jid}

@app.post("/api/tools/pdf-forms")
async def tool_pdf_forms(file: UploadFile = File(...), values: str = Form("{}"), password: str = Form("")):
    jid,d=new_job("pdf-forms",safe_name(file.filename,"document.pdf")); src=d/safe_name(file.filename,"input.pdf"); dst=d/"filled_form.pdf"
    await _save_upload(file,src); _submit(jid,run_forms_job,src,dst,values,password); return {"job_id":jid}

@app.post("/api/tools/pdfa")
async def tool_pdfa(file: UploadFile = File(...), level: str = Form("2b"), password: str = Form("")):
    if level not in {"1b","2b","3b"}: raise HTTPException(400,"PDF/A level must be 1b, 2b or 3b")
    jid,d=new_job("pdfa",safe_name(file.filename,"document.pdf")); src=d/safe_name(file.filename,"input.pdf"); dst=d/"archive.pdf"
    await _save_upload(file,src); _submit(jid,run_pdfa_job,src,dst,level,password); return {"job_id":jid}

@app.post("/api/tools/ocr-pdf")
async def tool_ocr_pdf(file: UploadFile = File(...), language: str = Form("eng"), dpi: int = Form(220), password: str = Form("")):
    if not re.fullmatch(r"[A-Za-z0-9_+.-]{2,32}",language): raise HTTPException(400,"Invalid OCR language code")
    jid,d=new_job("ocr-pdf",safe_name(file.filename,"document.pdf")); src=d/safe_name(file.filename,"input.pdf"); dst=d/"ocr.pdf"
    await _save_upload(file,src); _submit(jid,run_ocr_pdf_job,src,dst,language,dpi,password); return {"job_id":jid}

@app.post("/api/tools/html-pdf")
async def tool_html_pdf(html: str = Form(""), url: str = Form("")):
    jid,d=new_job("html-pdf","webpage.pdf"); dst=d/"webpage.pdf"; _submit(jid,run_html_pdf_job,html,url,dst); return {"job_id":jid}

@app.post("/api/tools/remove-file-password")
async def tool_remove_file_password(file: UploadFile = File(...), password: str = Form(...)):
    name=safe_name(file.filename,"encrypted_file"); jid,d=new_job("remove-file-password",name); src=d/name; dst=d/f"{Path(name).stem}_unlocked{Path(name).suffix}"
    await _save_upload(file,src); _submit(jid,run_remove_file_password_job,src,dst,password); return {"job_id":jid}

@app.post("/api/tools/image-convert")
async def tool_image_convert(file: UploadFile = File(...), target: str = Form("PNG"), quality: int = Form(95)):
    target=target.upper(); ext={"JPEG":"jpg","JPG":"jpg","PNG":"png","WEBP":"webp","BMP":"bmp"}.get(target)
    if not ext: raise HTTPException(400,"Unsupported output format.")
    jid,d=new_job("image-convert",safe_name(file.filename,"image.png")); src=d/safe_name(file.filename,"input.png"); dst=d/f"converted.{ext}"
    await _save_upload(file,src); _submit(jid,run_image_convert_job,src,dst,target,quality); return {"job_id":jid}


@app.exception_handler(PdfEngineError)
def pdf_error(_: Request, exc: PdfEngineError):
    return JSONResponse({"detail": str(exc)}, status_code=400)


@app.exception_handler(ToolUnavailableError)
def tool_error(_: Request, exc: ToolUnavailableError):
    return JSONResponse({"detail": str(exc)}, status_code=503)


# ------------------------------ ACCOUNTS & BILLING ------------------------------
class SignupReq(BaseModel):
    email: str
    password: str
    name: str = ""


class LoginReq(BaseModel):
    email: str
    password: str


class PasswordReq(BaseModel):
    current: str
    new: str


class OrderReq(BaseModel):
    plan: str


class VerifyReq(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str


def _login_response(user: accounts.User) -> JSONResponse:
    token = accounts.create_session(user)
    resp = JSONResponse({"ok": True, "user": user.public()})
    resp.set_cookie(SESSION_COOKIE, token, max_age=accounts.SESSION_DAYS * 86400, httponly=True, samesite="lax", secure=settings.secure_cookies)
    return resp


def _require_user() -> accounts.User:
    user = current_ctx().get("user")
    if not user:
        raise HTTPException(401, "Please log in first.")
    return user


@app.exception_handler(accounts.AuthError)
def auth_error(_: Request, exc: accounts.AuthError):
    return JSONResponse({"detail": str(exc)}, status_code=400)


@app.post("/api/auth/signup")
def auth_signup(r: SignupReq):
    return _login_response(accounts.create_user(r.email, r.password, r.name))


@app.post("/api/auth/login")
def auth_login(r: LoginReq):
    return _login_response(accounts.authenticate(r.email, r.password))


@app.post("/api/auth/logout")
def auth_logout(request: Request):
    accounts.delete_session(request.cookies.get(SESSION_COOKIE))
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(SESSION_COOKIE)
    return resp


@app.get("/api/auth/me")
def auth_me():
    ctx = current_ctx()
    user, plan = ctx.get("user"), ctx.get("plan") or settings.free_plan
    return {"user": user.public() if user else None, "plan": plan.name}


@app.post("/api/auth/change-password")
def auth_change_password(r: PasswordReq):
    accounts.change_password(_require_user(), r.current, r.new)
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(SESSION_COOKIE)
    return resp


@app.post("/api/billing/order")
def billing_order(r: OrderReq):
    user = _require_user()
    order = accounts.create_order(user, r.plan)
    order.update({"name": settings.site_name, "email": user.email, "user_name": user.name})
    return order


@app.post("/api/billing/verify")
def billing_verify(r: VerifyReq):
    until = accounts.verify_checkout(_require_user(), r.razorpay_order_id, r.razorpay_payment_id, r.razorpay_signature)
    return {"ok": True, "premium_until": until}


@app.post("/api/billing/webhook")
async def billing_webhook(request: Request):
    raw = await request.body()
    try:
        accounts.handle_webhook(raw, request.headers.get("x-razorpay-signature", ""))
    except accounts.AuthError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=400)
    return {"ok": True}


# ------------------------------ CLEANUP ------------------------------
def _cleanup_loop() -> None:
    while True:
        time.sleep(300)
        try:
            cutoff = time.time() - settings.file_retention_minutes * 60
            stale_jobs, stale_sessions = [], []
            with _lock:
                for jid, j in list(_jobs.items()):
                    last = max(j.get("updated_at", 0), j.get("touched", 0))
                    running = j.get("state") in {"queued", "running"}
                    if (not running and last < cutoff) or last < time.time() - 12 * 3600:
                        stale_jobs.append(jid); _jobs.pop(jid, None)
                for sid, m in list(_sessions.items()):
                    if m.get("touched", 0) < cutoff:
                        stale_sessions.append(m.get("dir")); _sessions.pop(sid, None)
            for jid in stale_jobs:
                shutil.rmtree(JOBS_ROOT / jid, ignore_errors=True)
            for d in stale_sessions:
                if d:
                    shutil.rmtree(d, ignore_errors=True)
            # orphan folders (e.g. from a previous run)
            for root in (JOBS_ROOT, SESSIONS_ROOT):
                for p in root.iterdir():
                    try:
                        if p.name not in _jobs and p.name not in _sessions and p.stat().st_mtime < cutoff:
                            shutil.rmtree(p, ignore_errors=True)
                    except Exception:
                        pass
        except Exception:
            pass


threading.Thread(target=_cleanup_loop, name="sv-cleanup", daemon=True).start()

# Page routes are registered last so /api routes always win.
import admin  # noqa: E402

admin.register(app, current=current_ctx, rate_check=_rate_check, client_ip=client_ip)
web.register(app, current=current_ctx, capabilities=capabilities)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=settings.host, port=settings.port, reload=False, workers=1, access_log=False,
                proxy_headers=settings.trust_proxy_headers, forwarded_allow_ips="127.0.0.1" if settings.trust_proxy_headers else None)
