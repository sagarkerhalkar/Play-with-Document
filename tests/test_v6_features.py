from __future__ import annotations

import io
import shutil
import time
import unittest
import zipfile
from pathlib import Path

import pymupdf as fitz
from docx import Document
from fastapi.testclient import TestClient
from PIL import Image

from server import app


def make_png(size=(320, 180), color="orange") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "PNG")
    return out.getvalue()


def make_pdf() -> bytes:
    out = io.BytesIO()
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 72), "V6 PDF to Word editable text", fontsize=16)
    doc.save(out)
    doc.close()
    return out.getvalue()


class V6FeatureTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def wait_job(self, jid: str, loops=600) -> dict:
        for _ in range(loops):
            d = self.client.get(f"/api/jobs/{jid}").json()
            if d["state"] in {"done", "error"}:
                return d
            time.sleep(0.03)
        self.fail("job timeout")

    def test_images_to_pdf_can_create_separate_pdfs_with_options(self):
        files = [
            ("files", ("one.png", make_png(), "image/png")),
            ("files", ("two.png", make_png(color="blue"), "image/png")),
        ]
        start = self.client.post(
            "/api/tools/images-pdf",
            files=files,
            data={"merge": "false", "page_size": "a4", "orientation": "landscape", "margin": "small"},
        )
        self.assertEqual(start.status_code, 200)
        job = self.wait_job(start.json()["job_id"])
        self.assertEqual(job["state"], "done", job.get("error"))
        self.assertFalse(job["merge"])
        z = self.client.get(f"/api/jobs/{job['id']}/download")
        self.assertEqual(z.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(z.content)) as zf:
            names = sorted(zf.namelist())
            self.assertEqual(len(names), 2)
            for name in names:
                self.assertTrue(name.endswith(".pdf"))
                pdf = fitz.open(stream=zf.read(name), filetype="pdf")
                self.assertEqual(pdf.page_count, 1)
                self.assertGreater(pdf[0].rect.width, pdf[0].rect.height)
                pdf.close()

    def test_pdf_to_word_editable_fallback_is_always_available(self):
        start = self.client.post(
            "/api/tools/pdf-word",
            files={"file": ("sample.pdf", make_pdf(), "application/pdf")},
            data={"mode": "editable"},
        )
        self.assertEqual(start.status_code, 200)
        job = self.wait_job(start.json()["job_id"])
        self.assertEqual(job["state"], "done", job.get("error"))
        result = self.client.get(f"/api/jobs/{job['id']}/download")
        self.assertEqual(result.status_code, 200)
        tmp = Path("/tmp/v6_pdf_word_test.docx")
        tmp.write_bytes(result.content)
        try:
            doc = Document(str(tmp))
            text = "\n".join(p.text for p in doc.paragraphs)
            self.assertIn("V6 PDF to Word editable text", text)
        finally:
            tmp.unlink(missing_ok=True)

    @unittest.skipUnless(shutil.which("soffice") or shutil.which("libreoffice"), "LibreOffice not installed")
    def test_word_to_pdf_libreoffice_real_conversion(self):
        bio = io.BytesIO()
        d = Document(); d.add_heading("V6 Office conversion", level=1); d.add_paragraph("Real DOCX to PDF test")
        tmp = Path("/tmp/v6_office_test.docx")
        d.save(str(tmp)); raw = tmp.read_bytes(); tmp.unlink(missing_ok=True)
        start = self.client.post(
            "/api/tools/office-pdf",
            files={"file": ("office.docx", raw, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            data={"engine": "libreoffice"},
        )
        self.assertEqual(start.status_code, 200)
        job = self.wait_job(start.json()["job_id"], loops=1000)
        self.assertEqual(job["state"], "done", job.get("error"))
        result = self.client.get(f"/api/jobs/{job['id']}/download")
        self.assertEqual(result.status_code, 200)
        pdf = fitz.open(stream=result.content, filetype="pdf")
        text = "\n".join(p.get_text() for p in pdf)
        pdf.close()
        self.assertIn("V6 Office conversion", text)

    def test_pdf_to_word_batch_returns_zip(self):
        raw = make_pdf()
        files = [
            ("files", ("one.pdf", raw, "application/pdf")),
            ("files", ("two.pdf", raw, "application/pdf")),
        ]
        start = self.client.post("/api/tools/pdf-word-batch", files=files, data={"mode": "editable"})
        self.assertEqual(start.status_code, 200)
        job = self.wait_job(start.json()["job_id"])
        self.assertEqual(job["state"], "done", job.get("error"))
        result = self.client.get(f"/api/jobs/{job['id']}/download")
        self.assertEqual(result.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(result.content)) as zf:
            names = sorted(zf.namelist())
            self.assertEqual(names, ["one.docx", "two.docx"])

    @unittest.skipUnless(shutil.which("soffice") or shutil.which("libreoffice"), "LibreOffice not installed")
    def test_word_to_pdf_batch_returns_zip(self):
        raws = []
        for text in ("Batch one", "Batch two"):
            tmp = Path(f"/tmp/{text.replace(' ', '_')}.docx")
            d = Document(); d.add_paragraph(text); d.save(str(tmp)); raws.append(tmp.read_bytes()); tmp.unlink(missing_ok=True)
        files = [
            ("files", ("one.docx", raws[0], "application/vnd.openxmlformats-officedocument.wordprocessingml.document")),
            ("files", ("two.docx", raws[1], "application/vnd.openxmlformats-officedocument.wordprocessingml.document")),
        ]
        start = self.client.post("/api/tools/office-pdf-batch", files=files, data={"engine": "libreoffice"})
        self.assertEqual(start.status_code, 200)
        job = self.wait_job(start.json()["job_id"], loops=1200)
        self.assertEqual(job["state"], "done", job.get("error"))
        result = self.client.get(f"/api/jobs/{job['id']}/download")
        self.assertEqual(result.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(result.content)) as zf:
            self.assertEqual(sorted(zf.namelist()), ["one.pdf", "two.pdf"])


if __name__ == "__main__":
    unittest.main()
