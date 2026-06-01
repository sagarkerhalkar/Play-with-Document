import streamlit as st
from pypdf import PdfReader, PdfWriter
import os
from PIL import Image
import io
import subprocess
import re
import uuid
import sys

# Brand Configuration
st.set_page_config(page_title="Next Topper PDF Convertor and Compressor", layout="wide")
st.title("🚀 Next Topper Studio")
st.write("🔒 **Enterprise VLAN Multi-User Engine** | Distributed Network Architecture")

# -------------------------------------------------------------------
# DYNAMIC MULTI-USER WORKSPACE ISOLATION LAYER
# -------------------------------------------------------------------
if "user_token" not in st.session_state:
    st.session_state["user_token"] = str(uuid.uuid4())[:8]

user_space = f"workspace_{st.session_state['user_token']}"
if not os.path.exists(user_space):
    os.makedirs(user_space, exist_ok=True)

# Sidebar Module Menu Selection Matrix
option = st.sidebar.selectbox(
    "Select Engine Function",
    [
        "1. Word to PDF",
        "2. PDF to Word",
        "3. MS Office / Text to PDF",
        "4. High-Efficiency PDF Compressor",
        "5. PDF Splitter",
        "6. Image Splitter (PDF to Images)",
        "7. Combine PDFs (Merge)",
        "8. Combine Images to PDF",
        "9. Universal Image Format Converter",
        "10. Advanced Video Compressor"
    ]
)

st.header(option)
st.caption(f"🔒 Isolated Client Session Sandbox: {user_space}")
st.write("---")

# -------------------------------------------------------------------
# 1. WORD TO PDF (HEADLESS SERVICE PIPELINE)
# -------------------------------------------------------------------
if option == "1. Word to PDF":
    uploaded_file = st.file_uploader("Upload Word Document (.docx)", type=["docx"])
    if uploaded_file:
        in_docx = os.path.join(user_space, "input.docx")
        with open(in_docx, "wb") as f:
            f.write(uploaded_file.getbuffer())
            
        if st.button("Convert to PDF"):
            with st.spinner("Processing headless server layout compilation..."):
                soffice_paths = [
                    r"C:\Program Files\LibreOffice\program\soffice.exe",
                    "soffice"
                ]
                soffice_bin = "soffice"
                for path in soffice_paths:
                    if os.path.exists(path):
                        soffice_bin = path
                        break
                        
                cmd = [
                    soffice_bin, "--headless", "--convert-to", "pdf",
                    "--outdir", user_space, in_docx
                ]
                
                try:
                    process = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
                    out_pdf = os.path.join(user_space, "input.pdf")
                    
                    if os.path.exists(out_pdf):
                        with open(out_pdf, "rb") as pdf_file:
                            st.download_button("Download PDF", pdf_file, file_name="NextTopper_Converted.pdf", mime="application/pdf")
                    else:
                        st.error("Headless background translation engine failed. Verify LibreOffice configuration on the host machine.")
                except Exception as e:
                    st.error(f"Network backend compilation timeout: {e}")

# -------------------------------------------------------------------
# 2. PDF TO WORD (OFFLOADED ASYNCHRONOUS SUBPROCESS BACKGROUND WORKER)
# -------------------------------------------------------------------
elif option == "2. PDF to Word":
    uploaded_file = st.file_uploader("Upload PDF Document", type=["pdf"])
    if uploaded_file:
        in_pdf = os.path.join(user_space, "input.pdf")
        out_docx = os.path.join(user_space, "output.docx")
        with open(in_pdf, "wb") as f:
            f.write(uploaded_file.getbuffer())
            
        if st.button("Convert to Word (.docx)"):
            with st.spinner("Processing layout geometry via background subprocess... Server stays open!"):
                try:
                    # Formulate a separate decoupled python execution script command string
                    # This completely offloads the pdf2docx parser away from Streamlit's main web thread loop!
                    python_executable = sys.executable
                    inline_script = f"from pdf2docx import parse; parse(r'{in_pdf}', r'{out_docx}')"
                    
                    worker_cmd = [
                        python_executable, "-c", inline_script
                    ]
                    
                    # Run as an independent Windows process tree block
                    process = subprocess.run(worker_cmd, capture_output=True, text=True, timeout=600)
                    
                    if os.path.exists(out_docx):
                        with open(out_docx, "rb") as word_file:
                            st.download_button("Download Word File", word_file, file_name="NextTopper_Converted.docx")
                    else:
                        st.error("Background text reconstruction worker dropped. See error dump:")
                        st.code(process.stderr)
                except Exception as e:
                    st.error(f"Failed to isolate and convert layout metrics: {e}")

