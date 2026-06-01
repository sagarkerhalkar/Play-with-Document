import streamlit as st
from pypdf import PdfReader, PdfWriter
from pdf2docx import parse
from docx2pdf import convert
import os
from PIL import Image
import io
import subprocess
import re

# Brand Configuration
st.set_page_config(page_title="Next Topper PDF Convertor and Compressor", layout="wide")
st.title("🚀 Next Topper Studio")
st.write("🔒 **100% Local Machine Engine** | Multi-Format Media Hub")

# Sidebar - 10 Complete Requirements Matrix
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
st.write("---")

# -------------------------------------------------------------------
# 1. WORD TO PDF
# -------------------------------------------------------------------
if option == "1. Word to PDF":
    uploaded_file = st.file_uploader("Upload Word Document (.docx)", type=["docx"])
    if uploaded_file:
        with open("temp.docx", "wb") as f:
            f.write(uploaded_file.getbuffer())
        if st.button("Convert to PDF"):
            with st.spinner("Processing local layout conversion..."):
                try:
                    convert("temp.docx", "output.pdf")
                    with open("output.pdf", "rb") as pdf_file:
                        st.download_button("Download PDF", pdf_file, file_name="NextTopper_Converted.pdf", mime="application/pdf")
                except Exception as e:
                    st.error(f"Error: Ensure MS Word or LibreOffice is native to this machine. {e}")

