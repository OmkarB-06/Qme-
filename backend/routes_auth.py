"""Authentication, registration, session and parental-consent APIs."""
from flask import Blueprint, jsonify, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from . import config, consent, db, mailer
from .consent import ConsentError
from .security import (PHONE_RE, USERNAME_RE, age_on, clean_text, client_ip, csrf_token, iso, mask_email,
                       parse_dob, password_problem, rate_blocked, rate_hit, rate_limited, reset_rate_limit, utcnow, valid_email)
from .web import body_json, current_user, json_error, login_required, start_user_session

bp = Blueprint("auth", __name__)
_DUMMY_HASH = generate_password_hash("not-a-real-password-for-timing")


@bp.route("/api/csrf")
def api_csrf():
    return jsonify({"csrf_token": csrf_token()})


# ----------------------------------------------------------------- helpers
def _welcome(name, first):
    return ("Hello, welcome %s!" if first else "Welcome back, %s!") % name


def _user_public(user):
    return {"id": user["id"], "name": user["name"], "username": user.get("username", ""), "email": user["email"]}


def _clean_registration(data, *, admin=False):
    """Validate the shared registration fields. Returns (fields, error)."""
    if not isinstance(data, dict):
        return None, "Invalid request data."
    name = clean_text(data.get("name"), 80, allow_empty=False)
    username = clean_text(data.get("username"), 30)
    email = clean_text(data.get("email"), 254)
    password = data.get("password")
    if not name or len(name) < 2:
        return None, "Please enter the student's full name (2–80 characters)."
    username = (username or "").lower()
    if not USERNAME_RE.match(username):
        return None, "Username must be 3–30 characters: letters, numbers, dots or underscores, starting with a letter or number."
    email = (email or "").lower()
    if not valid_email(email):
        return None, "Please enter a valid e-mail address."
    problem = password_problem(password, email=email, username=username, name=name)
    if problem:
        return None, problem
    dob = parse_dob(data.get("dob"))
    if not dob:
        return None, "Please enter a valid date of birth."
    age = age_on(dob)
    if age < 5:
        return None, "Question Me is for learners aged 5 and above."
    phone = clean_text(data.get("phone", ""), 20)
    if phone is None or (phone and not PHONE_RE.match(phone)):
        return None, "Please enter a valid phone number or leave it empty."
    course = clean_text(data.get("course"), 120, allow_empty=False)
    category = clean_text(data.get("category"), 120, allow_empty=False)
    institute_type = clean_text(data.get("institute_type"), 120, allow_empty=False)
    institute = clean_text(data.get("institute"), 160, allow_empty=False)
    if not (course and category and institute_type and institute):
        return None, "Please choose a course, category, institute subcategory and enter the institute name."
    return {"name": name, "username": username, "email": email, "password": password, "dob": dob, "age": age,
            "phone": phone or "", "course": course, "category": category, "institute_type": institute_type,
            "institute": institute}, None


def issue_and_send(rec_id, purpose="verify", manage_token=None):
    """Create a fresh OTP, store only its hash, and e-mail the guardian. Raises ConsentError."""
    with db.transaction() as data:
        rec = next((r for r in data["parental_consents"] if r["id"] == rec_id), None)
        if not rec:
            raise ConsentError("not_found", "Verification request not found.", 404)
        wait = consent.resend_wait_seconds(rec)
        if wait:
            raise ConsentError("cooldown", "Please wait %d seconds before requesting another code." % wait, 429, wait=wait)
        otp, token = consent.issue_code(rec, purpose)
        user = next(u for u in data["users"] if u["id"] == rec["user_id"])
        snapshot, student = dict(rec), user["name"]
    subject, text = consent.otp_email(snapshot, student, otp, token or manage_token or "", purpose)
    ok, err = mailer.send_mail(snapshot["guardian_email"], subject, text)
    if not ok:
        with db.transaction() as data:
            rec = next(r for r in data["parental_consents"] if r["id"] == rec_id)
            rec["otp_sent_at"], rec["otp_hash"] = None, None
        raise ConsentError("mail_failed", err, 502)
    return snapshot


