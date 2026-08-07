from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Callable, Iterable, Sequence
import io
import math

import pymupdf as fitz

PdfSource = bytes | bytearray | memoryview | str | Path

class PdfEngineError(RuntimeError): pass
class PasswordRequiredError(PdfEngineError): pass

@dataclass(frozen=True)
class PdfInfo:
    pages:int; size_bytes:int; encrypted:bool; title:str; author:str

@dataclass(frozen=True)
class OptimizationResult:
    data:bytes; original_size:int; output_size:int; used_original:bool; visually_verified:bool=False
    @property
    def saved_bytes(self)->int:return max(0,self.original_size-self.output_size)
    @property
    def saved_percent(self)->float:return self.saved_bytes/self.original_size*100 if self.original_size else 0.0

@dataclass(frozen=True)
class SmartCompressionResult:
    data:bytes; original_size:int; output_size:int; total_images:int; replaced_images:int; mode:str
    @property
    def saved_bytes(self)->int:return max(0,self.original_size-self.output_size)
    @property
    def saved_percent(self)->float:return self.saved_bytes/self.original_size*100 if self.original_size else 0.0


def _open_pdf(data:PdfSource,password:str="")->fitz.Document:
    try:
        if isinstance(data,(str,Path)):doc=fitz.open(str(data))
        else:doc=fitz.open(stream=bytes(data),filetype="pdf")
    except Exception as exc:raise PdfEngineError(f"Unable to open PDF: {exc}") from exc
    if doc.needs_pass:
        if not password:doc.close();raise PasswordRequiredError("This PDF is password protected.")
        if not doc.authenticate(password):doc.close();raise PasswordRequiredError("The PDF password is incorrect.")
    return doc


def _save_lossless(doc:fitz.Document,deep:bool=False)->bytes:
    out=BytesIO();doc.save(out,garbage=4 if deep else 3,clean=False,deflate=True,deflate_images=deep,deflate_fonts=True,use_objstms=1,compression_effort=100 if deep else 35,preserve_metadata=True);return out.getvalue()

def _source_size(data:PdfSource)->int:
    if isinstance(data,(str,Path)):return Path(data).stat().st_size
    return len(data)

def _source_bytes(data:PdfSource)->bytes:
    if isinstance(data,(str,Path)):return Path(data).read_bytes()
    return bytes(data)


def inspect_pdf(data:PdfSource,password:str="")->PdfInfo:
    doc=_open_pdf(data,password)
    try:
        m=doc.metadata or {};return PdfInfo(doc.page_count,_source_size(data),bool(doc.needs_pass),m.get("title","") or "",m.get("author","") or "")
    finally:doc.close()


def _render_identity(a:PdfSource,b:PdfSource,password:str="",dpi:int=96)->bool:
    da=_open_pdf(a,password);db=_open_pdf(b,password)
    try:
        if da.page_count!=db.page_count:return False
        for i in range(da.page_count):
            pa,pb=da[i],db[i]
            if pa.rect!=pb.rect or pa.rotation!=pb.rotation:return False
            xa=pa.get_pixmap(dpi=dpi,alpha=False);xb=pb.get_pixmap(dpi=dpi,alpha=False)
            if (xa.width,xa.height,xa.n)!=(xb.width,xb.height,xb.n) or bytes(xa.samples)!=bytes(xb.samples):return False
        return True
    finally:da.close();db.close()


def lossless_optimize_pdf(data:PdfSource,password:str="",verify_visual:bool=True,verify_dpi:int=96,profile:str="deep")->OptimizationResult:
    original_size=_source_size(data);doc=_open_pdf(data,password)
    try:optimized=_save_lossless(doc,deep=(profile!="fast"))
    finally:doc.close()
    if len(optimized)>=original_size:return OptimizationResult(_source_bytes(data),original_size,original_size,True,not verify_visual or True)
    verified=True
    if verify_visual:
        verified=_render_identity(data,optimized,password,verify_dpi)
        if not verified:return OptimizationResult(_source_bytes(data),original_size,original_size,True,False)
    return OptimizationResult(optimized,original_size,len(optimized),False,verified)


def parse_page_spec(spec:str,page_count:int)->list[int]:
    if page_count<=0:return []
    spec=(spec or "").strip()
    if not spec:return list(range(page_count))
    result=[]
    for raw in spec.split(","):
        part=raw.strip()
        if not part:continue
        if "-" in part:
            a,b=[x.strip() for x in part.split("-",1)]
            if not a.isdigit() or not b.isdigit():raise PdfEngineError(f"Invalid page range: {part}")
            start,end=int(a),int(b)
            if min(start,end)<1 or max(start,end)>page_count:raise PdfEngineError(f"Page range outside 1-{page_count}: {part}")
            step=1 if end>=start else -1;result.extend(i-1 for i in range(start,end+step,step))
        else:
            if not part.isdigit():raise PdfEngineError(f"Invalid page number: {part}")
            page=int(part)
            if page<1 or page>page_count:raise PdfEngineError(f"Page outside 1-{page_count}: {page}")
            result.append(page-1)
    if not result:raise PdfEngineError("No valid pages were selected.")
    return result


