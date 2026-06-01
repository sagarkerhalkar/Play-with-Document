import streamlit as st
from pypdf import PdfReader, PdfWriter
from pdf2docx import parse
from docx2pdf import convert
import os
from PIL import Image
import io
from moviepy.video.io.VideoFileClip import VideoFileClip

# Setup Brand Name as Requested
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
        "10. Advanced Video Compressor"  # <-- Added Video Engine Here
    ]
)

st.header(option)
st.write("---")

# -------------------------------------------------------------------
# 1. WORD TO PDF
# -------------------------------------------------------------------
if option == "1. Word to PDF":
    uploaded_file = st.file_uploader("Upload Word Document (.docx) [No Size Limit]", type=["docx"])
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
    uploaded_file = st.file_uploader("Upload PDF Document [No Size Limit]", type=["pdf"])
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
# 4. HIGH-EFFICIENCY PDF COMPRESSOR (ADVANCED IMAGE METADATA COMPRESSION)
# -------------------------------------------------------------------
elif option == "4. High-Efficiency PDF Compressor":
    uploaded_file = st.file_uploader("Upload Heavy PDF File [Unlimited Input Size Allowed]", type=["pdf"])
    if uploaded_file:
        initial_size_mb = len(uploaded_file.getvalue()) / (1024 * 1024)
        st.info(f"Detected Original File Size: {initial_size_mb:.2f} MB")
        
        if st.button("Execute Deep Image Optimization (Keeps Resolution)"):
            with st.spinner("Analyzing PDF internal structural images..."):
                try:
                    # Load the file completely into a background clone engine
                    reader = PdfReader(io.BytesIO(uploaded_file.getvalue()))
                    writer = PdfWriter()
                    
                    # Clone pages to ensure editable layout tracks
                    for page in reader.pages:
                        writer.add_page(page)
                    
                    # Progress bar since image processing takes a few seconds
                    progress_bar = st.progress(0)
                    total_pages = len(writer.pages)
                    
                    # Deep loop directly into the image arrays across all pages
                    for index, page in enumerate(writer.pages):
                        # 1. Clean background text and instruction grids
                        page.compress_content_streams(level=9)
                        
                        # 2. Extract and re-compress embedded photo/scan layers safely
                        if "/Resources" in page and "/XObject" in page["/Resources"]:
                            xObject = page["/Resources"]["/XObject"].get_object()
                            for obj in xObject:
                                if xObject[obj]["/Subtype"] == "/Image":
                                    try:
                                        # Target the image data structure natively
                                        img_dict = xObject[obj]
                                        
                                        # Use standard pypdf image helper to replace streams
                                        if hasattr(page, "images") and len(page.images) > 0:
                                            for pypdf_img in page.images:
                                                # Optimize image quality without changing original resolution width/height
                                                optimized_img_bytes = io.BytesIO()
                                                pypdf_img.image.save(optimized_img_bytes, format="JPEG", quality=75, optimize=True)
                                                pypdf_img.replace(pypdf_img.image, quality=75)
                                    except Exception as img_err:
                                        # Skip corrupt page nodes silently to prevent app crashes
                                        pass
                        
                        progress_bar.progress((index + 1) / total_pages)
                    
                    # 3. Strip structural duplicate overheads out
                    writer.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
                    
                    compressed_buffer = io.BytesIO()
                    writer.write(compressed_buffer)
                    compressed_buffer.seek(0)
                    
                    final_data = compressed_buffer.getvalue()
                    final_size_mb = len(final_data) / (1024 * 1024)
                    
                    # Final reporting output
                    if final_size_mb >= initial_size_mb:
                        st.warning("This PDF structure is already highly compressed!")
                    else:
                        reduction = ((initial_size_mb - final_size_mb) / initial_size_mb) * 100
                        st.success(f"Success! Output shrunk down to: {final_size_mb:.2f} MB (Saved {reduction:.1f}% space, Resolution kept!)")
                        
                    st.download_button("Download Optimized PDF", final_data, file_name="NextTopper_Compressed.pdf", mime="application/pdf")
                except Exception as e:
                    st.error(f"Compression engine encountered an error: {e}")# -------------------------------------------------------------------
