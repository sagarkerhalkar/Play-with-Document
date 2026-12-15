"""Server-rendered pages: home, one page per tool, pricing, account, legal pages, SEO files."""
from __future__ import annotations

import datetime as _dt
import html
import json
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, Response

from icons import LOGO, svg
from site_config import settings

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
ASSET_VERSION = "9.0.0"

_catalog_cache: dict[str, Any] = {}


def catalog() -> dict:
    p = STATIC / "tools.json"
    mtime = p.stat().st_mtime
    if _catalog_cache.get("mtime") != mtime:
        data = json.loads(p.read_text(encoding="utf-8"))
        data["by_slug"] = {t["slug"]: t for t in data["tools"]}
        _catalog_cache.clear()
        _catalog_cache.update({"mtime": mtime, "data": data})
    return _catalog_cache["data"]


def tool_name(slug: str) -> str:
    t = catalog()["by_slug"].get(slug or "")
    return t["name"] if t else ""


def e(v: Any) -> str:
    return html.escape("" if v is None else str(v), quote=True)


# (icon colour, tint) per category
CATEGORY_COLORS = {
    "organize": ("#c2410c", "#fff0e6"),
    "optimize": ("#2d46e0", "#eceffe"),
    "convert-to": ("#0369a1", "#e3f2fb"),
    "convert-from": ("#7c3aed", "#f1eafe"),
    "edit": ("#be185d", "#fde8f1"),
    "security": ("#334155", "#edf0f4"),
    "media": ("#0e7490", "#e1f4f8"),
}


def size_text(mb: int) -> str:
    return f"{mb // 1024} GB" if mb >= 1024 and mb % 1024 == 0 else f"{mb} MB"


def tile(tool: dict, size: str = "") -> str:
    fg, bg = CATEGORY_COLORS.get(tool["category"], ("#334155", "#edf0f4"))
    px = {"xs": 16, "sm": 20, "lg": 30}.get(size, 24)
    return f'<span class="tile {size}" style="--fg:{fg};--bg:{bg}" aria-hidden="true">{svg(tool.get("icon", "file"), px)}</span>'


# ------------------------------------------------------------------ ads
def ad_slot(kind: str, show_ads: bool) -> str:
    if not show_ads:
        return ""
    slot = {"top": settings.adsense_slot_top, "side": settings.adsense_slot_side, "result": settings.adsense_slot_result}.get(kind, "")
    if settings.adsense_client and slot:
        return (
            f'<div class="ad ad-{kind}"><span class="ad-label">Advertisement</span>'
            f'<ins class="adsbygoogle" style="display:block" data-ad-client="{e(settings.adsense_client)}" '
            f'data-ad-slot="{e(slot)}" data-ad-format="auto" data-full-width-responsive="true"></ins></div>'
        )
    if settings.ad_placeholders:
        return f'<div class="ad ad-{kind} ad-placeholder"><span class="ad-label">Advertisement</span><div>Ad space ({e(kind)})</div></div>'
    return ""


# ------------------------------------------------------------------ layout
def nav_menu() -> str:
    cat = catalog()
    cols = []
    for c in cat["categories"]:
        items = "".join(
            f'<a href="/{e(t["slug"])}">{tile(t, "xs")}<span>{e(t["name"])}</span></a>'
            for t in cat["tools"] if t["category"] == c["id"]
        )
        cols.append(f'<div class="menu-col"><h4>{e(c["name"])}</h4>{items}</div>')
    return "".join(cols)


def header(user: Any) -> str:
    if settings.inhouse_mode:
        account = ('<button class="name-chip hidden" id="nameChip" type="button" title="Change your name">'
                   '<span class="avatar" id="nameInitial">?</span><span id="nameText"></span></button>') if settings.ask_name else ""
    elif user:
        badge = '<span class="badge-premium">Premium</span>' if user.is_premium else ""
        initial = e((user.name or user.email or "?")[:1].upper())
        account = f'<a class="account-chip" href="/account">{badge}<span class="avatar">{initial}</span><span class="sr-only">My account</span></a>'
    else:
        account = '<a class="btn text" href="/login">Log in</a><a class="btn primary" href="/signup">Sign up free</a>'
    return f"""
<header class="site-header">
  <div class="wrap header-row">
    <a class="logo" href="/" aria-label="{e(settings.site_name)} home">{LOGO}<span class="logo-text">{e(settings.site_name)}</span></a>
    <nav class="main-nav" aria-label="Main">
      <div class="menu"><button class="menu-btn" type="button" aria-expanded="false">All tools {svg("down", 16)}</button>
        <div class="mega">{nav_menu()}</div></div>
      <a href="/compress-pdf">Compress</a><a href="/merge-pdf">Merge</a>
      <a href="/pdf-to-word">PDF to Word</a><a href="/edit-pdf">Edit PDF</a>
      {'' if settings.inhouse_mode else '<a href="/pricing">Pricing</a>'}
    </nav>
    <div class="header-actions">{account}</div>
    <button class="burger" type="button" aria-label="Open menu"><span></span><span></span><span></span></button>
  </div>
</header>"""


