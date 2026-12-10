"""Administrator area: sign-in, members/roles, users, levels, question bank, mock tests, notifications,
reports and analytics. Every endpoint is permission-checked on the server."""
import csv
import hmac
import io
import os
import re
from datetime import date

from flask import Blueprint, jsonify, redirect, render_template, request, send_file, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from . import config, consent, db, engine, levels as L, mailer, notify, options, permissions as P, reports
from .consent import ConsentError
from .routes_auth import _clean_registration, issue_and_send
from .security import clean_text, client_ip, iso, parse_iso, password_problem, rate_blocked, rate_hit, rate_limited, reset_rate_limit, valid_email
from .web import actor_label, admin_required, body_json, current_admin, json_error

bp = Blueprint("admin", __name__)
_DUMMY = generate_password_hash("not-a-real-admin-password")


# ====================================================================== pages
@bp.route("/admin/login")
def admin_login_page():
    if current_admin():
        return redirect(url_for("admin.admin_home"))
    return render_template("admin_login.html")


@bp.route("/admin")
@admin_required(page=True)
def admin_home():
    return render_template("admin.html")


@bp.route("/admin/users/<int:user_id>")
@admin_required("users.view", page=True)
def admin_student_page(user_id):
    return render_template("admin_student.html", user_id=user_id)


# ====================================================================== auth
@bp.route("/api/admin/login", methods=["POST"])
@bp.route("/admin/login", methods=["POST"])
def admin_login():
    d = body_json() or {}
    email, password = d.get("email"), d.get("password")
    if not isinstance(email, str) or not isinstance(password, str):
        return json_error("Enter your administrator e-mail and password.", 400)
    email = email.strip().lower()
    if rate_blocked("admin-ip:" + client_ip(), 10, 300) or rate_blocked("admin-id:" + email, 6, 300):
        return json_error("Too many attempts. Try again in five minutes.", 429)
    member = next((m for m in db.read()["admin_content"].get("admin_members", []) if m.get("email") == email), None)
    ok = check_password_hash(member["password_hash"] if member else _DUMMY, password) and bool(member) and member.get("active", True)
    if not ok:
        rate_hit("admin-ip:" + client_ip())
        rate_hit("admin-id:" + email)
        return json_error("Invalid administrator credentials.", 401)
    reset_rate_limit("admin-id:" + email)
    csrf = session.get("_csrf")
    session.clear()
    if csrf:
        session["_csrf"] = csrf
    session["admin_id"], session["admin_epoch"] = member["id"], member.get("epoch", 0)
    with db.transaction() as data:
        m = next(x for x in data["admin_content"]["admin_members"] if x["id"] == member["id"])
        m["last_login_at"] = iso()
    with db.transaction() as data:
        db.log_admin(data, email, "Admin sign-in")
    return jsonify({"success": True, "redirect": "/admin"})


@bp.route("/api/admin/logout", methods=["POST"])
@bp.route("/admin/logout", methods=["POST"])
@admin_required()
def admin_logout():
    with db.transaction() as data:
        db.log_admin(data, request.admin["email"], "Admin sign-out")
    csrf = session.get("_csrf")
    session.clear()
    if csrf:
        session["_csrf"] = csrf
    return jsonify({"success": True, "redirect": "/admin/login"})


@bp.route("/api/admin/me")
@admin_required()
def admin_me():
    a = request.admin
    return jsonify({"id": a["id"], "name": a["name"], "email": a["email"], "role": a["role"], "role_label": P.ROLES[a["role"]],
                    "permissions": a["permissions"], "permission_labels": P.PERMISSIONS})


@bp.route("/api/admin/meta")
@admin_required()
def admin_meta():
    data = db.read()
    courses = sorted(set(options.COURSES) | {u.get("course") for u in data["users"] if u.get("course")})
    return jsonify({"courses": courses, "student_categories": list(options.INSTITUTE_TYPES),
                    "question_categories": sorted(set(options.QUESTION_CATEGORIES) | {q.get("category") for q in data["question_bank"] if q.get("category")}),
                    "institutes": sorted({u.get("institute") for u in data["users"] if u.get("institute")}),
                    "difficulties": list(L.DIFFICULTIES), "level_statuses": list(L.LEVEL_STATUSES), "roles": P.ROLES,
                    "role_defaults": P.ROLE_DEFAULTS, "permissions": P.PERMISSIONS, "institute_types": options.INSTITUTE_TYPES,
                    "relationships": list(consent.RELATIONSHIPS), "mail_ready": mailer.is_configured(),
                    "mocks": [{"id": m["id"], "name": m["name"]} for m in data["mock_tests"]]})


# ================================================================== overview
@bp.route("/api/admin/overview")
@admin_required("dashboard.view")
def admin_overview():
    data = db.read()
    users = data["users"]
    pending = [u for u in users if u.get("status") in ("pending_parental_consent", "pending_admin_review")]
    return jsonify({
        "stats": {"students": len(users), "active_students": sum(1 for u in users if u.get("status") == "active"),
                  "pending_consent": len(pending), "levels_published": sum(1 for l in data["levels"] if l["status"] == "published"),
                  "levels_total": len(data["levels"]), "questions": sum(1 for q in data["question_bank"] if q.get("active")),
                  "mock_tests": sum(1 for m in data["mock_tests"] if m["status"] == "published"),
                  "completed_tests": len(reports.attempt_rows(data)), "feedback": len(data["user_feedback"])},
        "recent_users": [{"id": u["id"], "name": u["name"], "username": u.get("username"), "email": u["email"], "created_at": u.get("created_at"),
                          "status": u.get("status")} for u in sorted(users, key=lambda x: x.get("created_at", ""), reverse=True)[:6]]
        if "users.view" in request.admin["permissions"] else [],
        "recent_logs": data["admin_content"].get("activity_logs", [])[:8] if "logs.view" in request.admin["permissions"] else [],
    })


