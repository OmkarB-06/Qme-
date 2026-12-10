"""Versioned, non-destructive data migrations for the JSON data store.

Every migration is idempotent and only ADDS or normalises data - it never deletes users,
questions, attempts, progress, feedback or notifications. Before the first migration of a
file the runner writes a timestamped backup next to it (users.json.bak-v<old>-<time>).
"""
import json
import os
import re
from datetime import datetime, timezone

from . import levels as L

SEED_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed")
LATEST = 6


def _now():
    return datetime.now(timezone.utc).isoformat()


def _counter(data, name, start=1):
    counters = data.setdefault("counters", {})
    value = counters.get(name, start)
    counters[name] = value + 1
    return value


def _base_collections(data):
    for key in ("users", "user_reasons", "user_feedback", "user_progress", "user_profiles",
                "parental_consents", "attempts", "levels", "question_bank", "mock_tests", "notifications"):
        data.setdefault(key, [])
    data.setdefault("next_id", 1)
    data.setdefault("counters", {})
    content = data.setdefault("admin_content", {})
    for key in ("questions", "categories", "materials", "tests", "notifications", "activity_logs"):
        content.setdefault(key, [])
    content.setdefault("level_settings", {})
    content.setdefault("admin_members", [])


# --------------------------------------------------------------------------- v2
def m2_users(data):
    """Add username, DOB/minor flags, login counters and the session epoch to every user."""
    _base_collections(data)
    taken = {u.get("username") for u in data["users"] if u.get("username")}
    for user in data["users"]:
        if not user.get("username"):
            base = re.sub(r"[^a-z0-9_.]", "", (user.get("email", "user").split("@")[0]).lower()) or "user"
            base = (base + "000")[:24] if len(base) < 3 else base[:24]
            if not re.match(r"^[a-z0-9]", base):
                base = "u" + base
            candidate, n = base, 1
            while candidate in taken:
                n += 1
                candidate = "%s%d" % (base, n)
            user["username"] = candidate
            taken.add(candidate)
        user.setdefault("dob", None)
        user.setdefault("is_minor", False)
        user.setdefault("status", "active")
        user.setdefault("login_count", 1)  # existing accounts have signed in before -> "Welcome back"
        user.setdefault("last_login_at", None)
        user.setdefault("session_epoch", 0)
        user.setdefault("created_by", "self")
        user.setdefault("phone", "")
        user.setdefault("course", "")
        user.setdefault("category", "")
        user.setdefault("institute", "")
        user.setdefault("institute_type", "")
    return data


# --------------------------------------------------------------------------- v3
def _load_seed(name):
    path = os.path.join(SEED_DIR, name)
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def m3_levels_and_questions(data):
    """Create the question bank (bundled + supplement + legacy admin questions) and levels 1-100."""
    existing = {q.get("seed_key") for q in data["question_bank"] if q.get("seed_key")}
    for seed in _load_seed("questions_bundled.json") + _load_seed("questions_supplement.json"):
        if seed["key"] in existing:
            continue
        data["question_bank"].append({
            "id": _counter(data, "question_bank"), "seed_key": seed["key"], "level": seed["level"],
            "category": seed["category"], "topic": seed["topic"], "difficulty": seed["difficulty"],
            "qtext": seed["qtext"], "code": seed.get("code"), "opts": seed["opts"],
            "correct_index": seed["correct_index"], "explanation": seed.get("explanation", ""),
            "source": seed["source"], "active": True, "needs_review": False,
            "legacy_category": seed.get("legacy_category", ""), "created_at": _now(), "updated_at": _now(),
        })
        existing.add(seed["key"])
    # Questions previously created by administrators (free-text answer, no options): keep them, flagged.
    migrated = {q.get("legacy_id") for q in data["question_bank"] if q.get("legacy_id")}
    for old in data["admin_content"].get("questions", []):
        if old.get("id") in migrated:
            continue
        data["question_bank"].append({
            "id": _counter(data, "question_bank"), "legacy_id": old.get("id"), "seed_key": None, "level": None,
            "category": old.get("category") or "Aptitude", "topic": old.get("topic", ""),
            "difficulty": old.get("difficulty") if old.get("difficulty") in ("Easy", "Medium", "Hard") else "Medium",
            "qtext": str(old.get("question") or old.get("title") or ""), "code": old.get("code") or None,
            "opts": [], "correct_index": None, "explanation": old.get("explanation", ""),
            "legacy_answer": old.get("answer", ""), "source": "admin-legacy", "active": False, "needs_review": True,
            "created_at": old.get("created_at") or _now(), "updated_at": _now(),
        })
    have = {lv["number"] for lv in data["levels"]}
    pool_sizes = {}
    for q in data["question_bank"]:
        if q.get("active") and q.get("level"):
            pool_sizes[q["level"]] = pool_sizes.get(q["level"], 0) + 1
    for n in range(1, 101):
        if n in have:
            continue
        rules = L.default_rules(n)
        data["levels"].append({
            "number": n, "name": L.default_name(n), "description": L.default_description(n),
            "difficulty": L.default_difficulty(n), "question_count": rules["question_count"],
            "time_limit_minutes": rules["time_limit_minutes"], "passing_percent": 40,
            "status": "published",       # these levels were already visible to learners before the upgrade
            "available": True, "created_at": _now(), "updated_at": _now(), "created_by": "migration",
            "rules_version": 2,
        })
    data["levels"].sort(key=lambda lv: lv["number"])
    return data