def footer() -> str:
    cat = catalog()
    cols = []
    for c in cat["categories"][:4]:
        links = "".join(f'<a href="/{e(t["slug"])}">{e(t["name"])}</a>' for t in cat["tools"] if t["category"] == c["id"])
        cols.append(f'<div><h4>{e(c["name"])}</h4>{links}</div>')
    year = _dt.date.today().year
    if settings.inhouse_mode:
        company_col = '<div><h4>Company</h4><a href="/about">About</a><a href="/contact">Contact</a><a href="/privacy">Privacy policy</a></div>'
    else:
        company_col = ('<div><h4>Company</h4><a href="/pricing">Pricing</a><a href="/about">About</a><a href="/contact">Contact</a>'
                       '<a href="/privacy">Privacy policy</a><a href="/terms">Terms of use</a><a href="/refund-policy">Refund policy</a></div>')
    return f"""
<footer class="site-footer">
  <div class="wrap footer-grid">
    <div class="footer-brand"><a class="logo" href="/">{LOGO}<span class="logo-text">{e(settings.site_name)}</span></a>
      <p>Free online tools for PDF, documents, images and video. Files are deleted automatically after {settings.file_retention_minutes} minutes.</p></div>
    {''.join(cols)}
    {company_col}
  </div>
  <div class="wrap footer-bottom">© {year} {e(settings.company_name)}. All rights reserved.</div>
</footer>"""


def boot_payload(page: str, user: Any, plan: Any, show_ads: bool, tool: dict | None, capabilities: dict) -> dict:
    return {
        "page": page,
        "tool": tool,
        "user": user.public() if user else None,
        "plan": {
            "name": plan.name, "max_file_mb": plan.max_file_mb, "max_video_mb": plan.max_video_mb,
            "max_files": plan.max_files_per_job, "max_request_mb": settings.max_request_mb,
        },
        "ads": {"show": show_ads, "client": settings.adsense_client, "result_slot": settings.adsense_slot_result,
                "placeholders": settings.ad_placeholders},
        "payments": {"enabled": settings.payments_enabled, "monthly": settings.premium_monthly_inr,
                     "yearly": settings.premium_yearly_inr, "site": settings.site_name},
        "features": {"html_url": not settings.public_mode},
        "inhouse": settings.inhouse_mode,
        "ask_name": settings.inhouse_mode and settings.ask_name and page not in {"admin"},
        "capabilities": capabilities,
        "retention_minutes": settings.file_retention_minutes,
    }


def render_page(*, request: Request, user: Any, plan: Any, page: str, title: str, description: str,
                body: str, canonical_path: str, tool: dict | None = None, capabilities: dict | None = None,
                scripts: list[str] | None = None, noindex: bool = False, jsonld: dict | None = None) -> HTMLResponse:
    show_ads = settings.ads_enabled and plan.show_ads
    boot = json.dumps(boot_payload(page, user, plan, show_ads, tool, capabilities or {}), ensure_ascii=False).replace("</", "<\\/")
    adsense_head = ""
    if show_ads and settings.adsense_client:
        adsense_head = (f'<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={e(settings.adsense_client)}" '
                        'crossorigin="anonymous"></script>')
    canonical = settings.public_base_url + canonical_path
    script_tags = "".join(f'<script src="/static/{e(s)}?v={ASSET_VERSION}" defer></script>' for s in (scripts or []))
    ld = ""
    if jsonld:
        ld_json = json.dumps(jsonld, ensure_ascii=False).replace("</", "<\\/")
        ld = f'<script type="application/ld+json">{ld_json}</script>'
    robots = '<meta name="robots" content="noindex">' if noindex else ""
    doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(description)}">
