"""Sashova icon set: 24x24 line icons drawn with currentColor."""
from __future__ import annotations

DOC = '<path d="M7 3h7l5 5v12a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z"/><path d="M14 3v5h5"/>'

ICONS: dict[str, str] = {
    "merge": '<path d="M6 4v4a5 5 0 0 0 5 5h1"/><path d="M18 4v4a5 5 0 0 1-5 5h-1"/><path d="M12 13v7"/><path d="M9 17l3 3 3-3"/>',
    "split": '<path d="M12 4v7"/><path d="M12 11c0 3-6 3-6 7v2"/><path d="M12 11c0 3 6 3 6 7v2"/><path d="M9 7l3-3 3 3"/>',
    "remove": DOC + '<path d="M9.5 14.5h5"/>',
    "rotate": '<path d="M20 12a8 8 0 1 1-2.34-5.66"/><path d="M20 4v4.5h-4.5"/>',
    "numbers": DOC + '<path d="M10.5 11.5l-1 7M14 11.5l-1 7M9 13.5h6M8.5 16.5h6"/>',
    "crop": '<path d="M6 2v14a2 2 0 0 0 2 2h14"/><path d="M2 6h14a2 2 0 0 1 2 2v14"/>',
    "compress": '<path d="M4 9h5V4"/><path d="M20 9h-5V4"/><path d="M4 15h5v5"/><path d="M20 15h-5v5"/>',
    "repair": '<path d="M14.7 6.3a4 4 0 0 0-5.3 5.3L4 17l3 3 5.4-5.4a4 4 0 0 0 5.3-5.3l-2.4 2.4-2.6-.6-.6-2.6z"/>',
    "ocr": '<path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3"/><path d="M8 10h8M8 14h5"/>',
    "word": DOC + '<path d="M9 12l1.2 5 1.8-4 1.8 4L15 12"/>',
    "excel": DOC + '<path d="M9.5 12l5 5.5M14.5 12l-5 5.5"/>',
    "ppt": DOC + '<path d="M10 17.5V12h2.5a1.75 1.75 0 0 1 0 3.5H10"/>',
    "image": '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="M21 15.5l-5-5L7 19"/>',
    "text": DOC + '<path d="M9 12h6M9 15h6M9 18h3.5"/>',
    "code": '<path d="M8 8l-4 4 4 4M16 8l4 4-4 4M13.5 5.5l-3 13"/>',
    "archive": '<rect x="3" y="4" width="18" height="4.5" rx="1"/><path d="M5 8.5V19a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8.5"/><path d="M10 12.5h4"/>',
    "markdown": '<rect x="2.5" y="6" width="19" height="12" rx="2"/><path d="M6 15V9l2.5 3L11 9v6M17 9v6M15 13l2 2 2-2"/>',
    "edit": '<path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
    "sign": '<path d="M3 16c3 0 4-8 7-8 2.5 0-1.5 8 1.5 8 2 0 2.5-3 4-3s1.5 3 5.5 3"/><path d="M3 20.5h18"/>',
    "watermark": '<path d="M12 3s6 6.4 6 11a6 6 0 0 1-12 0c0-4.6 6-11 6-11z"/><path d="M9.5 15a2.5 2.5 0 0 0 2.5 2.5"/>',
    "redact": DOC + '<path d="M9 12h6M9 15.5h6" stroke-width="2.6"/>',
    "form": DOC + '<path d="M9 13l1.5 1.5L13.5 11.5M9 18h6"/>',
    "lock": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/><path d="M12 15v2"/>',
    "unlock": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 7.6-1.8"/><path d="M12 15v2"/>',
    "key": '<circle cx="8" cy="15" r="4"/><path d="M10.9 12.1L20 3M16.5 6.5l3 3M14 9l2 2"/>',
    "compare": '<rect x="3" y="4" width="7" height="16" rx="1.5"/><rect x="14" y="4" width="7" height="16" rx="1.5"/><path d="M5.5 9h2M5.5 12h2M16.5 9h2M16.5 12h2"/>',
    "convert": '<path d="M4 12a8 8 0 0 1 14-5.3"/><path d="M18.5 3v4h-4"/><path d="M20 12a8 8 0 0 1-14 5.3"/><path d="M5.5 21v-4h4"/>',
    "video": '<rect x="3" y="6" width="13" height="12" rx="2"/><path d="M16 10.5l5-3v9l-5-3"/>',
    # interface icons
    "upload": '<path d="M12 16V4M7 9l5-5 5 5"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/>',
    "download": '<path d="M12 4v12M7 11l5 5 5-5"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "shield": '<path d="M12 3l7 3v5c0 5-3.5 8.5-7 10-3.5-1.5-7-5-7-10V6z"/><path d="M9 12l2 2 4-4"/>',
    "bolt": '<path d="M13 3L5 13.5h6L10 21l8-10.5h-6z"/>',
    "devices": '<rect x="3" y="4" width="13" height="10" rx="1.5"/><path d="M7 18h5"/><rect x="17" y="8" width="4.5" height="12" rx="1"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    "up": '<path d="M6 15l6-6 6 6"/>',
    "down": '<path d="M6 9l6 6 6-6"/>',
    "file": DOC,
}


def svg(name: str, size: int = 24, cls: str = "") -> str:
    body = ICONS.get(name, DOC)
    c = f' class="{cls}"' if cls else ""
    return (f'<svg{c} width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{body}</svg>')


LOGO = ('<svg class="logo-mark" width="34" height="34" viewBox="0 0 34 34" aria-hidden="true">'
        '<rect width="34" height="34" rx="9" fill="#2d46e0"/>'
        '<path d="M24 0h1a9 9 0 0 1 9 9v1z" fill="#f5b53d"/>'
        '<path d="M22 11.6c-.9-1.9-2.8-3-5.1-3-3 0-5.1 1.6-5.1 4 0 5.5 10.6 2.9 10.6 8.6 0 2.5-2.2 4.3-5.4 4.3-2.6 0-4.7-1.3-5.6-3.4" '
        'fill="none" stroke="#fff" stroke-width="2.8" stroke-linecap="round"/></svg>')
