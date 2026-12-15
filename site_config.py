"""Site settings for Sashova.

Settings come from environment variables, or from a `.env` file next to this
file (KEY=value per line). Copy `.env.example` to `.env` and edit it.
"""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_env_file(ROOT / ".env")


def _bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None or v.strip() == "":
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "").strip() or default)
    except ValueError:
        return default


def _str(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def _secret_key() -> str:
    key = _str("SECRET_KEY")
    if key:
        return key
    # Persist a generated key so sessions survive restarts.
    p = ROOT / "data" / ".secret_key"
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        return p.read_text(encoding="utf-8").strip()
    key = secrets.token_urlsafe(48)
    p.write_text(key, encoding="utf-8")
    return key


@dataclass(frozen=True)
class Plan:
    name: str
    max_file_mb: int
    max_video_mb: int
    max_files_per_job: int
    jobs_per_hour: int
    concurrent_jobs: int
    show_ads: bool


@dataclass(frozen=True)
class Settings:
    site_name: str = field(default_factory=lambda: _str("SITE_NAME", "Sashova"))
    public_base_url: str = field(default_factory=lambda: _str("PUBLIC_BASE_URL", "http://localhost:3462").rstrip("/"))
    host: str = field(default_factory=lambda: _str("HOST", "0.0.0.0"))
    port: int = field(default_factory=lambda: _int("PORT", 3462))
    # Public mode turns on rate limits and disables features that are only
    # safe on a private network (URL fetching, browser HTML rendering, macros).
    public_mode: bool = field(default_factory=lambda: _bool("PUBLIC_MODE", False))
    # In-house mode: no sign-up, Premium, pricing or ads; everyone gets full limits.
    inhouse_mode: bool = field(default_factory=lambda: _bool("INHOUSE_MODE", True))
    # Ask each person their name once, so the activity report shows who did what.
    ask_name: bool = field(default_factory=lambda: _bool("ASK_NAME", True))
    trust_proxy_headers: bool = field(default_factory=lambda: _bool("TRUST_PROXY_HEADERS", False))
    secret_key: str = field(default_factory=_secret_key)
    data_dir: Path = field(default_factory=lambda: Path(_str("DATA_DIR", str(ROOT / "data"))))
    # Largest single upload request in MB (0 = no limit). Cloudflare's free plan allows about 100 MB.
    max_request_mb: int = field(default_factory=lambda: _int("MAX_REQUEST_MB", 0))
    file_retention_minutes: int = field(default_factory=lambda: _int("FILE_RETENTION_MINUTES", 60))
    contact_email: str = field(default_factory=lambda: _str("CONTACT_EMAIL", ""))
    company_name: str = field(default_factory=lambda: _str("COMPANY_NAME", "Sashova"))

    # Google AdSense
    adsense_client: str = field(default_factory=lambda: _str("ADSENSE_CLIENT"))  # ca-pub-XXXXXXXXXXXXXXXX
    adsense_slot_top: str = field(default_factory=lambda: _str("ADSENSE_SLOT_TOP"))
    adsense_slot_side: str = field(default_factory=lambda: _str("ADSENSE_SLOT_SIDE"))
    adsense_slot_result: str = field(default_factory=lambda: _str("ADSENSE_SLOT_RESULT"))
    ad_placeholders: bool = field(default_factory=lambda: _bool("AD_PLACEHOLDERS", False))

    # Razorpay (premium payments, INR)
    razorpay_key_id: str = field(default_factory=lambda: _str("RAZORPAY_KEY_ID"))
    razorpay_key_secret: str = field(default_factory=lambda: _str("RAZORPAY_KEY_SECRET"))
    razorpay_webhook_secret: str = field(default_factory=lambda: _str("RAZORPAY_WEBHOOK_SECRET"))
    premium_monthly_inr: int = field(default_factory=lambda: _int("PREMIUM_MONTHLY_INR", 199))
    premium_yearly_inr: int = field(default_factory=lambda: _int("PREMIUM_YEARLY_INR", 1499))

    # Plan limits
    free_plan: Plan = field(default_factory=lambda: Plan(
        name="free",
        max_file_mb=_int("FREE_MAX_FILE_MB", 100),
        max_video_mb=_int("FREE_MAX_VIDEO_MB", 300),
        max_files_per_job=_int("FREE_MAX_FILES", 20),
        jobs_per_hour=_int("FREE_JOBS_PER_HOUR", 60),
        concurrent_jobs=_int("FREE_CONCURRENT_JOBS", 2),
        show_ads=True,
    ))
    premium_plan: Plan = field(default_factory=lambda: Plan(
        name="premium",
        max_file_mb=_int("PREMIUM_MAX_FILE_MB", 1024),
        max_video_mb=_int("PREMIUM_MAX_VIDEO_MB", 4096),
        max_files_per_job=_int("PREMIUM_MAX_FILES", 100),
        jobs_per_hour=_int("PREMIUM_JOBS_PER_HOUR", 600),
        concurrent_jobs=_int("PREMIUM_CONCURRENT_JOBS", 4),
        show_ads=False,
    ))

    inhouse_plan: Plan = field(default_factory=lambda: Plan(
        name="inhouse",
        max_file_mb=_int("INHOUSE_MAX_FILE_MB", 4096),
        max_video_mb=_int("INHOUSE_MAX_VIDEO_MB", 16384),
        max_files_per_job=_int("INHOUSE_MAX_FILES", 500),
        jobs_per_hour=_int("INHOUSE_JOBS_PER_HOUR", 100000),
        concurrent_jobs=_int("INHOUSE_CONCURRENT_JOBS", 8),
        show_ads=False,
    ))

    @property
    def ads_enabled(self) -> bool:
        if self.inhouse_mode:
            return False
        return bool(self.adsense_client) or self.ad_placeholders

    @property
    def accounts_enabled(self) -> bool:
        return not self.inhouse_mode

    @property
    def payments_enabled(self) -> bool:
        return bool(self.razorpay_key_id and self.razorpay_key_secret)

    @property
    def secure_cookies(self) -> bool:
        return self.public_base_url.startswith("https://")


settings = Settings()
settings.data_dir.mkdir(parents=True, exist_ok=True)