<link rel="canonical" href="{e(canonical)}">
{robots}
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(description)}">
<meta property="og:type" content="website">
<meta property="og:url" content="{e(canonical)}">
<meta name="theme-color" content="#2d46e0">
<link rel="icon" href="/static/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/static/site.css?v={ASSET_VERSION}">
{adsense_head}
{ld}
</head>
<body data-page="{e(page)}">
{header(user)}
<main id="main">{body}</main>
{footer()}
<div id="toast" class="toast" role="status" aria-live="polite"></div>
<script id="boot" type="application/json">{boot}</script>
<script src="/static/site.js?v={ASSET_VERSION}" defer></script>
{script_tags}
</body>
</html>"""
    return HTMLResponse(doc)


# ------------------------------------------------------------------ page bodies
def home_body(show_ads: bool) -> str:
    cat = catalog()
    by = cat["by_slug"]
    chips = '<button class="chip active" data-cat="all" type="button">All tools</button>' + "".join(
        f'<button class="chip" data-cat="{e(c["id"])}" type="button">{e(c["name"])}</button>' for c in cat["categories"])
    cards = "".join(
        f'<a class="tool-card" href="/{e(t["slug"])}" data-cat="{e(t["category"])}" data-name="{e(t["name"].lower())}">{tile(t)}'
        f'<span class="tool-card-text"><b>{e(t["name"])}</b><span>{e(t["tagline"])}</span></span></a>'
        for t in cat["tools"]
    )
    popular = "".join(f'<a href="/{s_}">{e(by[s_]["name"])}</a>' for s_ in ["compress-pdf", "merge-pdf", "pdf-to-word", "jpg-to-pdf", "edit-pdf"] if s_ in by)
    sheets = (
        '<div class="fan" aria-hidden="true">'
        '<div class="sheet s1"><span class="kind k-pdf">PDF</span><i></i><i></i><i class="short"></i><i></i><i class="short"></i></div>'
        '<div class="sheet s2"><span class="kind k-doc">DOCX</span><i></i><i class="short"></i><i></i><i></i></div>'
        '<div class="sheet s3"><span class="kind k-img">JPG</span><div class="pic"></div></div>'
        f'<div class="badge-saved">{svg("compress", 16)} 8.4 MB to 2.1 MB</div>'
        '</div>'
    )
    return f"""
<section class="hero">
  <div class="wrap hero-grid">
    <div class="hero-copy">
      <h1>Do more with every PDF.</h1>
      <p class="lead">Compress, convert, merge, edit and sign documents in seconds. {len(cat["tools"])} tools, free to use, nothing to install.</p>
      <label class="search">{svg("search", 20)}<input id="toolSearch" type="search" placeholder="Find a tool, e.g. compress or Word" aria-label="Find a tool"></label>
      <p class="popular"><span>Popular:</span>{popular}</p>
    </div>
    {sheets}
  </div>
</section>
<section class="wrap tools-section" id="tools">
  {ad_slot("top", show_ads)}
  <div class="chips" role="group" aria-label="Filter tools">{chips}</div>
  <div class="tool-grid" id="toolGrid">{cards}</div>
  <p class="empty-search hidden" id="noTools">No tool matches that search. Try a shorter word like "pdf" or "image".</p>
</section>
<section class="band">
  <div class="wrap trust">
    <div>{svg("shield", 28)}<h3>Private by default</h3><p>Files are processed on our own servers and deleted automatically within {settings.file_retention_minutes} minutes. Nobody looks at them.</p></div>
    <div>{svg("bolt", 28)}<h3>Fast, even for big files</h3><p>Heavy work runs in the background with live progress, so you always know how long is left.</p></div>
    <div>{svg("devices", 28)}<h3>Works on any device</h3><p>Windows, Mac, Linux, Android or iPhone. All you need is a browser.</p></div>
  </div>
