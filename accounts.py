"""User accounts, login sessions and premium payments (SQLite, standard library only)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from site_config import Plan, settings

DB_PATH = settings.data_dir / "studio.db"
SESSION_DAYS = 30
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,24}$")

_db_lock = threading.Lock()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=15, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


_conn = _connect()


def init_db() -> None:
    with _db_lock:
        _conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL DEFAULT '',
                password_hash TEXT NOT NULL,
                premium_until INTEGER NOT NULL DEFAULT 0,
                is_admin INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                expires_at INTEGER NOT NULL,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS payments (
                order_id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                plan TEXT NOT NULL,
                amount_paise INTEGER NOT NULL,
                status TEXT NOT NULL,
                payment_id TEXT,
                created_at INTEGER NOT NULL,
                paid_at INTEGER
            );
            CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
            """
        )
        _conn.commit()


init_db()


class AuthError(Exception):
    """A user-facing account error."""


@dataclass
class User:
    id: int
    email: str
    name: str
    premium_until: int
    is_admin: bool

    @property
    def is_premium(self) -> bool:
        return self.premium_until > time.time()

    def public(self) -> dict:
        return {
            "email": self.email,
            "name": self.name,
            "premium": self.is_premium,
            "premium_until": self.premium_until if self.is_premium else None,
        }


def _row_to_user(row: sqlite3.Row | None) -> User | None:
    if not row:
        return None
    return User(row["id"], row["email"], row["name"], int(row["premium_until"]), bool(row["is_admin"]))


# ------------------------------ passwords ------------------------------
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, salt_b64, digest_b64 = stored.split("$", 2)
        if algo != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=len(expected))
        return hmac.compare_digest(digest, expected)
    except Exception:
        return False


def _validate_password(password: str) -> None:
    if len(password) < 8:
        raise AuthError("Password must be at least 8 characters.")
    if len(password) > 200:
        raise AuthError("Password is too long.")


def normalize_email(email: str) -> str:
    email = (email or "").strip().lower()
    if not EMAIL_RE.match(email):
        raise AuthError("Enter a valid email address.")
    return email


# ------------------------------ users ------------------------------
def create_user(email: str, password: str, name: str = "") -> User:
    email = normalize_email(email)
    _validate_password(password)
    name = (name or "").strip()[:80]
    with _db_lock:
        try:
            cur = _conn.execute(
                "INSERT INTO users(email, name, password_hash, created_at) VALUES (?,?,?,?)",
                (email, name, hash_password(password), int(time.time())),
            )
            _conn.commit()
        except sqlite3.IntegrityError:
            raise AuthError("An account with this email already exists. Log in instead.")
        row = _conn.execute("SELECT * FROM users WHERE id=?", (cur.lastrowid,)).fetchone()
    return _row_to_user(row)  # type: ignore[return-value]


def authenticate(email: str, password: str) -> User:
    try:
        email = normalize_email(email)
    except AuthError:
        raise AuthError("Email or password is incorrect.")
    with _db_lock:
        row = _conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if not row or not verify_password(password or "", row["password_hash"]):
        raise AuthError("Email or password is incorrect.")
    return _row_to_user(row)  # type: ignore[return-value]


def get_user_by_email(email: str) -> User | None:
    with _db_lock:
        row = _conn.execute("SELECT * FROM users WHERE email=?", (email.strip().lower(),)).fetchone()
    return _row_to_user(row)


def change_password(user: User, current: str, new: str) -> None:
    with _db_lock:
        row = _conn.execute("SELECT password_hash FROM users WHERE id=?", (user.id,)).fetchone()
    if not row or not verify_password(current or "", row["password_hash"]):
        raise AuthError("Current password is incorrect.")
    set_password(user.id, new)


def set_password(user_id: int, new: str) -> None:
    _validate_password(new)
    with _db_lock:
        _conn.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(new), user_id))
        _conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        _conn.commit()


