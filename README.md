# Next Topper Studio - Play with Document

Commercial local/VLAN document and media utility built with Streamlit.

## Version 2.0 commercial upgrade

### PDF Editor
- Reorder, delete and duplicate pages
- Rotate pages
- Add text boxes
- Add logo, image, stamp or signature overlays
- Highlight exact text
- Replace visible text without rasterizing the whole page
- Permanent text redaction
- Edit document metadata
- Live preview, undo and reset

### PDF quality policy
The default PDF optimizer is **lossless structural optimization**. It does not rasterize pages and does not intentionally downsample existing images. It removes unreachable/duplicate PDF objects and compresses eligible internal streams.

If structural optimization cannot make a file smaller, the application returns the original bytes instead of creating a larger "optimized" file.

Ghostscript prepress compression remains available only as an explicitly labeled optional mode because it can rewrite/recompress PDF internals. It is no longer described as zero-loss.

### Major bugs fixed
1. Removed unused `pythoncom` import that could crash startup when `pywin32` was absent.
2. Added `requirements.txt` for reproducible installation.
3. Replaced the hard-coded launcher Python path and `D:\apppdfconv` path.
4. Replaced the false Ghostscript "zero quality loss" claim with a tested structural optimizer.
5. Removed the old video `-fs 470M` cutoff that could truncate output.
6. Added subprocess return-code and output validation.
7. Added robust mixed/reverse PDF page ranges such as `1-3,5,8-6`.
8. Added selectable 150-600 DPI PDF image export as one ZIP file.
9. Added bounded PDF edit history to control memory use.

## Installation on Windows
1. Install Python 3.11 or newer.
2. Run `INSTALL_WINDOWS.bat`.
3. Optional: install LibreOffice for Office-to-PDF conversion.
4. Optional: install Ghostscript only for the explicitly non-lossless compression mode.
5. Run `launch_studio.bat`.

The launcher and Streamlit configuration default to **port 3462** because port 80 is already occupied on the target server.

To temporarily use another port:

```bat
set NEXTTOPPER_PORT=3463
launch_studio.bat
```

Direct launch:

```bat
python -m streamlit run app.py --server.port 3462 --server.address 0.0.0.0
```

## Tests

```bash
python -m unittest discover -s tests -v
```

The lossless optimizer regression test renders the PDF before and after optimization and requires pixel-identical output.

## Source layout
- `app.py` - Streamlit UI and tool routing
- `pdf_engine.py` - PDF editing and optimization engine
- `app_services.py` - external tool discovery and subprocess helpers
- `tests/test_pdf_engine.py` - PDF quality/editing regression tests
- `.streamlit/config.toml` - Streamlit server/theme settings
- `INSTALL_WINDOWS.bat` - dependency installer
- `launch_studio.bat` - portable launcher