</section>
{"" if settings.inhouse_mode else f'''<section class="wrap cta-wrap"><div class="premium-cta">
  <div><h2>Sashova Premium</h2><p>No ads, bigger files, more tasks at once. From ₹{settings.premium_monthly_inr} a month.</p></div>
  <a class="btn light big" href="/pricing">See plans</a>
</div></section>'''}"""


def tool_body(tool: dict, show_ads: bool, available: bool) -> str:
    cat = catalog()
    steps = "".join(f"<li><span>{i}</span><p>{e(s_)}</p></li>" for i, s_ in enumerate(tool.get("steps", []), 1))
    faq = "".join(f"<details><summary>{e(q)}</summary><p>{e(a)}</p></details>" for q, a in tool.get("faq", []))
    related = [t for t in cat["tools"] if t["category"] == tool["category"] and t["slug"] != tool["slug"]][:6]
    rel = "".join(f'<a class="mini-card" href="/{e(t["slug"])}">{tile(t, "sm")}<span>{e(t["name"])}</span></a>' for t in related)
    cat_name = next((c["name"] for c in cat["categories"] if c["id"] == tool["category"]), "")
    unavailable = "" if available else (
        '<div class="notice warn">This tool needs an extra program that isn\'t installed on the server yet. Please try again later.</div>')
    is_editor = tool["input"] == "editor"
    if is_editor:
        workspace = (STATIC / "partials" / "editor.html").read_text(encoding="utf-8")
    else:
        workspace = '<div id="tool-app" class="workspace"><noscript>Please turn on JavaScript to use this tool.</noscript></div>'
    side = "" if is_editor else f'<aside class="tool-side">{ad_slot("side", show_ads)}</aside>'
    return f"""
<section class="tool-head">
  <div class="wrap">
    <nav class="crumbs" aria-label="Breadcrumb"><a href="/">Home</a><span>/</span><a href="/#tools">{e(cat_name)}</a></nav>
    <div class="tool-title">{tile(tool, "lg")}<div><h1>{e(tool["name"])}</h1><p class="lead">{e(tool["tagline"])}</p></div></div>
  </div>
</section>
<section class="wrap tool-layout{' editor-layout' if is_editor else ''}">
  <div class="tool-main">
    {ad_slot("top", show_ads)}
    {unavailable}
    {workspace}
  </div>
  {side}
</section>
<template id="ad-result-tpl">{ad_slot("result", show_ads)}</template>
<section class="wrap guide">
  <div class="howto"><h2>How to use {e(tool["name"])}</h2><ol>{steps}</ol><p class="muted">{e(tool["description"])}</p></div>
  <div class="faq"><h2>Common questions</h2>{faq}</div>
</section>
<section class="wrap related"><h2>Related tools</h2><div class="mini-grid">{rel}</div></section>"""


def pricing_body(user: Any) -> str:
    f, p = settings.free_plan, settings.premium_plan
    pay = settings.payments_enabled
    if user and user.is_premium:
        until = _dt.datetime.fromtimestamp(user.premium_until).strftime("%d %b %Y")
        cta_premium = f'<div class="notice ok">You have Premium until {e(until)}. You can extend it below.</div>'
    else:
        cta_premium = ""
    buttons = (
        f'<button class="btn primary block buy" data-plan="monthly" type="button">Get Premium for ₹{settings.premium_monthly_inr}/month</button>'
        f'<button class="btn ghost block buy" data-plan="yearly" type="button">Or ₹{settings.premium_yearly_inr} for a year</button>'
    ) if pay else '<button class="btn ghost block" type="button" disabled>Online payment coming soon</button>'
    if pay and not user:
        buttons += '<p class="small muted">You will be asked to log in or sign up first.</p>'
    return f"""
<section class="page-head"><div class="wrap"><h1>Plans for everyone</h1><p class="lead">Every tool is free. Premium removes ads and lifts the limits.</p></div></section>
<section class="wrap pricing">
  <div class="price-card">
    <h2>Free</h2><div class="price">₹0</div>
    <ul>
      <li>All {len(catalog()["tools"])} tools</li>
      <li>Files up to {size_text(f.max_file_mb)} (videos up to {size_text(f.max_video_mb)})</li>
      <li>Up to {f.max_files_per_job} files per task</li>
      <li>{f.jobs_per_hour} tasks per hour</li>
      <li>Shows ads</li>
    </ul>
    <a class="btn ghost block" href="/">Start using tools</a>
  </div>
  <div class="price-card featured">
    <span class="ribbon">Most popular</span>
    <h2>Premium</h2><div class="price">₹{settings.premium_monthly_inr}<small>/month</small></div>
    <ul>
      <li><b>No ads</b></li>
      <li>Files up to {size_text(p.max_file_mb)} (videos up to {size_text(p.max_video_mb)})</li>
      <li>Up to {p.max_files_per_job} files per task</li>
      <li>{p.concurrent_jobs} tasks at the same time</li>
      <li>Priority support</li>
    </ul>
    {cta_premium}
    {buttons}
  </div>