def extend_premium(user_id: int, days: int) -> int:
    now = int(time.time())
    with _db_lock:
        row = _conn.execute("SELECT premium_until FROM users WHERE id=?", (user_id,)).fetchone()
        if not row:
            raise AuthError("User not found.")
        start = max(now, int(row["premium_until"]))
        until = start + days * 86400
        _conn.execute("UPDATE users SET premium_until=? WHERE id=?", (until, user_id))
        _conn.commit()
    return until


def list_users(limit: int = 200) -> list[dict]:
    with _db_lock:
        rows = _conn.execute("SELECT * FROM users ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def stats() -> dict:
    now = int(time.time())
    with _db_lock:
        users = _conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        premium = _conn.execute("SELECT COUNT(*) FROM users WHERE premium_until>?", (now,)).fetchone()[0]
        revenue = _conn.execute("SELECT COALESCE(SUM(amount_paise),0) FROM payments WHERE status='paid'").fetchone()[0]
    return {"users": users, "premium_users": premium, "revenue_inr": revenue / 100}


# ------------------------------ sessions ------------------------------
def _token_hash(token: str) -> str:
    return hashlib.sha256((settings.secret_key + ":" + token).encode()).hexdigest()


def create_session(user: User) -> str:
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    with _db_lock:
        _conn.execute(
            "INSERT INTO sessions(token_hash, user_id, expires_at, created_at) VALUES (?,?,?,?)",
            (_token_hash(token), user.id, now + SESSION_DAYS * 86400, now),
        )
        _conn.execute("DELETE FROM sessions WHERE expires_at<?", (now,))
        _conn.commit()
    return token


def user_from_session(token: str | None) -> User | None:
    if not token or len(token) > 200:
        return None
    with _db_lock:
        row = _conn.execute(
            "SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at>?",
            (_token_hash(token), int(time.time())),
        ).fetchone()
    return _row_to_user(row)


def delete_session(token: str | None) -> None:
    if not token:
        return
    with _db_lock:
        _conn.execute("DELETE FROM sessions WHERE token_hash=?", (_token_hash(token),))
        _conn.commit()


def plan_for(user: User | None) -> Plan:
    if settings.inhouse_mode:
        return settings.inhouse_plan
    return settings.premium_plan if user and user.is_premium else settings.free_plan


# ------------------------------ payments (Razorpay) ------------------------------
PLAN_DAYS = {"monthly": 30, "yearly": 365}


def plan_price_inr(plan: str) -> int:
    if plan == "monthly":
        return settings.premium_monthly_inr
    if plan == "yearly":
        return settings.premium_yearly_inr
    raise AuthError("Unknown plan.")


def create_order(user: User, plan: str) -> dict:
    if not settings.payments_enabled:
        raise AuthError("Online payment is not set up yet.")
    amount = plan_price_inr(plan) * 100
    body = json.dumps({
        "amount": amount,
        "currency": "INR",
        "receipt": f"u{user.id}-{int(time.time())}",
        "notes": {"user_id": str(user.id), "plan": plan},
    }).encode()
    auth = base64.b64encode(f"{settings.razorpay_key_id}:{settings.razorpay_key_secret}".encode()).decode()
    req = urllib.request.Request(
        "https://api.razorpay.com/v1/orders",
        data=body,
        headers={"Content-Type": "application/json", "Authorization": "Basic " + auth},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            order = json.loads(r.read().decode())
    except urllib.error.HTTPError as exc:
        raise AuthError("Payment provider rejected the order. Check the Razorpay keys.") from exc
    except Exception as exc:
        raise AuthError("Could not reach the payment provider. Try again.") from exc
    with _db_lock:
        _conn.execute(
            "INSERT OR REPLACE INTO payments(order_id, user_id, plan, amount_paise, status, created_at) VALUES (?,?,?,?,?,?)",
            (order["id"], user.id, plan, amount, "created", int(time.time())),
        )
        _conn.commit()
    return {"order_id": order["id"], "amount": amount, "currency": "INR", "key_id": settings.razorpay_key_id}


def _mark_paid(order_id: str, payment_id: str) -> int | None:
    """Mark an order paid once and extend premium. Returns new premium_until, or None if unknown order."""
    with _db_lock:
        row = _conn.execute("SELECT * FROM payments WHERE order_id=?", (order_id,)).fetchone()
        if not row:
            return None
        if row["status"] == "paid":
            u = _conn.execute("SELECT premium_until FROM users WHERE id=?", (row["user_id"],)).fetchone()
            return int(u["premium_until"]) if u else None
        _conn.execute(
            "UPDATE payments SET status='paid', payment_id=?, paid_at=? WHERE order_id=?",
            (payment_id, int(time.time()), order_id),
        )
        _conn.commit()
        user_id, plan = row["user_id"], row["plan"]
    return extend_premium(user_id, PLAN_DAYS.get(plan, 30))


def verify_checkout(user: User, order_id: str, payment_id: str, signature: str) -> int:
    if not settings.payments_enabled:
        raise AuthError("Online payment is not set up yet.")
    expected = hmac.new(settings.razorpay_key_secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature or ""):
        raise AuthError("Payment could not be verified.")
    with _db_lock:
        row = _conn.execute("SELECT user_id FROM payments WHERE order_id=?", (order_id,)).fetchone()
    if not row or row["user_id"] != user.id:
        raise AuthError("This payment does not belong to your account.")
    until = _mark_paid(order_id, payment_id)
    if until is None:
        raise AuthError("Unknown order.")
    return until


def handle_webhook(raw_body: bytes, signature: str) -> bool:
    if not settings.razorpay_webhook_secret:
        return False
    expected = hmac.new(settings.razorpay_webhook_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature or ""):
        raise AuthError("Invalid webhook signature.")
    event = json.loads(raw_body.decode() or "{}")
    if event.get("event") not in {"payment.captured", "order.paid"}:
        return True
    payment = (event.get("payload", {}).get("payment", {}) or {}).get("entity", {}) or {}
    order_id, payment_id = payment.get("order_id"), payment.get("id")
    if order_id and payment_id:
        _mark_paid(order_id, payment_id)
    return True


# ------------------------------ admin (activity report) ------------------------------
ADMIN_EMAIL = "admin@sashova.local"


def admin_exists() -> bool:
    with _db_lock:
        return _conn.execute("SELECT 1 FROM users WHERE email=? AND is_admin=1", (ADMIN_EMAIL,)).fetchone() is not None


def set_admin_password(password: str) -> User:
    _validate_password(password)
    h = hash_password(password)
    with _db_lock:
        row = _conn.execute("SELECT id FROM users WHERE email=?", (ADMIN_EMAIL,)).fetchone()
        if row:
            _conn.execute("UPDATE users SET password_hash=?, is_admin=1 WHERE id=?", (h, row["id"]))
            _conn.execute("DELETE FROM sessions WHERE user_id=?", (row["id"],))
        else:
            _conn.execute("INSERT INTO users(email, name, password_hash, is_admin, created_at) VALUES (?,?,?,?,?)",
                          (ADMIN_EMAIL, "Admin", h, 1, int(time.time())))
        _conn.commit()
        row = _conn.execute("SELECT * FROM users WHERE email=?", (ADMIN_EMAIL,)).fetchone()
    return _row_to_user(row)  # type: ignore[return-value]


def authenticate_admin(password: str) -> User:
    with _db_lock:
        row = _conn.execute("SELECT * FROM users WHERE email=? AND is_admin=1", (ADMIN_EMAIL,)).fetchone()
    if not row or not verify_password(password or "", row["password_hash"]):
        raise AuthError("Wrong admin password.")
    return _row_to_user(row)  # type: ignore[return-value]
