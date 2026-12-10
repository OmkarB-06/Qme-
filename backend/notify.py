"""Unified notification store shared by learners and administrators.

One record per notification. Who may see it is described by ``audience`` (all / course / category /
users) and, for targeted ones, a snapshot list of ``recipients``. Read state lives in ``reads``
({user_id: timestamp}), so the learner's bell and the admin delivery report are always in step.
"""
import hashlib
import json

from . import db
from .security import iso


def _audience_matches(n, user):
    aud = n.get("audience", {"type": "all"})
    kind = aud.get("type", "all")
    if kind == "all":
        return True
    return user["id"] in (n.get("recipients") or [])


def visible_to(n, user):
    return n.get("status") == "published" and _audience_matches(n, user)


def learner_list(data, user, limit=100):
    out = []
    for n in sorted(data["notifications"], key=lambda x: x.get("created_at", ""), reverse=True):
        if not visible_to(n, user):
            continue
        read_at = (n.get("reads") or {}).get(str(user["id"]))
        out.append({"id": n["id"], "kind": n.get("kind", "announcement"), "title": n["title"], "body": n.get("body", ""),
                    "link": n.get("link", ""), "created_at": n.get("created_at"), "read": bool(read_at), "read_at": read_at})
        if len(out) >= limit:
            break
    return out


def unread_count(data, user):
    return sum(1 for n in data["notifications"] if visible_to(n, user) and not (n.get("reads") or {}).get(str(user["id"])))


def mark_read(data, user, notification_id=None):
    """Mark one (or all, when notification_id is None) notifications read. Returns the number changed."""
    changed = 0
    for n in data["notifications"]:
        if notification_id is not None and n["id"] != notification_id:
            continue
        if visible_to(n, user):
            reads = n.setdefault("reads", {})
            if not reads.get(str(user["id"])):
                reads[str(user["id"])] = iso()
                changed += 1
    return changed


def recipients_for(data, *, courses=None, student_categories=None, user_ids=None):
    """Active students matching the audience (empty course/category lists mean 'everyone')."""
    out = []
    for u in data["users"]:
        if u.get("status") != "active":
            continue
        if user_ids is not None and u["id"] not in user_ids:
            continue
        if courses and u.get("course") not in courses:
            continue
        if student_categories and u.get("category") not in student_categories:
            continue
        out.append(u["id"])
    return out


def create(data, *, kind, title, body, audience, recipients=None, link="", created_by="system", dedupe_key=None, status="published"):
    """Create a notification. Returns (notification, created). A repeated dedupe_key is not re-sent."""
    if dedupe_key:
        for n in data["notifications"]:
            if n.get("dedupe_key") == dedupe_key:
                return n, False
    n = {"id": db.next_counter(data, "notifications"), "kind": kind, "title": title[:160], "body": body[:2000],
         "audience": audience, "recipients": list(recipients or []), "reads": {}, "link": link, "status": status,
         "dedupe_key": dedupe_key, "created_by": created_by, "created_at": iso()}
    data["notifications"].append(n)
    return n, True


def admin_row(data, n):
    """Delivery statistics for the admin notification list (live from the same store)."""
    if n.get("audience", {}).get("type", "all") == "all":
        total = sum(1 for u in data["users"] if u.get("status") == "active")
    else:
        total = len(n.get("recipients") or [])
    reads = n.get("reads") or {}
    return {"id": n["id"], "kind": n.get("kind"), "title": n["title"], "body": n.get("body", ""), "link": n.get("link", ""),
            "audience": n.get("audience"), "status": n.get("status"), "created_at": n.get("created_at"),
            "created_by": n.get("created_by"), "recipients": total, "read_count": len(reads)}


# ------------------------------------------------------------------ mock tests
IMPORTANT_FIELDS = ("name", "description", "duration_minutes", "question_count", "marks_per_question",
                    "negative_marks", "difficulty", "passing_percent", "available_from", "available_until")


def mock_fingerprint(mock):
    payload = {k: mock.get(k) for k in IMPORTANT_FIELDS}
    payload["courses"] = sorted(mock.get("courses") or [])
    payload["student_categories"] = sorted(mock.get("student_categories") or [])
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _change_summary(old, new):
    labels = {"duration_minutes": "duration", "question_count": "number of questions", "marks_per_question": "marks per question",
              "negative_marks": "negative marking", "difficulty": "difficulty", "passing_percent": "pass mark",
              "name": "name", "description": "description"}
    parts = []
    for key, label in labels.items():
        if old.get(key) != new.get(key):
            if key in ("name", "description"):
                parts.append("the %s was updated" % label)
            else:
                parts.append("%s changed from %s to %s" % (label, old.get(key), new.get(key)))
    return parts


def notify_mock_published(data, mock, previous=None, actor="admin"):
    """Notify only the relevant students about a published mock test or an important update.

    Returns the notification (or None when nothing needs sending). The fingerprint of the published
    content is part of the dedupe key, so re-saving without changes never sends a second message.
    """
    if mock.get("status") != "published":
        return None
    fp = mock_fingerprint(mock)
    recipients = recipients_for(data, courses=mock.get("courses"), student_categories=mock.get("student_categories"))
    if previous is None or previous.get("status") != "published":
        title = "New mock test available: %s" % mock["name"]
        desc = (mock.get("description") or "A new mock test has been published.").strip()
        if desc[-1] not in ".!?":
            desc += "."
        body = "%s %d questions · %d minutes." % (desc, mock["question_count"], mock["duration_minutes"])
        kind = "mock_published"
    else:
        changes = _change_summary(previous, mock)
        if not changes:
            return None
        title = "Mock test updated: %s" % mock["name"]
        body = "Update: " + "; ".join(changes) + "."
        kind = "mock_updated"
    n, created = create(data, kind=kind, title=title, body=body,
                        audience={"type": "targeted", "courses": mock.get("courses") or [], "student_categories": mock.get("student_categories") or [],
                                  "mock_id": mock["id"]},
                        recipients=recipients, link="/mock-tests#test-%d" % mock["id"], created_by=actor,
                        dedupe_key="mock:%d:%s" % (mock["id"], fp))
    return n if created else None