def select_pages(data:PdfSource,page_indexes:Sequence[int],password:str="")->bytes:
    doc=_open_pdf(data,password)
    try:
        if not page_indexes:raise PdfEngineError("At least one page must remain in the PDF.")
        if any(i<0 or i>=doc.page_count for i in page_indexes):raise PdfEngineError("A selected page is outside the PDF page range.")
        doc.select(list(page_indexes));return _save_lossless(doc)
    finally:doc.close()


def rotate_pages(data:PdfSource,page_indexes:Iterable[int],degrees:int,password:str="")->bytes:
    degrees%=360
    if degrees not in {0,90,180,270}:raise PdfEngineError("Rotation must be 0, 90, 180, or 270 degrees.")
    doc=_open_pdf(data,password)
    try:
        for i in set(page_indexes):
            if i<0 or i>=doc.page_count:raise PdfEngineError(f"Page {i+1} is outside the PDF page range.")
            p=doc[i];p.set_rotation((p.rotation+degrees)%360)
        return _save_lossless(doc)
    finally:doc.close()


def add_text_box(data:PdfSource,page_index:int,text:str,x:float,y:float,width:float,height:float,font_size:float=12,color:tuple[float,float,float]=(0,0,0),align:int=0,password:str="")->bytes:
    if not text:raise PdfEngineError("Text cannot be empty.")
    doc=_open_pdf(data,password)
    try:
        if page_index<0 or page_index>=doc.page_count:raise PdfEngineError("Selected page is outside the PDF page range.")
        rect=fitz.Rect(x,y,x+width,y+height)
        if rect.is_empty or rect.x0<0 or rect.y0<0:raise PdfEngineError("Text box coordinates are invalid.")
        remaining=doc[page_index].insert_textbox(rect,text,fontsize=font_size,fontname="helv",color=color,align=align,overlay=True)
        if remaining<0:raise PdfEngineError("The text does not fit inside the selected box. Increase the box or reduce font size.")
        return _save_lossless(doc)
    finally:doc.close()


def add_image_overlay(data:PdfSource,page_index:int,image_data:bytes,x:float,y:float,width:float,height:float,keep_proportion:bool=True,password:str="")->bytes:
    if not image_data:raise PdfEngineError("Image data is empty.")
    doc=_open_pdf(data,password)
    try:
        if page_index<0 or page_index>=doc.page_count:raise PdfEngineError("Selected page is outside the PDF page range.")
        doc[page_index].insert_image(fitz.Rect(x,y,x+width,y+height),stream=image_data,keep_proportion=keep_proportion,overlay=True);return _save_lossless(doc)
    finally:doc.close()


def highlight_text(data:PdfSource,search_text:str,pages:Sequence[int]|None=None,password:str="")->tuple[bytes,int]:
    if not search_text.strip():raise PdfEngineError("Search text cannot be empty.")
    doc=_open_pdf(data,password);count=0
    try:
        for i in list(pages) if pages is not None else range(doc.page_count):
            for rect in doc[i].search_for(search_text):doc[i].add_highlight_annot(rect).update();count+=1
        return (_save_lossless(doc),count) if count else (_source_bytes(data),0)
    finally:doc.close()


def redact_text(data:PdfSource,search_text:str,pages:Sequence[int]|None=None,password:str="")->tuple[bytes,int]:
    if not search_text.strip():raise PdfEngineError("Text to redact cannot be empty.")
    doc=_open_pdf(data,password);count=0;matched=set()
    try:
        for i in list(pages) if pages is not None else range(doc.page_count):
            for rect in doc[i].search_for(search_text):doc[i].add_redact_annot(rect,fill=(1,1,1));count+=1;matched.add(i)
        for i in matched:doc[i].apply_redactions()
        return (_save_lossless(doc),count) if count else (_source_bytes(data),0)
    finally:doc.close()