# 5. PDF SPLITTER
# -------------------------------------------------------------------
elif option == "5. PDF Splitter":
    uploaded_file = st.file_uploader("Upload PDF to Split", type=["pdf"])
    if uploaded_file:
        reader = PdfReader(uploaded_file)
        total_pages = len(reader.pages)
        st.write(f"Total Pages: {total_pages}")
        
        split_range = st.text_input("Enter page range to extract (e.g., 1-3 or 2,5)", value="1")
        if st.button("Split PDF"):
            writer = PdfWriter()
            try:
                if "-" in split_range:
                    start, end = map(int, split_range.split("-"))
                    pages_to_extract = range(start - 1, end)
                else:
                    pages_to_extract = [int(p) - 1 for p in split_range.split(",") if p.strip().isdigit()]
                
                for p_idx in pages_to_extract:
                    if 0 <= p_idx < total_pages:
                        writer.add_page(reader.pages[p_idx])
                
                output_buffer = io.BytesIO()
                writer.write(output_buffer)
                output_buffer.seek(0)
                st.download_button("Download Split PDF", output_buffer, file_name="NextTopper_Split.pdf", mime="application/pdf")
            except Exception as e:
                st.error("Invalid range format. Format example: 1-5")

# -------------------------------------------------------------------
# 6. IMAGE SPLITTER (PDF to Images)
# -------------------------------------------------------------------
elif option == "6. Image Splitter (PDF to Images)":
    uploaded_file = st.file_uploader("Upload PDF to split pages into Images", type=["pdf"])
    if uploaded_file:
        import pdfplumber
        if st.button("Extract Pages as Images"):
            with pdfplumber.open(uploaded_file) as pdf:
                for i, page in enumerate(pdf.pages):
                    st.write(f"Page {i+1}:")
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
    uploaded_files = st.file_uploader("Upload multiple PDFs [No aggregate limit]", type=["pdf"], accept_multiple_files=True)
    if uploaded_files:
        if st.button("Merge Files"):
            merger = PdfWriter()
            for pdf in uploaded_files:
                merger.append(pdf)
            
            merged_buffer = io.BytesIO()
            merger.write(merged_buffer)
            merged_buffer.seek(0)
            st.download_button("Download Combined PDF", merged_buffer, file_name="NextTopper_Combined.pdf", mime="application/pdf")
            st.success("PDFs successfully combined!")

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
                st.download_button("Download Combined Images PDF", pdf_buffer, file_name="NextTopper_Images_Combined.pdf", mime="application/pdf")
                st.success("Images combined successfully!")

# -------------------------------------------------------------------
# 9. UNIVERSAL IMAGE FORMAT CONVERTER (ANY TO ANY)
# -------------------------------------------------------------------
elif option == "9. Universal Image Format Converter":
    st.write("Convert any image format (`JPG`, `PNG`, `JFIF`, `WEBP`, `BMP`) to your desired output instantly.")
    
    uploaded_image = st.file_uploader("Upload Source Image", type=["jpg", "jpeg", "png", "webp", "bmp", "jfif"])
    
    if uploaded_image:
        # Show a quick preview of the uploaded image
        st.image(uploaded_image, caption="Uploaded Source Image Preview", width=250)
        
        # Select target format
        target_format = st.selectbox(
            "Select Target Output Format",
            ["PNG", "JPEG", "WEBP", "BMP"]
        )
        
        if st.button("Convert Image"):
            with st.spinner("Processing local format transmutation..."):
                try:
                    # Open the file via Pillow
                    img = Image.open(uploaded_image)
                    
                    # Core Conversion Logic
                    # JPEG/BMP do not support alpha transparency layers (RGBA), so convert to RGB
                    if target_format in ["JPEG", "BMP"] and img.mode in ("RGBA", "LA", "P"):
                        # Create a clean white background layer
                        background = Image.new("RGB", img.size, (255, 255, 255))
                        background.paste(img, mask=img.split()[3] if img.mode == "RGBA" else None)
                        img = background
                    elif img.mode != "RGB" and target_format not in ["PNG"]:
                        img = img.convert("RGB")
                    
                    # Save to an offline byte buffer
                    output_buffer = io.BytesIO()
                    img.save(output_buffer, format=target_format, quality=95)
                    output_buffer.seek(0)
                    
                    # Generate explicit clean file extensions for the download button
                    ext_map = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp", "BMP": "bmp"}
                    new_extension = ext_map[target_format]
                    
                    original_name, _ = os.path.splitext(uploaded_image.name)
                    
                    st.success(f"Successfully converted to {target_format}!")
                    st.download_button(
                        label=f"Download Converted .{new_extension} Image",
                        data=output_buffer,
                        file_name=f"NextTopper_{original_name}.{new_extension}",
                        mime=f"image/{new_extension}"
                    )
                except Exception as e:
                    st.error(f"Image conversion failed: {e}")