</section>"""


def auth_body(kind: str) -> str:
    if kind == "signup":
        return """
<section class="auth-wrap"><form class="auth-card" id="authForm" data-kind="signup" novalidate>
  <h1>Create your account</h1><p class="muted">Free forever. Upgrade to Premium any time.</p>
  <label>Name<input name="name" autocomplete="name" maxlength="80"></label>
  <label>Email<input name="email" type="email" autocomplete="email" required></label>
  <label>Password<input name="password" type="password" autocomplete="new-password" minlength="8" required></label>
  <p class="small muted">At least 8 characters.</p>
  <button class="btn primary block" type="submit">Sign up</button>
  <p class="form-error hidden" id="authError"></p>
  <p class="small">Already have an account? <a href="/login">Log in</a></p>
  <p class="small muted">By signing up you agree to the <a href="/terms">Terms</a> and <a href="/privacy">Privacy policy</a>.</p>
</form></section>"""
    return """
<section class="auth-wrap"><form class="auth-card" id="authForm" data-kind="login" novalidate>
  <h1>Log in</h1>
  <label>Email<input name="email" type="email" autocomplete="email" required></label>
  <label>Password<input name="password" type="password" autocomplete="current-password" required></label>
  <button class="btn primary block" type="submit">Log in</button>
  <p class="form-error hidden" id="authError"></p>
  <p class="small">New here? <a href="/signup">Create an account</a></p>
  <p class="small muted">Forgot your password? Contact us and we will reset it.</p>
</form></section>"""


def account_body(user: Any) -> str:
    if user.is_premium:
        until = _dt.datetime.fromtimestamp(user.premium_until).strftime("%d %b %Y")
        plan = f'<p><span class="badge-premium">Premium</span> active until <b>{e(until)}</b>. No ads, bigger files.</p><a class="btn ghost" href="/pricing">Extend Premium</a>'
    else:
        plan = '<p>You are on the <b>Free</b> plan.</p><a class="btn primary" href="/pricing">Upgrade to Premium</a>'
    return f"""
<section class="wrap account">
  <h1>My account</h1>
  <div class="account-grid">
    <div class="card"><h2>Profile</h2><p><b>{e(user.name or "—")}</b></p><p class="muted">{e(user.email)}</p>
      <button class="btn ghost" id="logoutBtn" type="button">Log out</button></div>
    <div class="card"><h2>Plan</h2>{plan}</div>
    <form class="card" id="passwordForm"><h2>Change password</h2>
      <label>Current password<input name="current" type="password" autocomplete="current-password" required></label>
      <label>New password<input name="new" type="password" autocomplete="new-password" minlength="8" required></label>
      <button class="btn primary" type="submit">Update password</button>
      <p class="form-error hidden" id="pwError"></p></form>
  </div>
</section>"""


def legal_body(kind: str) -> str:
    site, company = e(settings.site_name), e(settings.company_name)
    contact = e(settings.contact_email) if settings.contact_email else "the email address on our Contact page"
    mins = settings.file_retention_minutes
    today = _dt.date.today().strftime("%d %B %Y")
    if kind == "privacy":
        return f"""<section class="wrap legal"><h1>Privacy policy</h1><p class="muted">Last updated {today}</p>
<h2>Files you upload</h2><p>Files you upload to {site} are used only to perform the task you ask for. They are stored temporarily on our server and deleted automatically, normally within {mins} minutes. We do not look at, sell or share your files.</p>
<h2>Account information</h2><p>If you create an account we store your name, email address, a secure hash of your password and your plan status. We never store your password in readable form.</p>
<h2>Payments</h2><p>Premium payments are processed by Razorpay. We receive a payment confirmation but never see or store your card, UPI or bank details.</p>
<h2>Cookies</h2><p>We use a small number of cookies: one to keep you logged in, and one anonymous identifier so only you can download your processed files. Free pages show ads from Google AdSense; Google and its partners may use cookies to show and measure ads. You can learn more and control ad personalisation at <a href="https://policies.google.com/technologies/ads" rel="noopener" target="_blank">Google's ads policy page</a>.</p>
<h2>Fonts</h2><p>Our pages load fonts from Google Fonts, which means your browser connects to Google's servers when you open the site.</p>
<h2>Logs</h2><p>Like most websites, our server may record basic technical data such as IP address and browser type to protect the service against abuse.</p>
<h2>Your choices</h2><p>You can ask us to delete your account and its data at any time by writing to {contact}.</p>
<h2>Contact</h2><p>Questions about this policy: {contact}.</p></section>"""
    if kind == "terms":
        return f"""<section class="wrap legal"><h1>Terms of use</h1><p class="muted">Last updated {today}</p>
