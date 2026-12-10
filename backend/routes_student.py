"""Signed-in student pages and APIs: dashboard, level trail, tests, progress, notifications, feedback."""
from flask import Blueprint, abort, jsonify, redirect, render_template, request, url_for

from . import db, engine, notify
from .engine import EngineError
from .levels import TIER_BLURBS, tier_index
from .routes_public import safe_next
from .security import clean_text, iso
from .web import body_json, current_user, json_error, login_required

bp = Blueprint("student", __name__)

REASONS = ["To improve my logical thinking", "To improve my programming skills", "To prepare for placement interviews",
           "To prepare for aptitude exams", "To improve problem-solving skills", "To learn new programming languages",
           "To prepare for competitive exams", "Other"]


# -------------------------------------------------------------------- pages
@bp.route("/reasons")
@login_required
def reasons():
    return render_template("reasons.html")


@bp.route("/feedback")
@login_required
def feedback():
    """Student feedback form. ?from=<path> is the page the student came from; Back/Skip/after-submit return there."""
    back = safe_next(request.args.get("from"), "")
    if back.startswith("/feedback"):
        back = ""
    return render_template("feedback.html", back_url=back, already=db.has_user_feedback(request.user["id"]))


@bp.route("/dashboard")
@login_required
def dashboard():
    return render_template("dashboard.html")


@bp.route("/trail")
@login_required
def trail():
    return render_template("trail.html")


@bp.route("/mock-tests")
@login_required
def mock_tests_page():
    return render_template("mock_tests.html")


@bp.route("/test")
@login_required
def test():
    level, mock = request.args.get("level"), request.args.get("mock")
    try:
        if mock is not None:
            return render_template("test.html", kind="mock", ref=int(mock))
        return render_template("test.html", kind="level", ref=int(level or 1))
    except ValueError:
        abort(404)


@bp.route("/result")
@login_required
def result():
    return render_template("result.html")


@bp.route("/calendar")
@login_required
def calendar():
    return render_template("calendar.html")


@bp.route("/progress")
@login_required
def progress():
    return render_template("progress.html")


# ---------------------------------------------------------------- level trail
@bp.route("/api/trail")
@login_required
def api_trail():
    user = request.user
    if engine.has_expired(db.read(), user["id"]):
        with db.transaction() as data:
            engine.finalize_expired(data, user["id"])
    data = db.read()
    states = engine.level_state_map(data, user["id"])
    prog = db.get_user_progress(user["id"])
    running = {a["ref"]: a["id"] for a in data["attempts"] if a["user_id"] == user["id"] and a["status"] == "in_progress" and a["kind"] == "level"}
    out = []
    for lv in engine.published_levels(data):
        info = prog["levels"].get(str(lv["number"]), {})
        out.append({"number": lv["number"], "name": lv["name"], "description": lv["description"], "difficulty": lv["difficulty"],
                    "question_count": lv["question_count"], "time_limit_minutes": lv["time_limit_minutes"],
                    "passing_percent": lv.get("passing_percent", 40), "state": states.get(lv["number"], "locked"),
                    "best_percent": info.get("bestPercent"), "attempts": info.get("attempts", 0),
                    "in_progress_attempt": running.get(lv["number"]), "tier": tier_index(lv["number"]) + 1,
                    "tier_blurb": TIER_BLURBS[tier_index(lv["number"])]})
    return jsonify({"levels": out, "total": len(out), "passed": sum(1 for x in out if x["state"] == "passed")})


