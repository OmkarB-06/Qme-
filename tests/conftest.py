import email
import os
import re
import sys
from email import policy

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("APP_ENV", "development")

from backend import config, db, security  # noqa: E402
from backend.app import create_app  # noqa: E402

ADULT = {"name": "Riya Sharma", "username": "riya.s", "email": "riya@example.com", "password": "Str0ng!Passw0rd", "dob": "2000-05-01",
         "course": "BCA", "category": "College / University", "institute_type": "University", "institute": "XYZ University", "terms_accepted": True}
MINOR = {"name": "Arjun Patil", "username": "arjun.p", "email": "arjun@example.com", "password": "Str0ng!Passw0rd", "dob": "2012-03-10",
         "course": "Other", "category": "School", "institute_type": "Secondary School", "institute": "City School", "terms_accepted": True,
         "guardian_name": "Meena Patil", "guardian_relationship": "Mother", "guardian_email": "meena@example.com"}
ADMIN_EMAIL, ADMIN_PASSWORD = "boss@example.com", "Sup3r-Secret-Admin!"


class Client:
    """Test-client wrapper that always sends the CSRF header."""

    def __init__(self, app):
        self.app, self.c = app, app.test_client()
        self.token = self.c.get("/api/csrf").get_json()["csrf_token"]

    def req(self, method, url, json=None, **kw):
        headers = kw.pop("headers", {})
        headers["X-CSRF-Token"] = self.token
        return getattr(self.c, method)(url, json=json, headers=headers, **kw)

    def get(self, url, **kw):
        return self.req("get", url, **kw)

    def post(self, url, json=None, **kw):
        return self.req("post", url, json, **kw)

    def put(self, url, json=None, **kw):
        return self.req("put", url, json, **kw)

    def delete(self, url, **kw):
        return self.req("delete", url, **kw)


@pytest.fixture()
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MAIL_BACKEND", "file")
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(config, "ADMIN_EMAIL", ADMIN_EMAIL)
    monkeypatch.setattr(config, "ADMIN_PASSWORD", ADMIN_PASSWORD)
    monkeypatch.setattr(config, "REQUIRE_ADMIN_REVIEW_FOR_MINORS", False)
    security.clear_all_rate_limits()
    application = create_app(data_dir=str(tmp_path), secret_key="test-secret-key-0123456789-abcdefghijklmnop")
    application.config["TESTING"] = True
    yield application
    db.configure(None)


@pytest.fixture()
def client(app):
    return Client(app)


def mails(app, to=None):
    """Read e-mails from the development outbox (newest last)."""
    box = os.path.join(config.DATA_DIR, "dev_outbox")
    out = []
    if os.path.isdir(box):
        for name in sorted(os.listdir(box), key=lambda n: os.path.getmtime(os.path.join(box, n))):
            with open(os.path.join(box, name), "rb") as fh:
                msg = email.message_from_binary_file(fh, policy=policy.default)
            if to is None or msg["To"] == to:
                out.append(msg)
    return out


def last_code(app, to):
    body = mails(app, to)[-1].get_body().get_content()
    return re.search(r"code is: (\d{6})", body).group(1), re.search(r"(https?://\S+/parental-consent/\S+)", body).group(1).rstrip(".")


@pytest.fixture()
def student(app):
    c = Client(app)
    r = c.post("/api/signup", ADULT)
    assert r.status_code == 201, r.get_json()
    return c


@pytest.fixture()
def admin(app):
    c = Client(app)
    r = c.post("/api/admin/login", {"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    assert r.status_code == 200, r.get_json()
    return c


def make_student(app, **over):
    c = Client(app)
    data = {**ADULT, **over}
    r = c.post("/api/signup", data)
    assert r.status_code == 201, r.get_json()
    return c


def bank():
    return {q["id"]: q for q in db.read()["question_bank"]}


def start(client, kind, ref):
    r = client.post("/api/attempts", {"kind": kind, "ref": ref})
    return r, (r.get_json() if r.status_code in (200, 201) else None)


def play(client, kind, ref, right=None, wrong=0, submit=True):
    """Start an attempt and answer `right` questions correctly (all when None), `wrong` incorrectly, rest unanswered."""
    r, a = start(client, kind, ref)
    assert r.status_code in (200, 201), r.get_json()
    b = bank()
    n = len(a["questions"])
    right = n if right is None else right
    for i, q in enumerate(a["questions"]):
        correct = b[q["id"]]["correct_index"]
        if i < right:
            choice = correct
        elif i < right + wrong:
            choice = (correct + 1) % len(q["opts"])
        else:
            continue
        rr = client.put("/api/attempts/%d/answer" % a["id"], {"index": i, "choice": choice, "current_index": i})
        assert rr.status_code == 200, rr.get_json()
    if submit:
        assert client.post("/api/attempts/%d/submit" % a["id"]).status_code == 200
        return a, client.get("/api/attempts/%d/result" % a["id"]).get_json()
    return a, None


def pass_levels(client, upto):
    for n in range(1, upto + 1):
        _, res = play(client, "level", n)
        assert res["result"]["passed"], n