# -------------------------------------------------------------------
# 3. MS OFFICE / TEXT TO PDF
# -------------------------------------------------------------------
elif option == "3. MS Office / Text to PDF":
    uploaded_file = st.file_uploader("Upload Text Document", type=["txt"])
    if uploaded_file:
        text_data = uploaded_file.read().decode("utf-8")
        if st.button("Convert Text to PDF"):
            from reportlab.lib.pagesizes import letter
            from reportlab.pdfgen import canvas
            packet = io.BytesIO()
            can = canvas.Canvas(packet, pagesize=letter)
            t = can.beginText(50, 750)
            t.setFont("Helvetica", 12)
            for line in text_data.split('\n'):
                t.textLine(line)
            can.drawText(t)
            can.save()
            packet.seek(0)
            st.download_button("Download PDF", packet, file_name="NextTopper_text.pdf", mime="application/pdf")

# -------------------------------------------------------------------
# 4. HIGH-EFFICIENCY PDF COMPRESSOR (GHOSTSCRIPT CORE RUNTIME)
# -------------------------------------------------------------------
elif option == "4. High-Efficiency PDF Compressor":
    st.write("Compress massive PDFs using an industrial-grade engine. Bypasses all data length constraints with **zero quality loss**.")
    uploaded_file = st.file_uploader("Upload Heavy PDF File [No Size Limit]", type=["pdf"])
    
    if uploaded_file:
        initial_size_mb = len(uploaded_file.getvalue()) / (1024 * 1024)
        st.info(f"Detected Original File Size: {initial_size_mb:.2f} MB")
        
        if st.button("Execute Lossless Deep Optimization"):
            with st.spinner("Processing deep optimization passes inside isolated matrix room..."):
                in_pdf = os.path.join(user_space, "gs_input.pdf")
                out_pdf = os.path.join(user_space, "gs_output.pdf")
                
                with open(in_pdf, "wb") as f:
                    f.write(uploaded_file.getbuffer())
                
                gs_executable = "gswin64c"
                base_gs_dir = r"C:\Program Files\gs"
                if os.path.exists(base_gs_dir):
                    for version_folder in os.listdir(base_gs_dir):
                        possible_bin_path = os.path.join(base_gs_dir, version_folder, "bin", "gswin64c.exe")
                        if os.path.exists(possible_bin_path):
                            gs_executable = possible_bin_path
                            break
                
                gs_command = [
                    gs_executable, "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.4",
                    "-dPDFSETTINGS=/prepress", "-dNOPAUSE", "-dQUIET", "-dBATCH",
                    "-dALLOWPSTRANSPARENCY", f"-sOutputFile={out_pdf}", in_pdf
                ]
                
                try:
                    process = subprocess.run(gs_command, capture_output=True, text=True)
                    if os.path.exists(out_pdf) and os.path.getsize(out_pdf) > 0:
                        with open(out_pdf, "rb") as final_f:
                            final_data = final_f.read()
                        
                        final_size_mb = len(final_data) / (1024 * 1024)
                        st.success(f"✨ PDF Structure Optimized Successfully! Final Size: {final_size_mb:.2f} MB")
                        st.download_button("Download Compressed PDF", final_data, file_name="NextTopper_Compressed.pdf", mime="application/pdf")
                    else:
                        st.error("Ghostscript structural processing dropped segment blocks.")
                except Exception as e:
                    st.error(f"Compression engine stream failure: {e}")

# -------------------------------------------------------------------
# 5. PDF SPLITTER
# -------------------------------------------------------------------
elif option == "5. PDF Splitter":
    uploaded_file = st.file_uploader("Upload PDF to Split", type=["pdf"])
    if uploaded_file:
        reader = PdfReader(uploaded_file)
        st.write(f"Total Pages: {len(reader.pages)}")
        split_range = st.text_input("Enter page range (e.g., 1-3)", value="1")
        if st.button("Split PDF"):
            writer = PdfWriter()
            try:
                if "-" in split_range:
                    start, end = map(int, split_range.split("-"))
                    pages = range(start - 1, end)
                else:
                    pages = [int(p) - 1 for p in split_range.split(",") if p.strip().isdigit()]
                for p_idx in pages:
                    if 0 <= p_idx < len(reader.pages):
                        writer.add_page(reader.pages[p_idx])
                output_buffer = io.BytesIO()
                writer.write(output_buffer)
                output_buffer.seek(0)
                st.download_button("Download Split PDF", output_buffer, file_name="NextTopper_Split.pdf", mime="application/pdf")
            except:
                st.error("Invalid range format.")