<h2>Using the service</h2><p>{site} provides online tools for working with documents, images and video. You may use them for lawful purposes only, and only on files you have the right to process.</p>
<h2>Your files</h2><p>You keep all rights to your files. You give us permission to process them solely to deliver the result you request. Files are deleted automatically after processing.</p>
<h2>Passwords and protected files</h2><p>Unlock and password-removal tools only work when you supply the correct current password. Do not use them on files you are not authorised to open.</p>
<h2>Premium</h2><p>Premium is a prepaid plan for the period you choose (monthly or yearly). It does not renew automatically. Because access starts immediately, payments are generally non-refundable, except where required by law or if the service is unavailable for a long period.</p>
<h2>Fair use</h2><p>To keep the service fast for everyone we apply limits on file size, number of files and tasks per hour. Automated or abusive use may be blocked.</p>
<h2>No warranty</h2><p>The service is provided "as is". Always keep a copy of your original files. {company} is not liable for any loss arising from use of the service, to the extent permitted by law.</p>
<h2>Changes</h2><p>We may update these terms. Continued use after changes means you accept the new terms.</p>
<h2>Contact</h2><p>{contact}</p></section>"""
    if kind == "refund-policy":
        return f"""<section class="wrap legal"><h1>Refund and cancellation policy</h1><p class="muted">Last updated {today}</p>
<h2>What you buy</h2><p>Premium is a digital service. It is a one-time prepaid plan for 1 month or 1 year and is activated on your account immediately after payment. Nothing is shipped.</p>
<h2>No automatic renewal</h2><p>Premium does not renew by itself, so there is nothing to cancel. When the period ends your account returns to the Free plan.</p>
<h2>Refunds</h2><p>If you were charged but Premium was not activated, or you were charged twice, write to {contact} within 7 days with your Razorpay payment ID and we will activate Premium or refund the payment. If the service is unavailable for a long period during your Premium time, you can ask for a partial refund. Other payments are not refundable once Premium is active.</p>
<h2>How refunds are paid</h2><p>Approved refunds go back to the original payment method through Razorpay, usually within 5 to 7 working days.</p></section>"""
    if kind == "about":
        return f"""<section class="wrap legal"><h1>About {site}</h1>
<p>{site} is a set of fast, simple tools for everyday document work: merging and splitting PDFs, compressing files, converting between PDF, Word, Excel, PowerPoint and images, editing and signing PDFs, and compressing videos.</p>
<p>Every tool runs on our own server. Files are processed and then deleted automatically, normally within {mins} minutes.</p>
{"" if settings.inhouse_mode else '<p>The free version is supported by advertising. <a href="/pricing">Premium</a> removes ads and raises the limits.</p>'}</section>"""
    if kind == "contact":
        mail = f'<a href="mailto:{e(settings.contact_email)}">{e(settings.contact_email)}</a>' if settings.contact_email else "<i>Contact email not configured yet.</i>"
        return f"""<section class="wrap legal"><h1>Contact us</h1>
