"""Parental verification and consent workflow for students under 18.

Statuses of a consent record:
  awaiting_verification  code/link sent to the guardian, nothing confirmed yet
  awaiting_consent       guardian proved access to the e-mail address (OTP) and must now decide
  granted                guardian gave explicit consent
  pending_review         consent given but an administrator must approve (REQUIRE_ADMIN_REVIEW_FOR_MINORS)
  declined               guardian refused
  expired                the verification window passed without a decision
  withdrawn              guardian withdrew consent later

The student account stays inactive until the record reaches ``granted`` (or an administrator approves
a ``pending_review`` record). OTPs and link tokens are stored only as HMAC hashes.

NOTE: an e-mail OTP proves control of an inbox - not that the person is an adult or the legal
guardian. See README "Parental consent and legal compliance" before relying on this in production.
"""
from datetime import timedelta

from . import config, db
from .security import check_secret, generate_otp, hash_secret, iso, new_token, parse_iso, utcnow

RELATIONSHIPS = ("Mother", "Father", "Legal guardian", "Other legal representative")
OPEN_STATUSES = ("awaiting_verification", "awaiting_consent")
USER_STATUS_FOR = {
    "awaiting_verification": "pending_parental_consent", "awaiting_consent": "pending_parental_consent",
    "pending_review": "pending_admin_review", "granted": "active", "declined": "consent_declined",
    "expired": "consent_expired", "withdrawn": "consent_withdrawn",
}


class ConsentError(Exception):
    def __init__(self, code, message, status=400, **extra):
        super().__init__(message)
        self.code, self.message, self.status, self.extra = code, message, status, extra


def _event(rec, text):
    rec.setdefault("history", []).append({"at": iso(), "event": text})


def find_for_user(data, user_id):
    uid_ = db.uid(user_id)
    return next((r for r in data["parental_consents"] if r["user_id"] == uid_), None)


def find_by_token(data, token, field="link_token_hash"):
    """Tokens look like '<record id>.<random>'; the random part is stored only as a hash."""
    try:
        rid, _, secret = token.partition(".")
        rid = int(rid)
    except (ValueError, AttributeError):
        return None
    rec = next((r for r in data["parental_consents"] if r["id"] == rid), None)
    if rec and secret and check_secret("%s:%s" % (rec["id"], field), secret, rec.get(field)):
        return rec
    return None


def begin(data, user, guardian_name, relationship, guardian_email):
    rec = {
        "id": db.next_counter(data, "parental_consents"), "user_id": user["id"], "guardian_name": guardian_name,
        "relationship": relationship, "guardian_email": guardian_email.strip().lower(), "status": "awaiting_verification",
        "created_at": iso(), "expires_at": iso(utcnow() + timedelta(days=config.CONSENT_WINDOW_DAYS)),
        "otp_hash": None, "otp_expires_at": None, "otp_attempts": 0, "otp_sent_at": None, "otp_purpose": "verify",
        "resend_count": 0, "link_token_hash": None, "manage_token_hash": None, "verified_at": None,
        "consent_given_at": None, "consent_text_version": None, "decided_at": None, "history": [],
    }
    _event(rec, "Registration submitted; verification requested")
    data["parental_consents"].append(rec)
    user["status"] = "pending_parental_consent"
    return rec


def issue_code(rec, purpose="verify"):
    """Create a fresh OTP (and, for verification, a fresh link token that invalidates older links).

    Returns (otp, link_token_or_None). The withdrawal flow keeps the long-lived manage link as is.
    """
    otp = generate_otp()
    rec["otp_hash"] = hash_secret("%s:otp" % rec["id"], otp)
    rec["otp_expires_at"] = iso(utcnow() + timedelta(seconds=config.OTP_TTL_SECONDS))
    rec["otp_attempts"], rec["otp_sent_at"], rec["otp_purpose"] = 0, iso(), purpose
    rec["resend_count"] = rec.get("resend_count", 0) + 1
    if purpose != "verify":
        return otp, None
    secret = new_token()
    rec["link_token_hash"] = hash_secret("%s:link_token_hash" % rec["id"], secret)
    return otp, "%d.%s" % (rec["id"], secret)


def new_manage_token(rec):
    secret = new_token()
    rec["manage_token_hash"] = hash_secret("%s:manage_token_hash" % rec["id"], secret)
    return "%d.%s" % (rec["id"], secret)


def resend_wait_seconds(rec):
    """Seconds until a new code may be requested (0 when a resend is allowed now)."""
    sent = parse_iso(rec.get("otp_sent_at"))
    if not sent:
        return 0
    elapsed = (utcnow() - sent).total_seconds()
    return 0 if elapsed >= config.OTP_RESEND_SECONDS else int(config.OTP_RESEND_SECONDS - elapsed) + 1


