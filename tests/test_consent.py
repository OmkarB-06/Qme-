import re
from datetime import timedelta

import pytest

from backend import config, db
from backend.security import iso, utcnow
from conftest import ADULT, MINOR, Client, last_code, mails, make_student


def register_minor(app, **over):
    c = Client(app)
    r = c.post("/api/signup", {**MINOR, **over})
    return c, r


def test_adult_registration_is_active_without_parent(app):
    c = make_student(app)
    assert c.get("/api/me").status_code == 200
    assert db.get_user_by_email("riya@example.com")["status"] == "active" and not mails(app)


def test_minor_requires_guardian_fields(app):
    c = Client(app)
    for field in ("guardian_name", "guardian_relationship", "guardian_email"):
        body = {k: v for k, v in MINOR.items() if k != field}
        assert c.post("/api/signup", body).status_code == 400, field
    assert c.post("/api/signup", {**MINOR, "guardian_relationship": "Neighbour"}).status_code == 400
    assert c.post("/api/signup", {**MINOR, "guardian_email": MINOR["email"]}).status_code == 400


def test_minor_account_inactive_and_email_sent(app):
    c, r = register_minor(app)
    assert r.status_code == 202 and r.get_json()["status"] == "pending_parental_consent" and r.get_json()["email_sent"]
    assert c.get("/api/me").status_code == 401                                     # not signed in
    u = db.get_user_by_email("arjun@example.com")
    assert u["status"] == "pending_parental_consent" and u["is_minor"]
    code, link = last_code(app, "meena@example.com")
    assert len(code) == 6 and "/parental-consent/" in link
    # OTP is stored hashed only and never appears in stored data
    assert code not in open(db.DB_FILE, encoding="utf-8").read()
    # the student cannot sign in
    r = Client(app).post("/api/login", {"identifier": "arjun.p", "password": MINOR["password"]})
    assert r.status_code == 403 and r.get_json()["code"] == "consent_pending"


def _token(link):
    return link.rsplit("/", 1)[1]


def test_full_grant_flow_activates_account_and_no_reverify_needed(app):
    c, _ = register_minor(app)
    code, link = last_code(app, "meena@example.com")
    g = Client(app)
    assert g.get("/parental-consent/" + _token(link)).status_code == 200
    info = g.post("/api/consent/guardian/info", {"token": _token(link)}).get_json()
    assert info["verified"] is False and info["status"] == "awaiting_verification"
    # decision without verification is refused
    assert g.post("/api/consent/guardian/decision", {"token": _token(link), "decision": "grant", "attest": True}).status_code == 403
    assert g.post("/api/consent/guardian/verify", {"token": _token(link), "code": code}).status_code == 200
    assert g.post("/api/consent/guardian/verify", {"token": _token(link), "code": code}).status_code in (400, 409)  # single use
    assert g.post("/api/consent/guardian/decision", {"token": _token(link), "decision": "grant", "attest": False}).status_code == 400
    r = g.post("/api/consent/guardian/decision", {"token": _token(link), "decision": "grant", "attest": True})
    assert r.status_code == 200 and r.get_json()["status"] == "granted"
    assert db.get_user_by_email("arjun@example.com")["status"] == "active"
    # student logs in; first login -> "Hello, welcome"; second -> "Welcome back"
    s = Client(app)
    assert s.post("/api/login", {"identifier": "arjun@example.com", "password": MINOR["password"]}).get_json()["message"] == "Hello, welcome Arjun Patil!"
    s.post("/api/logout")
    assert s.post("/api/login", {"identifier": "arjun@example.com", "password": MINOR["password"]}).get_json()["message"] == "Welcome back, Arjun Patil!"
    rec = db.read()["parental_consents"][0]
    assert rec["status"] == "granted" and rec["consent_text_version"] == config.CONSENT_TEXT_VERSION and rec["consent_given_at"]
    assert any("Guardian granted consent" in h["event"] for h in rec["history"])


def test_decline_keeps_account_inactive(app):
    register_minor(app)
    code, link = last_code(app, "meena@example.com")
    g = Client(app)
    g.post("/api/consent/guardian/verify", {"token": _token(link), "code": code})
    r = g.post("/api/consent/guardian/decision", {"token": _token(link), "decision": "decline"})
    assert r.get_json()["status"] == "declined"
    assert db.get_user_by_email("arjun@example.com")["status"] == "consent_declined"
    assert Client(app).post("/api/login", {"identifier": "arjun.p", "password": MINOR["password"]}).status_code == 403


def test_invalid_otp_and_max_attempts(app):
    register_minor(app)
    code, link = last_code(app, "meena@example.com")
    g = Client(app)
    wrong = "000000" if code != "000000" else "111111"
    left = []
    for i in range(5):
        r = g.post("/api/consent/guardian/verify", {"token": _token(link), "code": wrong})
        assert r.status_code in (400, 429), r.get_json()
        left.append(r.get_json().get("attempts_left"))
    assert left[:4] == [4, 3, 2, 1] and left[4] == 0
    # the correct code no longer works after 5 failures
    r = g.post("/api/consent/guardian/verify", {"token": _token(link), "code": code})
    assert r.status_code in (400, 410, 429) and db.read()["parental_consents"][0]["status"] == "awaiting_verification"


def test_expired_otp(app):
    register_minor(app)
    code, link = last_code(app, "meena@example.com")
    with db.transaction() as d:
        d["parental_consents"][0]["otp_expires_at"] = iso(utcnow() - timedelta(seconds=1))
    r = Client(app).post("/api/consent/guardian/verify", {"token": _token(link), "code": code})
    assert r.status_code == 410 and "expired" in r.get_json()["error"].lower()