<p>Questions, feedback, account or payment help: {mail}</p>
<p>Please include your account email and, for payment questions, your Razorpay payment ID. We usually reply within two working days.</p></section>"""
    raise HTTPException(404)


def not_found_body() -> str:
    return """<section class="wrap legal center"><p class="big-404">404</p><h1>Page not found</h1><p>The page you are looking for does not exist.</p><a class="btn primary" href="/">See all tools</a></section>"""


# ------------------------------------------------------------------ routes
def register(app: FastAPI, *, current: Callable[[], dict], capabilities: Callable[[], dict]) -> None:
    """Register page routes. `current()` returns the request context dict with user and plan."""

    def ctx() -> tuple[Any, Any, bool]:
        c = current()
        plan = c["plan"]
        return c.get("user"), plan, settings.ads_enabled and plan.show_ads

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        user, plan, show_ads = ctx()
        return render_page(
            request=request, user=user, plan=plan, page="home",
            title=f"{settings.site_name} – Free online PDF tools: merge, compress, convert, edit",
            description="Free online PDF tools: merge, split, compress, convert PDF to Word, Excel, PowerPoint and JPG, edit, sign and protect PDFs. Files are deleted automatically.",
            body=home_body(show_ads), canonical_path="/",
            jsonld={"@context": "https://schema.org", "@type": "WebSite", "name": settings.site_name, "url": settings.public_base_url + "/"},
        )

    @app.get("/robots.txt", response_class=PlainTextResponse)
    def robots():
        return f"User-agent: *\nDisallow: /api/\nDisallow: /account\nDisallow: /admin\nSitemap: {settings.public_base_url}/sitemap.xml\n"

    @app.get("/ads.txt", response_class=PlainTextResponse)
    def ads_txt():
        if not settings.adsense_client:
            raise HTTPException(404)
        pub = settings.adsense_client.replace("ca-", "")
        return f"google.com, {pub}, DIRECT, f08c47fec0942fa0\n"

    @app.get("/sitemap.xml")
    def sitemap():
        paths = ["/", "/about", "/contact", "/privacy"] + ([] if settings.inhouse_mode else ["/pricing", "/terms", "/refund-policy"]) + [f"/{t['slug']}" for t in catalog()["tools"]]
        urls = "".join(f"<url><loc>{e(settings.public_base_url + p)}</loc></url>" for p in paths)
        xml = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'
        return Response(xml, media_type="application/xml")

    @app.get("/{slug}", response_class=HTMLResponse)
    def page(slug: str, request: Request):
        user, plan, show_ads = ctx()
        cat = catalog()
        tool = cat["by_slug"].get(slug)
        common = dict(request=request, user=user, plan=plan, canonical_path=f"/{slug}")
        if tool:
            caps = capabilities()
            req = tool.get("requires")
            available = not req or bool(caps.get(req))
            scripts = ["editor.js"] if tool["input"] == "editor" else ["tool.js"]
            public_tool = {k: v for k, v in tool.items() if k not in {"faq", "steps", "description"}}
            follow = [x for x in ["compress-pdf", "merge-pdf", "edit-pdf", "protect-pdf", "pdf-to-word", "sign-pdf"] if x != slug][:4]
            public_tool["next"] = [{"slug": x, "name": cat["by_slug"][x]["name"], "icon": tile(cat["by_slug"][x], "sm")} for x in follow if x in cat["by_slug"]]
            return render_page(
                **common, page="tool", tool=public_tool, capabilities={"available": available},
                title=f"{tool['name']} – free online | {settings.site_name}", description=tool["description"],
                body=tool_body(tool, show_ads, available), scripts=scripts,
                jsonld={"@context": "https://schema.org", "@type": "WebApplication", "name": tool["name"],
                        "applicationCategory": "UtilitiesApplication", "operatingSystem": "Any",
                        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "INR"}},
            )
        if settings.inhouse_mode and slug in {"pricing", "login", "signup", "account", "refund-policy"}:
            return Response(status_code=303, headers={"Location": "/"})
        if slug == "pricing":
            return render_page(**common, page="pricing", title=f"Pricing – {settings.site_name} Premium",
                               description="Use every tool free, or go Premium for no ads and bigger files.",
                               body=pricing_body(user),
                               scripts=["pricing.js"])
        if slug in {"login", "signup"}:
            if user:
                return Response(status_code=303, headers={"Location": "/account"})
            return render_page(**common, page=slug, title=f"{'Log in' if slug == 'login' else 'Sign up'} – {settings.site_name}",
                               description=f"{'Log in to' if slug == 'login' else 'Create'} your {settings.site_name} account.",
                               body=auth_body(slug), noindex=True)
        if slug == "account":
            if not user:
                return Response(status_code=303, headers={"Location": "/login?next=/account"})
            return render_page(**common, page="account", title=f"My account – {settings.site_name}",
                               description="Your account", body=account_body(user), noindex=True)
        if slug in {"privacy", "terms", "about", "contact", "refund-policy"}:
            titles = {"privacy": "Privacy policy", "terms": "Terms of use", "about": "About", "contact": "Contact", "refund-policy": "Refund and cancellation policy"}
            return render_page(**common, page="legal", title=f"{titles[slug]} – {settings.site_name}",
                               description=f"{titles[slug]} for {settings.site_name}.", body=legal_body(slug))
        resp = render_page(**common, page="404", title=f"Page not found – {settings.site_name}",
                           description="Page not found", body=not_found_body(), noindex=True)
        resp.status_code = 404
        return resp
