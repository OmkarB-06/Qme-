"""File-based data store with transactions and schema migrations.

The project keeps its original technology (a JSON document at data/users.json) so it runs with no
database installation. Safeguards:

* every write is atomic (temp file + fsync + os.replace)
* ``transaction()`` serialises read-modify-write cycles under one lock and only persists when the
  block finishes without an exception (an exception rolls the change back)
* a corrupted file is preserved as ``users.json.corrupt`` and the app refuses to start rather than
  silently replacing the data
* pending migrations (see migrations.py) run automatically, after a timestamped backup

The lock is per process: run the app as a single worker process (see README).
"""
import json
import os
import shutil
import threading
from contextlib import contextmanager
from datetime import datetime, timezone

from . import config, migrations

DB_DIR = config.DATA_DIR
DB_FILE = config.DB_FILE
_lock = threading.RLock()
_cache = {"sig": None, "data": None}     # read cache: valid only while the file's (mtime, size) is unchanged


def configure(data_dir=None):
    """Point the store at another directory (used by the test-suite)."""
    global DB_DIR, DB_FILE
    DB_DIR = data_dir or config.DATA_DIR
    DB_FILE = os.path.join(DB_DIR, "users.json")
    _cache.update(sig=None, data=None)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _empty():
    return {"users": [], "next_id": 1}


def _load():
    os.makedirs(DB_DIR, exist_ok=True)
    if not os.path.exists(DB_FILE):
        if os.path.exists(DB_FILE + ".corrupt"):
            raise RuntimeError("The database file is missing and a users.json.corrupt copy exists. Restore a valid backup.")
        data = _empty()
        data, _ = migrations.migrate(data)
        _save(data)
        return data
    try:
        with open(DB_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except json.JSONDecodeError as exc:
        corrupt = DB_FILE + ".corrupt"
        if not os.path.exists(corrupt):
            shutil.copy2(DB_FILE, corrupt)
        raise RuntimeError("The database file is corrupted. A copy was preserved at %s. Restore a valid backup." % corrupt) from exc
    if not isinstance(data, dict):
        raise RuntimeError("The database file has an unexpected format.")
    old_version = int(data.get("schema_version", 1))
    data, changed = migrations.migrate(data)
    if changed:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        shutil.copy2(DB_FILE, "%s.bak-v%d-%s" % (DB_FILE, old_version, stamp))
        _save(data)
    return data


def _save(data):
    os.makedirs(DB_DIR, exist_ok=True)
    tmp = DB_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, ensure_ascii=False)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, DB_FILE)
    _cache.update(sig=None, data=None)      # the next read re-parses the fresh file


def init():
    """Open the store once at start-up so migrations run before the first request."""
    with _lock:
        return _load().get("schema_version")


def _signature():
    try:
        st = os.stat(DB_FILE)
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def read():
    """Return the whole database for READING (shared, cached object - never modify it).

    Use ``transaction()`` for any change. The cache is dropped after every write and whenever the
    file's modification time or size changes (so a second process editing the file is noticed).
    """
    with _lock:
        sig = _signature()
        if sig is not None and _cache["sig"] == sig and _cache["data"] is not None:
            return _cache["data"]
        data = _load()
        _cache.update(sig=_signature(), data=data)
        return data


@contextmanager
def transaction():
    """Read-modify-write under one lock. Persist only when the block succeeds."""
    with _lock:
        data = _load()
        yield data
        _save(data)


def next_counter(data, name):
    counters = data.setdefault("counters", {})
    value = counters.get(name, 1)
    counters[name] = value + 1
    return value


def uid(value):
    """Normalise ids that may arrive as strings."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


# ----------------------------------------------------------------------- users
def _find_user(data, user_id):
    user_id = uid(user_id)
    return next((u for u in data["users"] if u["id"] == user_id), None)


def get_user_by_id(user_id):
    return _find_user(read(), user_id)


def get_user_by_email(email):
    normalized = (email or "").strip().lower()
    return next((u for u in read()["users"] if u.get("email", "").lower() == normalized), None)


def get_user_by_username(username):
    normalized = (username or "").strip().lower()
    return next((u for u in read()["users"] if u.get("username", "").lower() == normalized), None)


def get_user_by_login(identifier):
    """Look a user up by e-mail address or username."""
    identifier = (identifier or "").strip().lower()
    data = read()
    return next((u for u in data["users"] if u.get("email", "").lower() == identifier
                 or u.get("username", "").lower() == identifier), None)


class DuplicateUser(Exception):
    def __init__(self, field):
        super().__init__(field)
        self.field = field


def create_user_in(data, **fields):
    """Create a user inside an open transaction. Raises DuplicateUser on a clash."""
    email = fields["email"].strip().lower()
    username = fields["username"].strip().lower()
    for u in data["users"]:
        if u.get("email", "").lower() == email:
            raise DuplicateUser("email")
        if u.get("username", "").lower() == username:
            raise DuplicateUser("username")
    user = {
        "id": data["next_id"], "name": fields["name"].strip(), "username": username, "email": email,
        "password_hash": fields["password_hash"], "status": fields.get("status", "active"),
        "created_at": _now(), "reset_token_hash": None, "reset_token_expires": None,
        "course": fields.get("course", ""), "category": fields.get("category", ""),
        "institute": fields.get("institute", ""), "institute_type": fields.get("institute_type", ""),
        "dob": fields.get("dob"), "is_minor": bool(fields.get("is_minor", False)), "phone": fields.get("phone", ""),
        "login_count": 0, "last_login_at": None, "session_epoch": 0, "created_by": fields.get("created_by", "self"),
    }
    data["users"].append(user)
    data["next_id"] += 1
    return user


def create_user(name, email, password_hash, course="", category="", institute="", institute_type="",
                username=None, dob=None, is_minor=False, status="active", created_by="self", phone=""):
    """Create a user in its own transaction. Returns the user, or None when e-mail/username is taken."""
    base = username or email.split("@")[0]
    try:
        with transaction() as data:
            return create_user_in(data, name=name, email=email, username=base, password_hash=password_hash,
                                  course=course, category=category, institute=institute,
                                  institute_type=institute_type, dob=dob, is_minor=is_minor, status=status,
                                  created_by=created_by, phone=phone)
    except DuplicateUser:
        return None


def update_user(user_id, **fields):
    with transaction() as data:
        user = _find_user(data, user_id)
        if not user:
            return None
        user.update(fields)
        return dict(user)


def set_user_status(user_id, status):
    with transaction() as data:
        user = _find_user(data, user_id)
        if not user:
            return False
        user["status"] = status
        if status != "active":
            user["session_epoch"] = user.get("session_epoch", 0) + 1  # ends any open sessions
        return True


def record_login(user_id):
    """Count a successful sign-in. Returns True when this is the user's first one."""
    with transaction() as data:
        user = _find_user(data, user_id)
        if not user:
            return False
        first = int(user.get("login_count", 0)) == 0
        user["login_count"] = int(user.get("login_count", 0)) + 1
        user["last_login_at"] = _now()
        return first


