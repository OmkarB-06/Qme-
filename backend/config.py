"""Central configuration. Every secret/credential comes from environment variables.

Nothing in this file contains a real credential. See .env.example.
"""
import os
import secrets

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _env_int(name, default):
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


APP_ENV = os.environ.get("APP_ENV", "development").strip().lower()
IS_PRODUCTION = APP_ENV == "production"

DATA_DIR = os.environ.get("DATA_DIR") or os.path.join(BASE_DIR, "data")
DB_FILE = os.path.join(DATA_DIR, "users.json")

BRAND_NAME = "Question Me"
BRAND_SHORT = "Q me"

# ---- Parental consent / OTP policy (values required by the specification) ----
ADULT_AGE = 18
OTP_TTL_SECONDS = 5 * 60          # OTP expiry: 5 minutes
OTP_RESEND_SECONDS = 60           # resend available after 60 seconds
OTP_MAX_ATTEMPTS = 5              # max wrong attempts per OTP
CONSENT_WINDOW_DAYS = _env_int("CONSENT_WINDOW_DAYS", 7)
CONSENT_TEXT_VERSION = "2026-1"
REQUIRE_ADMIN_REVIEW_FOR_MINORS = _env_bool("REQUIRE_ADMIN_REVIEW_FOR_MINORS", False)

# ---- Mail ----
MAIL_BACKEND = os.environ.get("MAIL_BACKEND", "smtp").strip().lower()  # smtp | file | disabled
MAIL_FROM = os.environ.get("MAIL_FROM", "")
SMTP_HOST = os.environ.get("SMTP_HOST", "")
SMTP_PORT = _env_int("SMTP_PORT", 587)
SMTP_USER = os.environ.get("SMTP_USER", "")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
SMTP_USE_TLS = _env_bool("SMTP_USE_TLS", True)      # STARTTLS
SMTP_USE_SSL = _env_bool("SMTP_USE_SSL", False)     # implicit TLS (port 465)
PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "http://127.0.0.1:5000").rstrip("/")

# ---- Admin bootstrap (optional; see README) ----
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "").strip().lower()
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
ADMIN_UPDATE_PASSWORD = _env_bool("ADMIN_UPDATE_PASSWORD", False)   # 1 = overwrite the stored hash with ADMIN_PASSWORD at start-up


def load_secret_key():
    """SECRET_KEY must come from the environment in production.

    In development a random key is generated once and stored in data/.secret_key so
    that restarting the dev server does not log everybody out.
    """
    key = os.environ.get("SECRET_KEY", "")
    if key:
        if len(key) < 32:
            raise RuntimeError("SECRET_KEY must be at least 32 characters.")
        return key
    if IS_PRODUCTION:
        raise RuntimeError("SECRET_KEY is required when APP_ENV=production. Generate one with: "
                           "python -c \"import secrets; print(secrets.token_hex(32))\"")
    os.makedirs(DATA_DIR, exist_ok=True)
    path = os.path.join(DATA_DIR, ".secret_key")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as fh:
            stored = fh.read().strip()
        if len(stored) >= 32:
            return stored
    stored = secrets.token_hex(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(stored)
    return stored