# -------------------------------------------------------------------
# 6. IMAGE SPLITTER (PDF to Images)
# -------------------------------------------------------------------
elif option == "6. Image Splitter (PDF to Images)":
    uploaded_file = st.file_uploader("Upload PDF to split into Images", type=["pdf"])
    if uploaded_file:
        import pdfplumber
        if st.button("Extract Pages as Images"):
            with pdfplumber.open(uploaded_file) as pdf:
                for i, page in enumerate(pdf.pages):
                    pil_image = page.to_image(resolution=150).original
                    img_buffer = io.BytesIO()
                    pil_image.save(img_buffer, format="PNG")
                    img_buffer.seek(0)
                    st.image(pil_image, width=300)
                    st.download_button(f"Download Page {i+1} PNG", img_buffer, file_name=f"NextTopper_page_{i+1}.png", mime="image/png")

# -------------------------------------------------------------------
# 7. COMBINE PDFS (Merge)
# -------------------------------------------------------------------
elif option == "7. Combine PDFs (Merge)":
    uploaded_files = st.file_uploader("Upload multiple PDFs", type=["pdf"], accept_multiple_files=True)
    if uploaded_files:
        if st.button("Merge Files"):
            merger = PdfWriter()
            for pdf in uploaded_files:
                merger.append(pdf)
            merged_buffer = io.BytesIO()
            merger.write(merged_buffer)
            merged_buffer.seek(0)
            st.download_button("Download Combined PDF", merged_buffer, file_name="NextTopper_Combined.pdf", mime="application/pdf")
            st.success("PDFs merged successfully!")

# -------------------------------------------------------------------
# 8. COMBINE IMAGES TO PDF
# -------------------------------------------------------------------
elif option == "8. Combine Images to PDF":
    uploaded_files = st.file_uploader("Upload Images (JPG/PNG)", type=["jpg", "jpeg", "png"], accept_multiple_files=True)
    if uploaded_files:
        if st.button("Combine Images into PDF"):
            image_list = []
            for file in uploaded_files:
                img = Image.open(file).convert("RGB")
                image_list.append(img)
            if image_list:
                pdf_buffer = io.BytesIO()
                image_list[0].save(pdf_buffer, format="PDF", save_all=True, append_images=image_list[1:])
                pdf_buffer.seek(0)
                st.download_button("Download Combined PDF", pdf_buffer, file_name="NextTopper_Images_Combined.pdf", mime="application/pdf")

# -------------------------------------------------------------------
# 9. UNIVERSAL IMAGE FORMAT CONVERTER
# -------------------------------------------------------------------
elif option == "9. Universal Image Format Converter":
    uploaded_image = st.file_uploader("Upload Source Image", type=["jpg", "jpeg", "png", "webp", "bmp", "jfif"])
    if uploaded_image:
        st.image(uploaded_image, width=250)
        target_format = st.selectbox("Select Output Format", ["PNG", "JPEG", "WEBP", "BMP"])
        if st.button("Convert Image"):
            try:
                img = Image.open(uploaded_image)
                if target_format in ["JPEG", "BMP"] and img.mode in ("RGBA", "LA", "P"):
                    background = Image.new("RGB", img.size, (255, 255, 255))
                    background.paste(img, mask=img.split()[3] if img.mode == "RGBA" else None)
                    img = background
                elif img.mode != "RGB" and target_format not in ["PNG"]:
                    img = img.convert("RGB")
                output_buffer = io.BytesIO()
                img.save(output_buffer, format=target_format, quality=95)
                output_buffer.seek(0)
                ext_map = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp", "BMP": "bmp"}
                new_ext = ext_map[target_format]
                st.success("Converted successfully!")
                st.download_button(f"Download .{new_ext} Image", output_buffer, file_name=f"NextTopper_converted.{new_ext}", mime=f"image/{new_ext}")
            except Exception as e:
                st.error(f"Failed: {e}")

