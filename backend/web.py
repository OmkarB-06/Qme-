"""Shared request helpers: current user, login decorators, JSON helpers."""
from functools import wraps

from flask import jsonify, redirect, request, session, url_for

from . import db, permissions
from .security import utcnow


def json_error(message, status=400, **extra):
    body = {"error": message}
    body.update(extra)
    return jsonify(body), status


def body_json():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else None


def current_user():
    """Return the signed-in, active student or None (and clear a stale session)."""
    uid_ = session.get("uid")
    if not uid_:
        return None
    user = db.get_user_by_id(uid_)
    if not user or user.get("status") != "active" or session.get("epoch") != user.get("session_epoch", 0):
        for key in ("uid", "epoch"):
            session.pop(key, None)
        return None
    return user


def start_user_session(user):
    csrf = session.get("_csrf")
    session.clear()
    if csrf:
        session["_csrf"] = csrf
    session["uid"] = user["id"]
    session["epoch"] = user.get("session_epoch", 0)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if not user:
            if request.path.startswith("/api/"):
                return json_error("Please sign in first.", 401)
            return redirect(url_for("public.login", next=request.full_path.rstrip("?")))
        request.user = user
        return view(*args, **kwargs)
    return wrapped


# ----------------------------------------------------------------------- admin
def current_admin():
    """Resolve the signed-in administrator from the session, re-reading role/permissions every request."""
    aid = session.get("admin_id")
    if not aid:
        return None
    if aid == "env":
        return {"id": "env", "name": "Super Admin", "email": session.get("admin_email", ""), "role": "super_admin",
                "permissions": permissions.ALL_PERMISSIONS}
    data = db.read()
    member = next((m for m in data["admin_content"].get("admin_members", []) if str(m.get("id")) == str(aid)), None)
    if not member or not member.get("active", True) or member.get("epoch", 0) != session.get("admin_epoch", 0):
        session.pop("admin_id", None)
        return None
    return {"id": member["id"], "name": member.get("name", ""), "email": member["email"], "role": member["role"],
            "permissions": permissions.effective_permissions(member["role"], member.get("permissions"))}


def admin_required(permission=None, page=False):
    """Server-side permission gate. ``page=True`` redirects instead of returning JSON errors."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            admin = current_admin()
            if not admin:
                if page:
                    return redirect(url_for("admin.admin_login_page"))
                return json_error("Administrator sign-in required.", 401)
            if permission and permission not in admin["permissions"]:
                if page:
                    return redirect(url_for("admin.admin_home"))
                return json_error("You do not have permission to do this.", 403)
            request.admin = admin
            return view(*args, **kwargs)
        return wrapped
    return decorator


def actor_label():
    admin = getattr(request, "admin", None) or {}
    return "%s (%s)" % (admin.get("email", "unknown"), admin.get("role", "?"))