# -------------------------------------------------------------- registration
@bp.route("/api/signup", methods=["POST"])
def api_signup():
    data = body_json()
    if rate_limited("signup:" + client_ip(), 120, 3600):      # generous: a whole class may share one campus IP
        return json_error("Too many sign-up attempts. Please try again later.", 429)
    fields, err = _clean_registration(data)
    if err:
        return json_error(err, 400)
    if data.get("terms_accepted") is not True:
        return json_error("Please accept the Terms & Conditions and Privacy Notice to create an account.", 400)
    minor = fields["age"] < config.ADULT_AGE
    guardian = None
    if minor:
        g_name = clean_text(data.get("guardian_name"), 80, allow_empty=False)
        g_rel = data.get("guardian_relationship")
        g_email = (clean_text(data.get("guardian_email"), 254) or "").lower()
        if not g_name or len(g_name) < 2:
            return json_error("Please enter the parent or guardian's full name.", 400)
        if g_rel not in consent.RELATIONSHIPS:
            return json_error("Please choose your relationship with the student.", 400)
        if not valid_email(g_email):
            return json_error("Please enter a valid parent or guardian e-mail address.", 400)
        if g_email == fields["email"]:
            return json_error("The parent or guardian e-mail must be different from the student's e-mail.", 400)
        if not mailer.is_configured():
            return json_error("Parental verification e-mail is not available right now, so we cannot register students under 18 yet. Please contact the administrator.", 503)
        guardian = (g_name, g_rel, g_email)
    pw_hash = generate_password_hash(fields["password"])
    try:
        with db.transaction() as store:
            user = db.create_user_in(store, name=fields["name"], username=fields["username"], email=fields["email"],
                                     password_hash=pw_hash, course=fields["course"], category=fields["category"],
                                     institute=fields["institute"], institute_type=fields["institute_type"],
                                     dob=fields["dob"].isoformat(), is_minor=minor, phone=fields["phone"],
                                     status="pending_parental_consent" if minor else "active")
            user["terms_accepted_at"] = iso()
            rec = consent.begin(store, user, *guardian) if minor else None
            if not minor:
                user["login_count"], user["last_login_at"] = 1, iso()
    except db.DuplicateUser as dup:
        return json_error("That %s is already registered." % ("e-mail address" if dup.field == "email" else "username"), 409, field=dup.field)
    if not minor:
        start_user_session(user)
        session["welcome"] = _welcome(user["name"], True)
        return jsonify({"message": _welcome(user["name"], True), "welcome": _welcome(user["name"], True),
                        "user": _user_public(user), "redirect": "/reasons"}), 201
    csrf = session.get("_csrf")
    session.clear()
    if csrf:
        session["_csrf"] = csrf
    session["pending_uid"] = user["id"]
    sent = True
    try:
        issue_and_send(rec["id"], "verify")
    except ConsentError:
        sent = False
    return jsonify({"message": "Account created. It will be activated after your parent or guardian verifies and gives consent.",
                    "status": "pending_parental_consent", "email_sent": sent, "redirect": "/signup/pending"}), 202


@bp.route("/api/check-availability")
def api_check_availability():
    """Live username/e-mail availability hint (does not reveal more than the signup form would)."""
    if rate_limited("avail:" + client_ip(), 60, 300):
        return json_error("Too many requests.", 429)
    username = (request.args.get("username") or "").strip().lower()
    out = {}
    if username:
        out["username_taken"] = bool(USERNAME_RE.match(username)) and db.get_user_by_username(username) is not None
    return jsonify(out)