def test_otp_ttl_is_five_minutes(app):
    register_minor(app)
    rec = db.read()["parental_consents"][0]
    from backend.security import parse_iso
    ttl = (parse_iso(rec["otp_expires_at"]) - parse_iso(rec["otp_sent_at"])).total_seconds()
    assert config.OTP_TTL_SECONDS == 300 and 299 <= ttl <= 301 and config.OTP_MAX_ATTEMPTS == 5 and config.OTP_RESEND_SECONDS == 60


def test_resend_cooldown_60_seconds_then_new_code_replaces_old(app):
    c, _ = register_minor(app)
    old_code, old_link = last_code(app, "meena@example.com")
    r = c.post("/api/consent/resend")
    assert r.status_code == 429 and r.get_json()["wait"] > 0
    with db.transaction() as d:                                      # pretend 61 seconds passed
        d["parental_consents"][0]["otp_sent_at"] = iso(utcnow() - timedelta(seconds=61))
    assert c.post("/api/consent/resend").status_code == 200
    new_code, new_link = last_code(app, "meena@example.com")
    assert len(mails(app, "meena@example.com")) == 2
    g = Client(app)
    assert g.post("/api/consent/guardian/info", {"token": _token(old_link)}).status_code == 404       # old link invalid
    if new_code != old_code:
        assert g.post("/api/consent/guardian/verify", {"token": _token(new_link), "code": old_code}).status_code == 400
    assert g.post("/api/consent/guardian/verify", {"token": _token(new_link), "code": new_code}).status_code == 200


def test_correct_parent_email(app):
    c, _ = register_minor(app, guardian_email="typo@example.com")
    assert c.post("/api/consent/change-email", {"email": "meena@example.com", "password": "wrong"}).status_code == 403
    r = c.post("/api/consent/change-email", {"email": "meena@example.com", "password": MINOR["password"]})
    assert r.status_code == 200, r.get_json()
    assert mails(app, "meena@example.com") and db.read()["parental_consents"][0]["guardian_email"] == "meena@example.com"
    st = c.get("/api/consent/status").get_json()
    assert st["guardian_email_masked"].startswith("m***@") and st["status"] == "awaiting_verification"


def test_verification_window_expiry_and_restart(app):
    c, _ = register_minor(app)
    with db.transaction() as d:
        d["parental_consents"][0]["expires_at"] = iso(utcnow() - timedelta(hours=1))
    st = c.get("/api/consent/status").get_json()
    assert st["status"] == "expired" and st["can_restart"]
    assert db.get_user_by_email("arjun@example.com")["status"] == "consent_expired"
    assert Client(app).post("/api/login", {"identifier": "arjun.p", "password": MINOR["password"]}).status_code == 403
    assert c.post("/api/consent/restart").status_code == 200
    assert c.get("/api/consent/status").get_json()["status"] == "awaiting_verification"


def test_withdrawal_requires_otp_and_deactivates(app):
    c, _ = register_minor(app)
    code, link = last_code(app, "meena@example.com")
    g = Client(app)
    g.post("/api/consent/guardian/verify", {"token": _token(link), "code": code})
    g.post("/api/consent/guardian/decision", {"token": _token(link), "decision": "grant", "attest": True})
    manage = re.search(r"/parental-consent/manage/(\S+)", mails(app, "meena@example.com")[-1].get_body().get_content()).group(1)
    s = Client(app)
    s.post("/api/login", {"identifier": "arjun.p", "password": MINOR["password"]})
    assert s.get("/api/me").status_code == 200
    assert g.post("/api/consent/manage/withdraw", {"token": manage, "code": "123456"}).status_code == 400    # no code requested yet
    assert g.post("/api/consent/manage/request-code", {"token": manage}).status_code == 429       # cooldown still applies right after the earlier code
    with db.transaction() as d:
        d["parental_consents"][0]["otp_sent_at"] = iso(utcnow() - timedelta(minutes=5))
    assert g.post("/api/consent/manage/request-code", {"token": manage}).status_code == 200
    wcode = re.search(r"code is: (\d{6})", mails(app, "meena@example.com")[-1].get_body().get_content()).group(1)
    assert g.post("/api/consent/manage/withdraw", {"token": manage, "code": wcode}).status_code == 200
    assert db.get_user_by_email("arjun@example.com")["status"] == "consent_withdrawn"
    assert s.get("/api/me").status_code == 401                                  # open session ended immediately


def test_admin_review_option(app, monkeypatch):
    monkeypatch.setattr(config, "REQUIRE_ADMIN_REVIEW_FOR_MINORS", True)
    register_minor(app)
    code, link = last_code(app, "meena@example.com")
    g = Client(app)
    g.post("/api/consent/guardian/verify", {"token": _token(link), "code": code})
    assert g.post("/api/consent/guardian/decision", {"token": _token(link), "decision": "grant", "attest": True}).get_json()["status"] == "pending_review"
    assert db.get_user_by_email("arjun@example.com")["status"] == "pending_admin_review"
    a = Client(app)
    a.post("/api/admin/login", {"email": "boss@example.com", "password": "Sup3r-Secret-Admin!"})
    uid = db.get_user_by_email("arjun@example.com")["id"]
    assert a.post("/api/admin/users/%d/consent" % uid, {"action": "approve"}).status_code == 200
    assert db.get_user_by_email("arjun@example.com")["status"] == "active"


def test_minor_blocked_when_mail_not_configured(app, monkeypatch):
    monkeypatch.setattr(config, "MAIL_BACKEND", "disabled")
    r = Client(app).post("/api/signup", MINOR)
    assert r.status_code == 503 and db.get_user_by_email("arjun@example.com") is None


def test_no_otp_in_logs(app, caplog):
    import logging
    caplog.set_level(logging.DEBUG)
    register_minor(app)
    code, _ = last_code(app, "meena@example.com")
    assert code not in caplog.text