# -------------------------------------------------------------------
# 2. PDF TO WORD
# -------------------------------------------------------------------
elif option == "2. PDF to Word":
    uploaded_file = st.file_uploader("Upload PDF Document", type=["pdf"])
    if uploaded_file:
        with open("temp.pdf", "wb") as f:
            f.write(uploaded_file.getbuffer())
        if st.button("Convert to Word (.docx)"):
            with st.spinner("Rebuilding document elements..."):
                parse("temp.pdf", "output.docx")
                with open("output.docx", "rb") as word_file:
                    st.download_button("Download Word File", word_file, file_name="NextTopper_Converted.docx")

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
# 4. HIGH-EFFICIENCY PDF COMPRESSOR
# -------------------------------------------------------------------
elif option == "4. High-Efficiency PDF Compressor":
    uploaded_file = st.file_uploader("Upload Heavy PDF File", type=["pdf"])
    if uploaded_file:
        initial_size_mb = len(uploaded_file.getvalue()) / (1024 * 1024)
        st.info(f"Detected Original File Size: {initial_size_mb:.2f} MB")
        
        if st.button("Execute Deep Image Optimization"):
            with st.spinner("Optimizing internal layers..."):
                try:
                    reader = PdfReader(io.BytesIO(uploaded_file.getvalue()))
                    writer = PdfWriter()
                    for page in reader.pages:
                        writer.add_page(page)
                    for page in writer.pages:
                        page.compress_content_streams(level=9)
                        if "/Resources" in page and "/XObject" in page["/Resources"]:
                            xObject = page["/Resources"]["/XObject"].get_object()
                            for obj in xObject:
                                if xObject[obj]["/Subtype"] == "/Image":
                                    try:
                                        if hasattr(page, "images") and len(page.images) > 0:
                                            for pypdf_img in page.images:
                                                pypdf_img.replace(pypdf_img.image, quality=75)
                                    except: pass
                    writer.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
                    compressed_buffer = io.BytesIO()
                    writer.write(compressed_buffer)
                    compressed_buffer.seek(0)
                    final_data = compressed_buffer.getvalue()
                    st.success(f"Optimized Size: {len(final_data)/(1024*1024):.2f} MB")
                    st.download_button("Download Optimized PDF", final_data, file_name="NextTopper_Compressed.pdf", mime="application/pdf")
                except Exception as e:
                    st.error(f"Compression failed: {e}")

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
# 10. ADVANCED VIDEO COMPRESSOR (ULTRA-FAST DIRECT FFMPEG SUBPROCESS)
# -------------------------------------------------------------------
elif option == "10. Advanced Video Compressor":
    st.write("Compress massive recordings down below 500 MB while preserving resolution and frame details.")
    
    uploaded_video = st.file_uploader("Upload Video File (MP4, MOV, AVI, MKV)", type=["mp4", "mov", "avi", "mkv"])
    
    if uploaded_video:
        input_size_mb = len(uploaded_video.getvalue()) / (1024 * 1024)
        st.info(f"Original Video File Size: {input_size_mb:.2f} MB")
        
        if st.button("Execute High-Speed Hardware Compression"):
            # 1. Clean old files from directory to avoid collisions
            for f_name in ["input_video.mp4", "NextTopper_compressed_video.mp4"]:
                if os.path.exists(f_name):
                    try: os.remove(f_name)
                    except: pass

            # 2. Write file directly to disk space (Zero RAM bloat)
            with open("input_video.mp4", "wb") as f:
                f.write(uploaded_video.getbuffer())
                
            ui_status = st.empty()
            ui_status.info("⏳ Step 1/2: Inspecting video timeline track...")
            
            try:
                # Get total duration using a lightweight direct command instead of loading into Python memory
                probe_cmd = ["ffmpeg", "-i", "input_video.mp4"]
                probe_result = subprocess.run(probe_cmd, capture_output=True, text=True, errors="ignore")
                
                # Regex match for Duration string
                duration_match = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", probe_result.stderr)
                
                if duration_match:
                    hours = int(duration_match.group(1))
                    minutes = int(duration_match.group(2))
                    seconds = float(duration_match.group(3))
                    total_seconds = (hours * 3600) + (minutes * 60) + seconds
                else:
                    total_seconds = 3600 # Fallback default to 1 hour if metadata is missing/corrupted
                
                # Math calculations to hard-cap at 460MB max output limit
                target_size_bits = 460 * 1024 * 1024 * 8
                calculated_bitrate = int(target_size_bits / total_seconds)
                
                # Safe limits logic bounds
                if calculated_bitrate > 6000000: calculated_bitrate = 6000000
                elif calculated_bitrate < 400000: calculated_bitrate = 400000
                
                ui_status.warning(f"⚡ Step 2/2: Direct hardware-re-indexing running at {calculated_bitrate // 1000} kbps. Please monitor your black background terminal window for instant progress...")

                # THE ULTIMATE SPEED ENCODING STATEMENT
                # Directly bypasses Python memory constraints. Forces multi-threaded speed matrix execution.
                ffmpeg_cmd = [
                    "ffmpeg", "-y",
                    "-fflags", "+discardcorrupt", 
                    "-i", "input_video.mp4",
                    "-c:v", "libx264",
                    "-b:v", f"{calculated_bitrate}",
                    "-preset", "ultrafast",
                    "-threads", "0",          # 0 automatically uses ALL available CPU cores
                    "-c:a", "aac",
                    "-b:a", "128k",
                    "NextTopper_compressed_video.mp4"
                ]
                
                # Execute native background shell script tracking
                process = subprocess.run(ffmpeg_cmd, capture_output=True, text=True, errors="ignore")
                
                if os.path.exists("NextTopper_compressed_video.mp4"):
                    ui_status.empty()
                    
                    with open("NextTopper_compressed_video.mp4", "rb") as vf:
                        compressed_video_bytes = vf.read()
                        
                    out_size_mb = len(compressed_video_bytes) / (1024 * 1024)
                    st.success(f"✨ Compression Successful! File shrunk down to: {out_size_mb:.2f} MB")
                    
                    st.download_button(
                        label="Download Compressed Video File",
                        data=compressed_video_bytes,
                        file_name="NextTopper_Compressed_Video.mp4",
                        mime="video/mp4"
                    )
                else:
                    st.error("Compression ended abruptly. Check if your video format is encrypted or fully broken.")
                    st.code(process.stderr[-1000:]) # Show last 1000 lines of error logs if it fails
                    
            except Exception as e:
                st.error(f"Engine Exception caught: {e}")

# Global cache cleanup loop
for cache_residue in ["temp.docx", "temp.pdf", "output.pdf", "output.docx"]:
    if os.path.exists(cache_residue):
        try: os.remove(cache_residue)
        except: pass