def _paginate(items, args, default_per=20):
    try:
        page = max(1, int(args.get("page", 1)))
        per = min(100, max(1, int(args.get("per_page", default_per))))
    except ValueError:
        page, per = 1, default_per
    total = len(items)
    return items[(page - 1) * per: page * per], {"page": page, "per_page": per, "total": total, "pages": max(1, -(-total // per))}


# ===================================================================== users
def _user_row(u, att, prog, fb):
    mine = att.get(u["id"], [])
    return {"id": u["id"], "username": u.get("username", ""), "name": u["name"], "email": u["email"], "created_at": u.get("created_at"),
            "course": u.get("course", ""), "category": u.get("category", ""), "institute": u.get("institute", ""),
            "institute_type": u.get("institute_type", ""), "status": u.get("status", "active"), "is_minor": u.get("is_minor", False),
            "tests": len(mine), "levels_cleared": sum(1 for v in prog.get(u["id"], {}).get("levels", {}).values() if v.get("passed")),
            "avg_percent": reports._avg(x["percent"] for x in mine), "rating": fb.get(u["id"], {}).get("rating"),
            "feedback": (fb.get(u["id"], {}).get("comments") or fb.get(u["id"], {}).get("liked") or "")[:120] if u["id"] in fb else "",
            "last_login_at": u.get("last_login_at")}


@bp.route("/api/admin/users")
@admin_required("users.view")
def admin_users():
    data = db.read()
    f = reports.Filters(request.args)
    att = reports._by_user(reports.attempt_rows(data))
    prog = {r["user_id"]: r["progress"] for r in data["user_progress"]}
    fb = reports._feedback_by_user(data)
    rows = []
    for u in reports.students(data, f):
        if f.status and u.get("status", "").lower() != f.status:
            continue
        if request.args.get("age") == "minor" and not u.get("is_minor"):
            continue
        if f.q and f.q not in " ".join([u["name"], u["email"], u.get("username", ""), u.get("course", ""), u.get("institute", "")]).lower():
            continue
        rows.append(_user_row(u, att, prog, fb))
    key = request.args.get("sort", "created_at")
    if key not in ("created_at", "name", "username", "email", "course", "status", "tests", "levels_cleared", "avg_percent", "rating"):
        key = "created_at"
    rows.sort(key=lambda r: ((r.get(key) is None), r.get(key) if r.get(key) is not None else 0, ) if key in ("tests", "levels_cleared", "avg_percent", "rating")
              else str(r.get(key) or "").lower(), reverse=request.args.get("dir", "desc") == "desc")
    page, meta = _paginate(rows, request.args)
    return jsonify({"users": page, **meta})


@bp.route("/api/admin/users/<int:user_id>")
@admin_required("users.view")
def admin_user_detail(user_id):
    data = db.read()
    u = next((x for x in data["users"] if x["id"] == user_id), None)
    if not u:
        return json_error("User not found.", 404)
    att = reports.attempt_rows(data, None, {user_id})
    prog = db.get_user_progress(user_id)
    fb = next((x for x in data["user_feedback"] if x["user_id"] == user_id), None)
    rec = consent.find_for_user(data, user_id)
    safe = {k: u.get(k, "") for k in ("id", "name", "username", "email", "created_at", "status", "course", "category", "institute",
                                      "institute_type", "phone", "is_minor", "login_count", "last_login_at", "created_by")}
    safe["age_group"] = "Under 18" if u.get("is_minor") else "18 or above"
    consent_info = None
    if rec and "users.manage" in request.admin["permissions"]:
        consent_info = {k: rec.get(k) for k in ("status", "guardian_name", "relationship", "guardian_email", "created_at", "expires_at",
                                                "verified_at", "consent_given_at", "consent_text_version", "decided_at", "history")}
    elif rec:
        consent_info = {"status": rec["status"]}
    return jsonify({"user": safe, "progress": prog, "attempts": sorted(att, key=lambda a: a["date"], reverse=True), "feedback": fb,
                    "consent": consent_info, "reasons": db.get_user_reasons(user_id)})


@bp.route("/api/admin/users/<int:user_id>/status", methods=["PUT"])
@admin_required("users.manage")
def admin_user_status(user_id):
    status = (body_json() or {}).get("status")
    if status not in ("active", "suspended"):
        return json_error("Invalid status.", 400)
    with db.transaction() as data:
        u = next((x for x in data["users"] if x["id"] == user_id), None)
        if not u:
            return json_error("User not found.", 404)
        rec = consent.find_for_user(data, user_id)
        if status == "active" and (u.get("is_minor") and (not rec or rec["status"] != "granted")):
            return json_error("This student is under 18 and has no recorded parental consent. Use the consent controls instead.", 409)
        u["status"] = status
        if status == "suspended":
            u["session_epoch"] = u.get("session_epoch", 0) + 1
        db.log_admin(data, actor_label(), "Changed member status", "%s -> %s" % (u["username"], status))
    return jsonify({"success": True})


@bp.route("/api/admin/users/<int:user_id>/consent", methods=["POST"])
@admin_required("users.manage")
def admin_user_consent(user_id):
    action = (body_json() or {}).get("action")
    with db.transaction() as data:
        u = next((x for x in data["users"] if x["id"] == user_id), None)
        rec = consent.find_for_user(data, user_id) if u else None
        if not u or not rec:
            return json_error("No parental-consent record for this user.", 404)
        if action == "approve":
            if rec["status"] != "pending_review":
                return json_error("Only registrations awaiting administrator review can be approved.", 409)
            consent.set_status(data, rec, "granted", "Administrator approved after review (%s)" % request.admin["email"])
        elif action == "reopen":
            if rec["status"] not in ("declined", "expired"):
                return json_error("Only declined or expired requests can be reopened.", 409)
            consent.restart(data, rec)
            rec["otp_sent_at"] = None
        else:
            return json_error("Unknown action.", 400)
        db.log_admin(data, actor_label(), "Consent %s" % action, u["username"])
        rid = rec["id"]
    if action == "reopen":
        try:
            issue_and_send(rid, "verify")
        except ConsentError as e:
            return json_error("Request reopened but the e-mail could not be sent: " + e.message, 502)
    return jsonify({"success": True})


@bp.route("/api/admin/users", methods=["POST"])
@admin_required("users.create")
def admin_create_user():
    d = body_json()
    fields, err = _clean_registration(d, admin=True)
    if err:
        return json_error(err, 400)
    minor = fields["age"] < config.ADULT_AGE
    guardian = None
    if minor:
        g_name = clean_text(d.get("guardian_name"), 80, allow_empty=False)
        g_rel = d.get("guardian_relationship")
        g_email = (clean_text(d.get("guardian_email"), 254) or "").lower()
        if not g_name or g_rel not in consent.RELATIONSHIPS or not valid_email(g_email) or g_email == fields["email"]:
            return json_error("This student is under 18: enter the guardian's name, relationship and a different e-mail address.", 400)
        if not mailer.is_configured():
            return json_error("Parental verification e-mail is not configured, so an under-18 account cannot be created.", 503)
        guardian = (g_name, g_rel, g_email)
    try:
        with db.transaction() as data:
            u = db.create_user_in(data, name=fields["name"], username=fields["username"], email=fields["email"],
                                  password_hash=generate_password_hash(fields["password"]), course=fields["course"],
                                  category=fields["category"], institute=fields["institute"], institute_type=fields["institute_type"],
                                  dob=fields["dob"].isoformat(), is_minor=minor, phone=fields["phone"],
                                  created_by="admin:" + request.admin["email"], status="pending_parental_consent" if minor else "active")
            rec = consent.begin(data, u, *guardian) if minor else None
            db.log_admin(data, actor_label(), "Created member", "%s%s" % (u["username"], " (under 18, consent requested)" if minor else ""))
            uid_, rid = u["id"], rec["id"] if rec else None
    except db.DuplicateUser as dup:
        return json_error("That %s is already registered." % ("e-mail address" if dup.field == "email" else "username"), 409, field=dup.field)
    note = "Member created."
    if minor:
        try:
            issue_and_send(rid, "verify")
            note = "Member created but inactive: a verification code was e-mailed to the parent or guardian."
        except ConsentError:
            note = "Member created but inactive; the verification e-mail could not be sent. Reopen the request from the member's profile."
    return jsonify({"success": True, "user_id": uid_, "message": note, "pending_consent": minor}), 201


# ============================================================= admin members
def _member_public(m):
    return {"id": m["id"], "name": m.get("name", ""), "email": m["email"], "role": m["role"], "role_label": P.ROLES.get(m["role"], m["role"]),
            "permissions": P.effective_permissions(m["role"], m.get("permissions")), "active": m.get("active", True),
            "created_at": m.get("created_at"), "last_login_at": m.get("last_login_at"), "created_by": m.get("created_by", "")}


def _clean_perms(role, perms):
    if role == "super_admin":
        return list(P.ALL_PERMISSIONS)
    if not isinstance(perms, list):
        return list(P.ROLE_DEFAULTS.get(role, []))
    return [p for p in dict.fromkeys(perms) if p in P.PERMISSIONS and p not in P.SUPER_ONLY]


@bp.route("/api/admin/members")
@admin_required("admins.manage")
def admin_members():
    members = db.read()["admin_content"].get("admin_members", [])
    out = [_member_public(m) for m in members]
    return jsonify({"members": out})


@bp.route("/api/admin/members", methods=["POST"])
@admin_required("admins.manage")
def admin_member_create():
    d = body_json() or {}
    name, email, role = clean_text(d.get("name"), 80, allow_empty=False), (clean_text(d.get("email"), 254) or "").lower(), d.get("role")
    if not name or not valid_email(email) or role not in P.ROLES:
        return json_error("Enter a name, a valid e-mail and a role.", 400)
    problem = password_problem(d.get("password"), email=email, name=name)
    if problem:
        return json_error(problem, 400)
    with db.transaction() as data:
        members = data["admin_content"].setdefault("admin_members", [])
        if any(m["email"] == email for m in members):
            return json_error("An administrator with this e-mail already exists.", 409)
        m = {"id": db.next_counter(data, "admin_members"), "name": name, "email": email, "password_hash": generate_password_hash(d["password"]),
             "role": role, "permissions": _clean_perms(role, d.get("permissions")), "active": True, "epoch": 0, "created_at": iso(),
             "created_by": request.admin["email"]}
        members.append(m)
        db.log_admin(data, actor_label(), "Created admin account", "%s as %s" % (email, role))
    return jsonify({"success": True, "member": _member_public(m)}), 201


def _super_count(members):
    return sum(1 for m in members if m["role"] == "super_admin" and m.get("active", True))


@bp.route("/api/admin/members/<int:member_id>", methods=["PUT", "DELETE"])
@admin_required("admins.manage")
def admin_member_update(member_id):
    with db.transaction() as data:
        members = data["admin_content"].setdefault("admin_members", [])
        m = next((x for x in members if x["id"] == member_id), None)
        if not m:
            return json_error("Administrator not found.", 404)
        if request.method == "DELETE":
            if str(request.admin["id"]) == str(member_id):
                return json_error("You cannot remove your own account.", 409)
            if m["role"] == "super_admin" and _super_count(members) <= 1:
                return json_error("The last Super Admin cannot be removed.", 409)
            members.remove(m)
            db.log_admin(data, actor_label(), "Removed admin account", m["email"])
            return jsonify({"success": True})
        d = body_json() or {}
        if d.get("role") in P.ROLES and d["role"] != m["role"]:
            if m["role"] == "super_admin" and _super_count(members) <= 1:
                return json_error("The last Super Admin cannot be demoted.", 409)
            m["role"] = d["role"]
            m["permissions"] = _clean_perms(d["role"], d.get("permissions"))
        elif "permissions" in d:
            m["permissions"] = _clean_perms(m["role"], d["permissions"])
        if isinstance(d.get("active"), bool):
            if not d["active"] and str(request.admin["id"]) == str(member_id):
                return json_error("You cannot deactivate your own account.", 409)
            if not d["active"] and m["role"] == "super_admin" and _super_count(members) <= 1:
                return json_error("The last Super Admin cannot be deactivated.", 409)
            m["active"] = d["active"]
        if d.get("password"):
            problem = password_problem(d["password"], email=m["email"], name=m.get("name", ""))
            if problem:
                return json_error(problem, 400)
            m["password_hash"] = generate_password_hash(d["password"])
        m["epoch"] = m.get("epoch", 0) + 1       # permission/role/password changes end that admin's open sessions
        db.log_admin(data, actor_label(), "Updated admin account", m["email"])
        return jsonify({"success": True, "member": _member_public(m)})


@bp.route("/api/admin/profile", methods=["GET", "PUT"])
@admin_required()
def admin_profile():
    a = request.admin
    if request.method == "GET":
        data = db.read()
        m = next((x for x in data["admin_content"].get("admin_members", []) if x["id"] == a["id"]), {})
        return jsonify({"name": a["name"], "email": a["email"], "role": a["role"], "role_label": P.ROLES[a["role"]], "permissions": a["permissions"],
                        "created_at": m.get("created_at"), "last_login_at": m.get("last_login_at"), "can_change_password": a["id"] != "env"})
    d = body_json() or {}
    with db.transaction() as data:
        m = next((x for x in data["admin_content"].get("admin_members", []) if x["id"] == a["id"]), None)
        if not m:
            return json_error("The bootstrap account is managed through environment variables.", 409)
        if d.get("name") is not None:
            name = clean_text(d.get("name"), 80, allow_empty=False)
            if not name:
                return json_error("Enter a display name.", 400)
            m["name"] = name
        if d.get("new_password"):
            if not check_password_hash(m["password_hash"], d.get("current_password") or ""):
                return json_error("Current password is incorrect.", 403)
            problem = password_problem(d["new_password"], email=m["email"], name=m.get("name", ""))
            if problem:
                return json_error(problem, 400)
            m["password_hash"] = generate_password_hash(d["new_password"])
            m["epoch"] = m.get("epoch", 0) + 1
            session["admin_epoch"] = m["epoch"]
        db.log_admin(data, actor_label(), "Updated own admin profile")
    return jsonify({"success": True})


# ===================================================================== levels
def _level_payload(d, existing=None):
    """Validate a level form. Returns (fields, error)."""
    out = {}
    name = clean_text(d.get("name"), 80, allow_empty=False)
    desc = clean_text(d.get("description", ""), 500)
    if not name:
        return None, "Enter a level name (up to 80 characters)."
    if desc is None:
        return None, "Description must be 500 characters or fewer."
    if d.get("difficulty") not in L.DIFFICULTIES:
        return None, "Choose a difficulty."
    try:
        qc, tl, pp = int(d.get("question_count")), int(d.get("time_limit_minutes")), int(d.get("passing_percent", 40))
    except (TypeError, ValueError):
        return None, "Question count, time limit and pass mark must be whole numbers."
    if not (1 <= qc <= 200 and 1 <= tl <= 300 and 1 <= pp <= 100):
        return None, "Question count must be 1–200, time limit 1–300 minutes and pass mark 1–100%."
    out.update(name=name, description=desc, difficulty=d["difficulty"], question_count=qc, time_limit_minutes=tl,
               passing_percent=pp, available=bool(d.get("available", True)))
    return out, None


def _level_row(data, lv, sizes):
    assigned, others = sizes
    return {**L.public_level(lv), "assigned_questions": assigned, "pool_capacity": assigned + others,
            "ready": assigned + others >= lv["question_count"], "standard_rule": L.default_rules(lv["number"]),
            "matches_standard_rule": {"question_count": lv["question_count"], "time_limit_minutes": lv["time_limit_minutes"]} == L.default_rules(lv["number"]),
            "updated_at": lv.get("updated_at"), "created_at": lv.get("created_at")}


@bp.route("/api/admin/levels")
@admin_required("levels.manage")
def admin_levels():
    data = db.read()
    q = (request.args.get("q") or "").strip().lower()
    status, diff = request.args.get("status", ""), request.args.get("difficulty", "")
    rows = []
    for lv in data["levels"]:
        if status and lv["status"] != status:
            continue
        if diff and lv["difficulty"] != diff:
            continue
        if q and q not in ("%s %s %s" % (lv["number"], lv["name"], lv.get("description", ""))).lower() and q != str(lv["number"]):
            continue
        assigned, others = engine.level_pool_stats(data, lv)
        rows.append(_level_row(data, lv, (len(assigned), len(others))))
    key = request.args.get("sort", "number")
    if key not in ("number", "name", "status", "difficulty", "question_count", "time_limit_minutes", "updated_at"):
        key = "number"
    rows.sort(key=lambda r: (r[key] if isinstance(r[key], int) else str(r[key] or "").lower()), reverse=request.args.get("dir", "asc") == "desc")
    page, meta = _paginate(rows, request.args, 15)
    counts = {s: sum(1 for l in data["levels"] if l["status"] == s) for s in L.LEVEL_STATUSES}
    return jsonify({"levels": page, "counts": counts, **meta})


@bp.route("/api/admin/levels", methods=["POST"])
@admin_required("levels.manage")
def admin_level_create():
    d = body_json() or {}
    try:
        number = int(d.get("number"))
    except (TypeError, ValueError):
        return json_error("Enter a level number.", 400)
    if not 1 <= number <= L.MAX_LEVEL_NUMBER:
        return json_error("Level number must be between 1 and %d." % L.MAX_LEVEL_NUMBER, 400)
    rules = L.default_rules(number)
    d = {"name": L.default_name(number), "description": L.default_description(number), "difficulty": L.default_difficulty(number),
         "passing_percent": 40, **rules, **{k: v for k, v in d.items() if v not in (None, "")}}
    fields, err = _level_payload(d)
    if err:
        return json_error(err, 400)
    with db.transaction() as data:
        if any(lv["number"] == number for lv in data["levels"]):
            return json_error("Level %d already exists." % number, 409)
        lv = {"number": number, **fields, "status": "draft", "created_at": iso(), "updated_at": iso(), "created_by": request.admin["email"], "rules_version": 2}
        data["levels"].append(lv)
        data["levels"].sort(key=lambda x: x["number"])
        db.log_admin(data, actor_label(), "Created level (draft)", "Level %d" % number)
        a, o = engine.level_pool_stats(data, lv)
        return jsonify({"success": True, "level": _level_row(data, lv, (len(a), len(o)))}), 201


@bp.route("/api/admin/levels/<int:number>", methods=["PUT"])
@admin_required("levels.manage")
def admin_level_update(number):
    d = body_json() or {}
    if d.get("reset_to_standard"):
        d = {**d, **L.default_rules(number)}
    with db.transaction() as data:
        lv = next((x for x in data["levels"] if x["number"] == number), None)
        if not lv:
            return json_error("Level not found.", 404)
        merged = {**{k: lv.get(k) for k in ("name", "description", "difficulty", "question_count", "time_limit_minutes", "passing_percent", "available")}, **d}
        fields, err = _level_payload(merged)
        if err:
            return json_error(err, 400)
        if lv["status"] == "published":
            a, o = engine.level_pool_stats(data, {**lv, **fields})
            if len(a) + len(o) < fields["question_count"]:
                return json_error("Only %d usable questions are available for this level, fewer than the %d requested." % (len(a) + len(o), fields["question_count"]), 409)
        lv.update(fields)
        lv["updated_at"] = iso()
        db.log_admin(data, actor_label(), "Edited level", "Level %d" % number)
        a, o = engine.level_pool_stats(data, lv)
        return jsonify({"success": True, "level": _level_row(data, lv, (len(a), len(o)))})


@bp.route("/api/admin/levels/<int:number>/status", methods=["POST"])
@admin_required("levels.manage")
def admin_level_status(number):
    status = (body_json() or {}).get("status")
    if status not in L.LEVEL_STATUSES:
        return json_error("Status must be draft, published or unpublished.", 400)
    with db.transaction() as data:
        lv = next((x for x in data["levels"] if x["number"] == number), None)
        if not lv:
            return json_error("Level not found.", 404)
        if status == "published":
            a, o = engine.level_pool_stats(data, lv)
            if len(a) + len(o) < lv["question_count"]:
                return json_error("Level %d cannot be published: it needs %d questions but only %d usable questions are available." % (number, lv["question_count"], len(a) + len(o)), 409)
        lv["status"], lv["updated_at"] = status, iso()
        db.log_admin(data, actor_label(), "Level status -> %s" % status, "Level %d" % number)
    return jsonify({"success": True, "status": status})


# ============================================================== question bank
def _question_payload(d):
    qtext = clean_text(d.get("qtext"), 2000, allow_empty=False)
    code = clean_text(d.get("code") or "", 4000)
    category, topic = clean_text(d.get("category"), 60, allow_empty=False), clean_text(d.get("topic", ""), 80)
    expl = clean_text(d.get("explanation", ""), 2000)
    opts = d.get("opts")
    if not qtext:
        return None, "Enter the question text (up to 2000 characters)."
    if not category or topic is None or expl is None or code is None:
        return None, "Check the category, topic, code and explanation fields."
    if d.get("difficulty") not in ("Easy", "Medium", "Hard"):
        return None, "Choose Easy, Medium or Hard."
    if not isinstance(opts, list) or not 2 <= len(opts) <= 6 or not all(isinstance(o, str) and 0 < len(o.strip()) <= 300 for o in opts):
        return None, "Provide between 2 and 6 answer options (each up to 300 characters)."
    opts = [o.strip() for o in opts]
    if len({o.lower() for o in opts}) != len(opts):
        return None, "Answer options must be different from each other."
    ci = d.get("correct_index")
    if not isinstance(ci, int) or isinstance(ci, bool) or not 0 <= ci < len(opts):
        return None, "Select which option is correct."
    level = d.get("level")
    if level in ("", None):
        level = None
    else:
        try:
            level = int(level)
        except (TypeError, ValueError):
            return None, "Level must be a number or empty."
        if not 1 <= level <= L.MAX_LEVEL_NUMBER:
            return None, "Level must be between 1 and %d." % L.MAX_LEVEL_NUMBER
    return {"qtext": qtext, "code": code or None, "category": category, "topic": topic, "difficulty": d["difficulty"], "opts": opts,
            "correct_index": ci, "explanation": expl, "level": level}, None


@bp.route("/api/admin/questions")
@admin_required("questions.manage")
def admin_questions():
    data = db.read()
    a = request.args
    q = (a.get("q") or "").strip().lower()
    rows = []
    for x in data["question_bank"]:
        if a.get("category") and x.get("category") != a["category"]:
            continue
        if a.get("difficulty") and x.get("difficulty") != a["difficulty"]:
            continue
        if a.get("level") and str(x.get("level") or "") != a["level"]:
            continue
        if a.get("source") and x.get("source") != a["source"]:
            continue
        if a.get("status") == "active" and not x.get("active"):
            continue
        if a.get("status") == "inactive" and x.get("active"):
            continue
        if a.get("status") == "review" and not x.get("needs_review"):
            continue
        if q and q not in ("%s %s %s" % (x.get("qtext", ""), x.get("topic", ""), x.get("category", ""))).lower():
            continue
        rows.append(x)
    key = a.get("sort", "id")
    rows.sort(key=lambda r: (r.get(key) is None, r.get(key) if isinstance(r.get(key), int) else str(r.get(key) or "").lower()) if key in ("id", "level", "category", "difficulty", "topic") else r["id"],
              reverse=a.get("dir", "asc") == "desc")
    page, meta = _paginate(rows, a, 15)
    summary = {"total": len(data["question_bank"]), "active": sum(1 for x in data["question_bank"] if x.get("active")),
               "needs_review": sum(1 for x in data["question_bank"] if x.get("needs_review"))}
    return jsonify({"questions": page, "summary": summary, **meta})


@bp.route("/api/admin/questions", methods=["POST"])
@admin_required("questions.manage")
def admin_question_create():
    fields, err = _question_payload(body_json() or {})
    if err:
        return json_error(err, 400)
    with db.transaction() as data:
        q = {"id": db.next_counter(data, "question_bank"), "seed_key": None, **fields, "source": "admin", "active": True, "needs_review": False,
             "created_at": iso(), "updated_at": iso()}
        data["question_bank"].append(q)
        db.log_admin(data, actor_label(), "Created question", "#%d" % q["id"])
    return jsonify({"success": True, "question": q}), 201


@bp.route("/api/admin/questions/<int:qid>", methods=["PUT"])
@admin_required("questions.manage")
def admin_question_update(qid):
    d = body_json() or {}
    with db.transaction() as data:
        q = next((x for x in data["question_bank"] if x["id"] == qid), None)
        if not q:
            return json_error("Question not found.", 404)
        if set(d) == {"active"}:
            if d["active"] and not engine.question_usable({**q, "active": True}):
                return json_error("This question has no valid answer options yet. Edit it and choose the correct option first.", 409)
            q["active"] = bool(d["active"])
        else:
            merged = {k: q.get(k) for k in ("qtext", "code", "category", "topic", "difficulty", "opts", "correct_index", "explanation", "level")}
            merged.update(d)
            fields, err = _question_payload(merged)
            if err:
                return json_error(err, 400)
            q.update(fields)
            if q.get("needs_review") and engine.question_usable({**q, "active": True}):
                q["needs_review"], q["active"] = False, True
        q["updated_at"] = iso()
        db.log_admin(data, actor_label(), "Edited question", "#%d" % qid)
        return jsonify({"success": True, "question": q})


IMPORT_COLUMNS = ["Question", "Option A", "Option B", "Option C", "Option D", "Correct", "Category", "Topic", "Difficulty", "Level", "Explanation", "Code"]


def _read_rows(upload):
    name = (upload.filename or "").lower()
    raw = upload.read()
    if len(raw) > 1024 * 1024:
        raise ValueError("The file is larger than 1 MB.")
    if name.endswith(".xlsx"):
        from openpyxl import load_workbook
        ws = load_workbook(io.BytesIO(raw), read_only=True, data_only=True).active
        rows = [["" if c is None else str(c) for c in r] for r in ws.iter_rows(values_only=True)]
    elif name.endswith(".csv"):
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    else:
        raise ValueError("Upload a .csv or .xlsx file.")
    rows = [r for r in rows if any((c or "").strip() for c in r)]
    if len(rows) < 2:
        raise ValueError("The file has no question rows.")
    if len(rows) > 2001:
        raise ValueError("A single import can contain at most 2000 questions.")
    return rows


@bp.route("/api/admin/questions/import", methods=["POST"])
@admin_required("questions.manage")
def admin_question_import():
    upload = request.files.get("file")
    if not upload:
        return json_error("Choose a CSV or XLSX file.", 400)
    try:
        rows = _read_rows(upload)
    except (ValueError, UnicodeDecodeError, KeyError, OSError) as e:
        return json_error(str(e) if isinstance(e, ValueError) else "The file could not be read.", 400)
    except Exception:  # noqa: BLE001 - corrupt xlsx etc.
        return json_error("The file could not be read. Use the template format.", 400)
    header = [h.strip().lower() for h in rows[0]]
    idx = {c: header.index(c.lower()) for c in IMPORT_COLUMNS if c.lower() in header}
    missing = [c for c in ("Question", "Option A", "Option B", "Correct", "Category", "Difficulty") if c not in idx]
    if missing:
        return json_error("Missing column(s): %s. Download the template for the exact headings." % ", ".join(missing), 400)
    dry = request.form.get("dry_run") == "1"
    skip_invalid = request.form.get("skip_invalid") == "1"
    parsed, errors = [], []
    with db.transaction() as data:
        seen = {(re.sub(r"\s+", " ", (x.get("qtext") or "").strip().lower()), tuple(o.lower() for o in x.get("opts", []))) for x in data["question_bank"]}
        for n, row in enumerate(rows[1:], start=2):
            cell = lambda c: (row[idx[c]].strip() if c in idx and idx[c] < len(row) and row[idx[c]] is not None else "")
            opts = [cell(c) for c in ("Option A", "Option B", "Option C", "Option D") if cell(c)]
            correct = cell("Correct").upper()
            ci = "ABCDEF".find(correct[:1]) if correct and not correct.isdigit() else (int(correct) - 1 if correct.isdigit() else -1)
            payload = {"qtext": cell("Question"), "opts": opts, "correct_index": ci if ci >= 0 else None, "category": cell("Category"),
                       "topic": cell("Topic"), "difficulty": cell("Difficulty").capitalize(), "level": cell("Level") or None,
                       "explanation": cell("Explanation"), "code": cell("Code")}
            fields, err = _question_payload(payload)
            if err:
                errors.append({"row": n, "error": err})
                continue
            sig = (re.sub(r"\s+", " ", fields["qtext"].lower()), tuple(o.lower() for o in fields["opts"]))
            if sig in seen:
                errors.append({"row": n, "error": "Duplicate of an existing question (skipped)."})
                continue
            seen.add(sig)
            parsed.append(fields)
        if errors and not skip_invalid:
            return jsonify({"imported": 0, "valid": len(parsed), "errors": errors, "dry_run": dry,
                            "message": "Nothing was imported. Fix the listed rows, or tick “skip invalid rows”."}), (200 if dry else 422)
        if dry:
            return jsonify({"imported": 0, "valid": len(parsed), "errors": errors, "dry_run": True, "message": "%d question(s) are valid." % len(parsed)})
        for fields in parsed:
            data["question_bank"].append({"id": db.next_counter(data, "question_bank"), "seed_key": None, **fields, "source": "import", "active": True,
                                          "needs_review": False, "created_at": iso(), "updated_at": iso()})
        db.log_admin(data, actor_label(), "Imported questions", "%d added, %d skipped" % (len(parsed), len(errors)))
    return jsonify({"imported": len(parsed), "valid": len(parsed), "errors": errors, "dry_run": False, "message": "%d question(s) imported." % len(parsed)})


@bp.route("/api/admin/questions/template.csv")
@admin_required("questions.manage")
def admin_question_template():
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(IMPORT_COLUMNS)
    w.writerow(["What is 15% of 200?", "20", "25", "30", "35", "C", "Aptitude", "Percentages", "Easy", "", "15% of 200 = 0.15 × 200 = 30.", ""])
    w.writerow(["What does this print?", "2", "3", "4", "Error", "B", "Programming", "Python", "Easy", "3", "len() returns the number of items.", "print(len([1, 2, 3]))"])
    return send_file(io.BytesIO(buf.getvalue().encode("utf-8-sig")), mimetype="text/csv", as_attachment=True, download_name="question_import_template.csv")


@bp.route("/api/admin/questions/demo-pdf")
@admin_required("questions.manage")
def admin_question_demo_pdf():
    path = os.path.join(config.BASE_DIR, "static", "downloads", "Question_Bank_Demo.pdf")
    if not os.path.exists(path):
        return json_error("The demo PDF has not been generated. Run: python tools/build_demo_pdf.py", 404)
    return send_file(path, mimetype="application/pdf", as_attachment=True, download_name="Question_Me_Question_Bank_Demo.pdf")


# =============================================================== mock tests
def _mock_payload(d, data):
    name = clean_text(d.get("name"), 120, allow_empty=False)
    desc = clean_text(d.get("description", ""), 1000)
    if not name or desc is None:
        return None, "Enter a test name (up to 120 characters) and a description up to 1000 characters."
    if d.get("difficulty") not in L.DIFFICULTIES:
        return None, "Choose a difficulty."
    try:
        qc, dur = int(d.get("question_count")), int(d.get("duration_minutes"))
        marks, neg, pp = float(d.get("marks_per_question", 1)), float(d.get("negative_marks", 0)), int(d.get("passing_percent", 40))
    except (TypeError, ValueError):
        return None, "Question count, duration, marks and pass mark must be numbers."
    if not (1 <= qc <= 200 and 1 <= dur <= 300 and 0.25 <= marks <= 10 and 0 <= neg <= marks and 1 <= pp <= 100):
        return None, "Question count 1–200, duration 1–300 min, marks 0.25–10, negative marks 0 up to the marks per question, pass mark 1–100%."
    listy = lambda v: [clean_text(x, 120) for x in v] if isinstance(v, list) and all(isinstance(x, str) for x in v) else None
    cats, courses, scats = listy(d.get("question_categories", [])), listy(d.get("courses", [])), listy(d.get("student_categories", []))
    if cats is None or courses is None or scats is None or None in cats + courses + scats:
        return None, "Categories and audiences must be lists of text."

    def when(v):
        if not v:
            return None, True
        dt = parse_iso(v if "T" in v else v + "T00:00:00")
        return (iso(dt), True) if dt else (None, False)
    start, ok1 = when(d.get("available_from"))
    end, ok2 = when(d.get("available_until"))
    if not (ok1 and ok2):
        return None, "Availability dates are not valid."
    if start and end and parse_iso(end) <= parse_iso(start):
        return None, "The availability end must be after the start."
    return {"name": name, "description": desc, "difficulty": d["difficulty"], "question_count": qc, "duration_minutes": dur,
            "marks_per_question": marks, "negative_marks": neg, "passing_percent": pp, "question_categories": cats, "courses": courses,
            "student_categories": scats, "available_from": start, "available_until": end}, None


def _mock_row(data, m):
    pool = len(engine.mock_pool(data, m))
    return {**m, "pool_size": pool, "ready": pool >= m["question_count"], "total_marks": m["question_count"] * m["marks_per_question"],
            "attempts": sum(1 for a in data["attempts"] if a["kind"] == "mock" and a["ref"] == m["id"] and a["status"] == "submitted")}


@bp.route("/api/admin/mock-tests")
@admin_required("tests.manage")
def admin_mocks():
    data = db.read()
    q, status = (request.args.get("q") or "").strip().lower(), request.args.get("status", "")
    rows = [_mock_row(data, m) for m in data["mock_tests"] if (not status or m["status"] == status) and (not q or q in m["name"].lower())]
    rows.sort(key=lambda r: r.get("updated_at") or "", reverse=True)
    page, meta = _paginate(rows, request.args, 15)
    return jsonify({"tests": page, **meta})


@bp.route("/api/admin/mock-tests", methods=["POST"])
@admin_required("tests.manage")
def admin_mock_create():
    with db.transaction() as data:
        fields, err = _mock_payload(body_json() or {}, data)
        if err:
            return json_error(err, 400)
        m = {"id": db.next_counter(data, "mock_tests"), **fields, "status": "draft", "revision": 1, "created_by": request.admin["email"],
             "created_at": iso(), "updated_at": iso()}
        data["mock_tests"].append(m)
        db.log_admin(data, actor_label(), "Created mock test (draft)", m["name"])
        return jsonify({"success": True, "test": _mock_row(data, m)}), 201


@bp.route("/api/admin/mock-tests/<int:mid>", methods=["PUT"])
@admin_required("tests.manage")
def admin_mock_update(mid):
    d = body_json() or {}
    with db.transaction() as data:
        m = next((x for x in data["mock_tests"] if x["id"] == mid), None)
        if not m:
            return json_error("Mock test not found.", 404)
        merged = {k: m.get(k) for k in ("name", "description", "difficulty", "question_count", "duration_minutes", "marks_per_question", "negative_marks",
                                          "passing_percent", "question_categories", "courses", "student_categories", "available_from", "available_until")}
        merged.update(d)
        fields, err = _mock_payload(merged, data)
        if err:
            return json_error(err, 400)
        previous = dict(m)
        candidate = {**m, **fields}
        if m["status"] == "published" and len(engine.mock_pool(data, candidate)) < fields["question_count"]:
            return json_error("Only %d usable questions match this test's filters, fewer than the %d requested." % (len(engine.mock_pool(data, candidate)), fields["question_count"]), 409)
        m.update(fields)
        m["updated_at"], m["revision"] = iso(), m.get("revision", 1) + 1
        n = notify.notify_mock_published(data, m, previous, actor=request.admin["email"]) if m["status"] == "published" else None
        db.log_admin(data, actor_label(), "Edited mock test", m["name"])
        return jsonify({"success": True, "test": _mock_row(data, m), "notified": len(n["recipients"]) if n else 0, "notification_id": n["id"] if n else None})


@bp.route("/api/admin/mock-tests/<int:mid>/status", methods=["POST"])
@admin_required("tests.manage")
def admin_mock_status(mid):
    status = (body_json() or {}).get("status")
    if status not in L.LEVEL_STATUSES:
        return json_error("Status must be draft, published or unpublished.", 400)
    with db.transaction() as data:
        m = next((x for x in data["mock_tests"] if x["id"] == mid), None)
        if not m:
            return json_error("Mock test not found.", 404)
        previous = dict(m)
        if status == "published" and len(engine.mock_pool(data, m)) < m["question_count"]:
            return json_error("Cannot publish: only %d usable questions match this test's filters, but %d are required." % (len(engine.mock_pool(data, m)), m["question_count"]), 409)
        m["status"], m["updated_at"] = status, iso()
        n = notify.notify_mock_published(data, m, previous, actor=request.admin["email"]) if status == "published" else None
        db.log_admin(data, actor_label(), "Mock test status -> %s" % status, m["name"])
        return jsonify({"success": True, "status": status, "notified": len(n["recipients"]) if n else 0})


# ============================================================== notifications
@bp.route("/api/admin/notifications")
@admin_required("notifications.manage")
def admin_notifications():
    data = db.read()
    rows = [notify.admin_row(data, n) for n in sorted(data["notifications"], key=lambda x: x.get("created_at", ""), reverse=True)]
    page, meta = _paginate(rows, request.args, 15)
    return jsonify({"notifications": page, **meta})


@bp.route("/api/admin/notifications", methods=["POST"])
@admin_required("notifications.manage")
def admin_notification_create():
    d = body_json() or {}
    title, body = clean_text(d.get("title"), 160, allow_empty=False), clean_text(d.get("body", ""), 2000)
    if not title or body is None:
        return json_error("Enter a title (up to 160 characters) and a message up to 2000 characters.", 400)
    courses = [c for c in d.get("courses", []) if isinstance(c, str)] if isinstance(d.get("courses", []), list) else []
    cats = [c for c in d.get("student_categories", []) if isinstance(c, str)] if isinstance(d.get("student_categories", []), list) else []
    with db.transaction() as data:
        if courses or cats:
            rec = notify.recipients_for(data, courses=courses, student_categories=cats)
            audience = {"type": "targeted", "courses": courses, "student_categories": cats}
        else:
            rec, audience = [], {"type": "all"}
        n, _ = notify.create(data, kind="announcement", title=title, body=body, audience=audience, recipients=rec, created_by=request.admin["email"])
        db.log_admin(data, actor_label(), "Sent notification", title)
        return jsonify({"success": True, "notification": notify.admin_row(data, n)}), 201


@bp.route("/api/admin/notifications/<int:nid>", methods=["DELETE"])
@admin_required("notifications.manage")
def admin_notification_withdraw(nid):
    """Withdraw (hide) a notification from learners. The record and its read history are kept."""
    with db.transaction() as data:
        n = next((x for x in data["notifications"] if x["id"] == nid), None)
        if not n:
            return json_error("Notification not found.", 404)
        n["status"] = "withdrawn"
        db.log_admin(data, actor_label(), "Withdrew notification", n["title"])
    return jsonify({"success": True})


# ================================================================ feedback
@bp.route("/api/admin/feedback")
@admin_required("feedback.view")
def admin_feedback():
    data = db.read()
    f = reports.Filters(request.args)
    headers, rows = reports.build_report(data, "feedback", f)
    keys = ["user_id", "name", "email", "course", "institute", "rating", "ease", "question_quality", "time_limit",
            "recommend", "features", "liked", "problems", "suggestions", "comments", "submitted_at"]
    items = [dict(zip(keys, r)) for r in rows]
    page, meta = _paginate(items, request.args, 15)
    ratings = [i["rating"] for i in items if i["rating"]]
    return jsonify({"feedback": page, "average": reports._avg(ratings), "count": len(items), **meta})


# ================================================================ reports
def _check_report(kind):
    return kind if kind in reports.REPORTS else None


@bp.route("/api/admin/reports/<kind>")
@admin_required("reports.view")
def admin_report_preview(kind):
    if not _check_report(kind):
        return json_error("Unknown report.", 404)
    headers, rows = reports.build_report(db.read(), kind, reports.Filters(request.args))
    page, meta = _paginate(rows, request.args, 25)
    return jsonify({"title": reports.REPORTS[kind], "headers": headers, "rows": page, **meta})


@bp.route("/api/admin/reports/<kind>/export.xlsx")
@admin_required("reports.view")
def admin_report_export(kind):
    if not _check_report(kind):
        return json_error("Unknown report.", 404)
    headers, rows = reports.build_report(db.read(), kind, reports.Filters(request.args))
    blob = reports.to_xlsx(reports.REPORTS[kind], headers, rows, reports.REPORTS[kind])
    with db.transaction() as data:
        db.log_admin(data, actor_label(), "Exported report", "%s (%d rows)" % (kind, len(rows)))
    return send_file(io.BytesIO(blob), mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", as_attachment=True,
                     download_name="question-me-%s-%s.xlsx" % (kind.replace("_", "-"), date.today().isoformat()))


@bp.route("/api/admin/export/<kind>.xlsx")
@admin_required()
def admin_quick_export(kind):
    """Shortcut exports used by the Member Management and Feedback tabs."""
    mapping = {"members": ("learners", "users.view"), "feedback": ("feedback", "feedback.view")}
    if kind not in mapping or mapping[kind][1] not in request.admin["permissions"]:
        return json_error("You do not have permission to do this.", 403)
    headers, rows = reports.build_report(db.read(), mapping[kind][0], reports.Filters(request.args))
    blob = reports.to_xlsx(reports.REPORTS[mapping[kind][0]], headers, rows)
    return send_file(io.BytesIO(blob), mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", as_attachment=True,
                     download_name="question-me-%s-%s.xlsx" % (kind, date.today().isoformat()))


@bp.route("/api/admin/analytics")
@admin_required("analytics.view")
def admin_analytics():
    if engine.has_expired(db.read()):
        with db.transaction() as data:
            engine.finalize_expired(data)
    return jsonify(reports.analytics(db.read(), reports.Filters(request.args)))


@bp.route("/api/admin/logs")
@admin_required("logs.view")
def admin_logs():
    logs = db.read()["admin_content"].get("activity_logs", [])
    page, meta = _paginate(logs, request.args, 25)
    return jsonify({"logs": page, **meta})