# --------------------------------------------------------------- login/logout
@bp.route("/api/login", methods=["POST"])
def api_login():
    data = body_json()
    if data is None:
        return json_error("Invalid request data.", 400)
    ident = data.get("email") if data.get("email") is not None else data.get("identifier")
    password = data.get("password")
    if not isinstance(ident, str) or not isinstance(password, str):
        return json_error("Email (or username) and password must be text.", 400)
    ident = ident.strip().lower()
    if not ident or not password:
        return json_error("Please enter both your e-mail or username and your password.", 400)
    if len(password) > 128 or len(ident) > 254:
        return json_error("Incorrect e-mail/username or password.", 401)
    # Only FAILED attempts count, so many students signing in from one shared network are not blocked.
    if rate_blocked("login-ip:" + client_ip(), 40, 300) or rate_blocked("login-id:" + ident, 8, 300):
        return json_error("Too many attempts. Please wait five minutes and try again.", 429)
    user = db.get_user_by_login(ident)
    ok = check_password_hash(user["password_hash"] if user else _DUMMY_HASH, password)
    if not user or not ok:
        rate_hit("login-ip:" + client_ip())
        rate_hit("login-id:" + ident)
        return json_error("Incorrect e-mail/username or password.", 401)
    status = user.get("status", "active")
    if status != "active":
        # The password is correct, so it is safe to explain the account state.
        if status in ("pending_parental_consent", "pending_admin_review", "consent_expired"):
            session["pending_uid"] = user["id"]
            return json_error("Your account is waiting for parental consent.", 403, code="consent_pending", redirect="/signup/pending")
        if status == "consent_declined":
            return json_error("Your parent or guardian declined consent, so this account cannot be used.", 403, code=status)
        if status == "consent_withdrawn":
            return json_error("Consent for this account was withdrawn by your parent or guardian.", 403, code=status)
        return json_error("This account is not active. Please contact the administrator.", 403, code=status)
    reset_rate_limit("login-id:" + ident)
    first = db.record_login(user["id"])
    user = db.get_user_by_id(user["id"])
    start_user_session(user)
    msg = _welcome(user["name"], first)
    session["welcome"] = msg
    return jsonify({"message": msg, "welcome": msg, "first_login": first, "user": _user_public(user),
                    "redirect": "/dashboard"})


@bp.route("/api/logout", methods=["POST"])
def api_logout():
    if not session.get("uid"):
        return json_error("You are not signed in.", 401)
    csrf = session.get("_csrf")
    session.clear()
    if csrf:
        session["_csrf"] = csrf
    return jsonify({"message": "Signed out.", "redirect": "/login?logged_out=1"})


@bp.route("/logout", methods=["POST"])
def logout_form():
    session.clear()
    from flask import redirect
    return redirect(url_for("public.login", logged_out="1"), 303)


@bp.route("/api/me")
def api_me():
    user = current_user()
    if not user:
        return json_error("Not signed in.", 401)
    # The one-time welcome banner is only consumed by pages that ask for it (?welcome=1, the dashboard).
    welcome = session.pop("welcome", None) if request.args.get("welcome") == "1" else None
    data = db.read()
    from . import notify
    return jsonify({"user": {**_user_public(user), "course": user.get("course", ""), "institute": user.get("institute", ""),
                             "is_minor": user.get("is_minor", False)},
                    "welcome": welcome, "unread_notifications": notify.unread_count(data, user)})


# -------------------------------------------------- student side of consent
def _pending_user():
    uid_ = session.get("pending_uid")
    if not uid_:
        return None, None
    with db.transaction() as data:
        consent.expire_overdue(data)
    data = db.read()
    user = next((u for u in data["users"] if u["id"] == uid_), None)
    rec = consent.find_for_user(data, uid_) if user else None
    return user, rec


def _status_payload(user, rec):
    return {
        "student_name": user["name"], "account_status": user["status"], "status": rec["status"],
        "guardian_name": rec["guardian_name"], "guardian_email_masked": mask_email(rec["guardian_email"]),
        "relationship": rec["relationship"], "expires_at": rec["expires_at"], "resend_wait": consent.resend_wait_seconds(rec),
        "otp_active": bool(rec.get("otp_hash")), "can_resend": rec["status"] in consent.OPEN_STATUSES,
        "can_correct_email": rec["status"] in consent.OPEN_STATUSES or rec["status"] == "expired",
        "can_restart": rec["status"] == "expired", "activated": user["status"] == "active",
        "review_required": rec["status"] == "pending_review",
    }


@bp.route("/api/consent/status")
def consent_status():
    user, rec = _pending_user()
    if not user or not rec:
        return json_error("No pending registration in this browser session.", 404)
    return jsonify(_status_payload(user, rec))


@bp.route("/api/consent/resend", methods=["POST"])
def consent_resend():
    user, rec = _pending_user()
    if not user or not rec:
        return json_error("No pending registration in this browser session.", 404)
    if rec["status"] not in consent.OPEN_STATUSES:
        return json_error("A new code cannot be requested for this registration.", 409)
    if rate_limited("consent-resend:%d" % rec["id"], 6, 3600):
        return json_error("Too many requests. Please try again later.", 429)
    try:
        issue_and_send(rec["id"], "verify")
    except ConsentError as e:
        return json_error(e.message, e.status, **e.extra)
    return jsonify({"message": "A new code was sent to the parent or guardian.", "resend_wait": config.OTP_RESEND_SECONDS})