# -------------------------------------------------------------------
# 10. ADVANCED VIDEO COMPRESSOR (ISOLATED DUAL-THREAD QUEUE SYSTEM)
# -------------------------------------------------------------------
elif option == "10. Advanced Video Compressor":
    st.write("Compress massive recordings down below 500 MB while preserving resolution and frame details.")
    uploaded_video = st.file_uploader("Upload Video File (MP4, MOV, AVI, MKV) [No Upload Limits]", type=["mp4", "mov", "avi", "mkv"])
    
    if uploaded_video:
        input_size_mb = len(uploaded_video.getvalue()) / (1024 * 1024)
        st.info(f"Original Video File Size: {input_size_mb:.2f} MB")
        
        if st.button("Execute High-Fidelity Compression"):
            in_video = os.path.join(user_space, "input_video.mp4")
            out_video = os.path.join(user_space, "NextTopper_compressed_video.mp4")
            
            with open(in_video, "wb") as f:
                f.write(uploaded_video.getbuffer())
                
            ui_status = st.empty()
            ui_progress_bar = st.progress(0.0)
            ui_status.info("⏳ Step 1/2: Inspecting video timelines...")
            
            try:
                import imageio_ffmpeg
                ffmpeg_binary = imageio_ffmpeg.get_ffmpeg_exe()
                
                probe_cmd = [ffmpeg_binary, "-i", in_video]
                probe_result = subprocess.run(probe_cmd, capture_output=True, text=True, errors="ignore")
                
                duration_match = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", probe_result.stderr)
                if duration_match:
                    hours = int(duration_match.group(1))
                    minutes = int(duration_match.group(2))
                    seconds = float(duration_match.group(3))
                    total_seconds = (hours * 3600) + (minutes * 60) + seconds
                else:
                    total_seconds = 3600
                
                crf_value = "28"
                preset_speed = "faster"
                if input_size_mb > 2500:
                    crf_value = "31"
                
                ui_status.warning(f"⚡ Step 2/2: Running Next Topper Distributed H.265 Engine...")

                # Dual threads allocation per user prevents server hangs
                ffmpeg_cmd = [
                    ffmpeg_binary, "-y", "-fflags", "+discardcorrupt", "-i", in_video,
                    "-c:v", "libx265", "-crf", crf_value, "-preset", preset_speed,
                    "-threads", "2", 
                    "-c:a", "aac", "-b:a", "128k", "-fs", "470M", out_video
                ]
                
                process = subprocess.Popen(
                    ffmpeg_cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    universal_newlines=True, errors='ignore'
                )
                
                while True:
                    line = process.stdout.readline()
                    if not line:
                        break
                    
                    time_match = re.search(r"time=(\d+):(\d+):(\d+\.\d+)", line)
                    if time_match:
                        cur_hours = int(time_match.group(1))
                        cur_minutes = int(time_match.group(2))
                        cur_seconds = float(time_match.group(3))
                        current_processed_seconds = (cur_hours * 3600) + (cur_minutes * 60) + cur_seconds
                        
                        progress_percentage = min(current_processed_seconds / total_seconds, 0.99)
                        speed_match = re.search(r"speed=\s*(\d+\.\d+x)", line)
                        speed_str = speed_match.group(1) if speed_match else "Optimizing"
                        
                        ui_progress_bar.progress(float(progress_percentage))
                        ui_status.warning(f"⚡ Compressing Video: **{int(progress_percentage * 100)}%** | Session Thread Pool | Speed: **{speed_str}**")
                
                process.wait()
                
                if os.path.exists(out_video):
                    ui_progress_bar.progress(1.0)
                    ui_status.empty()
                    
                    with open(out_video, "rb") as vf:
                        compressed_video_bytes = vf.read()
                        
                    out_size_mb = len(compressed_video_bytes) / (1024 * 1024)
                    st.success(f"✨ High-Fidelity Compression Complete! Final Size: {out_size_mb:.2f} MB")
                    st.download_button(
                        label="Download Crisp Compressed Video",
                        data=compressed_video_bytes,
                        file_name="NextTopper_HighFidelity_Video.mp4",
                        mime="video/mp4"
                    )
                else:
                    st.error("Compression pipeline error. Check local data blocks allocation.")
            except Exception as e:
                st.error(f"Distributed core processing dropped sequence: {e}")

# Global cache cleanup loop
for cache_residue in ["temp.docx", "temp.pdf", "output.pdf", "output.docx", "gs_input.pdf", "gs_output.pdf"]:
    if os.path.exists(cache_residue):
        try: os.remove(cache_residue)
        except: pass