# --------------------------------------------------------------------------- v4
def m4_notifications(data):
    """Copy legacy administrator announcements into the unified notification store (originals kept)."""
    done = {n.get("legacy_id") for n in data["notifications"] if n.get("legacy_id")}
    for old in data["admin_content"].get("notifications", []):
        if old.get("id") in done:
            continue
        status = str(old.get("status", "Published")).lower()
        data["notifications"].append({
            "id": _counter(data, "notifications"), "legacy_id": old.get("id"),
            "kind": "announcement", "title": str(old.get("title", "Announcement"))[:160],
            "body": str(old.get("message") or old.get("body") or "")[:2000],
            "audience": {"type": "all"}, "recipients": [], "reads": {}, "link": "",
            "status": "published" if status == "published" else "draft",
            "dedupe_key": None, "created_by": "migration", "created_at": old.get("created_at") or _now(),
        })
    return data


# --------------------------------------------------------------------------- v5
def m5_mock_tests(data):
    """Turn legacy 'tests' records into mock-test definitions (originals kept)."""
    done = {t.get("legacy_id") for t in data["mock_tests"] if t.get("legacy_id")}
    for old in data["admin_content"].get("tests", []):
        if old.get("id") in done:
            continue

        def num(v, default):
            try:
                return int(v)
            except (TypeError, ValueError):
                return default
        status = "published" if str(old.get("status", "Draft")).lower() == "published" else "draft"
        data["mock_tests"].append({
            "id": _counter(data, "mock_tests"), "legacy_id": old.get("id"),
            "name": str(old.get("title") or "Mock test")[:120], "description": str(old.get("description", ""))[:1000],
            "question_categories": [old["category"]] if old.get("category") else [], "difficulty": "Mixed",
            "question_count": num(old.get("question_count"), 15), "duration_minutes": num(old.get("duration"), 30),
            "marks_per_question": 1, "negative_marks": 0, "passing_percent": num(old.get("passing_percent"), 40),
            "courses": [], "student_categories": [], "status": status, "available_from": None, "available_until": None,
            "revision": 1, "created_by": "migration", "created_at": old.get("created_at") or _now(), "updated_at": _now(),
        })
    return data


# --------------------------------------------------------------------------- v6
ROLE_MAP = {"admin": "manager", "analyst": "limited", "support": "limited"}


def m6_admin_roles(data):
    """Map the old admin roles to Super Admin / Manager / Limited Access with explicit permissions."""
    from .permissions import ROLE_DEFAULTS, LEGACY_PERMISSIONS
    for member in data["admin_content"].get("admin_members", []):
        old = member.get("role")
        if old in ROLE_MAP:
            member["legacy_role"] = old
            member["role"] = ROLE_MAP[old]
            member.setdefault("permissions", list(LEGACY_PERMISSIONS.get(old, ROLE_DEFAULTS[ROLE_MAP[old]])))
        member.setdefault("permissions", list(ROLE_DEFAULTS.get(member.get("role"), [])))
        member.setdefault("created_at", _now())
    return data


MIGRATIONS = [
    (2, "users: username, dob, login counters, session epoch", m2_users),
    (3, "levels 1-100 and question bank", m3_levels_and_questions),
    (4, "unified notifications", m4_notifications),
    (5, "mock tests", m5_mock_tests),
    (6, "admin roles and permissions", m6_admin_roles),
]


def current_version(data):
    return int(data.get("schema_version", 1))


def migrate(data):
    """Apply pending migrations. Returns (data, changed)."""
    version = current_version(data)
    if version >= LATEST:
        return data, False
    history = data.setdefault("migration_history", [])
    for target, name, fn in MIGRATIONS:
        if version < target:
            data = fn(data)
            version = target
            data["schema_version"] = version
            history.append({"version": target, "name": name, "applied_at": _now()})
    return data, True