@bp.route("/api/mock-tests")
@login_required
def api_mock_tests():
    user = request.user
    data = db.read()
    mine = {}
    for a in data["attempts"]:
        if a["user_id"] == user["id"] and a["kind"] == "mock":
            entry = mine.setdefault(a["ref"], {"attempts": 0, "best": None, "running": None})
            if a["status"] == "submitted":
                entry["attempts"] += 1
                pct = a["result"]["percent"]
                entry["best"] = pct if entry["best"] is None else max(entry["best"], pct)
            elif a["status"] == "in_progress":
                entry["running"] = a["id"]
    out = []
    for m in data["mock_tests"]:
        if not engine.mock_visible_to(m, user):
            continue
        s = mine.get(m["id"], {"attempts": 0, "best": None, "running": None})
        out.append({"id": m["id"], "name": m["name"], "description": m["description"], "difficulty": m["difficulty"],
                    "question_count": m["question_count"], "duration_minutes": m["duration_minutes"],
                    "marks_per_question": m["marks_per_question"], "negative_marks": m["negative_marks"],
                    "total_marks": m["question_count"] * m["marks_per_question"], "passing_percent": m["passing_percent"],
                    "available_until": m.get("available_until"), "updated_at": m.get("updated_at"),
                    "attempts": s["attempts"], "best_percent": s["best"], "in_progress_attempt": s["running"],
                    "ready": len(engine.mock_pool(data, m)) >= m["question_count"]})
    return jsonify({"tests": out})


# ------------------------------------------------------------------- attempts
def _engine_error(e):
    return json_error(e.message, e.status, code=e.code)


@bp.route("/api/attempts", methods=["POST"])
@login_required
def api_start_attempt():
    payload = body_json() or {}
    kind, ref = payload.get("kind"), payload.get("ref")
    if not isinstance(ref, int) or isinstance(ref, bool):
        return json_error("Choose a level or test to start.", 400)
    try:
        with db.transaction() as data:
            attempt, resumed = engine.start_attempt(data, request.user, kind, ref)
            body = engine.public_attempt(data, attempt)
    except EngineError as e:
        return _engine_error(e)
    body["resumed"] = resumed
    return jsonify(body), (200 if resumed else 201)


@bp.route("/api/attempts/<int:attempt_id>")
@login_required
def api_get_attempt(attempt_id):
    try:
        if engine.has_expired(db.read(), request.user["id"]):
            with db.transaction() as data:
                engine.finalize_expired(data, request.user["id"])
        data = db.read()
        attempt = engine.get_attempt(data, request.user["id"], attempt_id)
        if attempt["status"] != "in_progress":
            return jsonify({"status": attempt["status"], "redirect": "/result?attempt=%d" % attempt_id})
        return jsonify(engine.public_attempt(data, attempt))
    except EngineError as e:
        return _engine_error(e)


@bp.route("/api/attempts/<int:attempt_id>/answer", methods=["PUT"])
@login_required
def api_answer(attempt_id):
    p = body_json() or {}
    outcome = None
    try:
        with db.transaction() as data:
            if "index" in p and "choice" in p:
                outcome = engine.save_answer(data, request.user["id"], attempt_id, p.get("index"), p.get("choice"), p.get("current_index"))
            else:
                engine.save_position(data, request.user["id"], attempt_id, p.get("current_index"))
    except EngineError as e:
        return json_error(e.message, e.status, code=e.code, redirect="/result?attempt=%d" % attempt_id if e.code == "closed" else None)
    if outcome == "expired":      # the auto-submission above has been committed
        return json_error("Time is up. Your test was submitted automatically.", 410, code="expired", redirect="/result?attempt=%d" % attempt_id)
    return jsonify({"saved": True})


@bp.route("/api/attempts/<int:attempt_id>/submit", methods=["POST"])
@login_required
def api_submit(attempt_id):
    try:
        with db.transaction() as data:
            engine.submit_attempt(data, request.user["id"], attempt_id)
    except EngineError as e:
        return _engine_error(e)
    return jsonify({"submitted": True, "redirect": "/result?attempt=%d" % attempt_id})


@bp.route("/api/attempts/<int:attempt_id>/result")
@login_required
def api_result(attempt_id):
    try:
        data = db.read()
        attempt = engine.get_attempt(data, request.user["id"], attempt_id)
        payload = engine.result_payload(attempt)
    except EngineError as e:
        return _engine_error(e)
    payload["next_level"] = None
    if attempt["kind"] == "level":
        nxt = [lv for lv in engine.published_levels(data) if lv["number"] > attempt["level"] and lv.get("available", True)]
        if nxt and payload["result"]["passed"]:
            payload["next_level"] = nxt[0]["number"]
    return jsonify(payload)


