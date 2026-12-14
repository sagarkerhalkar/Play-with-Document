from __future__ import annotations

import io
import sys
import unittest
from pathlib import Path

import pymupdf as fitz
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pdf_engine import (  # noqa: E402
    add_image_overlay,
    add_text_box,
    extract_text_spans,
    highlight_rect,
    highlight_text,
    inspect_pdf,
    lossless_optimize_pdf,
    parse_page_spec,
    replace_text,
    replace_text_rect,
    rotate_pages,
    select_pages,
)


def build_sample_pdf() -> bytes:
    img = Image.new("RGB", (500, 280), "white")
    draw = ImageDraw.Draw(img)
    for x in range(0, 500, 20):
        draw.line((x, 0, x, 280), fill=(220, 220, 220), width=1)
    draw.rectangle((30, 30, 470, 250), outline="black", width=4)
    image_buffer = io.BytesIO()
    img.save(image_buffer, format="PNG")

    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((60, 70), "Commercial PDF Quality Test", fontsize=20)
    page.insert_text((60, 110), "ReplaceMe", fontsize=14)
    page.insert_image(fitz.Rect(50, 160, 545, 437), stream=image_buffer.getvalue())
    page2 = doc.new_page(width=595, height=842)
    page2.insert_text((60, 70), "Second Page", fontsize=20)
    raw = io.BytesIO()
    doc.save(raw, garbage=0, deflate=False, use_objstms=0)
    doc.close()
    return raw.getvalue()


def render_samples(pdf: bytes) -> list[bytes]:
    doc = fitz.open(stream=pdf, filetype="pdf")
    result = []
    for page in doc:
        pix = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5), alpha=False)
        result.append(bytes(pix.samples))
    doc.close()
    return result


class PdfEngineTests(unittest.TestCase):
    def setUp(self):
        self.source = build_sample_pdf()

    def test_lossless_optimizer_preserves_render(self):
        before = render_samples(self.source)
        result = lossless_optimize_pdf(self.source)
        after = render_samples(result.data)
        self.assertEqual(before, after)
        self.assertLessEqual(result.output_size, result.original_size)

    def test_page_spec_mixed_and_reverse(self):
        self.assertEqual(parse_page_spec("1-2,4,3-2", 4), [0, 1, 3, 2, 1])

    def test_select_and_duplicate_pages(self):
        output = select_pages(self.source, [1, 0, 0])
        self.assertEqual(inspect_pdf(output).pages, 3)

    def test_rotate_is_structural(self):
        output = rotate_pages(self.source, [0], 90)
        doc = fitz.open(stream=output, filetype="pdf")
        self.assertEqual(doc[0].rotation, 90)
        doc.close()

    def test_add_text_keeps_page_count(self):
        output = add_text_box(self.source, 0, "AddedText", 60, 500, 200, 50, font_size=12)
        self.assertEqual(inspect_pdf(output).pages, 2)
        doc = fitz.open(stream=output, filetype="pdf")
        self.assertIn("AddedText", doc[0].get_text())
        doc.close()

    def test_highlight_and_replace(self):
        highlighted, count = highlight_text(self.source, "ReplaceMe")
        self.assertEqual(count, 1)
        doc = fitz.open(stream=highlighted, filetype="pdf")
        self.assertIsNotNone(doc[0].first_annot)
        doc.close()

        replaced, count = replace_text(self.source, "ReplaceMe", "Done", font_size=11)
        self.assertEqual(count, 1)
        doc = fitz.open(stream=replaced, filetype="pdf")
        text = doc[0].get_text()
        self.assertNotIn("ReplaceMe", text)
        self.assertIn("Done", text)
        doc.close()

    def test_path_source_and_direct_text_selection_edit(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.pdf"
            path.write_bytes(self.source)
            self.assertEqual(inspect_pdf(path).pages, 2)
            spans = extract_text_spans(path, 0)
            target = next(span for span in spans if "ReplaceMe" in span["text"])
            edited = replace_text_rect(path, 0, target["bbox"], "DirectEdit", font_size=11)
            doc = fitz.open(stream=edited, filetype="pdf")
            text = doc[0].get_text()
            self.assertNotIn("ReplaceMe", text)
            self.assertIn("DirectEdit", text)
            doc.close()

    def test_direct_highlight_and_image_overlay(self):
        spans = extract_text_spans(self.source, 0)
        target = next(span for span in spans if "ReplaceMe" in span["text"])
        highlighted = highlight_rect(self.source, 0, target["bbox"])
        doc = fitz.open(stream=highlighted, filetype="pdf")
        self.assertIsNotNone(doc[0].first_annot)
        doc.close()

        image = Image.new("RGBA", (120, 60), (255, 0, 0, 180))
        buf = io.BytesIO(); image.save(buf, format="PNG")
        output = add_image_overlay(self.source, 0, buf.getvalue(), 350, 650, 120, 60)
        self.assertEqual(inspect_pdf(output).pages, 2)

    def test_direct_text_edit_preserves_colored_background(self):
        doc = fitz.open()
        page = doc.new_page(width=300, height=200)
        page.draw_rect(fitz.Rect(30, 60, 230, 120), color=(0.1, 0.3, 0.8), fill=(0.1, 0.3, 0.8))
        page.insert_text((50, 95), "ColorText", fontsize=16, color=(1, 1, 1))
        raw = io.BytesIO(); doc.save(raw); doc.close()
        source = raw.getvalue()
        spans = extract_text_spans(source, 0)
        target = next(span for span in spans if "ColorText" in span["text"])
        edited = replace_text_rect(source, 0, target["bbox"], "NewText", font_size=16, color=(1,1,1), origin=target["origin"])

        def pixel(pdf, x, y):
            d = fitz.open(stream=pdf, filetype="pdf"); pix = d[0].get_pixmap(matrix=fitz.Matrix(2,2), alpha=False);
            off = (int(y*2) * pix.width + int(x*2)) * pix.n; value = tuple(pix.samples[off:off+3]); d.close(); return value

        # Pixel away from glyphs but inside the selected background remains blue.
        self.assertEqual(pixel(source, 210, 105), pixel(edited, 210, 105))


if __name__ == "__main__":
    unittest.main()