@bp.route("/api/consent/change-email", methods=["POST"])
def consent_change_email():
    user, rec = _pending_user()
    data = body_json()
    if not user or not rec or data is None:
        return json_error("No pending registration in this browser session.", 404)
    if rec["status"] not in consent.OPEN_STATUSES and rec["status"] != "expired":
        return json_error("The guardian e-mail can no longer be changed.", 409)
    if rate_limited("consent-change:%d" % rec["id"], 5, 3600):
        return json_error("Too many requests. Please try again later.", 429)
    password, new_email = data.get("password"), (clean_text(data.get("email"), 254) or "").lower()
    if not isinstance(password, str) or not check_password_hash(user["password_hash"], password):
        return json_error("Enter the student account password to confirm this change.", 403)
    if not valid_email(new_email) or new_email == user["email"]:
        return json_error("Please enter a valid parent or guardian e-mail (different from the student's).", 400)
    with db.transaction() as store:
        r = consent.find_for_user(store, user["id"])
        consent.restart(store, r, new_email=new_email)
        r["otp_sent_at"] = None
    try:
        issue_and_send(rec["id"], "verify")
    except ConsentError as e:
        return json_error(e.message, e.status, **e.extra)
    return jsonify({"message": "Guardian e-mail updated and a new code was sent."})


@bp.route("/api/consent/restart", methods=["POST"])
def consent_restart():
    user, rec = _pending_user()
    if not user or not rec or rec["status"] != "expired":
        return json_error("Only expired verifications can be restarted.", 409)
    if rate_limited("consent-restart:%d" % rec["id"], 3, 86400):
        return json_error("Too many requests. Please try again tomorrow.", 429)
    with db.transaction() as store:
        r = consent.find_for_user(store, user["id"])
        consent.restart(store, r)
        r["otp_sent_at"] = None
    try:
        issue_and_send(rec["id"], "verify")
    except ConsentError as e:
        return json_error(e.message, e.status, **e.extra)
    return jsonify({"message": "A new verification request was sent to the parent or guardian."})


# ------------------------------------------------ guardian side of consent
def _record_for_token(data, token, field="link_token_hash"):
    rec = consent.find_by_token(data, token, field)
    if rec is None:
        raise ConsentError("invalid_link", "This link is not valid or has been replaced by a newer one.", 404)
    return rec


@bp.route("/api/consent/guardian/info", methods=["POST"])
def guardian_info():
    data = body_json() or {}
    with db.transaction() as store:
        consent.expire_overdue(store)
    store = db.read()
    try:
        rec = _record_for_token(store, data.get("token", ""))
    except ConsentError as e:
        return json_error(e.message, e.status)
    user = next(u for u in store["users"] if u["id"] == rec["user_id"])
    verified = session.get("consent_ok", {}).get("rid") == rec["id"]
    return jsonify({"student_first_name": user["name"].split()[0], "guardian_name": rec["guardian_name"], "relationship": rec["relationship"],
                    "status": rec["status"], "verified": verified and rec["status"] == "awaiting_consent",
                    "otp_active": bool(rec.get("otp_hash")), "text_version": config.CONSENT_TEXT_VERSION,
                    "resend_wait": consent.resend_wait_seconds(rec), "student_name": user["name"] if verified else None,
                    "student_age_group": "under 18"})


@bp.route("/api/consent/guardian/verify", methods=["POST"])
def guardian_verify():
    data = body_json() or {}
    token, code = data.get("token", ""), data.get("code", "")
    if rate_limited("guardian-verify:" + client_ip(), 20, 600):
        return json_error("Too many attempts. Please wait and try again.", 429)
    failure = None
    with db.transaction() as store:
        consent.expire_overdue(store)
        try:
            rec = _record_for_token(store, token)
        except ConsentError as e:
            return json_error(e.message, e.status)
        if rec["status"] not in consent.OPEN_STATUSES:
            return json_error("This verification request is no longer open.", 409)
        failure = consent.verify_otp(rec, code, "verify")
        if failure is None:
            rec["status"], rec["verified_at"] = "awaiting_consent", iso()
            consent._event(rec, "Guardian verified e-mail access with a one-time code")
            rid = rec["id"]
    if failure:
        return json_error(failure.message, failure.status, **failure.extra)
    session["consent_ok"] = {"rid": rid, "at": iso()}
    return jsonify({"verified": True})


