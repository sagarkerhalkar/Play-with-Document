"""Activity log: who used which tool, when, on which files, and how it went."""
from __future__ import annotations

import csv
import io
import json
import re
import time
from typing import Any

from accounts import _conn, _db_lock

KEEP_DAYS = 365


def init() -> None:
    with _db_lock:
        _conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS activity (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts INTEGER NOT NULL,
                job_id TEXT,
                person TEXT NOT NULL DEFAULT '',
                device TEXT NOT NULL DEFAULT '',
                ip TEXT NOT NULL DEFAULT '',
                browser TEXT NOT NULL DEFAULT '',
                tool TEXT NOT NULL DEFAULT '',
                files TEXT NOT NULL DEFAULT '',
                in_bytes INTEGER NOT NULL DEFAULT 0,
                out_bytes INTEGER NOT NULL DEFAULT 0,
                seconds REAL NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'done',
                error TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_activity_ts ON activity(ts);
            """
        )
        _conn.execute("DELETE FROM activity WHERE ts < ?", (int(time.time()) - KEEP_DAYS * 86400,))
        _conn.commit()


init()


def short_browser(ua: str) -> str:
    ua = ua or ""
    os_ = ("Windows" if "Windows" in ua else "Android" if "Android" in ua else "iPhone" if "iPhone" in ua
           else "iPad" if "iPad" in ua else "Mac" if "Mac OS" in ua else "Linux" if "Linux" in ua else "")
    br = ("Edge" if "Edg/" in ua else "Opera" if "OPR/" in ua else "Chrome" if "Chrome/" in ua
          else "Firefox" if "Firefox/" in ua else "Safari" if "Safari/" in ua else "")
    out = " on ".join(x for x in (br, os_) if x)
    return out or (ua[:40] if ua else "Unknown")


def log(*, job_id: str, person: str, device: str, ip: str, browser: str, tool: str, files: list[str],
        in_bytes: int, out_bytes: int, seconds: float, status: str, error: str = "", ts: float | None = None) -> None:
    try:
        with _db_lock:
            _conn.execute(
                "INSERT INTO activity(ts, job_id, person, device, ip, browser, tool, files, in_bytes, out_bytes, seconds, status, error)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (int(ts or time.time()), job_id, person[:60], device[:20], ip[:64], browser[:80], tool[:60],
                 json.dumps(files[:50], ensure_ascii=False), int(in_bytes), int(out_bytes), round(seconds, 1), status, error[:500]),
            )
            _conn.commit()
    except Exception:
        pass  # logging must never break a task


# ------------------------------------------------------------------ queries
def _where(f: dict[str, Any]) -> tuple[str, list]:
    clauses, args = ["ts >= ?", "ts < ?"], [int(f["start"]), int(f["end"])]
    if f.get("person"):
        clauses.append("person = ?"); args.append(f["person"])
    if f.get("tool"):
        clauses.append("tool = ?"); args.append(f["tool"])
    if f.get("status") in {"done", "error"}:
        clauses.append("status = ?"); args.append(f["status"])
    if f.get("q"):
        clauses.append("(files LIKE ? OR ip LIKE ? OR error LIKE ?)")
        like = "%" + re.sub(r"[%_]", "", f["q"])[:80] + "%"
        args += [like, like, like]
    return " AND ".join(clauses), args


def summary(f: dict[str, Any]) -> dict:
    w, a = _where(f)
    with _db_lock:
        r = _conn.execute(
            f"SELECT COUNT(*), SUM(status='error'), COALESCE(SUM(in_bytes),0), COALESCE(SUM(out_bytes),0),"
            f" COUNT(DISTINCT CASE WHEN person != '' THEN person ELSE device END) FROM activity WHERE {w}", a).fetchone()
    return {"tasks": r[0] or 0, "failed": r[1] or 0, "in_bytes": r[2] or 0, "out_bytes": r[3] or 0, "people": r[4] or 0}


def top_tools(f: dict[str, Any], limit: int = 8) -> list[tuple[str, int]]:
    w, a = _where(f)
    with _db_lock:
        return [tuple(r) for r in _conn.execute(
            f"SELECT tool, COUNT(*) c FROM activity WHERE {w} GROUP BY tool ORDER BY c DESC LIMIT ?", a + [limit]).fetchall()]


def per_day(f: dict[str, Any]) -> list[tuple[str, int]]:
    w, a = _where(f)
    with _db_lock:
        rows = _conn.execute(
            f"SELECT date(ts, 'unixepoch', 'localtime') d, COUNT(*) FROM activity WHERE {w} GROUP BY d ORDER BY d", a).fetchall()
    return [tuple(r) for r in rows]


def people(f: dict[str, Any], limit: int = 50) -> list[dict]:
    w, a = _where(f)
    with _db_lock:
        rows = _conn.execute(
            f"SELECT person, device, MAX(browser), MAX(ip), COUNT(*), SUM(status='error'), MAX(ts) FROM activity WHERE {w}"
            f" GROUP BY person, device ORDER BY MAX(ts) DESC LIMIT ?", a + [limit]).fetchall()
    return [{"person": r[0], "device": r[1], "browser": r[2], "ip": r[3], "tasks": r[4], "failed": r[5] or 0, "last": r[6]} for r in rows]


def rows(f: dict[str, Any], limit: int = 50, offset: int = 0) -> tuple[list[dict], int]:
    w, a = _where(f)
    with _db_lock:
        total = _conn.execute(f"SELECT COUNT(*) FROM activity WHERE {w}", a).fetchone()[0]
        rs = _conn.execute(f"SELECT * FROM activity WHERE {w} ORDER BY ts DESC LIMIT ? OFFSET ?", a + [limit, offset]).fetchall()
    out = []
    for r in rs:
        d = dict(r)
        try:
            d["files"] = json.loads(d["files"] or "[]")
        except ValueError:
            d["files"] = []
        out.append(d)
    return out, total


def distinct(column: str) -> list[str]:
    assert column in {"person", "tool"}
    with _db_lock:
        return [r[0] for r in _conn.execute(
            f"SELECT DISTINCT {column} FROM activity WHERE {column} != '' ORDER BY {column} COLLATE NOCASE").fetchall()]


def export_csv(f: dict[str, Any]) -> str:
    data, _ = rows(f, limit=100000)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Time", "Person", "Device", "IP", "Browser", "Tool", "Files", "Input bytes", "Output bytes", "Seconds", "Result", "Error"])
    for r in data:
        w.writerow([time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["ts"])), r["person"], r["device"], r["ip"], r["browser"],
                    r["tool"], "; ".join(r["files"]), r["in_bytes"], r["out_bytes"], r["seconds"], r["status"], r["error"]])
    return buf.getvalue()
