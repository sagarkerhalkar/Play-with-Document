from __future__ import annotations

import io
import time
import unittest
import zipfile
from pathlib import Path

import pymupdf as fitz
from docx import Document
from fastapi.testclient import TestClient
from PIL import Image

from server import app


def wait_job(client: TestClient, jid: str, loops: int = 800) -> dict:
    for _ in range(loops):
        d = client.get(f"/api/jobs/{jid}").json()
        if d["state"] in {"done", "error"}:
            return d
        time.sleep(0.03)
    raise AssertionError("job timeout")


def text_pdf() -> bytes:
    doc = fitz.open(); p = doc.new_page(width=595, height=842)
    p.insert_text((72, 72), "V7 editable PDF to Word", fontsize=18)
    out = io.BytesIO(); doc.save(out); doc.close(); return out.getvalue()


def scanned_pdf() -> bytes:
    img = Image.new("RGB", (1200, 1600), "white")
    bio = io.BytesIO(); img.save(bio, "JPEG", quality=95)
    doc = fitz.open(); p = doc.new_page(width=595, height=842)
    p.insert_image(p.rect, stream=bio.getvalue())
    out = io.BytesIO(); doc.save(out); doc.close(); return out.getvalue()


class V7WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_health_reports_v7_and_capabilities(self):
        d = self.client.get("/api/health").json()
        self.assertTrue(d["ok"])
        self.assertEqual(d["version"], "9.0")
        self.assertTrue(d["capabilities"]["builtin_docx_pdf"])
        self.assertTrue(d["capabilities"]["pdf_word_editable"])

    def test_builtin_docx_to_pdf_always_works(self):
        tmp = Path("/tmp/v7_builtin.docx")
        d = Document(); d.add_heading("Built in converter", 1); d.add_paragraph("DOCX fallback works")
        table = d.add_table(rows=2, cols=2); table.cell(0,0).text="A"; table.cell(0,1).text="B"; table.cell(1,0).text="1"; table.cell(1,1).text="2"
        d.save(tmp); raw = tmp.read_bytes(); tmp.unlink(missing_ok=True)
        r = self.client.post("/api/tools/office-pdf", files={"file": ("sample.docx", raw, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}, data={"engine":"builtin"})
        self.assertEqual(r.status_code, 200)
        job = wait_job(self.client, r.json()["job_id"])
        self.assertEqual(job["state"], "done", job.get("error"))
        pdf_raw = self.client.get(f"/api/jobs/{job['id']}/download").content
        pdf = fitz.open(stream=pdf_raw, filetype="pdf")
        txt = "\n".join(p.get_text() for p in pdf); pdf.close()
        self.assertIn("Built in converter", txt)
        self.assertIn("DOCX fallback works", txt)

    def test_scanned_pdf_auto_returns_visual_word(self):
        raw = scanned_pdf()
        r = self.client.post("/api/tools/pdf-word", files={"file": ("scan.pdf", raw, "application/pdf")}, data={"mode":"auto"})
        self.assertEqual(r.status_code, 200)
        job = wait_job(self.client, r.json()["job_id"])
        self.assertEqual(job["state"], "done", job.get("error"))
        self.assertEqual(job.get("engine"), "Visual fidelity")
        docx_raw = self.client.get(f"/api/jobs/{job['id']}/download").content
        out = Path("/tmp/v7_scan.docx"); out.write_bytes(docx_raw)
        try:
            doc = Document(out)
            self.assertGreaterEqual(len(doc.inline_shapes), 1)
        finally:
            out.unlink(missing_ok=True)

    def test_pdf_to_images_high_quality_jpg_and_extract_original(self):
        raw = scanned_pdf()
        # page rendering
        r = self.client.post("/api/tools/pdf-images", files={"file": ("scan.pdf", raw, "application/pdf")}, data={"dpi":"300","image_format":"jpg","quality":"95","output_mode":"pages"})
        job = wait_job(self.client, r.json()["job_id"])
        self.assertEqual(job["state"], "done", job.get("error"))
        zraw = self.client.get(f"/api/jobs/{job['id']}/download").content
        with zipfile.ZipFile(io.BytesIO(zraw)) as z:
            names = z.namelist(); self.assertEqual(len(names), 1); self.assertTrue(names[0].endswith('.jpg'))
            im = Image.open(io.BytesIO(z.read(names[0])))
            self.assertGreater(im.width, 2000)
        # original embedded image extraction
        r = self.client.post("/api/tools/pdf-images", files={"file": ("scan.pdf", raw, "application/pdf")}, data={"output_mode":"extract"})
        job = wait_job(self.client, r.json()["job_id"])
        self.assertEqual(job["state"], "done", job.get("error"))
        zraw = self.client.get(f"/api/jobs/{job['id']}/download").content
        with zipfile.ZipFile(io.BytesIO(zraw)) as z:
            self.assertTrue(any(n.startswith('image_') for n in z.namelist()))

    def test_images_to_pdf_preserves_source_pixel_dimensions(self):
        im = Image.new("RGB", (1400, 900), "navy")
        bio = io.BytesIO(); im.save(bio, "JPEG", quality=96)
        r = self.client.post("/api/tools/images-pdf", files=[("files", ("photo.jpg", bio.getvalue(), "image/jpeg"))], data={"merge":"true","page_size":"fit","orientation":"auto","margin":"none"})
        job = wait_job(self.client, r.json()["job_id"])
        self.assertEqual(job["state"], "done", job.get("error"))
        raw = self.client.get(f"/api/jobs/{job['id']}/download").content
        pdf = fitz.open(stream=raw, filetype="pdf")
        xref = pdf[0].get_images(full=True)[0][0]
        extracted = pdf.extract_image(xref)
        pdf.close()
        out = Image.open(io.BytesIO(extracted["image"]))
        self.assertEqual(out.size, (1400, 900))

    def test_pdf_word_editable_mode_still_works(self):
        raw = text_pdf()
        r = self.client.post("/api/tools/pdf-word", files={"file": ("text.pdf", raw, "application/pdf")}, data={"mode":"editable"})
        job = wait_job(self.client, r.json()["job_id"])
        self.assertEqual(job["state"], "done", job.get("error"))
        out = Path("/tmp/v7_editable.docx"); out.write_bytes(self.client.get(f"/api/jobs/{job['id']}/download").content)
        try:
            doc = Document(out); txt = "\n".join(p.text for p in doc.paragraphs)
            self.assertIn("V7 editable PDF to Word", txt)
        finally:
            out.unlink(missing_ok=True)

    def test_more_pdf_tools_work_end_to_end(self):
        raw = text_pdf()

        # Rotate all pages
        r = self.client.post("/api/tools/rotate-pdf", files={"file": ("a.pdf", raw, "application/pdf")}, data={"degrees":"90","spec":""})
        job = wait_job(self.client, r.json()["job_id"]); self.assertEqual(job["state"],"done",job.get("error"))
        rot = self.client.get(f"/api/jobs/{job['id']}/download").content
        pdf=fitz.open(stream=rot,filetype="pdf"); self.assertEqual(pdf[0].rotation,90); pdf.close()

        # Page numbers
        r = self.client.post("/api/tools/page-numbers", files={"file": ("a.pdf", raw, "application/pdf")}, data={"position":"bottom-center","start_number":"7","font_size":"11"})
        job = wait_job(self.client, r.json()["job_id"]); self.assertEqual(job["state"],"done",job.get("error"))
        numbered=self.client.get(f"/api/jobs/{job['id']}/download").content
        pdf=fitz.open(stream=numbered,filetype="pdf"); self.assertIn("7",pdf[0].get_text()); pdf.close()

        # Watermark
        r = self.client.post("/api/tools/watermark", files={"file": ("a.pdf", raw, "application/pdf")}, data={"text":"CONFIDENTIAL","opacity":"0.2","font_size":"36"})
        job = wait_job(self.client, r.json()["job_id"]); self.assertEqual(job["state"],"done",job.get("error"))
        marked=self.client.get(f"/api/jobs/{job['id']}/download").content
        pdf=fitz.open(stream=marked,filetype="pdf"); self.assertIn("CONFIDENTIAL",pdf[0].get_text()); pdf.close()

        # Protect then unlock
        r = self.client.post("/api/tools/protect-pdf", files={"file": ("a.pdf", raw, "application/pdf")}, data={"password":"Secret123"})
        job = wait_job(self.client, r.json()["job_id"]); self.assertEqual(job["state"],"done",job.get("error"))
        protected=self.client.get(f"/api/jobs/{job['id']}/download").content
        encrypted=fitz.open(stream=protected,filetype="pdf"); self.assertTrue(encrypted.needs_pass); encrypted.close()
        r = self.client.post("/api/tools/unlock-pdf", files={"file": ("p.pdf", protected, "application/pdf")}, data={"password":"Secret123"})
        job = wait_job(self.client, r.json()["job_id"]); self.assertEqual(job["state"],"done",job.get("error"))
        unlocked=self.client.get(f"/api/jobs/{job['id']}/download").content
        pdf=fitz.open(stream=unlocked,filetype="pdf"); self.assertFalse(pdf.needs_pass); pdf.close()

        # Repair
        r = self.client.post("/api/tools/repair-pdf", files={"file": ("a.pdf", raw, "application/pdf")})
        job = wait_job(self.client, r.json()["job_id"]); self.assertEqual(job["state"],"done",job.get("error"))
        repaired=self.client.get(f"/api/jobs/{job['id']}/download").content
        pdf=fitz.open(stream=repaired,filetype="pdf"); self.assertEqual(pdf.page_count,1); pdf.close()

    def test_remove_pages_keeps_requested_complement(self):
        doc=fitz.open()
        for i in range(4):
            page=doc.new_page(); page.insert_text((72,72),f"Page {i+1}")
        bio=io.BytesIO(); doc.save(bio); doc.close()
        r=self.client.post("/api/tools/remove-pages",files={"file":("multi.pdf",bio.getvalue(),"application/pdf")},data={"spec":"2,4"})
        job=wait_job(self.client,r.json()["job_id"]); self.assertEqual(job["state"],"done",job.get("error"))
        out=self.client.get(f"/api/jobs/{job['id']}/download").content
        pdf=fitz.open(stream=out,filetype="pdf"); self.assertEqual(pdf.page_count,2); txt=" ".join(p.get_text() for p in pdf); pdf.close()
        self.assertIn("Page 1",txt); self.assertIn("Page 3",txt); self.assertNotIn("Page 2",txt)


if __name__ == "__main__":
    unittest.main()