def replace_text(data:PdfSource,search_text:str,replacement:str,pages:Sequence[int]|None=None,font_size:float=11,password:str="")->tuple[bytes,int]:
    if not search_text.strip():raise PdfEngineError("Text to replace cannot be empty.")
    doc=_open_pdf(data,password);matches={};count=0
    try:
        for i in list(pages) if pages is not None else range(doc.page_count):
            rects=list(doc[i].search_for(search_text))
            if rects:matches[i]=rects;count+=len(rects)
        for i,rects in matches.items():
            p=doc[i]
            for rect in rects:p.add_redact_annot(rect,fill=(1,1,1))
            p.apply_redactions()
            for rect in rects:
                if replacement:p.insert_textbox(fitz.Rect(rect.x0,rect.y0,max(rect.x1,rect.x0+20),rect.y1+max(2,font_size*.35)),replacement,fontsize=font_size,fontname="helv",color=(0,0,0),overlay=True)
        return (_save_lossless(doc),count) if count else (_source_bytes(data),0)
    finally:doc.close()


def set_metadata(data:PdfSource,title:str="",author:str="",subject:str="",keywords:str="",password:str="")->bytes:
    doc=_open_pdf(data,password)
    try:m=dict(doc.metadata or {});m.update({"title":title,"author":author,"subject":subject,"keywords":keywords});doc.set_metadata(m);return _save_lossless(doc)
    finally:doc.close()


def render_page_png(data:PdfSource,page_index:int,dpi:int=120,password:str="")->bytes:
    doc=_open_pdf(data,password)
    try:
        if page_index<0 or page_index>=doc.page_count:raise PdfEngineError("Selected page is outside the PDF page range.")
        return doc[page_index].get_pixmap(dpi=dpi,alpha=False).tobytes("png")
    finally:doc.close()


def page_dimensions(data:PdfSource,page_index:int,password:str="")->tuple[float,float]:
    doc=_open_pdf(data,password)
    try:
        if page_index<0 or page_index>=doc.page_count:raise PdfEngineError("Selected page is outside the PDF page range.")
        r=doc[page_index].rect;return float(r.width),float(r.height)
    finally:doc.close()


def extract_text_spans(data:PdfSource,page_index:int,password:str="")->list[dict]:
    doc=_open_pdf(data,password)
    try:
        if page_index<0 or page_index>=doc.page_count:raise PdfEngineError("Selected page is outside the PDF page range.")
        page=doc[page_index];display_rect=page.rect;rotation=page.rotation_matrix;spans=[];n=0
        for block in page.get_text("dict").get("blocks",[]):
            if block.get("type")!=0:continue
            for line in block.get("lines",[]):
                for span in line.get("spans",[]):
                    text=str(span.get("text",""))
                    if not text.strip():continue
                    raw=fitz.Rect(span["bbox"]);shown=raw*rotation if page.rotation else raw
                    if shown.is_empty:continue
                    try:rgb255=fitz.sRGB_to_rgb(int(span.get("color",0) or 0))
                    except Exception:rgb255=(0,0,0)
                    spans.append({"id":f"s{n}","text":text,"bbox":[float(raw.x0),float(raw.y0),float(raw.x1),float(raw.y1)],"origin":[float(v) for v in span.get("origin",(raw.x0,raw.y1))],"x":max(0.,shown.x0/display_rect.width),"y":max(0.,shown.y0/display_rect.height),"w":max(.002,shown.width/display_rect.width),"h":max(.004,shown.height/display_rect.height),"font_size":float(span.get("size",11) or 11),"font":str(span.get("font","")),"color":"#%02x%02x%02x"%tuple(int(v) for v in rgb255)});n+=1
        return spans
    finally:doc.close()


def replace_text_rect(data:PdfSource,page_index:int,bbox:Sequence[float],replacement:str,font_size:float=11,color:tuple[float,float,float]=(0,0,0),password:str="",origin:Sequence[float]|None=None,font_name:str="helv",fit_to_box:bool=True)->bytes:
    doc=_open_pdf(data,password)
    try:
        if page_index<0 or page_index>=doc.page_count:raise PdfEngineError("Selected page is outside the PDF page range.")
        page=doc[page_index];rect=fitz.Rect(*bbox)
        if rect.is_empty:raise PdfEngineError("Selected text rectangle is invalid.")
        page.add_redact_annot(rect,fill=False,cross_out=False);page.apply_redactions(images=0,graphics=0,text=0)
        if replacement:
            use=float(font_size)
            try:
                if fit_to_box and rect.width>1:
                    tw=fitz.get_text_length(replacement,fontname=font_name,fontsize=use)
                    if tw>rect.width*1.04:use=max(4.,use*(rect.width*1.04/max(tw,.1)))
            except Exception:font_name="helv"
            if origin and len(origin)>=2:page.insert_text(fitz.Point(float(origin[0]),float(origin[1])),replacement,fontsize=use,fontname=font_name,color=color,overlay=True)
            else:page.insert_textbox(fitz.Rect(rect.x0,rect.y0-1,max(rect.x1,rect.x0+18),rect.y1+max(3,use*.45)),replacement,fontsize=use,fontname=font_name,color=color,overlay=True)
        return _save_lossless(doc)
    finally:doc.close()


