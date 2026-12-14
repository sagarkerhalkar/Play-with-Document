from __future__ import annotations

import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import pymupdf as fitz
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app_services import compress_video_with_progress, find_ffmpeg
from pdf_engine import smart_compress_pdf


def image_heavy_pdf() -> bytes:
    img = Image.new("RGB", (2200, 1600), "white")
    draw = ImageDraw.Draw(img)
    for i in range(100):
        x = (i * 37) % 2050; y = (i * 61) % 1450
        draw.rectangle((x, y, x + 120, y + 90), fill=((i*31)%255, (i*53)%255, (i*79)%255))
    raw = io.BytesIO(); img.save(raw, format="PNG")
    doc = fitz.open()
    for i in range(4):
        page = doc.new_page(width=595, height=842)
        page.insert_text((50, 60), f"Selectable vector text {i+1}", fontsize=18)
        page.insert_image(fitz.Rect(35, 100, 560, 482), stream=raw.getvalue())
    out = io.BytesIO(); doc.save(out, garbage=0, deflate=False, use_objstms=0); doc.close()
    return out.getvalue()


class V4CompressionTests(unittest.TestCase):
    def test_smart_compression_reduces_image_pdf_and_keeps_text(self):
        source = image_heavy_pdf(); events = []
        result = smart_compress_pdf(source, "high", progress=lambda p, s: events.append((p, s)))
        self.assertLess(result.output_size, result.original_size)
        self.assertEqual(events[-1][0], 100)
        doc = fitz.open(stream=result.data, filetype="pdf")
        self.assertIn("Selectable vector text 1", doc[0].get_text())
        doc.close()

    @unittest.skipUnless(shutil.which("ffmpeg"), "system ffmpeg not available")
    def test_video_progress_reaches_100_and_reduces_target(self):
        ffmpeg = find_ffmpeg()
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "in.mp4"; dst = Path(td) / "out.mp4"
            import subprocess
            subprocess.run([
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24",
                "-t", "2", "-c:v", "libx264", "-preset", "ultrafast", "-b:v", "3M", str(src)
            ], check=True)
            events = []
            result = compress_video_with_progress(src, dst, "balanced", lambda p, s: events.append((p, s)))
            self.assertEqual(events[-1][0], 100)
            self.assertTrue(dst.exists())
            self.assertLess(result["output_size"], result["source_size"])


if __name__ == "__main__": unittest.main()
