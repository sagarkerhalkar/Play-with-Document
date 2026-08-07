from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import BinaryIO, Callable

class ToolUnavailableError(RuntimeError): pass

def format_bytes(size:int)->str:
    value=float(size)
    for unit in ("B","KB","MB","GB","TB"):
        if value<1024 or unit=="TB":return f"{value:.2f} {unit}"
        value/=1024
    return f"{value:.2f} TB"

def stream_to_path(uploaded_file:BinaryIO,destination:str|Path,chunk_size:int=8*1024*1024)->Path:
    destination=Path(destination);destination.parent.mkdir(parents=True,exist_ok=True)
    try:uploaded_file.seek(0)
    except Exception:pass
    with destination.open("wb") as handle:
        while True:
            chunk=uploaded_file.read(chunk_size)
            if not chunk:break
            handle.write(chunk)
    return destination

def find_libreoffice()->str:
    candidates=[shutil.which("soffice"),shutil.which("libreoffice"),r"C:\Program Files\LibreOffice\program\soffice.exe",r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"]
    for candidate in candidates:
        if candidate and os.path.exists(candidate):return candidate
    raise ToolUnavailableError("LibreOffice was not found. Install LibreOffice or add soffice to PATH.")

def find_ffmpeg()->str:
    system=shutil.which("ffmpeg")
    if system:return system
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:raise ToolUnavailableError("FFmpeg was not found.") from exc

def convert_office_to_pdf(input_path:str|Path,output_dir:str|Path,timeout:int=300)->Path:
    soffice=find_libreoffice();input_path=Path(input_path);output_dir=Path(output_dir);output_dir.mkdir(parents=True,exist_ok=True);expected=output_dir/f"{input_path.stem}.pdf"
    if expected.exists():expected.unlink()
    result=subprocess.run([soffice,"--headless","--convert-to","pdf","--outdir",str(output_dir),str(input_path)],capture_output=True,text=True,timeout=timeout)
    if result.returncode!=0 or not expected.exists() or expected.stat().st_size==0:raise RuntimeError(f"Office conversion failed: {(result.stderr or result.stdout or 'Unknown LibreOffice error').strip()}")
    return expected

def probe_video(input_path:str|Path,ffmpeg:str|None=None)->dict:
    ffmpeg=ffmpeg or find_ffmpeg();result=subprocess.run([ffmpeg,"-hide_banner","-i",str(input_path)],capture_output=True,text=True,errors="ignore",timeout=60);text=result.stderr or result.stdout;duration=0.0
    m=re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)",text)
    if m:duration=int(m.group(1))*3600+int(m.group(2))*60+float(m.group(3))
    bitrate=0;m=re.search(r"bitrate:\s*(\d+)\s*kb/s",text)
    if m:bitrate=int(m.group(1))*1000
    width=height=0;m=re.search(r"Video:.*?\s(\d{2,5})x(\d{2,5})(?:[ ,])",text)
    if m:width,height=int(m.group(1)),int(m.group(2))
    codec="";m=re.search(r"Video:\s*([^,\s]+)",text)
    if m:codec=m.group(1)
    if duration<=0:raise RuntimeError("Could not read video duration.")
    return {"duration":duration,"bitrate":bitrate,"width":width,"height":height,"codec":codec,"raw":text}

def available_encoders(ffmpeg:str|None=None)->set[str]:
    ffmpeg=ffmpeg or find_ffmpeg();result=subprocess.run([ffmpeg,"-hide_banner","-encoders"],capture_output=True,text=True,errors="ignore",timeout=30);text=result.stdout+"\n"+result.stderr;names=set()
    for line in text.splitlines():
        parts=line.strip().split()
        if len(parts)>=2 and len(parts[0])>=6 and parts[0][0]=="V":names.add(parts[1])
    return names

def choose_video_encoder(ffmpeg:str,mode:str)->tuple[str,list[str],str]:
    enc=available_encoders(ffmpeg)
    if mode=="fast":candidates=[("h264_nvenc","NVIDIA H.264",["-preset","p3"]),("h264_qsv","Intel Quick Sync H.264",["-preset","veryfast"]),("h264_amf","AMD H.264",["-quality","speed"]),("hevc_nvenc","NVIDIA HEVC",["-preset","p3"]),("hevc_qsv","Intel Quick Sync HEVC",["-preset","veryfast"]),("hevc_amf","AMD HEVC",["-quality","speed"])]
    else:candidates=[("hevc_nvenc","NVIDIA HEVC",["-preset","p4"]),("hevc_qsv","Intel Quick Sync HEVC",["-preset","veryfast"]),("hevc_amf","AMD HEVC",["-quality","balanced" if mode=="balanced" else "quality"]),("h264_nvenc","NVIDIA H.264",["-preset","p4"]),("h264_qsv","Intel Quick Sync H.264",["-preset","veryfast"]),("h264_amf","AMD H.264",["-quality","balanced"])]
    for name,label,extra in candidates:
        if name in enc:return name,extra,label
    if mode=="smaller" and "libx265" in enc:return "libx265",["-preset","faster"],"CPU H.265"
    if "libx264" in enc:return "libx264",["-preset","veryfast"],"CPU H.264"
    if "libx265" in enc:return "libx265",["-preset","ultrafast"],"CPU H.265"
    raise ToolUnavailableError("No supported H.264/H.265 encoder was found in FFmpeg.")

