from __future__ import annotations

import io
import time
import unittest

import pymupdf as fitz
from fastapi.testclient import TestClient
from PIL import Image

from server import app


def sample_pdf() -> bytes:
    out = io.BytesIO()
    doc = fitz.open()
    for i in range(2):
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 72), f"Editable Page {i+1}", fontsize=18)
    doc.save(out)
    doc.close()
    return out.getvalue()


def png_bytes() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (200, 100), "navy").save(out, "PNG")
    return out.getvalue()


class V5ServerTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.pdf = sample_pdf()

    def wait_job(self, jid: str) -> dict:
        for _ in range(300):
            data = self.client.get(f"/api/jobs/{jid}").json()
            if data["state"] in {"done", "error"}:
                return data
            time.sleep(0.02)
        self.fail("job timeout")

    def test_editor_open_render_select_edit_and_version(self):
        opened = self.client.post("/api/editor/open", files={"file": ("sample.pdf", self.pdf, "application/pdf")})
        self.assertEqual(opened.status_code, 200)
        info = opened.json(); sid = info["sid"]
        self.assertEqual(info["version"], 1)
        self.assertEqual(self.client.get(f"/api/editor/{sid}/page/1").status_code, 200)
        spans = self.client.get(f"/api/editor/{sid}/spans/1").json()["spans"]
        self.assertTrue(spans)
        span = spans[0]
        changed = self.client.post(
            f"/api/editor/{sid}/replace",
            json={"page": 1, "bbox": span["bbox"], "origin": span["origin"], "text": "Edited V5", "font_size": span["font_size"], "color": span["color"], "font": span["font"]},
        )
        self.assertEqual(changed.status_code, 200)
        self.assertGreater(changed.json()["version"], 1)

    def test_background_split_and_text_pdf_jobs(self):
        start = self.client.post("/api/tools/split", files={"file": ("sample.pdf", self.pdf, "application/pdf")}, data={"spec": "2,1"})
        job = self.wait_job(start.json()["job_id"])
        self.assertEqual(job["state"], "done")
        self.assertEqual(job["progress"], 100)
        self.assertEqual(self.client.get(f"/api/jobs/{job['id']}/download").status_code, 200)

        start = self.client.post("/api/tools/text-pdf", data={"text": "Hello\nV5"})
        job = self.wait_job(start.json()["job_id"])
        self.assertEqual(job["state"], "done")

    def test_image_convert_and_images_to_pdf_jobs(self):
        raw = png_bytes()
        start = self.client.post("/api/tools/image-convert", files={"file": ("a.png", raw, "image/png")}, data={"target": "JPEG", "quality": "92"})
        self.assertEqual(self.wait_job(start.json()["job_id"])["state"], "done")
        files = [("files", ("a.png", raw, "image/png")), ("files", ("b.png", raw, "image/png"))]
        start = self.client.post("/api/tools/images-pdf", files=files)
        self.assertEqual(self.wait_job(start.json()["job_id"])["state"], "done")

    def test_batch_pdf_compression_returns_zip_and_file_results(self):
        files = [
            ("files", ("one.pdf", self.pdf, "application/pdf")),
            ("files", ("two.pdf", self.pdf, "application/pdf")),
        ]
        start = self.client.post("/api/compress/pdf-batch", files=files, data={"mode": "balanced"})
        self.assertEqual(start.status_code, 200)
        job = self.wait_job(start.json()["job_id"])
        self.assertEqual(job["state"], "done")
        self.assertEqual(job["progress"], 100)
        self.assertEqual(job["total_files"], 2)
        self.assertEqual(job["completed_files"], 2)
        self.assertEqual(len(job["results"]), 2)
        download = self.client.get(f"/api/jobs/{job['id']}/download")
        self.assertEqual(download.status_code, 200)
        import zipfile
        with zipfile.ZipFile(io.BytesIO(download.content)) as zf:
            names = zf.namelist()
            self.assertEqual(len(names), 2)
            self.assertTrue(all(name.endswith(".pdf") for name in names))


if __name__ == "__main__":
    unittest.main()
