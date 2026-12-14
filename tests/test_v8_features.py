import io, json, tempfile, time, unittest, zipfile
from pathlib import Path

import pymupdf as fitz
from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas

import server


def wait_job(client, jid, timeout=30):
    end=time.time()+timeout
    while time.time()<end:
        d=client.get(f'/api/jobs/{jid}').json()
        if d.get('state') in {'done','error'}:
            return d
        time.sleep(.08)
    raise AssertionError('job timeout')


def sample_pdf_bytes(text='Secret test document'):
    doc=fitz.open(); p=doc.new_page(width=400,height=500); p.insert_text((50,80),text,fontsize=18); raw=doc.tobytes(); doc.close(); return raw


def protect(raw,password='pass123'):
    r=PdfReader(io.BytesIO(raw)); w=PdfWriter()
    for p in r.pages:w.add_page(p)
    w.encrypt(password,algorithm='AES-256'); bio=io.BytesIO(); w.write(bio); w.close(); return bio.getvalue()


class V8Features(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.client=TestClient(server.app)

    def test_health_v8(self):
        d=self.client.get('/api/health').json(); self.assertEqual(d['version'],'8.0'); self.assertTrue(d['capabilities']['pdf_password'])

    def test_password_protected_pdf_split_requires_password(self):
        raw=protect(sample_pdf_bytes())
        r=self.client.post('/api/tools/split',files={'file':('locked.pdf',raw,'application/pdf')},data={'spec':'1'})
        d=wait_job(self.client,r.json()['job_id']); self.assertEqual(d['state'],'error'); self.assertIn('password',d['error'].lower())
        r=self.client.post('/api/tools/split',files={'file':('locked.pdf',raw,'application/pdf')},data={'spec':'1','password':'pass123'})
        d=wait_job(self.client,r.json()['job_id']); self.assertEqual(d['state'],'done')

    def test_unlock_pdf(self):
        raw=protect(sample_pdf_bytes())
        r=self.client.post('/api/tools/unlock-pdf',files={'file':('locked.pdf',raw,'application/pdf')},data={'password':'pass123'})
        d=wait_job(self.client,r.json()['job_id']); self.assertEqual(d['state'],'done')
        out=self.client.get(f"/api/jobs/{d['id']}/download").content
        self.assertFalse(PdfReader(io.BytesIO(out)).is_encrypted)

    def test_crop_password_pdf(self):
        raw=protect(sample_pdf_bytes())
        r=self.client.post('/api/tools/crop-pdf',files={'file':('locked.pdf',raw,'application/pdf')},data={'left':'5','top':'5','right':'5','bottom':'5','password':'pass123'})
        d=wait_job(self.client,r.json()['job_id']); self.assertEqual(d['state'],'done')

    def test_markdown_password_pdf(self):
        raw=protect(sample_pdf_bytes('Markdown content'))
        r=self.client.post('/api/tools/pdf-markdown',files={'file':('locked.pdf',raw,'application/pdf')},data={'password':'pass123'})
        d=wait_job(self.client,r.json()['job_id']); self.assertEqual(d['state'],'done')
        out=self.client.get(f"/api/jobs/{d['id']}/download").text; self.assertIn('Markdown content',out)

    def test_pdf_to_powerpoint(self):
        raw=sample_pdf_bytes('Slide content')
        r=self.client.post('/api/tools/pdf-powerpoint',files={'file':('a.pdf',raw,'application/pdf')},data={'dpi':'150'})
        d=wait_job(self.client,r.json()['job_id']); self.assertEqual(d['state'],'done'); self.assertGreater(d['output_size'],1000)

    def test_pdf_to_excel(self):
        raw=sample_pdf_bytes('Excel content')
        r=self.client.post('/api/tools/pdf-excel',files={'file':('a.pdf',raw,'application/pdf')})
        d=wait_job(self.client,r.json()['job_id']); self.assertEqual(d['state'],'done'); self.assertGreater(d['output_size'],1000)

    def test_redact_text(self):
        raw=sample_pdf_bytes('SECRET 123')
        r=self.client.post('/api/tools/redact-text',files={'file':('a.pdf',raw,'application/pdf')},data={'text':'SECRET'})
        d=wait_job(self.client,r.json()['job_id']); self.assertEqual(d['state'],'done')
        out=self.client.get(f"/api/jobs/{d['id']}/download").content; doc=fitz.open(stream=out,filetype='pdf'); txt=''.join(p.get_text() for p in doc); doc.close(); self.assertNotIn('SECRET',txt)

    def test_compare_pdf(self):
        a=sample_pdf_bytes('Alpha'); b=sample_pdf_bytes('Beta')
        r=self.client.post('/api/tools/compare-pdf',files=[('left',('a.pdf',a,'application/pdf')),('right',('b.pdf',b,'application/pdf'))])
        d=wait_job(self.client,r.json()['job_id']); self.assertEqual(d['state'],'done'); self.assertIn('similarity',d)

    def test_html_to_pdf(self):
        r=self.client.post('/api/tools/html-pdf',data={'html':'<h1>Hello V8</h1><p>Commercial local HTML PDF</p>'})
        d=wait_job(self.client,r.json()['job_id'],timeout=40); self.assertEqual(d['state'],'done'); self.assertGreater(d['output_size'],500)


    def test_sign_text(self):
        raw=sample_pdf_bytes('Sign here')
        r=self.client.post('/api/tools/sign-text',files={'file':('a.pdf',raw,'application/pdf')},data={'signature':'Sagar K','page':'1','x':'10','y':'80','size':'20'})
        d=wait_job(self.client,r.json()['job_id']); self.assertEqual(d['state'],'done')
        out=self.client.get(f"/api/jobs/{d['id']}/download").content; doc=fitz.open(stream=out,filetype='pdf'); txt=''.join(p.get_text() for p in doc); doc.close(); self.assertIn('Sagar K',txt)

    def test_generic_pdf_password_removal(self):
        raw=protect(sample_pdf_bytes())
        r=self.client.post('/api/tools/remove-file-password',files={'file':('locked.pdf',raw,'application/pdf')},data={'password':'pass123'})
        d=wait_job(self.client,r.json()['job_id']); self.assertEqual(d['state'],'done')
        out=self.client.get(f"/api/jobs/{d['id']}/download").content; self.assertFalse(PdfReader(io.BytesIO(out)).is_encrypted)

    def test_pdfa_when_ghostscript_available(self):
        import shutil
        if not (shutil.which('gs') or shutil.which('gswin64c') or shutil.which('gswin32c')):
            self.skipTest('Ghostscript not installed')
        raw=sample_pdf_bytes('Archive')
        r=self.client.post('/api/tools/pdfa',files={'file':('a.pdf',raw,'application/pdf')},data={'level':'2b'})
        d=wait_job(self.client,r.json()['job_id'],timeout=20); self.assertEqual(d['state'],'done',d.get('error')); self.assertGreater(d['output_size'],500)

    def test_forms_inspect_fill(self):
        bio=io.BytesIO(); c=canvas.Canvas(bio,pagesize=(400,500)); c.drawString(40,450,'Name:'); c.acroForm.textfield(name='Name',x=100,y=430,width=200,height=24); c.save(); raw=bio.getvalue()
        r=self.client.post('/api/tools/pdf-forms',files={'file':('form.pdf',raw,'application/pdf')},data={'values':'{"Name":"Sagar"}'})
        d=wait_job(self.client,r.json()['job_id']); self.assertEqual(d['state'],'done',d.get('error')); self.assertEqual(d.get('filled'),1)

    def test_ocr_when_tesseract_available(self):
        import shutil
        if not shutil.which('tesseract'): self.skipTest('Tesseract not installed')
        from PIL import Image, ImageDraw
        im=Image.new('RGB',(1000,400),'white'); draw=ImageDraw.Draw(im); draw.text((80,150),'HELLO OCR TEST',fill='black'); img=io.BytesIO(); im.save(img,'PNG')
        pdf=fitz.open(); page=pdf.new_page(width=500,height=200); page.insert_image(page.rect,stream=img.getvalue()); raw=pdf.tobytes(); pdf.close()
        r=self.client.post('/api/tools/ocr-pdf',files={'file':('scan.pdf',raw,'application/pdf')},data={'language':'eng','dpi':'180'})
        d=wait_job(self.client,r.json()['job_id'],timeout=40); self.assertEqual(d['state'],'done',d.get('error')); self.assertGreaterEqual(d.get('ocr_words',0),1)

if __name__=='__main__': unittest.main()