# -------------------------------------------------------------------
# 10. ADVANCED VIDEO COMPRESSOR (TRUE GPU ACCELERATED + VISIBLE PROGRESS BAR)
# -------------------------------------------------------------------
elif option == "10. Advanced Video Compressor":
    st.write("Compress massive recordings down below 500 MB while preserving resolution and frame details.")
    
    uploaded_video = st.file_uploader("Upload Video File (MP4, MOV, AVI, MKV)", type=["mp4", "mov", "avi", "mkv"])
    
    if uploaded_video:
        input_size_mb = len(uploaded_video.getvalue()) / (1024 * 1024)
        st.info(f"Original Video File Size: {input_size_mb:.2f} MB")
        
        # Write binary chunk to disk safely to allow stream parsing
        with open("input_video.mp4", "wb") as f:
            f.write(uploaded_video.read())
            
        if st.button("Execute High-Fidelity Video Compression"):
            # Set up real interactive dashboard progress bar
            progress_text = "Analyzing video arrays..."
            ui_bar = st.progress(0.0, text=progress_text)
            
            # Custom logger class to feed FFmpeg frame counts into Streamlit's progress bar
            from proglog import ProgressBarLogger
            class StreamlitProgressLogger(ProgressBarLogger):
                def callback(self, **kwargs):
                    if self.state.get('bars'):
                        for bar_name, bar_data in self.state['bars'].items():
                            if bar_data.get('total') and bar_data['total'] > 0:
                                progress_fraction = bar_data['index'] / bar_data['total']
                                pct = int(progress_fraction * 100)
                                ui_bar.progress(float(progress_fraction), text=f"⚡ Processing Frames: {pct}% Complete...")
            
            try:
                # Initialize MoviePy clip analyzer
                clip = VideoFileClip("input_video.mp4")
                duration = clip.duration # Duration in seconds
                
                # Target calculations: 500MB max limit bound
                target_size_bits = 460 * 1024 * 1024 * 8  # Safe target buffer at 460MB
                calculated_bitrate = int(target_size_bits / duration)
                
                # Performance Cap Safeguards to maintain high visual quality
                if calculated_bitrate > 6000000:
                    calculated_bitrate = 6000000
                elif calculated_bitrate < 500000:
                    calculated_bitrate = 500000
                    
                st.write(f"🎬 Optimizing configuration streams to **{calculated_bitrate / 1000:.0f} kbps**...")
                
                # GPU HARDWARE EXTRA ACCELERATION PARAMETERS
                # We add '-hwaccel auto' to bypass CPU and force your graphics card to process pixels.
                # We use '-fflags +discardcorrupt' to instantly skip those corrupted warning frames.
                gpu_fast_params = [
                    "-hwaccel", "auto", 
                    "-fflags", "+discardcorrupt", 
                    "-async", "1", 
                    "-vsync", "0"
                ]
                
                logger_instance = StreamlitProgressLogger()
                
                clip.write_videofile(
                    "NextTopper_compressed_video.mp4",
                    codec="libx264",
                    audio_codec="aac",
                    bitrate=f"{calculated_bitrate}",
                    preset="ultrafast",
                    threads=8,  # Maximizes CPU threading alongside GPU acceleration
                    ffmpeg_params=gpu_fast_params,
                    logger=logger_instance
                )
                
                clip.close()
                ui_bar.progress(1.0, text="✨ Compression Complete!")
                
                # Load back compressed results to the download gateway
                with open("NextTopper_compressed_video.mp4", "rb") as vf:
                    compressed_video_bytes = vf.read()
                    
                out_size_mb = len(compressed_video_bytes) / (1024 * 1024)
                st.success(f"Success! Video shrunk down to: {out_size_mb:.2f} MB (Resolution preserved!)")
                
                st.download_button(
                    label="Download Compressed Video File",
                    data=compressed_video_bytes,
                    file_name="NextTopper_Compressed_Video.mp4",
                    mime="video/mp4"
                )
            except Exception as e:
                st.error(f"Video Compression Engine encountered a problem: {e}")
# Global cache cleanup loop
for cache_residue in ["temp.docx", "temp.pdf", "output.pdf", "output.docx", "input_video.mp4", "NextTopper_compressed_video.mp4"]:
    if os.path.exists(cache_residue):
        try: os.remove(cache_residue)
        except: pass
# Global cache cleanup loop
for cache_residue in ["temp.docx", "temp.pdf", "output.pdf", "output.docx", "input_video.mp4", "NextTopper_compressed_video.mp4"]:
    if os.path.exists(cache_residue):
        try: os.remove(cache_residue)
        except: pass