def verify_otp(rec, code, purpose="verify"):
    """Check a submitted OTP and update the record (attempt counter, single-use consumption).

    Returns None on success or a ConsentError describing the failure. The error is RETURNED, not raised,
    so that the caller can commit the updated attempt counter before reporting it.
    """
    if rec.get("otp_purpose") != purpose or not rec.get("otp_hash"):
        return ConsentError("no_code", "There is no active code. Please request a new one.", 400)
    if utcnow() > parse_iso(rec["otp_expires_at"]):
        rec["otp_hash"] = None
        return ConsentError("otp_expired", "This code has expired. Request a new code.", 410)
    if rec["otp_attempts"] >= config.OTP_MAX_ATTEMPTS:
        rec["otp_hash"] = None
        return ConsentError("otp_locked", "Too many incorrect attempts. Request a new code.", 429)
    rec["otp_attempts"] += 1
    if not (isinstance(code, str) and code.isdigit() and len(code) == 6 and check_secret("%s:otp" % rec["id"], code, rec["otp_hash"])):
        left = config.OTP_MAX_ATTEMPTS - rec["otp_attempts"]
        if left <= 0:
            rec["otp_hash"] = None
        return ConsentError("otp_invalid", "That code is not correct.%s" % (" %d attempt(s) left." % left if left > 0 else " No attempts left — request a new code."), 400, attempts_left=max(0, left))
    rec["otp_hash"] = None          # single use
    rec["otp_expires_at"] = None
    return None


def expire_overdue(data):
    """Mark unfinished verifications past their window as expired (accounts stay inactive)."""
    now, n = utcnow(), 0
    for rec in data["parental_consents"]:
        if rec["status"] in OPEN_STATUSES and now > parse_iso(rec["expires_at"]):
            rec["status"] = "expired"
            _event(rec, "Verification window expired")
            user = next((u for u in data["users"] if u["id"] == rec["user_id"]), None)
            if user:
                user["status"] = "consent_expired"
            n += 1
    return n


def set_status(data, rec, status, note):
    rec["status"] = status
    _event(rec, note)
    user = next((u for u in data["users"] if u["id"] == rec["user_id"]), None)
    if user:
        user["status"] = USER_STATUS_FOR[status]
        if status in ("declined", "expired", "withdrawn"):
            user["session_epoch"] = user.get("session_epoch", 0) + 1
    return user


def grant(data, rec):
    rec["consent_given_at"], rec["consent_text_version"], rec["decided_at"] = iso(), config.CONSENT_TEXT_VERSION, iso()
    new_status = "pending_review" if config.REQUIRE_ADMIN_REVIEW_FOR_MINORS else "granted"
    return set_status(data, rec, new_status, "Guardian granted consent (text v%s)" % config.CONSENT_TEXT_VERSION)


def decline(data, rec):
    rec["decided_at"] = iso()
    return set_status(data, rec, "declined", "Guardian declined consent")


def restart(data, rec, *, new_email=None):
    """Start over (new window, new code). Used for 'resend after expiry' and 'correct parent e-mail'."""
    if new_email:
        _event(rec, "Guardian e-mail corrected")
        rec["guardian_email"] = new_email.strip().lower()
    rec["status"] = "awaiting_verification"
    rec["verified_at"] = None
    rec["expires_at"] = iso(utcnow() + timedelta(days=config.CONSENT_WINDOW_DAYS))
    rec["resend_count"] = 0 if new_email else rec.get("resend_count", 0)
    user = next((u for u in data["users"] if u["id"] == rec["user_id"]), None)
    if user:
        user["status"] = "pending_parental_consent"
    return user


def otp_email(rec, student_name, otp, token, purpose="verify"):
    base = config.PUBLIC_BASE_URL
    if purpose == "verify":
        url = "%s/parental-consent/%s" % (base, token)
        subject = "Question Me: parental verification for %s" % student_name
        intro = ("%s has asked to create a Question Me account and told us you are their %s. Because they are under 18, "
                 "we need your verification and consent before the account can be used." % (student_name, rec["relationship"].lower()))
    else:
        url = "%s/parental-consent/manage/%s" % (base, token)
        subject = "Question Me: confirm withdrawal of consent"
        intro = "Someone asked to withdraw consent for %s's Question Me account using this address." % student_name
    text = ("Hello %s,\n\n%s\n\nYour verification code is: %s\nThe code expires in %d minutes and can be used once.\n\n"
            "Open this secure page and enter the code:\n%s\n\nIf you did not expect this e-mail, you can ignore it — "
            "nothing happens without your code. Never share the code with anyone, including the student.\n\n— Question Me (Q me)\n"
            % (rec["guardian_name"], intro, otp, config.OTP_TTL_SECONDS // 60, url))
    return subject, text


def granted_email(rec, student_name, manage_url):
    subject = "Question Me: consent recorded for %s" % student_name
    text = ("Hello %s,\n\nWe recorded your consent for %s to use Question Me on %s.\n\nYou can withdraw your consent at any time here "
            "(you will be asked for a new e-mail code):\n%s\n\n— Question Me (Q me)\n" % (rec["guardian_name"], student_name, rec["consent_given_at"][:10], manage_url))
    return subject, text