def highlight_rect(data:PdfSource,page_index:int,bbox:Sequence[float],password:str="")->bytes:
    doc=_open_pdf(data,password)
    try:
        if page_index<0 or page_index>=doc.page_count:raise PdfEngineError("Selected page is outside the PDF page range.")
        doc[page_index].add_highlight_annot(fitz.Rect(*bbox)).update();return _save_lossless(doc)
    finally:doc.close()


def redact_rect(data:PdfSource,page_index:int,bbox:Sequence[float],password:str="")->bytes:
    doc=_open_pdf(data,password)
    try:
        if page_index<0 or page_index>=doc.page_count:raise PdfEngineError("Selected page is outside the PDF page range.")
        p=doc[page_index];p.add_redact_annot(fitz.Rect(*bbox),fill=(0,0,0));p.apply_redactions();return _save_lossless(doc)
    finally:doc.close()


def smart_compress_pdf(data:PdfSource,mode:str="high",password:str="",progress:Callable[[int,str],None]|None=None)->SmartCompressionResult:
    from PIL import Image
    profiles={"high":{"dpi":220,"quality":90,"threshold":1.25},"balanced":{"dpi":170,"quality":84,"threshold":1.18},"strong":{"dpi":130,"quality":76,"threshold":1.10}}
    if mode not in profiles:raise PdfEngineError("Unknown smart compression mode.")
    cfg=profiles[mode];original_size=_source_size(data)
    if progress:progress(2,"Opening PDF")
    doc=_open_pdf(data,password)
    try:
        images={}
        for page_index in range(doc.page_count):
            page=doc[page_index]
            for item in page.get_images(full=True):
                xref=int(item[0]);smask=int(item[1] or 0);entry=images.setdefault(xref,{"page":page_index,"smask":smask,"max_w":0.,"max_h":0.})
                try:rects=page.get_image_rects(xref)
                except Exception:rects=[]
                for rect in rects:entry["max_w"]=max(entry["max_w"],float(rect.width));entry["max_h"]=max(entry["max_h"],float(rect.height))
        total=len(images)
        if total==0:
            optimized=_save_lossless(doc)
            if len(optimized)>=original_size:optimized=_source_bytes(data)
            if progress:progress(100,"Complete")
            return SmartCompressionResult(optimized,original_size,len(optimized),0,0,mode)
        replaced=0
        for pos,(xref,entry) in enumerate(images.items(),1):
            if progress:progress(5+int((pos-1)/max(1,total)*78),f"Optimizing image {pos} of {total}")
            try:
                if entry["smask"]:continue
                extracted=doc.extract_image(xref);raw=extracted.get("image",b"")
                if not raw:continue
                with Image.open(io.BytesIO(raw)) as im:
                    has_alpha=im.mode in {"RGBA","LA"} or "transparency" in im.info;src_w,src_h=im.size;disp_w=max(entry["max_w"],1.);disp_h=max(entry["max_h"],1.);target_w=max(1,int(math.ceil(disp_w/72.*cfg["dpi"])));target_h=max(1,int(math.ceil(disp_h/72.*cfg["dpi"])));scale=min(1.,target_w/src_w,target_h/src_h)
                    if scale>1./cfg["threshold"]:scale=1.
                    work=im.copy()
                    if scale<.999:work=work.resize((max(1,int(src_w*scale)),max(1,int(src_h*scale))),Image.Resampling.LANCZOS)
                    out=io.BytesIO()
                    if has_alpha:
                        if work.mode not in {"RGBA","LA"}:work=work.convert("RGBA")
                        work.save(out,format="PNG",optimize=True,compress_level=9)
                    else:
                        if work.mode not in {"RGB","L"}:work=work.convert("RGB")
                        work.save(out,format="JPEG",quality=cfg["quality"],optimize=True,progressive=True,subsampling=0 if mode=="high" else 2)
                    candidate=out.getvalue()
                if candidate and len(candidate)<len(raw)*.97:doc[int(entry["page"])].replace_image(xref,stream=candidate);replaced+=1
            except Exception:continue
        if progress:progress(86,"Optimizing PDF structure")
        out=BytesIO();doc.save(out,garbage=4,clean=False,deflate=True,deflate_fonts=True,use_objstms=1,compression_effort=25,preserve_metadata=True);output=out.getvalue()
    finally:doc.close()
    if len(output)>=original_size:output=_source_bytes(data);replaced=0
    if progress:progress(100,"Complete")
    return SmartCompressionResult(output,original_size,len(output),total,replaced,mode)