@bp.route("/api/attempts/latest-result")
@login_required
def api_latest_result():
    data = db.read()
    mine = [a for a in data["attempts"] if a["user_id"] == request.user["id"] and a["status"] == "submitted"]
    if not mine:
        return json_error("No completed tests yet.", 404)
    return jsonify({"id": max(mine, key=lambda a: a["submitted_at"])["id"]})


# --------------------------------------------------------- progress/history
@bp.route("/api/progress")
@login_required
def api_progress():
    """Read-only. Progress is recorded by the server when a test is submitted."""
    uid_ = request.user["id"]
    data = db.read()
    prog = db.get_user_progress(uid_)
    running = [{"id": a["id"], "kind": a["kind"], "ref": a["ref"], "title": a["title"], "deadline_at": a["deadline_at"]}
               for a in data["attempts"] if a["user_id"] == uid_ and a["status"] == "in_progress"]
    return jsonify({"success": True, "progress": prog, "in_progress": running})


@bp.route("/api/history")
@login_required
def api_history():
    uid_ = request.user["id"]
    data = db.read()
    prog = db.get_user_progress(uid_)
    rows = []
    for a in prog.get("attempts", []):
        rows.append({"kind": "level", "title": "Level %s" % a.get("level"), "level": a.get("level"), "date": a.get("date"),
                     "submitted_at": a.get("submitted_at") or (a.get("date") or ""), "correct": a.get("correct", 0),
                     "incorrect": a.get("incorrect", 0), "unattempted": a.get("unattempted", 0), "percent": a.get("percent", 0),
                     "grade": a.get("grade", ""), "passed": a.get("passed", False), "total": a.get("total") or (a.get("correct", 0) + a.get("incorrect", 0) + a.get("unattempted", 0)),
                     "attempt_id": a.get("attempt_id")})
    for a in data["attempts"]:
        if a["user_id"] == uid_ and a["kind"] == "mock" and a["status"] == "submitted":
            r = a["result"]
            rows.append({"kind": "mock", "title": a["title"], "level": None, "date": a["submitted_at"][:10], "submitted_at": a["submitted_at"],
                         "correct": r["correct"], "incorrect": r["incorrect"], "unattempted": r["unattempted"], "percent": r["percent"],
                         "grade": r["grade"], "passed": r["passed"], "total": r["total"], "attempt_id": a["id"]})
    rows.sort(key=lambda r: r["submitted_at"], reverse=True)
    return jsonify({"history": rows})


# ----------------------------------------------------------------- profile
@bp.route("/api/profile", methods=["GET"])
@login_required
def get_profile():
    user = request.user
    profile = db.get_user_profile(user["id"])
    return jsonify({"success": True, "profile": {
        "name": profile["name"], "bio": profile.get("bio", ""), "email": user["email"], "username": user.get("username", ""),
        "course": user.get("course", ""), "category": user.get("category", ""), "institute": user.get("institute", ""),
        "joined": (user.get("created_at") or "")[:10]}})


@bp.route("/api/profile", methods=["POST"])
@login_required
def update_profile():
    d = body_json()
    if d is None:
        return json_error("Invalid profile data.", 400)
    name, bio = clean_text(d.get("name"), 80, allow_empty=False), clean_text(d.get("bio"), 300)
    if not name:
        return json_error("Please enter a name (up to 80 characters).", 400)
    if bio is None:
        return json_error("Bio must be 300 characters or fewer.", 400)
    db.save_user_profile(request.user["id"], name, bio)
    return jsonify({"success": True, "message": "Profile updated."})


# ----------------------------------------------------------- notifications
@bp.route("/api/notifications")
@login_required
def api_notifications():
    data = db.read()
    return jsonify({"notifications": notify.learner_list(data, request.user), "unread": notify.unread_count(data, request.user)})


@bp.route("/api/notifications/<int:nid>/read", methods=["POST"])
@login_required
def api_notification_read(nid):
    with db.transaction() as data:
        notify.mark_read(data, request.user, nid)
        unread = notify.unread_count(data, request.user)
    return jsonify({"ok": True, "unread": unread})