@bp.route("/api/consent/guardian/resend", methods=["POST"])
def guardian_resend():
    data = body_json() or {}
    store = db.read()
    try:
        rec = _record_for_token(store, data.get("token", ""))
    except ConsentError as e:
        return json_error(e.message, e.status)
    if rec["status"] not in consent.OPEN_STATUSES:
        return json_error("This verification request is no longer open.", 409)
    if rate_limited("consent-resend:%d" % rec["id"], 6, 3600):
        return json_error("Too many requests. Please try again later.", 429)
    try:
        issue_and_send(rec["id"], "verify")
    except ConsentError as e:
        return json_error(e.message, e.status, **e.extra)
    return jsonify({"message": "A new code was sent. Use the newest e-mail (the earlier link no longer works)."})


@bp.route("/api/consent/guardian/decision", methods=["POST"])
def guardian_decision():
    data = body_json() or {}
    decision = data.get("decision")
    if decision not in ("grant", "decline"):
        return json_error("Choose whether to give or decline consent.", 400)
    if decision == "grant" and data.get("attest") is not True:
        return json_error("Please confirm the statements to give consent.", 400)
    manage_token = None
    with db.transaction() as store:
        consent.expire_overdue(store)
        try:
            rec = _record_for_token(store, data.get("token", ""))
        except ConsentError as e:
            return json_error(e.message, e.status)
        ok = session.get("consent_ok", {})
        if ok.get("rid") != rec["id"] or rec["status"] != "awaiting_consent":
            return json_error("Please verify with the e-mail code first.", 403)
        if decision == "grant":
            user = consent.grant(store, rec)
            manage_token = consent.new_manage_token(rec)
        else:
            user = consent.decline(store, rec)
        snapshot, student = dict(rec), user["name"]
        final = rec["status"]
    session.pop("consent_ok", None)
    if decision == "grant":
        url = "%s/parental-consent/manage/%s" % (config.PUBLIC_BASE_URL, manage_token)
        subject, text = consent.granted_email(snapshot, student, url)
        mailer.send_mail(snapshot["guardian_email"], subject, text)
    return jsonify({"status": final, "message": {
        "granted": "Thank you. Consent has been recorded and the student's account is now active.",
        "pending_review": "Thank you. Consent has been recorded. An administrator will review the registration before the account is activated.",
        "declined": "You declined consent. The student's account will remain inactive."}[final]})


# ---------------------------------------------------------- withdrawal
@bp.route("/api/consent/manage/request-code", methods=["POST"])
def manage_request_code():
    data = body_json() or {}
    token = data.get("token", "")
    store = db.read()
    try:
        rec = _record_for_token(store, token, "manage_token_hash")
    except ConsentError as e:
        return json_error(e.message, e.status)
    if rec["status"] not in ("granted", "pending_review"):
        return json_error("Consent is not currently active for this account.", 409)
    if rate_limited("consent-withdraw:%d" % rec["id"], 6, 3600):
        return json_error("Too many requests. Please try again later.", 429)
    try:
        issue_and_send(rec["id"], "withdraw", manage_token=token)
    except ConsentError as e:
        return json_error(e.message, e.status, **e.extra)
    return jsonify({"message": "A confirmation code was sent to the guardian's e-mail address.", "resend_wait": config.OTP_RESEND_SECONDS})


@bp.route("/api/consent/manage/withdraw", methods=["POST"])
def manage_withdraw():
    data = body_json() or {}
    token, code = data.get("token", ""), data.get("code", "")
    if rate_limited("guardian-withdraw:" + client_ip(), 20, 600):
        return json_error("Too many attempts. Please wait and try again.", 429)
    failure = None
    with db.transaction() as store:
        try:
            rec = _record_for_token(store, token, "manage_token_hash")
        except ConsentError as e:
            return json_error(e.message, e.status)
        if rec["status"] not in ("granted", "pending_review"):
            return json_error("Consent is not currently active for this account.", 409)
        failure = consent.verify_otp(rec, code, "withdraw")
        if failure is None:
            user = consent.set_status(store, rec, "withdrawn", "Guardian withdrew consent")
            rec["decided_at"] = iso()
            user["erasure_requested"] = True
    if failure:
        return json_error(failure.message, failure.status, **failure.extra)
    return jsonify({"message": "Consent withdrawn. The student's account has been deactivated and flagged for data review/erasure."})
