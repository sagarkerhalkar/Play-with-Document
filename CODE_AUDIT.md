# V5 Rebuild Audit

## User-reported failures that triggered the rebuild

- UI/UX repeatedly looked like a rollback instead of a new commercial application.
- PDF Editor was form-driven rather than direct manipulation.
- Several original tools became hidden or disappeared from the visible V4 product flow.
- Editor/compression work caused long waits and memory/CPU pressure.
- PDF lossless optimization could save only ~0.1 MB but was presented too positively.
- Video compression used slow software H.265 choices and did not provide a sufficiently useful progress experience.
- Port 80 is occupied; this product must use port 3462.

## V5 corrective architecture

- Removed Streamlit production entry point and Streamlit configuration.
- FastAPI server with dedicated HTML/CSS/JS UI.
- Client-side top navigation: switching tools causes no conversion/render/encode work.
- Restored all 11 original tools as visible product capabilities.
- Bounded background-job pool for heavy operations.
- Upload progress followed by processing progress, stage, elapsed time and ETA.
- Persistent task dock while moving between tools.
- Editor page render/text spans cached by document version.
- Lazy page thumbnails; normal edits refresh only the active page.
- Disk-backed 12-step undo.
- Launcher protects port 3462 and restarts after unexpected server exit.

## PDF Editor

- Click real selectable text on the page.
- Contextual text editing with detected font approximation, source size and color.
- Transparent text-only redaction before replacement to preserve underlying page graphics where possible.
- Click-to-place text, image/logo/stamp and signature.
- Draw or upload signature.
- Highlight and permanent redaction.
- Rotate, duplicate, delete, reorder pages.
- Undo, reset, download.

## Compression policy

Smart PDF modes optimize oversized embedded raster images while retaining PDF text/vector instructions:

- High Quality: 220 DPI / JPEG 90
- Smart Balanced: 170 DPI / JPEG 84 (default)
- Strong: 130 DPI / JPEG 76
- 100% Lossless: structural optimization only

If a result saves less than both 2% and 0.5 MB, the UI reports that the PDF is already efficiently encoded at that quality level instead of calling the tiny reduction a major success.

Video compression prefers supported NVIDIA / Intel Quick Sync / AMD encoders and falls back to fast CPU encoding if a hardware encoder cannot initialize. FFmpeg timeline progress drives the percentage display; no hard file-size cutoff truncates the video.

## Validation

The downloadable V5 package passes 14 automated tests covering PDF render identity, direct text editing, background preservation, image overlay, page manipulation, smart PDF compression, real video progress, editor API flow, split/text-PDF jobs, image conversion and Images-to-PDF.