@bp.route("/api/notifications/read-all", methods=["POST"])
@login_required
def api_notification_read_all():
    with db.transaction() as data:
        changed = notify.mark_read(data, request.user)
    return jsonify({"ok": True, "changed": changed, "unread": 0})


# --------------------------------------------------------- reasons/feedback
@bp.route("/api/feedback-status")
@login_required
def api_feedback_status():
    return jsonify({"submitted": db.has_user_feedback(request.user["id"])})


@bp.route("/api/save-reasons", methods=["POST"])
@login_required
def api_save_reasons():
    d = body_json()
    if d is None:
        return json_error("Invalid request data.", 400)
    reasons, other = d.get("reasons", []), d.get("other_reason", "")
    if not isinstance(other, str) or not isinstance(reasons, list) or not all(isinstance(r, str) for r in reasons):
        return json_error("Invalid reasons.", 400)
    other = other.strip()
    if not reasons or len(reasons) != len(set(reasons)) or any(r not in REASONS for r in reasons):
        return json_error("Please select at least one valid reason.", 400)
    if "Other" in reasons and not other:
        return json_error("Please enter your other reason.", 400)
    if len(other) > 500:
        return json_error("Other reason is too long.", 400)
    db.save_user_reasons(request.user["id"], reasons, other if "Other" in reasons else "")
    return jsonify({"message": "Your reasons have been saved!", "redirect": "/dashboard"})


FEEDBACK_SCALES = ("ease", "question_quality")                         # optional 1-5 ratings
FEEDBACK_CHOICES = {"time_limit": ("too_short", "about_right", "too_long")}
FEEDBACK_FEATURES = ("Level Trail", "Mock Tests", "Progress", "Notifications", "Calendar")


def _feedback_extra(d):
    """Validate the optional structured answers. Returns (dict, error)."""
    out = {}
    for k in FEEDBACK_SCALES:
        v = d.get(k)
        if v in (None, ""):
            continue
        if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 5:
            return None, "Ratings must be from 1 to 5."
        out[k] = v
    v = d.get("recommend")
    if v not in (None, ""):
        if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 10:
            return None, "Recommendation score must be from 0 to 10."
        out["recommend"] = v
    for k, allowed in FEEDBACK_CHOICES.items():
        v = d.get(k)
        if v in (None, ""):
            continue
        if v not in allowed:
            return None, "Invalid choice for %s." % k.replace("_", " ")
        out[k] = v
    feats = d.get("features")
    if feats not in (None, ""):
        if not isinstance(feats, list) or any(f not in FEEDBACK_FEATURES for f in feats):
            return None, "Invalid feature selection."
        out["features"] = list(dict.fromkeys(feats))
    return out, None


@bp.route("/api/save-feedback", methods=["POST"])
@login_required
def api_save_feedback():
    d = body_json()
    if d is None:
        return json_error("Invalid request data.", 400)
    fields = [d.get(k, "") for k in ("liked", "problems", "suggestions", "comments")]
    if not all(isinstance(v, str) for v in fields):
        return json_error("Feedback fields must be text.", 400)
    liked, problems, suggestions, comments = [v.strip() for v in fields]
    rating = d.get("rating")
    back = safe_next(d.get("return_to"), "/dashboard")      # same-site paths only; defaults to the dashboard
    if not isinstance(rating, int) or isinstance(rating, bool) or not 1 <= rating <= 5:
        return json_error("Please select a rating from 1 to 5.", 400)
    if any(len(v) > 1000 for v in (liked, problems, suggestions, comments)):
        return json_error("Please keep each answer under 1000 characters.", 400)
    extra, err = _feedback_extra(d)
    if err:
        return json_error(err, 400)
    result = db.save_user_feedback(request.user["id"], rating, liked, problems, suggestions, comments, extra)
    if result == "already_submitted":
        return jsonify({"message": "You have already submitted feedback.", "redirect": back}), 409
    return jsonify({"message": "Thank you for your feedback!", "redirect": back})
