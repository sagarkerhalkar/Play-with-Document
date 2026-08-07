# Next Topper Studio 5.0 — Play with Document

**Port: 3462**  
**Runtime: FastAPI + dedicated browser UI (no Streamlit)**  
**Scope: local/VLAN commercial document and media workstation**

## Why V5 exists

V4 changed the backend but visually stayed too close to the old product (dark navigation rail, dashboard cards, and form-heavy editing). It also reduced the visible tool inventory. V5 is a full product reset based on the original app requirements **plus the latest requirements from the chat**.

V5 must not be treated as a cosmetic reskin. The locked requirements are below.

## LOCKED REQUIREMENTS FROM THE USER

### Completely new international UI/UX
- Do not reuse the old permanent dark sidebar / V3 / V4 visual pattern.
- Use a clean commercial product bar with top navigation.
- Home shows the complete tool inventory immediately.
- Each tool opens into a focused workspace instead of one endless dashboard page.
- Compact cards, consistent typography/spacing, responsive layout, professional controls.
- UI remains responsive while processing is running.

### Real professional PDF Editor
- PDF Editor is a first-class top-level tool.
- Three-pane workspace: lazy page thumbnails, PDF canvas, contextual Properties inspector.
- Select existing selectable PDF text by clicking it directly on the page.
- Edit selected text from the inspector without rasterizing the whole PDF page.
- Detect source size/font-style approximation/color as the starting values.
- Add text, image/logo/stamp and signature by clicking the page location.
- Draw or upload signatures.
- Highlight and permanently redact selected text.
- Rotate, duplicate and delete pages.
- Advanced page reorder/duplicate specification remains available.
- Undo, Reset and Download.
- Scanned/image-only PDFs are identified as requiring OCR for direct text selection.

### Editor performance and crash prevention
- Do not reload all thumbnails after every edit.
- Generate thumbnails lazily only near the visible page rail.
- Cache page renders and extracted text spans by editor version.
- Load active-page image and text layer in parallel.
- Normal edits refresh only the current page.
- Undo snapshots are disk-backed.
- Limit background-job concurrency to protect RAM/CPU.
- Clean stale temporary sessions/jobs.
- Launcher records unexpected exits and automatically restarts V5.

### PDF compression
Modes:
- High Quality — 220 DPI / JPEG quality 90.
- Smart Balanced (default) — 170 DPI / JPEG quality 84.
- Strong — 130 DPI / JPEG quality 76.
- 100% Lossless — structural optimization only.

Smart modes preserve selectable PDF text and vector page instructions while optimizing oversized raster images individually. Lossless mode never silently becomes lossy. If saving is below 2% and below 0.5 MB, V5 says the PDF is already efficiently encoded instead of presenting a tiny reduction as a major compression success.

Always show original size, output size, saved MB/%, stage and completion state.

### Video compression
- Do not always use slow software libx265 medium.
- Prefer NVIDIA / Intel Quick Sync / AMD hardware encoding where usable.
- Fast mode prioritizes fast hardware H.264; Balanced/Smaller prefer hardware HEVC.
- Retry safely with fast CPU fallback if a hardware encoder cannot initialize.
- Never truncate the timeline with a hard file-size cutoff.
- Show actual FFmpeg timeline percentage, stage, elapsed time and ETA.

### Every long operation shows progress
For noticeable tasks show:
- upload percentage while a large file is being transferred,
- processing percentage,
- current stage,
- elapsed time,
- ETA where calculable,
- success/failure state,
- download action.

A persistent task dock remains visible if the user changes tools.

### Complete original tool inventory
1. PDF Editor
2. PDF Compressor
3. Word / Office → PDF
4. PDF → Word
5. Text → PDF
6. Split / Reorder PDF
7. Merge PDFs
8. PDF → Images
9. Images → PDF
10. Image Format Converter
11. Video Compressor

No tool may be silently dropped in a redesign.

### Performance rule for all tabs
- Navigation is client-side and starts no server work.
- No thumbnails/conversions/scans/encodes start just by opening a tab.
- Heavy utilities use the common background-job system.
- Editor fetches only the current page and visible thumbnails.

### Deployment
- Port 3462 by default because port 80 is occupied.
- Bind 0.0.0.0 for LAN use.
- One production entry point: server.py.
- One portable launcher: launch_studio.bat.
- One installer: INSTALL_WINDOWS.bat.
- STOP_PORT_3462.bat is included for intentionally stopping an older process occupying 3462.
- Dedicated .venv.

## V5 navigation

The old dark sidebar is gone. V5 uses a top product bar:

**Home · Edit PDF · Compress PDF · Convert · Organize · Images · Video**

Home exposes all 11 tools as application tiles. Convert, Organize and Images contain focused related tools without loading them until the user starts an operation.

## Performance changes

### PDF Editor
- IntersectionObserver thumbnail lazy loading.
- 64-DPI cached JPEG thumbnails.
- 128-DPI active page render by default.
- Cached active-page text-span JSON.
- Active page image and text spans fetched concurrently.
- Current-page-only refresh for normal edits.
- Disk-backed 12-step undo.

### Background processing
- Shared bounded worker pool prevents unlimited simultaneous CPU/RAM-heavy jobs.
- PDF/video compression, split, merge, PDF image export, Office→PDF, PDF→Word, Images→PDF and image conversion run as jobs.
- Navigation remains usable while a job is running.

## Installation on Windows

1. Extract V5 to a new folder; do not overwrite V3/V4 while testing.
2. Install Python 3.11+.
3. Run `INSTALL_WINDOWS.bat`.
4. Optional: LibreOffice for Office→PDF; a full system FFmpeg in PATH is recommended for GPU video encoding.
5. Run `launch_studio.bat`.
6. Open `http://localhost:3462` or `http://SERVER-IP:3462` from a LAN client.

## Validation

```bat
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

V5 validation includes PDF editing, background utilities, smart PDF compression and real video progress tests.

## Important quality truth

There is no general algorithm that can guarantee both large PDF size reduction and bit-for-bit original image quality on every PDF. If the source is already efficiently encoded, true lossless optimization may only save a small amount. V5 therefore keeps lossless and smart image compression as separate, clearly labeled choices rather than making a false “zero quality loss + huge compression” claim.
