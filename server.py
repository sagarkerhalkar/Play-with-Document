from __future__ import annotations

import io
import json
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
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from PIL import Image, ImageOps
from pypdf import PdfWriter

from app_services import ToolUnavailableError, compress_video_with_progress, convert_office_to_pdf, format_bytes
from pdf_engine import (
    PdfEngineError, add_image_overlay, add_text_box, extract_text_spans, highlight_rect,
    inspect_pdf, lossless_optimize_pdf, page_dimensions, parse_page_spec, redact_rect,
    render_page_png, replace_text_rect, rotate_pages, select_pages, smart_compress_pdf,
)

APP_NAME = "Next Topper Studio"
APP_VERSION = "5.0"
PORT = 3462
ROOT = Path(__file__).resolve().parent
DATA_ROOT = Path(tempfile.gettempdir()) / "nexttopper_studio_v5"
SESSIONS_ROOT = DATA_ROOT / "sessions"
JOBS_ROOT = DATA_ROOT / "jobs"
for p in (SESSIONS_ROOT, JOBS_ROOT): p.mkdir(parents=True, exist_ok=True)

app = FastAPI(title=APP_NAME, version=APP_VERSION)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
_sessions: dict[str, dict[str, Any]] = {}
_jobs: dict[str, dict[str, Any]] = {}
_lock = threading.RLock()
_executor = ThreadPoolExecutor(max_workers=max(2, min(4, (os.cpu_count() or 4) // 2 or 2)))


def _cleanup_stale(root: Path, older_than_hours: int = 18) -> None:
    cutoff = time.time() - older_than_hours * 3600
    for p in root.iterdir():
        try:
            if p.is_dir() and p.stat().st_mtime < cutoff: shutil.rmtree(p, ignore_errors=True)
        except Exception: pass

_cleanup_stale(SESSIONS_ROOT); _cleanup_stale(JOBS_ROOT)


def safe_name(name: str, default: str) -> str:
    name = Path(name or default).name
    return re.sub(r"[^A-Za-z0-9._ -]+", "_", name)[:140] or default


def rgb_from_hex(value: str) -> tuple[float, float, float]:
    value = (value or "#000000").lstrip("#")
    try: return tuple(int(value[i:i+2], 16) / 255 for i in (0, 2, 4))
    except Exception: return (0, 0, 0)


def font_alias(source: str | None) -> str:
    name = (source or "").lower(); bold = any(x in name for x in ("bold", "black", "semibold")); italic = any(x in name for x in ("italic", "oblique"))
    if "times" in name or "serif" in name: return "tibi" if bold and italic else "tibo" if bold else "tiit" if italic else "tiro"
    if "cour" in name or "mono" in name or "consol" in name: return "cobi" if bold and italic else "cobo" if bold else "coit" if italic else "cour"
    return "hebi" if bold and italic else "hebo" if bold else "heit" if italic else "helv"


async def _save_upload(file: UploadFile, dest: Path, chunk_size: int = 8 * 1024 * 1024) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("wb") as out:
        while True:
            chunk = await file.read(chunk_size)
            if not chunk: break
            out.write(chunk)
    await file.close(); return dest


def sdir(sid: str) -> Path:
    if sid not in _sessions: raise HTTPException(404, "Editor session not found. Re-open the PDF.")
    return Path(_sessions[sid]["dir"])

def current_pdf(sid: str) -> Path: return sdir(sid) / "current.pdf"
def source_pdf(sid: str) -> Path: return sdir(sid) / "source.pdf"


def _cache_dir(sid: str) -> Path:
    d = sdir(sid) / "cache" / str(_sessions[sid].get("version", 1)); d.mkdir(parents=True, exist_ok=True); return d


def _bump_version(sid: str) -> int:
    meta = _sessions[sid]; meta["version"] = int(meta.get("version", 1)) + 1
    cache_root = sdir(sid) / "cache"
    try:
        versions = sorted([p for p in cache_root.iterdir() if p.is_dir()], key=lambda p: p.stat().st_mtime)
        for old in versions[:-2]: shutil.rmtree(old, ignore_errors=True)
    except Exception: pass
    return meta["version"]


def snapshot(sid: str) -> None:
    d=sdir(sid); hist=d/"history"; hist.mkdir(exist_ok=True); p=hist/f"{time.time_ns()}.pdf"; shutil.copy2(current_pdf(sid),p)
    h=_sessions[sid].setdefault("history",[]); h.append(str(p))
    while len(h)>12:
        try: Path(h.pop(0)).unlink(missing_ok=True)
        except Exception: pass


def apply_bytes(sid: str, data: bytes) -> None:
    snapshot(sid); tmp=sdir(sid)/"current.next.pdf"; tmp.write_bytes(data); os.replace(tmp,current_pdf(sid)); _bump_version(sid)


def editor_info(sid: str) -> dict:
    meta=_sessions[sid]; info=inspect_pdf(current_pdf(sid),meta.get("password",""))
    return {"sid":sid,"filename":meta["filename"],"pages":info.pages,"size":info.size_bytes,"size_text":format_bytes(info.size_bytes),"undo":len(meta.get("history",[])),"version":int(meta.get("version",1))}


def set_job(job_id: str, **kwargs: Any) -> None:
    with _lock:
        if job_id in _jobs: _jobs[job_id].update(kwargs); _jobs[job_id]["updated_at"]=time.time()


def new_job(kind: str, filename: str) -> tuple[str, Path]:
    jid=uuid.uuid4().hex; d=JOBS_ROOT/jid; d.mkdir(parents=True,exist_ok=True)
    with _lock: _jobs[jid]={"id":jid,"kind":kind,"filename":filename,"state":"queued","progress":0,"stage":"Queued","elapsed":0.0,"eta":None,"created_at":time.time(),"updated_at":time.time()}
    return jid,d


def _job_progress(jid: str, started: float):
    def cb(pct:int,stage:str,eta:float|None=None):
        pct=max(0,min(100,int(pct)))
        if eta is None and 3<=pct<100:
            elapsed=max(.01,time.time()-started); eta=max(0.0,elapsed*(100-pct)/max(1,pct))
        set_job(jid,state="running",progress=pct,stage=stage,elapsed=round(time.time()-started,1),eta=None if eta is None else round(eta,1))
    return cb


def _finish_job(jid: str, started: float, output: Path, *, original_size: int|None=None, message: str="Complete", download_name: str|None=None, media_type: str|None=None, **extra: Any) -> None:
    payload={"state":"done","progress":100,"stage":"Complete","elapsed":round(time.time()-started,1),"eta":0.0,"output":str(output),"output_size":output.stat().st_size if output.exists() else 0,"message":message,"download_name":download_name or output.name,"media_type":media_type or "application/octet-stream"}
    if original_size is not None:
        payload["original_size"]=original_size; payload["saved_bytes"]=max(0,original_size-payload["output_size"]); payload["saved_percent"]=round(payload["saved_bytes"]/original_size*100 if original_size else 0.0,1)
    payload.update(extra); set_job(jid,**payload)

def _fail_job(jid: str, started: float, exc: Exception) -> None: set_job(jid,state="error",stage="Failed",error=str(exc),elapsed=round(time.time()-started,1),eta=None)
def _submit(jid: str, fn: Callable[..., None], *args: Any) -> None: _executor.submit(fn,jid,*args)


def run_pdf_job(jid:str,src:Path,dst:Path,mode:str,password:str)->None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        cb(2,"Reading PDF",None)
        if mode=="lossless":
            cb(10,"Lossless structural optimization",None); r=lossless_optimize_pdf(src,password=password,verify_visual=False,profile="fast"); cb(92,"Writing optimized PDF",None); dst.write_bytes(r.data); replaced=0
        else:
            def smart_cb(p:int,stage:str): cb(p,stage,None)
            r=smart_compress_pdf(src,mode=mode,password=password,progress=smart_cb); dst.write_bytes(r.data); replaced=r.replaced_images
        original=src.stat().st_size; output=dst.stat().st_size; saved=max(0,original-output); saved_pct=saved/original*100 if original else 0; meaningful=saved>=524288 or saved_pct>=2.0
        message="Compression completed." if meaningful else "This PDF is already efficiently encoded at this quality level. Try Balanced or Strong only if a smaller file is more important than preserving the current image quality."
        _finish_job(jid,started,dst,original_size=original,message=message,download_name=f"{src.stem}_compressed.pdf",media_type="application/pdf",meaningful=meaningful,replaced_images=replaced)
    except Exception as exc: _fail_job(jid,started,exc)


def run_video_job(jid:str,src:Path,dst:Path,mode:str)->None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        result=compress_video_with_progress(src,dst,mode=mode,progress=cb); original=result["source_size"]; meaningful=(original-result["output_size"])>=1024*1024 or result["saved_percent"]>=5
        message="Video compression completed." if meaningful else "The source video was already highly compressed; this profile produced limited additional saving."
        _finish_job(jid,started,dst,original_size=original,message=message,download_name=f"{src.stem}_compressed.mp4",media_type="video/mp4",encoder=result["encoder"],meaningful=meaningful,width=result.get("width",0),height=result.get("height",0))
    except Exception as exc: _fail_job(jid,started,exc)


def run_split_job(jid:str,src:Path,dst:Path,spec:str)->None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        cb(10,"Reading page map",None); info=inspect_pdf(src); pages=parse_page_spec(spec,info.pages); cb(45,f"Selecting {len(pages)} page(s)",None); dst.write_bytes(select_pages(src,pages)); cb(95,"Finalizing PDF",0.0)
        _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_pages.pdf",media_type="application/pdf",message="Pages extracted successfully.")
    except Exception as exc:_fail_job(jid,started,exc)


def run_merge_job(jid:str,sources:list[Path],dst:Path)->None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        writer=PdfWriter(); total=max(1,len(sources))
        for i,p in enumerate(sources,1): cb(5+int(i/total*80),f"Adding PDF {i} of {total}",None); writer.append(str(p))
        with dst.open("wb") as out: writer.write(out)
        writer.close(); cb(96,"Finalizing merged PDF",0.0); _finish_job(jid,started,dst,original_size=sum(p.stat().st_size for p in sources),download_name="merged.pdf",media_type="application/pdf",message=f"Merged {len(sources)} PDF files.")
    except Exception as exc:_fail_job(jid,started,exc)


def run_pdf_images_job(jid:str,src:Path,dst:Path,dpi:int)->None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        info=inspect_pdf(src)
        with zipfile.ZipFile(dst,"w",zipfile.ZIP_DEFLATED) as z:
            for i in range(info.pages): cb(5+int((i+1)/max(1,info.pages)*88),f"Rendering page {i+1} of {info.pages}",None); z.writestr(f"page_{i+1:04d}.png",render_page_png(src,i,max(100,min(int(dpi),600))))
        cb(97,"Finalizing ZIP",0.0); _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}_images.zip",media_type="application/zip",message=f"Exported {info.pages} page(s) as PNG.")
    except Exception as exc:_fail_job(jid,started,exc)


def run_office_pdf_job(jid:str,src:Path,dst:Path)->None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        cb(10,"Starting LibreOffice",None); out=convert_office_to_pdf(src,dst.parent); cb(90,"Copying converted PDF",None)
        if out.resolve()!=dst.resolve(): shutil.copy2(out,dst)
        cb(98,"Finalizing",0.0); _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}.pdf",media_type="application/pdf",message="Office document converted to PDF.")
    except Exception as exc:_fail_job(jid,started,exc)


def run_pdf_word_job(jid:str,src:Path,dst:Path)->None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        cb(8,"Inspecting PDF",None); pages=inspect_pdf(src).pages; cb(15,f"Reconstructing {pages} page(s) into Word",None); script="from pdf2docx import parse; import sys; parse(sys.argv[1], sys.argv[2])"
        proc=subprocess.run([sys.executable,"-c",script,str(src),str(dst)],capture_output=True,text=True,timeout=1800)
        if proc.returncode!=0 or not dst.exists() or dst.stat().st_size==0: raise RuntimeError((proc.stderr or proc.stdout or "PDF to Word conversion failed")[-4000:])
        cb(96,"Finalizing Word document",0.0); _finish_job(jid,started,dst,original_size=src.stat().st_size,download_name=f"{src.stem}.docx",media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",message="PDF converted to Word. Complex PDFs may require minor layout cleanup in Word.")
    except Exception as exc:_fail_job(jid,started,exc)


def run_text_pdf_job(jid:str,text:str,dst:Path)->None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        cb(20,"Building document",None); from reportlab.lib.pagesizes import A4; from reportlab.lib.styles import getSampleStyleSheet; from reportlab.platypus import Paragraph,SimpleDocTemplate,Spacer; from reportlab.lib.units import mm
        styles=getSampleStyleSheet(); story=[]; lines=text.splitlines() or [""]
        for i,line in enumerate(lines):
            safe=(line.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")) or "&nbsp;"; story.extend([Paragraph(safe,styles["BodyText"]),Spacer(1,2*mm)])
            if i%20==0: cb(min(85,20+int((i+1)/max(1,len(lines))*65)),"Laying out text",None)
        SimpleDocTemplate(str(dst),pagesize=A4,rightMargin=18*mm,leftMargin=18*mm,topMargin=18*mm,bottomMargin=18*mm).build(story); cb(98,"Finalizing PDF",0.0); _finish_job(jid,started,dst,message="Text converted to PDF.",download_name="text_document.pdf",media_type="application/pdf")
    except Exception as exc:_fail_job(jid,started,exc)


def run_images_pdf_job(jid:str,sources:list[Path],dst:Path)->None:
    started=time.time(); cb=_job_progress(jid,started); opened=[]
    try:
        total=max(1,len(sources))
        for i,p in enumerate(sources,1):
            cb(5+int(i/total*70),f"Preparing image {i} of {total}",None); im=ImageOps.exif_transpose(Image.open(p))
            if im.mode in ("RGBA","LA"): bg=Image.new("RGB",im.size,"white"); bg.paste(im.convert("RGB"),mask=im.getchannel("A")); im.close(); im=bg
            elif im.mode!="RGB": im=im.convert("RGB")
            opened.append(im)
        cb(85,"Writing PDF",None)
        if not opened: raise RuntimeError("No valid images were uploaded.")
        opened[0].save(dst,"PDF",resolution=150.0,save_all=True,append_images=opened[1:]); cb(98,"Finalizing",0.0); _finish_job(jid,started,dst,original_size=sum(p.stat().st_size for p in sources),message=f"Combined {len(opened)} image(s) into PDF.",download_name="images_combined.pdf",media_type="application/pdf")
    except Exception as exc:_fail_job(jid,started,exc)
    finally:
        for im in opened:
            try: im.close()
            except Exception: pass


def run_image_convert_job(jid:str,src:Path,dst:Path,target:str,quality:int)->None:
    started=time.time(); cb=_job_progress(jid,started)
    try:
        cb(20,"Reading image",None)
        with Image.open(src) as im0:
            im=ImageOps.exif_transpose(im0); target=target.upper(); save_kwargs={}
            if target in {"JPEG","JPG"}:
                target="JPEG"
                if im.mode in ("RGBA","LA"): bg=Image.new("RGB",im.size,"white"); bg.paste(im.convert("RGB"),mask=im.getchannel("A")); im=bg
                elif im.mode!="RGB": im=im.convert("RGB")
                save_kwargs={"quality":int(quality),"optimize":True,"subsampling":0 if quality>=92 else 2}
            elif target=="WEBP": save_kwargs={"quality":int(quality),"method":4}
            elif target=="PNG": save_kwargs={"optimize":True,"compress_level":7}
            elif target=="BMP":
                if im.mode not in {"RGB","L"}: im=im.convert("RGB")
            else: raise RuntimeError("Unsupported output format.")
            cb(65,f"Encoding {target}",None); im.save(dst,format=target,**save_kwargs)
        cb(98,"Finalizing image",0.0); mime={"JPEG":"image/jpeg","PNG":"image/png","WEBP":"image/webp","BMP":"image/bmp"}[target]; _finish_job(jid,started,dst,original_size=src.stat().st_size,message=f"Image converted to {target}.",download_name=dst.name,media_type=mime)
    except Exception as exc:_fail_job(jid,started,exc)

@app.get("/")
def home(): return FileResponse(ROOT/"static"/"index.html")
@app.get("/api/health")
def health(): return {"ok":True,"app":APP_NAME,"version":APP_VERSION,"port":PORT,"workers":_executor._max_workers}

@app.post("/api/editor/open")
async def editor_open(file:UploadFile=File(...),password:str=Form("")):
    if not (file.filename or "").lower().endswith(".pdf"): raise HTTPException(400,"Upload a PDF file.")
    sid=uuid.uuid4().hex; d=SESSIONS_ROOT/sid; d.mkdir(parents=True); source=d/"source.pdf"; current=d/"current.pdf"; original_name=safe_name(file.filename,"document.pdf"); await _save_upload(file,source)
    try: inspect_pdf(source,password)
    except Exception: shutil.rmtree(d,ignore_errors=True); raise
    shutil.copy2(source,current); _sessions[sid]={"dir":str(d),"filename":original_name,"password":password,"history":[],"version":1}; return editor_info(sid)
@app.get("/api/editor/{sid}/info")
def editor_get_info(sid:str): return editor_info(sid)
@app.get("/api/editor/{sid}/page/{page}")
def editor_page(sid:str,page:int,dpi:int=128):
    meta=_sessions.get(sid)
    if not meta: raise HTTPException(404,"Editor session not found")
    dpi=max(90,min(int(dpi),220)); cache=_cache_dir(sid)/f"page_{page}_{dpi}.png"
    if not cache.exists(): cache.write_bytes(render_page_png(current_pdf(sid),page-1,dpi=dpi,password=meta.get("password","")))
    return FileResponse(cache,media_type="image/png",headers={"Cache-Control":"private, max-age=31536000, immutable"})
@app.get("/api/editor/{sid}/thumb/{page}")
def editor_thumb(sid:str,page:int):
    meta=_sessions.get(sid)
    if not meta: raise HTTPException(404,"Editor session not found")
    cache=_cache_dir(sid)/f"thumb_{page}.jpg"
    if not cache.exists():
        raw=render_page_png(current_pdf(sid),page-1,dpi=64,password=meta.get("password",""))
        with Image.open(io.BytesIO(raw)) as im: im=im.convert("RGB"); im.thumbnail((190,250),Image.Resampling.LANCZOS); im.save(cache,"JPEG",quality=72,optimize=True)
    return FileResponse(cache,media_type="image/jpeg",headers={"Cache-Control":"private, max-age=31536000, immutable"})
@app.get("/api/editor/{sid}/spans/{page}")
def editor_spans(sid:str,page:int):
    meta=_sessions.get(sid)
    if not meta: raise HTTPException(404,"Editor session not found")
    cache=_cache_dir(sid)/f"spans_{page}.json"
    if cache.exists(): return JSONResponse(json.loads(cache.read_text("utf-8")))
    payload={"spans":extract_text_spans(current_pdf(sid),page-1,meta.get("password",""))}; cache.write_text(json.dumps(payload,ensure_ascii=False),"utf-8"); return JSONResponse(payload,headers={"Cache-Control":"private, max-age=31536000, immutable"})

class ReplaceReq(BaseModel): page:int; bbox:list[float]; text:str; font_size:float=12; color:str="#000000"; font:str|None=None; origin:list[float]|None=None
@app.post("/api/editor/{sid}/replace")
def editor_replace(sid:str,r:ReplaceReq):
    m=_sessions[sid]; data=replace_text_rect(current_pdf(sid),r.page-1,r.bbox,r.text,font_size=r.font_size,color=rgb_from_hex(r.color),font_name=font_alias(r.font),origin=r.origin,password=m.get("password","")); apply_bytes(sid,data); return editor_info(sid)
class TextReq(BaseModel): page:int; x:float; y:float; text:str; font_size:float=14; color:str="#111827"; width_pct:float=45; height_pct:float=10
@app.post("/api/editor/{sid}/add-text")
def editor_add_text(sid:str,r:TextReq):
    m=_sessions[sid]; pw,ph=page_dimensions(current_pdf(sid),r.page-1,m.get("password","")); data=add_text_box(current_pdf(sid),r.page-1,r.text,r.x*pw,r.y*ph,max(30,pw*r.width_pct/100),max(16,ph*r.height_pct/100),font_size=r.font_size,color=rgb_from_hex(r.color),password=m.get("password","")); apply_bytes(sid,data); return editor_info(sid)
@app.post("/api/editor/{sid}/add-image")
async def editor_add_image(sid:str,file:UploadFile=File(...),page:int=Form(...),x:float=Form(...),y:float=Form(...),width_pct:float=Form(25)):
    m=_sessions[sid]; raw=await file.read(); await file.close(); pw,ph=page_dimensions(current_pdf(sid),page-1,m.get("password","")); width=pw*max(3,min(90,width_pct))/100; height=min(ph*.8,width*.75); data=add_image_overlay(current_pdf(sid),page-1,raw,x*pw,y*ph,width,height,True,m.get("password","")); apply_bytes(sid,data); return editor_info(sid)
class RectReq(BaseModel): page:int; bbox:list[float]
@app.post("/api/editor/{sid}/highlight")
def editor_highlight(sid:str,r:RectReq): m=_sessions[sid]; apply_bytes(sid,highlight_rect(current_pdf(sid),r.page-1,r.bbox,m.get("password",""))); return editor_info(sid)
@app.post("/api/editor/{sid}/redact")
def editor_redact(sid:str,r:RectReq): m=_sessions[sid]; apply_bytes(sid,redact_rect(current_pdf(sid),r.page-1,r.bbox,m.get("password",""))); return editor_info(sid)
class RotateReq(BaseModel): page:int; degrees:int
@app.post("/api/editor/{sid}/rotate")
def editor_rotate(sid:str,r:RotateReq): m=_sessions[sid]; apply_bytes(sid,rotate_pages(current_pdf(sid),[r.page-1],r.degrees,m.get("password",""))); return editor_info(sid)
class ReorderReq(BaseModel): spec:str
@app.post("/api/editor/{sid}/reorder")
def editor_reorder(sid:str,r:ReorderReq): m=_sessions[sid]; info=inspect_pdf(current_pdf(sid),m.get("password","")); apply_bytes(sid,select_pages(current_pdf(sid),parse_page_spec(r.spec,info.pages),m.get("password",""))); return editor_info(sid)
@app.post("/api/editor/{sid}/undo")
def editor_undo(sid:str):
    h=_sessions[sid].get("history",[])
    if h: p=Path(h.pop()); shutil.copy2(p,current_pdf(sid)); p.unlink(missing_ok=True); _bump_version(sid)
    return editor_info(sid)
@app.post("/api/editor/{sid}/reset")
def editor_reset(sid:str):
    shutil.copy2(source_pdf(sid),current_pdf(sid)); [Path(p).unlink(missing_ok=True) for p in _sessions[sid].get("history",[])]; _sessions[sid]["history"]=[]; _bump_version(sid); return editor_info(sid)
@app.get("/api/editor/{sid}/download")
def editor_download(sid:str): return FileResponse(current_pdf(sid),media_type="application/pdf",filename=f"{Path(_sessions[sid]['filename']).stem}_edited.pdf")

@app.post("/api/compress/pdf")
async def compress_pdf(file:UploadFile=File(...),mode:str=Form("balanced"),password:str=Form("")):
    if mode not in {"lossless","high","balanced","strong"}: raise HTTPException(400,"Unknown compression mode")
    jid,d=new_job("pdf",safe_name(file.filename,"document.pdf")); src=d/safe_name(file.filename,"input.pdf"); dst=d/"output.pdf"; await _save_upload(file,src); _submit(jid,run_pdf_job,src,dst,mode,password); return {"job_id":jid}
@app.post("/api/compress/video")
async def compress_video(file:UploadFile=File(...),mode:str=Form("balanced")):
    if mode not in {"fast","balanced","smaller"}: raise HTTPException(400,"Unknown video mode")
    jid,d=new_job("video",safe_name(file.filename,"video.mp4")); suffix=Path(file.filename or ".mp4").suffix or ".mp4"; src=d/f"input{suffix}"; dst=d/"output.mp4"; await _save_upload(file,src); _submit(jid,run_video_job,src,dst,mode); return {"job_id":jid}
@app.get("/api/jobs/{jid}")
def get_job(jid:str):
    with _lock:
        if jid not in _jobs: raise HTTPException(404,"Job not found")
        j=dict(_jobs[jid])
    j.pop("output",None)
    if "original_size" in j:j["original_size_text"]=format_bytes(j["original_size"])
    if "output_size" in j:j["output_size_text"]=format_bytes(j["output_size"])
    if "saved_bytes" in j:j["saved_text"]=format_bytes(j["saved_bytes"])
    return j
@app.get("/api/jobs/{jid}/download")
def download_job(jid:str):
    with _lock:j=_jobs.get(jid)
    if not j or j.get("state")!="done" or not j.get("output"): raise HTTPException(404,"Output not ready")
    return FileResponse(j["output"],media_type=j.get("media_type") or "application/octet-stream",filename=j.get("download_name","output"))

@app.post("/api/tools/split")
async def tool_split(file:UploadFile=File(...),spec:str=Form("1")):
    jid,d=new_job("split",safe_name(file.filename,"document.pdf")); src=d/safe_name(file.filename,"input.pdf"); dst=d/"pages.pdf"; await _save_upload(file,src); _submit(jid,run_split_job,src,dst,spec); return {"job_id":jid}
@app.post("/api/tools/merge")
async def tool_merge(files:list[UploadFile]=File(...)):
    if len(files)<2:raise HTTPException(400,"Choose at least two PDFs.")
    jid,d=new_job("merge","merged.pdf"); paths=[]
    for i,f in enumerate(files,1): p=d/f"{i:03d}_{safe_name(f.filename,f'document_{i}.pdf')}"; await _save_upload(f,p); paths.append(p)
    dst=d/"merged.pdf"; _submit(jid,run_merge_job,paths,dst); return {"job_id":jid}
@app.post("/api/tools/pdf-images")
async def tool_pdf_images(file:UploadFile=File(...),dpi:int=Form(200)):
    jid,d=new_job("pdf-images",safe_name(file.filename,"document.pdf")); src=d/safe_name(file.filename,"input.pdf"); dst=d/"pages.zip"; await _save_upload(file,src); _submit(jid,run_pdf_images_job,src,dst,dpi); return {"job_id":jid}
@app.post("/api/tools/office-pdf")
async def tool_office_pdf(file:UploadFile=File(...)):
    jid,d=new_job("office-pdf",safe_name(file.filename,"document.docx")); src=d/safe_name(file.filename,"input.docx"); dst=d/f"{src.stem}.pdf"; await _save_upload(file,src); _submit(jid,run_office_pdf_job,src,dst); return {"job_id":jid}
@app.post("/api/tools/pdf-word")
async def tool_pdf_word(file:UploadFile=File(...)):
    jid,d=new_job("pdf-word",safe_name(file.filename,"document.pdf")); src=d/safe_name(file.filename,"input.pdf"); dst=d/f"{src.stem}.docx"; await _save_upload(file,src); _submit(jid,run_pdf_word_job,src,dst); return {"job_id":jid}
@app.post("/api/tools/text-pdf")
async def tool_text_pdf(text:str=Form(...)):
    jid,d=new_job("text-pdf","text_document.pdf"); dst=d/"text_document.pdf"; _submit(jid,run_text_pdf_job,text,dst); return {"job_id":jid}
@app.post("/api/tools/images-pdf")
async def tool_images_pdf(files:list[UploadFile]=File(...)):
    if not files:raise HTTPException(400,"Choose one or more images.")
    jid,d=new_job("images-pdf","images_combined.pdf"); paths=[]
    for i,f in enumerate(files,1): p=d/f"{i:03d}_{safe_name(f.filename,f'image_{i}.png')}"; await _save_upload(f,p); paths.append(p)
    dst=d/"images_combined.pdf"; _submit(jid,run_images_pdf_job,paths,dst); return {"job_id":jid}
@app.post("/api/tools/image-convert")
async def tool_image_convert(file:UploadFile=File(...),target:str=Form("PNG"),quality:int=Form(95)):
    target=target.upper(); ext={"JPEG":"jpg","JPG":"jpg","PNG":"png","WEBP":"webp","BMP":"bmp"}.get(target)
    if not ext:raise HTTPException(400,"Unsupported output format.")
    jid,d=new_job("image-convert",safe_name(file.filename,"image.png")); src=d/safe_name(file.filename,"input.png"); dst=d/f"converted.{ext}"; await _save_upload(file,src); _submit(jid,run_image_convert_job,src,dst,target,quality); return {"job_id":jid}

@app.exception_handler(PdfEngineError)
def pdf_error(_:Request,exc:PdfEngineError): return JSONResponse({"detail":str(exc)},status_code=400)
@app.exception_handler(ToolUnavailableError)
def tool_error(_:Request,exc:ToolUnavailableError): return JSONResponse({"detail":str(exc)},status_code=503)

if __name__=="__main__":
    import uvicorn
    uvicorn.run("server:app",host="0.0.0.0",port=PORT,reload=False,workers=1,access_log=False)