def _parse_out_time(value:str)->float:
    try:h,m,s=value.strip().split(":");return int(h)*3600+int(m)*60+float(s)
    except Exception:return 0.0

def _eta_from_progress(start:float,pct:int)->float|None:
    if pct<=2:return None
    elapsed=max(.001,time.time()-start);return max(0.0,elapsed*(100-pct)/pct)

def _emit_progress(progress,pct:int,stage:str,eta:float|None=None)->None:
    if not progress:return
    try:progress(pct,stage,eta)
    except TypeError:progress(pct,stage)

def compress_video_with_progress(input_path:str|Path,output_path:str|Path,mode:str="balanced",progress:Callable|None=None)->dict:
    if mode not in {"fast","balanced","smaller"}:raise RuntimeError("Unknown video compression mode.")
    ffmpeg=find_ffmpeg();input_path=Path(input_path);output_path=Path(output_path);started=time.time();_emit_progress(progress,2,"Reading video information",None);meta=probe_video(input_path,ffmpeg);duration=meta["duration"];source_size=input_path.stat().st_size;derived_bitrate=int(source_size*8/max(duration,.1));source_bitrate=meta["bitrate"] or derived_bitrate;ratio={"fast":.72,"balanced":.55,"smaller":.42}[mode];target_total=max(550000,int(source_bitrate*ratio));audio_bitrate=160000 if mode=="fast" else 128000;target_video=max(400000,target_total-audio_bitrate);encoder,encoder_args,encoder_label=choose_video_encoder(ffmpeg,mode)
    def run(enc:str,enc_args:list[str],label:str):
        if output_path.exists():output_path.unlink()
        cmd=[ffmpeg,"-y","-hide_banner","-i",str(input_path),"-map","0:v:0","-map","0:a?","-map_metadata","0","-c:v",enc,*enc_args,"-b:v",str(target_video),"-maxrate",str(int(target_video*1.2)),"-bufsize",str(int(target_video*2)),"-c:a","aac","-b:a",str(audio_bitrate),"-movflags","+faststart","-progress","pipe:1","-nostats",str(output_path)]
        _emit_progress(progress,5,f"Encoding with {label}",None);proc=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,errors="ignore",bufsize=1);last_pct=5
        assert proc.stdout is not None
        for line in proc.stdout:
            if line.startswith("out_time="):
                sec=_parse_out_time(line.split("=",1)[1]);pct=min(97,max(5,int(sec/duration*97)))
                if pct>last_pct:last_pct=pct;_emit_progress(progress,pct,f"Encoding · {sec:.0f}s / {duration:.0f}s",_eta_from_progress(started,pct))
        stderr=proc.stderr.read() if proc.stderr else "";code=proc.wait()
        try:
            if proc.stdout:proc.stdout.close()
            if proc.stderr:proc.stderr.close()
        except Exception:pass
        return code,stderr
    code,detail=run(encoder,encoder_args,encoder_label)
    if code!=0 and encoder not in {"libx264","libx265"}:
        fallback="libx265" if mode=="smaller" else "libx264";fallback_args=["-preset","faster" if fallback=="libx265" else "veryfast"];code,detail=run(fallback,fallback_args,f"CPU fallback {fallback}");encoder_label=f"CPU fallback {fallback}"
    if code!=0 or not output_path.exists() or output_path.stat().st_size==0:raise RuntimeError((detail or "FFmpeg compression failed")[-4000:])
    _emit_progress(progress,99,"Finalizing MP4",0.0);output_size=output_path.stat().st_size;_emit_progress(progress,100,"Complete",0.0)
    return {"duration":duration,"source_size":source_size,"output_size":output_size,"saved_percent":max(0.0,(source_size-output_size)/source_size*100 if source_size else 0.0),"encoder":encoder_label,"target_ratio":ratio,"width":meta["width"],"height":meta["height"]}

def session_temp_dir(prefix:str="nexttopper_")->tempfile.TemporaryDirectory:return tempfile.TemporaryDirectory(prefix=prefix)
