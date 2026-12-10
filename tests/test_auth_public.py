import os
import re

from conftest import ADULT, Client, make_student


def test_public_pages_need_no_login(client):
    for url in ("/", "/about", "/help", "/terms", "/privacy", "/login", "/signup"):
        r = client.get(url)
        assert r.status_code == 200, url
    assert client.get("/about").status_code == 200 and b"login" not in client.get("/about").headers.get("Location", b"").__str__().encode()
    # legacy duplicates redirect to the single public page
    assert client.get("/about1").status_code == 301 and client.get("/help1").status_code == 301


def test_private_pages_redirect_to_login(client):
    for url in ("/dashboard", "/trail", "/test?level=1", "/result", "/calendar", "/progress", "/mock-tests", "/reasons", "/feedback"):
        r = client.get(url)
        assert r.status_code == 302 and "/login" in r.headers["Location"], url
    assert client.get("/api/me").status_code == 401 and client.get("/api/trail").status_code == 401


def test_branding_everywhere(client, student):
    for url in ("/", "/about", "/help", "/login", "/signup", "/privacy", "/terms"):
        body = client.get(url).get_data(as_text=True)
        assert "Question Me" in body and "ClimbIQ" not in body and "Climb IQ" not in body, url
    assert "Q me" in client.get("/").get_data(as_text=True)
    for url in ("/dashboard", "/trail", "/progress", "/mock-tests"):
        assert "ClimbIQ" not in student.get(url).get_data(as_text=True)


def test_no_climbiq_left_in_project():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    hits = []
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", ".pytest_cache", "data")]
        for f in files:
            if f.endswith((".py", ".html", ".js", ".css", ".md", ".txt", ".json", ".example")) and f != "test_auth_public.py":
                text = open(os.path.join(base, f), encoding="utf-8", errors="ignore").read()
                if re.search(r"climb\s?iq", text, re.I):
                    hits.append(f)
    assert hits == [] or hits == ["README.md"], hits  # README may name the old brand once in the change log


def test_welcome_messages_new_and_returning(app):
    c = Client(app)
    r = c.post("/api/signup", ADULT)
    assert r.status_code == 201 and r.get_json()["message"] == "Hello, welcome Riya Sharma!"
    assert c.get("/api/me").get_json()["welcome"] is None          # pages that do not ask for it leave it untouched
    assert c.get("/api/me?welcome=1").get_json()["welcome"] == "Hello, welcome Riya Sharma!"
    assert c.get("/api/me?welcome=1").get_json()["welcome"] is None   # shown once
    c.post("/api/logout")
    r = c.post("/api/login", {"identifier": "riya@example.com", "password": ADULT["password"]})
    assert r.get_json()["message"] == "Welcome back, Riya Sharma!" and r.get_json()["first_login"] is False
    assert c.get("/api/me?welcome=1").get_json()["welcome"] == "Welcome back, Riya Sharma!"


def test_session_persists_across_navigation_and_ends_on_logout(student):
    for _ in range(3):
        assert student.get("/dashboard").status_code == 200 and student.get("/api/me").status_code == 200
    assert student.post("/api/logout").status_code == 200
    assert student.get("/api/me").status_code == 401 and student.get("/dashboard").status_code == 302


def test_session_cookie_is_browser_session_and_hardened(app):
    c = Client(app)
    r = c.post("/api/signup", ADULT)
    cookie = [h for h in r.headers.getlist("Set-Cookie") if h.startswith("qme_session")][0]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie and "Expires" not in cookie and "Max-Age" not in cookie


def test_login_by_username_and_wrong_password(app, student):
    c = Client(app)
    assert c.post("/api/login", {"identifier": "RIYA.S", "password": ADULT["password"]}).status_code == 200
    c2 = Client(app)
    assert c2.post("/api/login", {"identifier": "riya.s", "password": "nope"}).status_code == 401
    assert c2.post("/api/login", {"identifier": "ghost", "password": "nope"}).get_json()["error"] == c2.post("/api/login", {"identifier": "riya.s", "password": "nope"}).get_json()["error"]
    assert c2.post("/api/login", {"identifier": ["x"], "password": 1}).status_code == 400


def test_login_rate_limit(app, student):
    c = Client(app)
    codes = [c.post("/api/login", {"identifier": "riya.s", "password": "bad%d" % i}).status_code for i in range(12)]
    assert 429 in codes
    assert c.post("/api/login", {"identifier": "riya.s", "password": ADULT["password"]}).status_code == 429


def test_csrf_required(app, student):
    raw = app.test_client()
    assert raw.post("/api/login", json={"identifier": "x", "password": "y"}).status_code == 400
    assert student.c.post("/api/logout").status_code == 400            # header missing
    assert student.get("/api/me").status_code == 200


def test_signup_validation(app):
    c = Client(app)
    bad = [({"password": "short"}, "Password"), ({"password": "password1234"}, "common"), ({"email": "nope"}, "e-mail"), ({"username": "a b"}, "Username"),
           ({"dob": "2999-01-01"}, "date of birth"), ({"dob": "2024-01-01"}, "5 and above"), ({"terms_accepted": False}, "Terms"), ({"course": ""}, "course")]
    for over, needle in bad:
        r = c.post("/api/signup", {**ADULT, **over})
        assert r.status_code == 400 and needle.lower() in r.get_json()["error"].lower(), (over, r.get_json())
    assert c.post("/api/signup", {**ADULT, "name": {"a": 1}}).status_code == 400          # wrong types never crash
    assert c.post("/api/signup", {**ADULT, "password": 12345678901}).status_code == 400
    assert c.post("/api/signup", ADULT).status_code == 201
    dup = Client(app).post("/api/signup", {**ADULT, "username": "other.name"})
    assert dup.status_code == 409 and dup.get_json()["field"] == "email"
    dup = Client(app).post("/api/signup", {**ADULT, "email": "new@example.com"})
    assert dup.status_code == 409 and dup.get_json()["field"] == "username"


def test_passwords_are_hashed(app, student):
    from backend import db
    u = db.get_user_by_email("riya@example.com")
    assert u["password_hash"] != ADULT["password"] and u["password_hash"].split("$")[0] in ("scrypt:32768:8:1", "pbkdf2:sha256", "scrypt") or "$" in u["password_hash"]
    assert ADULT["password"] not in open(db.DB_FILE, encoding="utf-8").read()


def test_security_headers_and_error_pages(client):
    r = client.get("/")
    assert r.headers["X-Frame-Options"] == "DENY" and "script-src 'self'" in r.headers["Content-Security-Policy"] and r.headers["Cache-Control"] == "no-store"
    r = client.get("/does-not-exist")
    assert r.status_code == 404 and b"Traceback" not in r.data
    r = client.get("/api/does-not-exist")
    assert r.status_code == 404 and r.get_json()["error"]


def test_open_redirect_blocked(client):
    r = client.get("/login?next=//evil.com")
    assert r.status_code == 200 and b"evil.com" not in r.data