def bump_session_epoch(user_id):
    with transaction() as data:
        user = _find_user(data, user_id)
        if user:
            user["session_epoch"] = user.get("session_epoch", 0) + 1


def update_password(user_id, new_password_hash):
    with transaction() as data:
        user = _find_user(data, user_id)
        if not user:
            return None
        user["password_hash"] = new_password_hash
        user["session_epoch"] = user.get("session_epoch", 0) + 1
        return dict(user)


# --------------------------------------------------------- reasons / feedback
def save_user_reasons(user_id, reasons, other_reason=""):
    with transaction() as data:
        if not _find_user(data, user_id):
            return False
        uid_ = uid(user_id)
        data["user_reasons"] = [r for r in data["user_reasons"] if r["user_id"] != uid_]
        data["user_reasons"].append({"user_id": uid_, "reasons": reasons, "other_reason": other_reason, "submitted_at": _now()})
        return True


def get_user_reasons(user_id):
    uid_ = uid(user_id)
    return next((r for r in read()["user_reasons"] if r["user_id"] == uid_), None)


def has_user_feedback(user_id):
    uid_ = uid(user_id)
    return any(f["user_id"] == uid_ for f in read().get("user_feedback", []))


def save_user_feedback(user_id, rating, liked, problems, suggestions, comments="", extra=None):
    with transaction() as data:
        if not _find_user(data, user_id):
            return "user_not_found"
        uid_ = uid(user_id)
        if any(f["user_id"] == uid_ for f in data["user_feedback"]):
            return "already_submitted"
        data["user_feedback"].append({"user_id": uid_, "rating": rating, "liked": liked, "problems": problems,
                                      "suggestions": suggestions, "comments": comments, "submitted_at": _now(), **(extra or {})})
        return "success"


# ------------------------------------------------------------------- progress
def empty_progress():
    return {"levels": {}, "attempts": []}


def progress_record(data, user_id):
    uid_ = uid(user_id)
    rec = next((p for p in data["user_progress"] if p["user_id"] == uid_), None)
    if rec is None:
        rec = {"user_id": uid_, "progress": empty_progress(), "updated_at": _now()}
        data["user_progress"].append(rec)
    rec["progress"].setdefault("levels", {})
    rec["progress"].setdefault("attempts", [])
    return rec


def get_user_progress(user_id):
    uid_ = uid(user_id)
    rec = next((p for p in read()["user_progress"] if p["user_id"] == uid_), None)
    return rec["progress"] if rec else empty_progress()


# -------------------------------------------------------------------- profile
def get_user_profile(user_id):
    data = read()
    uid_ = uid(user_id)
    user = _find_user(data, uid_)
    if not user:
        return None
    profile = next((p for p in data.get("user_profiles", []) if p["user_id"] == uid_), None)
    return profile or {"user_id": uid_, "name": user["name"], "bio": ""}


def save_user_profile(user_id, name, bio):
    with transaction() as data:
        user = _find_user(data, user_id)
        if not user:
            return False
        uid_ = uid(user_id)
        user["name"] = name.strip()
        data["user_profiles"] = [p for p in data["user_profiles"] if p["user_id"] != uid_]
        data["user_profiles"].append({"user_id": uid_, "name": name.strip(), "bio": bio.strip(), "updated_at": _now()})
        return True


# ------------------------------------------------------- admin content helpers
def admin_content(data):
    return data.setdefault("admin_content", {})


def log_admin(data, actor, action, detail=""):
    logs = admin_content(data).setdefault("activity_logs", [])
    logs.insert(0, {"id": next_counter(data, "logs"), "actor": actor, "action": action,
                    "detail": str(detail)[:300], "at": _now()})
    del logs[1000:]
