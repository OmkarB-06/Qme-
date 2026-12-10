"""Security helpers: CSRF, rate limiting, OTP hashing, input validation."""
import hmac
import hashlib
import re
import secrets
import time
from collections import defaultdict, deque
from datetime import date, datetime, timezone
from threading import Lock

from flask import abort, current_app, jsonify, request, session

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]{2,}$")
USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9_.]{2,29}$")
PHONE_RE = re.compile(r"^[0-9+()\-\s]{7,20}$")

_COMMON_BASES = {
    "password", "passw0rd", "qwerty", "qwertyuiop", "asdfghjkl", "zxcvbnm", "letmein", "welcome", "admin", "administrator", "iloveyou",
    "monkey", "dragon", "football", "baseball", "master", "sunshine", "princess", "login", "abc", "abcdef", "abcdefgh", "abcdefghij",
    "trustno", "changeme", "default", "secret", "questionme", "qme", "student", "teacher", "india", "india123", "hello", "hellohello",
}


def _too_common(lowered):
    """True for passwords built from a very common word plus digits/symbols (e.g. 'Password1234!')."""
    core = lowered.rstrip("0123456789!@#$%^&*()_+-=.?~ ").lstrip("0123456789")
    if lowered.isdigit() or core in _COMMON_BASES or core in {"", }:
        return True
    return any(core == base or (core.startswith(base) and len(core) - len(base) <= 2) for base in _COMMON_BASES)


def utcnow():
    return datetime.now(timezone.utc)


def iso(dt=None):
    return (dt or utcnow()).isoformat()


def parse_iso(value):
    try:
        dt = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ----------------------------------------------------------------- validation
def clean_text(value, max_len, allow_empty=True):
    """Return a trimmed string (control characters removed) or None when invalid."""
    if not isinstance(value, str):
        return None
    value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", value).strip()
    if len(value) > max_len or (not allow_empty and not value):
        return None
    return value


def valid_email(value):
    return isinstance(value, str) and len(value) <= 254 and bool(EMAIL_RE.match(value))


def parse_dob(value):
    """Parse an ISO date (YYYY-MM-DD). Returns a date or None."""
    if not isinstance(value, str):
        return None
    try:
        dob = date.fromisoformat(value.strip())
    except ValueError:
        return None
    today = date.today()
    if dob >= today or dob.year < today.year - 110:
        return None
    return dob


def age_on(dob, today=None):
    today = today or date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def password_problem(password, *, email="", username="", name=""):
    """Return a human-readable problem with the password, or None if it is acceptable."""
    if not isinstance(password, str):
        return "Password must be text."
    if len(password) < 10 or len(password) > 128:
        return "Password must be between 10 and 128 characters."
    lowered = password.lower()
    if _too_common(lowered) or len(set(lowered)) < 4:
        return "That password is too common or too simple. Choose a less predictable one."
    for part in (email.split("@")[0] if email else "", username):
        if part and len(part) >= 4 and part.lower() in lowered:
            return "Your password should not contain your email name or username."
    return None


# ------------------------------------------------------------------ rate limit
_buckets = defaultdict(deque)
_bucket_lock = Lock()


def rate_limited(key, limit, window):
    """Sliding-window limiter (in-memory, per process). True when the call must be blocked."""
    now = time.time()
    with _bucket_lock:
        q = _buckets[key]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            return True
        q.append(now)
        return False


def rate_blocked(key, limit, window):
    """True when the key already reached its limit. Does not record a hit (used for failure-only limits)."""
    now = time.time()
    with _bucket_lock:
        q = _buckets[key]
        while q and now - q[0] > window:
            q.popleft()
        return len(q) >= limit


def rate_hit(key):
    with _bucket_lock:
        _buckets[key].append(time.time())


def reset_rate_limit(key):
    with _bucket_lock:
        _buckets.pop(key, None)


def clear_all_rate_limits():
    with _bucket_lock:
        _buckets.clear()


def client_ip():
    return request.remote_addr or "unknown"


# ------------------------------------------------------------------------ OTP
def generate_otp():
    return "%06d" % secrets.randbelow(1_000_000)


def _hmac_key():
    return current_app.secret_key.encode() if isinstance(current_app.secret_key, str) else current_app.secret_key


def hash_secret(record_id, value):
    """HMAC-SHA256 of an OTP/token bound to a record id (never store the plain value)."""
    msg = ("%s:%s" % (record_id, value)).encode()
    return hmac.new(_hmac_key(), msg, hashlib.sha256).hexdigest()


def check_secret(record_id, value, stored_hash):
    if not stored_hash or not isinstance(value, str):
        return False
    return hmac.compare_digest(hash_secret(record_id, value), stored_hash)


def new_token():
    return secrets.token_urlsafe(32)


# ----------------------------------------------------------------------- CSRF
def csrf_token():
    token = session.get("_csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf"] = token
    return token


def verify_csrf():
    """Reject state-changing requests that do not carry the session's CSRF token."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return None
    sent = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token") or ""
    expected = session.get("_csrf", "")
    if not expected or not hmac.compare_digest(sent, expected):
        if request.path.startswith("/api/") or request.is_json:
            return jsonify({"error": "Your session security token is missing or expired. Refresh the page and try again."}), 400
        abort(400)
    return None


def mask_email(email):
    try:
        local, domain = email.split("@", 1)
    except ValueError:
        return "***"
    return (local[:1] + "***@" + domain) if local else "***@" + domain
