"""Admin page: password-protected activity report (who used which tool, when, on which files)."""
from __future__ import annotations

import datetime as dt
import time
from typing import Any, Callable
from urllib.parse import urlencode

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

import accounts
import activity
import web
from icons import svg
from site_config import settings

ADMIN_COOKIE = "sv_admin"
PAGE_SIZE = 50


def _is_local(request: Request) -> bool:
    """True only for a browser on the server PC itself (not via Cloudflare or another proxy)."""
    if any(h in request.headers for h in ("cf-connecting-ip", "x-forwarded-for", "x-real-ip", "forwarded")):
        return False
    host = request.client.host if request.client else ""
    return host in {"127.0.0.1", "::1", "localhost"}


def _admin_user(request: Request):
    u = accounts.user_from_session(request.cookies.get(ADMIN_COOKIE))
    return u if u and u.is_admin else None


def _fmt_bytes(n: int) -> str:
    v = float(n or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if v < 1024 or unit == "GB":
            return f"{v:.0f} {unit}" if unit == "B" else f"{v:.1f} {unit}"
        v /= 1024
    return ""


def _fmt_secs(s: float) -> str:
    s = int(round(s or 0))
    return f"{s}s" if s < 60 else f"{s // 60}m {s % 60}s" if s < 3600 else f"{s // 3600}h {(s % 3600) // 60}m"


def _ts(ts: int, fmt: str = "%d %b %Y, %H:%M") -> str:
    return dt.datetime.fromtimestamp(ts).strftime(fmt)


def _filters(q: dict[str, str]) -> dict[str, Any]:
    today = dt.date.today()
    period = q.get("period", "7d")
    start_d, end_d = today - dt.timedelta(days=6), today
    if period == "today":
        start_d = today
    elif period == "30d":
        start_d = today - dt.timedelta(days=29)
    elif period == "custom":
        try:
            start_d = dt.date.fromisoformat(q.get("from", ""))
            end_d = dt.date.fromisoformat(q.get("to", "")) if q.get("to") else today
        except ValueError:
            period = "7d"
    else:
        period = "7d"
    start = time.mktime(start_d.timetuple())
    end = time.mktime((end_d + dt.timedelta(days=1)).timetuple())
    return {"period": period, "start": start, "end": end, "from": start_d.isoformat(), "to": end_d.isoformat(),
            "person": q.get("person", "")[:60], "tool": q.get("tool", "")[:60],
            "status": q.get("status", "") if q.get("status") in {"done", "error"} else "", "q": q.get("q", "")[:80]}


def _page(request: Request, current: Callable[[], dict], title: str, body: str) -> HTMLResponse:
    c = current()
    resp = web.render_page(request=request, user=None, plan=c.get("plan") or settings.free_plan, page="admin",
                           title=f"{title} – {settings.site_name}", description=title, body=body,
                           canonical_path="/admin", noindex=True)
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _login_body(error: str = "", local: bool = False) -> str:
    err = f'<p class="form-error">{web.e(error)}</p>' if error else ""
    reset = ('<p class="small muted">Forgot it? Because you are on the server PC you can '
             '<a href="/admin?reset=1">set a new password</a>.</p>') if local else \
            '<p class="small muted">Forgot the password? Open this page on the server PC to set a new one.</p>'
    return f"""<section class="auth-wrap"><form class="auth-card" method="post" action="/admin/login">
  <h1>Admin</h1><p class="muted">Enter the admin password to see the activity report.</p>
  <label>Password<input name="password" type="password" autocomplete="current-password" required autofocus></label>
  <button class="btn primary block" type="submit">Open report</button>{err}{reset}
</form></section>"""


def _setup_body(error: str = "", reset: bool = False) -> str:
    err = f'<p class="form-error">{web.e(error)}</p>' if error else ""
    head = "Set a new admin password" if reset else "Create the admin password"
    note = ("The old password stops working." if reset else
            "Only you need this. It protects the activity report. You can only do this on the server PC.")
    return f"""<section class="auth-wrap"><form class="auth-card" method="post" action="/admin/setup">
  <h1>{head}</h1><p class="muted">{note}</p>
  <label>New password<input name="password" type="password" autocomplete="new-password" minlength="8" required autofocus></label>
  <label>Type it again<input name="confirm" type="password" autocomplete="new-password" minlength="8" required></label>
  <p class="small muted">At least 8 characters.</p>
  <button class="btn primary block" type="submit">Save password</button>{err}
</form></section>"""


def _not_local_body() -> str:
    return """<section class="auth-wrap"><div class="auth-card"><h1>Admin not set up yet</h1>
  <p class="muted">For safety, the admin password can only be created on the PC that runs Sashova.
  On that PC, open <b>http://localhost:3462/admin</b>.</p></div></section>"""


def _select(name: str, current: str, options: list[tuple[str, str]]) -> str:
    opts = "".join(f'<option value="{web.e(v)}"{" selected" if v == current else ""}>{web.e(label)}</option>' for v, label in options)
    return f'<select name="{name}">{opts}</select>'


def _dashboard(f: dict[str, Any], page: int, msg: str = "") -> str:
    s = activity.summary(f)
    tools = activity.top_tools(f)
    days = activity.per_day(f)
    ppl = activity.people(f)
    data, total = activity.rows(f, limit=PAGE_SIZE, offset=(page - 1) * PAGE_SIZE)
    persons = activity.distinct("person")
    tool_list = activity.distinct("tool")

    qs = {k: f[k] for k in ("period", "person", "tool", "status", "q") if f.get(k)}
    if f["period"] == "custom":
        qs.update({"from": f["from"], "to": f["to"]})

    period_tabs = "".join(
        f'<a class="chip{" active" if f["period"] == p else ""}" href="/admin?{urlencode({**qs, "period": p})}">{label}</a>'
        for p, label in (("today", "Today"), ("7d", "Last 7 days"), ("30d", "Last 30 days"))
    )
    filters = f"""<form class="admin-filters" method="get" action="/admin">
      <input type="hidden" name="period" value="custom">
      <label>From<input type="date" name="from" value="{f['from']}"></label>
      <label>To<input type="date" name="to" value="{f['to']}"></label>
      <label>Person{_select("person", f["person"], [("", "Everyone")] + [(p, p) for p in persons])}</label>
      <label>Tool{_select("tool", f["tool"], [("", "All tools")] + [(t, t) for t in tool_list])}</label>
      <label>Result{_select("status", f["status"], [("", "All"), ("done", "Worked"), ("error", "Failed")])}</label>
      <label class="grow">Search<input type="search" name="q" value="{web.e(f['q'])}" placeholder="File name, IP or error"></label>
      <button class="btn primary" type="submit">Apply</button>
      <a class="btn ghost" href="/admin">Reset</a>
    </form>"""

    cards = f"""<div class="kpis">
      <div class="kpi"><small>Tasks</small><b>{s['tasks']:,}</b></div>
      <div class="kpi"><small>People</small><b>{s['people']:,}</b></div>
      <div class="kpi"><small>Files processed</small><b>{_fmt_bytes(s['in_bytes'])}</b></div>
      <div class="kpi{' bad' if s['failed'] else ''}"><small>Failed</small><b>{s['failed']:,}</b></div>
    </div>"""

    tmax = max([c for _, c in tools] or [1])
    tool_bars = "".join(
        f'<li><span class="bl">{web.e(t)}</span><span class="bar"><i style="width:{c / tmax * 100:.0f}%"></i></span><b>{c}</b></li>'
        for t, c in tools) or '<li class="muted">No tasks in this period.</li>'
    dmax = max([c for _, c in days] or [1])
    day_cols = "".join(
        f'<div class="col" title="{web.e(d)}: {c} tasks"><i style="height:{max(4, c / dmax * 100):.0f}%"></i>'
        f'<span>{dt.date.fromisoformat(d).strftime("%d %b")}</span></div>'
        for d, c in days[-31:]) or '<p class="muted">No tasks in this period.</p>'

    people_rows = "".join(
        f'<tr><td><b>{web.e(p["person"]) or "<span class=muted>No name</span>"}</b></td>'
        f'<td>{web.e(p["browser"])}<br><span class="muted small">{web.e(p["ip"])} · device {web.e(p["device"])}</span></td>'
        f'<td>{p["tasks"]}</td><td>{p["failed"] or ""}</td><td>{_ts(p["last"])}</td>'
        f'<td><a href="/admin?{urlencode({**qs, "person": p["person"]})}">Show</a></td></tr>'
        for p in ppl) or '<tr><td colspan="6" class="muted">Nobody used Sashova in this period.</td></tr>'

    log_rows = "".join(
        f'<tr class="{"row-err" if r["status"] == "error" else ""}"><td class="nowrap">{_ts(r["ts"])}</td>'
        f'<td>{web.e(r["person"]) or "<span class=muted>No name</span>"}<br><span class="muted small">{web.e(r["ip"])}</span></td>'
        f'<td>{web.e(r["tool"])}</td>'
        f'<td class="files">{web.e(", ".join(x for x in r["files"] if x))}</td>'
        f'<td class="nowrap">{_fmt_bytes(r["in_bytes"])}{" → " + _fmt_bytes(r["out_bytes"]) if r["out_bytes"] else ""}</td>'
        f'<td class="nowrap">{_fmt_secs(r["seconds"])}</td>'
        f'<td>{"<span class=ok-pill>Worked</span>" if r["status"] == "done" else "<span class=err-pill>Failed</span><br><span class=small>" + web.e(r["error"][:140]) + "</span>"}</td></tr>'
        for r in data) or '<tr><td colspan="7" class="muted">No tasks match these filters.</td></tr>'

    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    pager = ""
    if pages > 1:
        prev_l = f'<a class="btn ghost" href="/admin?{urlencode({**qs, "page": page - 1})}">Newer</a>' if page > 1 else ""
        next_l = f'<a class="btn ghost" href="/admin?{urlencode({**qs, "page": page + 1})}">Older</a>' if page < pages else ""
        pager = f'<div class="pager">{prev_l}<span class="muted">Page {page} of {pages}</span>{next_l}</div>'

    notice = f'<div class="notice ok">{web.e(msg)}</div>' if msg else ""
    return f"""
<section class="wrap admin">
  <div class="admin-head">
    <div><h1>Activity report</h1><p class="muted">Who used which tool, when, and whether it worked. Times are this PC's local time.</p></div>
    <div class="admin-actions">
      <a class="btn ghost" href="/admin/export.csv?{urlencode(qs)}">{svg("download", 18)} Download as Excel (CSV)</a>
      <form method="post" action="/admin/logout"><button class="btn text" type="submit">Log out</button></form>
    </div>
  </div>
  {notice}
  <div class="chips">{period_tabs}</div>
  {filters}
  {cards}
  <div class="admin-grid">
    <div class="card"><h2>Most used tools</h2><ul class="hbars">{tool_bars}</ul></div>
    <div class="card"><h2>Tasks per day</h2><div class="cols">{day_cols}</div></div>
  </div>
  <div class="card table-card"><h2>People</h2>
    <div class="table-wrap"><table><thead><tr><th>Name</th><th>Computer</th><th>Tasks</th><th>Failed</th><th>Last active</th><th></th></tr></thead>
    <tbody>{people_rows}</tbody></table></div></div>
  <div class="card table-card"><h2>All activity <span class="muted small">({total:,} tasks)</span></h2>
    <div class="table-wrap"><table><thead><tr><th>Time</th><th>Person</th><th>Tool</th><th>File</th><th>Size</th><th>Took</th><th>Result</th></tr></thead>
    <tbody>{log_rows}</tbody></table></div>{pager}</div>
  <form class="card pw-card" method="post" action="/admin/password">
    <h2>Change admin password</h2>
    <div class="pw-row"><label>Current password<input name="current" type="password" autocomplete="current-password" required></label>
    <label>New password<input name="new" type="password" autocomplete="new-password" minlength="8" required></label>
    <button class="btn primary" type="submit">Change password</button></div>
  </form>
</section>"""


def register(app: FastAPI, *, current: Callable[[], dict], rate_check: Callable[..., bool], client_ip: Callable[[Request], str]) -> None:

    def same_origin(request: Request) -> bool:
        origin = request.headers.get("origin")
        if not origin or origin == "null":
            return origin is None
        return origin.split("://", 1)[-1].rstrip("/").lower() == request.headers.get("host", "").lower()

    @app.get("/admin", response_class=HTMLResponse)
    def admin_home(request: Request):
        q = dict(request.query_params)
        local = _is_local(request)
        if not accounts.admin_exists():
            body = _setup_body() if local else _not_local_body()
            return _page(request, current, "Admin setup", body)
        if q.get("reset") == "1" and local:
            return _page(request, current, "Reset admin password", _setup_body(reset=True))
        if not _admin_user(request):
            return _page(request, current, "Admin", _login_body(local=local))
        try:
            page = max(1, int(q.get("page", "1")))
        except ValueError:
            page = 1
        return _page(request, current, "Activity report", _dashboard(_filters(q), page, q.get("msg", "")[:120]))

    @app.post("/admin/setup", response_class=HTMLResponse)
    def admin_setup(request: Request, password: str = Form(""), confirm: str = Form("")):
        if not same_origin(request) or not _is_local(request):
            return _page(request, current, "Admin setup", _not_local_body())
        reset = accounts.admin_exists()
        if password != confirm:
            return _page(request, current, "Admin setup", _setup_body("The two passwords are different.", reset))
        try:
            user = accounts.set_admin_password(password)
        except accounts.AuthError as exc:
            return _page(request, current, "Admin setup", _setup_body(str(exc), reset))
        resp = RedirectResponse("/admin", status_code=303)
        resp.set_cookie(ADMIN_COOKIE, accounts.create_session(user), max_age=7 * 86400, httponly=True, samesite="strict", secure=settings.secure_cookies)
        return resp

    @app.post("/admin/login", response_class=HTMLResponse)
    def admin_login(request: Request, password: str = Form("")):
        if not same_origin(request):
            return _page(request, current, "Admin", _login_body("Please try again.", _is_local(request)))
        if not rate_check(f"admin:{client_ip(request)}", 10, 900):
            return _page(request, current, "Admin", _login_body("Too many wrong tries. Wait 15 minutes.", _is_local(request)))
        try:
            user = accounts.authenticate_admin(password)
        except accounts.AuthError as exc:
            return _page(request, current, "Admin", _login_body(str(exc), _is_local(request)))
        resp = RedirectResponse("/admin", status_code=303)
        resp.set_cookie(ADMIN_COOKIE, accounts.create_session(user), max_age=7 * 86400, httponly=True, samesite="strict", secure=settings.secure_cookies)
        return resp

    @app.post("/admin/logout")
    def admin_logout(request: Request):
        accounts.delete_session(request.cookies.get(ADMIN_COOKIE))
        resp = RedirectResponse("/admin", status_code=303)
        resp.delete_cookie(ADMIN_COOKIE)
        return resp

    @app.post("/admin/password")
    def admin_password(request: Request, current_pw: str = Form("", alias="current"), new: str = Form("")):
        if not _admin_user(request) or not same_origin(request):
            return RedirectResponse("/admin", status_code=303)
        try:
            accounts.authenticate_admin(current_pw)
            user = accounts.set_admin_password(new)
        except accounts.AuthError as exc:
            return RedirectResponse("/admin?" + urlencode({"msg": str(exc)}), status_code=303)
        resp = RedirectResponse("/admin?" + urlencode({"msg": "Admin password changed."}), status_code=303)
        resp.set_cookie(ADMIN_COOKIE, accounts.create_session(user), max_age=7 * 86400, httponly=True, samesite="strict", secure=settings.secure_cookies)
        return resp

    @app.get("/admin/export.csv")
    def admin_export(request: Request):
        if not _admin_user(request):
            return RedirectResponse("/admin", status_code=303)
        f = _filters(dict(request.query_params))
        name = f"sashova_activity_{f['from']}_to_{f['to']}.csv"
        return Response("﻿" + activity.export_csv(f), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})
