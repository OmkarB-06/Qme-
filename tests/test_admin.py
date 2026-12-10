import io
import os

from openpyxl import load_workbook

from backend import db, permissions as P
from conftest import ADMIN_EMAIL, ADMIN_PASSWORD, ADULT, Client, bank, make_student, pass_levels, play, start, mails

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def new_admin(admin, role, perms, email=None):
    email = email or "%s@example.com" % role
    r = admin.post("/api/admin/members", {"name": role.title(), "email": email, "role": role, "password": "Adm1n-Passw0rd-%s" % role, "permissions": perms})
    assert r.status_code == 201, r.get_json()
    return email, "Adm1n-Passw0rd-%s" % role


def login_admin(app, email, pw):
    c = Client(app)
    r = c.post("/api/admin/login", {"email": email, "password": pw})
    assert r.status_code == 200, r.get_json()
    return c


# ------------------------------------------------------------------ access control
def test_admin_area_is_protected(app, student):
    anon = Client(app)
    assert anon.get("/admin").status_code == 302 and "/admin/login" in anon.get("/admin").headers["Location"]
    for url in ("/api/admin/overview", "/api/admin/users", "/api/admin/levels", "/api/admin/reports/learners", "/api/admin/analytics"):
        assert anon.get(url).status_code == 401, url
        assert student.get(url).status_code == 401, url                    # a signed-in student is not an admin
    assert student.get("/admin").status_code == 302
    assert Client(app).post("/api/admin/login", {"email": ADMIN_EMAIL, "password": "wrong"}).status_code == 401
    assert Client(app).post("/api/admin/login", {"email": 1, "password": []}).status_code == 400


def test_no_public_admin_registration(client):
    for url in ("/api/admin/register", "/admin/register", "/api/admin/signup"):
        assert client.post(url, {"email": "x@y.com", "password": "Abcdefg-12345"}).status_code in (404, 405)


def test_roles_and_permissions_enforced_on_server(app, admin):
    lim, lpw = new_admin(admin, "limited", ["dashboard.view"], "lim@example.com")
    mgr, mpw = new_admin(admin, "manager", ["dashboard.view", "levels.manage", "users.view", "reports.view"], "mgr@example.com")
    L_ = login_admin(app, lim, lpw)
    M = login_admin(app, mgr, mpw)
    assert L_.get("/api/admin/overview").status_code == 200
    for url in ("/api/admin/levels", "/api/admin/users", "/api/admin/questions", "/api/admin/mock-tests", "/api/admin/reports/learners", "/api/admin/analytics", "/api/admin/members", "/api/admin/feedback", "/api/admin/logs"):
        assert L_.get(url).status_code == 403, url
    assert L_.post("/api/admin/levels", {"number": 101}).status_code == 403
    # manager: has levels + users.view + reports, nothing else
    assert M.get("/api/admin/levels").status_code == 200 and M.get("/api/admin/users").status_code == 200 and M.get("/api/admin/reports/learners").status_code == 200
    assert M.get("/api/admin/questions").status_code == 403 and M.get("/api/admin/analytics").status_code == 403
    assert M.post("/api/admin/users", dict(ADULT)).status_code == 403            # no users.create
    assert M.get("/api/admin/members").status_code == 403                         # admin management is Super Admin only
    assert M.post("/api/admin/members", {"name": "x", "email": "z@example.com", "role": "manager", "password": "Abcdefg-12345"}).status_code == 403
    # a manager given "admins.manage" explicitly still cannot use it (Super Admin only)
    me = M.get("/api/admin/me").get_json()
    assert "admins.manage" not in me["permissions"] and me["role"] == "manager"
    admin.put("/api/admin/members/%d" % [m for m in admin.get("/api/admin/members").get_json()["members"] if m["email"] == mgr][0]["id"], {"permissions": ["admins.manage", "dashboard.view"]})
    M2 = login_admin(app, mgr, mpw)
    assert M2.get("/api/admin/members").status_code == 403
    # permission changes end the old session immediately
    assert M.get("/api/admin/overview").status_code == 401


def test_super_admin_member_management_and_safeguards(app, admin):
    members = admin.get("/api/admin/members").get_json()["members"]
    assert members[0]["email"] == ADMIN_EMAIL and members[0]["role"] == "super_admin" and members[0]["created_by"] == "environment"
    assert admin.post("/api/admin/members", {"name": "A", "email": "dup@example.com", "role": "manager", "password": "short"}).status_code == 400
    new_admin(admin, "manager", [], "dup@example.com")
    assert admin.post("/api/admin/members", {"name": "A", "email": "dup@example.com", "role": "manager", "password": "Abcdefg-12345-x"}).status_code == 409
    new_admin(admin, "super_admin", [], "second.super@example.com")
    sid = [m for m in admin.get("/api/admin/members").get_json()["members"] if m["email"] == "second.super@example.com"][0]["id"]
    assert [m for m in admin.get("/api/admin/members").get_json()["members"] if m["id"] == sid][0]["permissions"] == P.ALL_PERMISSIONS
    assert admin.delete("/api/admin/members/%d" % sid).status_code == 200
    # passwords are hashed, never returned
    blob = str(admin.get("/api/admin/members").get_json())
    assert "password" not in blob.lower().replace("permissions", "")


def test_last_super_admin_cannot_be_removed(app):
    c = login_admin(app, ADMIN_EMAIL, ADMIN_PASSWORD)
    sid = c.get("/api/admin/members").get_json()["members"][0]["id"]
    assert c.delete("/api/admin/members/%d" % sid).status_code == 409
    assert c.put("/api/admin/members/%d" % sid, {"role": "manager"}).status_code == 409
    assert c.put("/api/admin/members/%d" % sid, {"active": False}).status_code == 409


def test_env_admin_is_stored_hashed_in_database(app, tmp_path, monkeypatch):
    from backend import config
    from backend.app import create_app
    from werkzeug.security import check_password_hash
    m = [x for x in db.read()["admin_content"]["admin_members"] if x["email"] == ADMIN_EMAIL]
    assert len(m) == 1 and m[0]["role"] == "super_admin" and m[0]["password_hash"] != ADMIN_PASSWORD and check_password_hash(m[0]["password_hash"], ADMIN_PASSWORD)
    assert ADMIN_PASSWORD not in open(db.DB_FILE, encoding="utf-8").read()
    create_app(data_dir=str(tmp_path), secret_key="x" * 40)                              # restart: no duplicate account
    assert len([x for x in db.read()["admin_content"]["admin_members"] if x["email"] == ADMIN_EMAIL]) == 1
    # changing the env password does NOT silently overwrite the stored one ...
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "Another-Env-Passw0rd!")
    create_app(data_dir=str(tmp_path), secret_key="x" * 40)
    assert Client(app).post("/api/admin/login", {"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}).status_code == 200
    assert Client(app).post("/api/admin/login", {"email": ADMIN_EMAIL, "password": "Another-Env-Passw0rd!"}).status_code == 401
    # ... unless ADMIN_UPDATE_PASSWORD=1
    monkeypatch.setattr(config, "ADMIN_UPDATE_PASSWORD", True)
    create_app(data_dir=str(tmp_path), secret_key="x" * 40)
    assert Client(app).post("/api/admin/login", {"email": ADMIN_EMAIL, "password": "Another-Env-Passw0rd!"}).status_code == 200
    assert Client(app).post("/api/admin/login", {"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}).status_code == 401


def test_admin_profile_and_password_change(app, admin):
    email, pw = new_admin(admin, "manager", ["dashboard.view"], "prof@example.com")
    c = login_admin(app, email, pw)
    p = c.get("/api/admin/profile").get_json()
    assert p["email"] == email and p["role_label"] == "Manager" and p["can_change_password"]
    assert c.put("/api/admin/profile", {"current_password": "bad", "new_password": "N3w-Passw0rd-xyz!"}).status_code == 403
    assert c.put("/api/admin/profile", {"current_password": pw, "new_password": "N3w-Passw0rd-xyz!"}).status_code == 200
    assert c.get("/api/admin/overview").status_code == 200                          # this session stays valid
    assert Client(app).post("/api/admin/login", {"email": email, "password": pw}).status_code == 401
    assert Client(app).post("/api/admin/login", {"email": email, "password": "N3w-Passw0rd-xyz!"}).status_code == 200


# ------------------------------------------------------------------ levels
def test_level_management_draft_default_publish_and_visibility(app, admin, student):
    r = admin.post("/api/admin/levels", {"number": 101})
    assert r.status_code == 201 and r.get_json()["level"]["status"] == "draft"
    lv = r.get_json()["level"]
    assert (lv["question_count"], lv["time_limit_minutes"]) == (30, 30) and lv["difficulty"] == "Hard"
    assert 101 not in [x["number"] for x in student.get("/api/trail").get_json()["levels"]]          # draft is hidden
    assert admin.post("/api/admin/levels", {"number": 101}).status_code == 409
    assert admin.post("/api/admin/levels", {"number": 0}).status_code == 400
    assert admin.post("/api/admin/levels", {"number": 102, "question_count": 9999}).status_code == 400
    # drafts are still visible to admins
    assert any(x["number"] == 101 for x in admin.get("/api/admin/levels?status=draft").get_json()["levels"])
    assert admin.post("/api/admin/levels/101/status", {"status": "published"}).status_code == 200
    assert student.get("/api/trail").get_json()["total"] == 101
    assert admin.post("/api/admin/levels/101/status", {"status": "unpublished"}).status_code == 200
    assert student.get("/api/trail").get_json()["total"] == 100
    assert any(x["number"] == 101 and x["status"] == "unpublished" for x in admin.get("/api/admin/levels?status=unpublished").get_json()["levels"])
    assert admin.post("/api/admin/levels/101/status", {"status": "bogus"}).status_code == 400
    assert admin.post("/api/admin/levels/999/status", {"status": "published"}).status_code == 404


def test_level_cannot_be_published_without_enough_questions(admin):
    admin.post("/api/admin/levels", {"number": 150, "difficulty": "Easy", "question_count": 200, "time_limit_minutes": 60})
    r = admin.post("/api/admin/levels/150/status", {"status": "published"})
    assert r.status_code == 409 and "usable questions" in r.get_json()["error"]


def test_level_edit_does_not_break_attempts_or_progress(app, admin, student):
    a, res = play(student, "level", 1)
    r, running = start(student, "level", 2)
    before_progress = student.get("/api/progress").get_json()["progress"]
    e = admin.put("/api/admin/levels/2", {"name": "Renamed", "question_count": 10, "time_limit_minutes": 8, "difficulty": "Hard", "description": "x", "passing_percent": 60, "available": True})
    assert e.status_code == 200 and e.get_json()["level"]["question_count"] == 10
    # the running attempt keeps the settings it started with
    again = student.get("/api/attempts/%d" % running["id"]).get_json()
    assert again["question_count"] == 15 and again["time_limit_minutes"] == 15 and len(again["questions"]) == 15
    assert student.get("/api/progress").get_json()["progress"]["levels"] == before_progress["levels"]
    assert student.get("/api/attempts/%d/result" % a["id"]).get_json()["config"]["question_count"] == 15       # old result untouched
    student.post("/api/attempts/%d/submit" % running["id"])
    _, new = start(student, "level", 2)                                  # next attempt uses the new settings
    assert new["question_count"] == 10 and new["time_limit_minutes"] == 8
    assert admin.put("/api/admin/levels/2", {"question_count": 0}).status_code == 400
    assert admin.put("/api/admin/levels/2", {"reset_to_standard": True}).get_json()["level"]["question_count"] == 15


def test_level_search_filter_sort_pagination(admin):
    d = admin.get("/api/admin/levels?per_page=15&page=2").get_json()
    assert d["total"] == 100 and d["pages"] == 7 and d["levels"][0]["number"] == 16
    assert [l["number"] for l in admin.get("/api/admin/levels?q=37").get_json()["levels"]] == [37]
    assert admin.get("/api/admin/levels?q=placement-ready").get_json()["total"] == 20
    assert admin.get("/api/admin/levels?difficulty=Easy").get_json()["total"] == 3
    with db.transaction() as d_:
        for l in d_["levels"]:
            if l["number"] in (5, 6):
                l["status"] = "draft"
    assert admin.get("/api/admin/levels?status=draft").get_json()["total"] == 2
    desc = admin.get("/api/admin/levels?sort=number&dir=desc").get_json()["levels"]
    assert desc[0]["number"] == 100
    by_q = admin.get("/api/admin/levels?sort=question_count&per_page=100").get_json()["levels"]
    assert by_q[0]["question_count"] == 15 and by_q[-1]["question_count"] == 30


# ------------------------------------------------------------------ question bank
def test_demo_pdf_download(admin):
    r = admin.get("/api/admin/questions/demo-pdf")
    assert r.status_code == 200 and r.mimetype == "application/pdf" and r.data.startswith(b"%PDF")
    assert "attachment" in r.headers["Content-Disposition"]


def test_import_demo_csv_and_duplicates(admin):
    csv_bytes = open(os.path.join(ROOT, "static", "downloads", "Question_Bank_Demo.csv"), "rb").read()
    before = len(bank())
    r = admin.post("/api/admin/questions/import", data={"file": (io.BytesIO(csv_bytes), "q.csv"), "dry_run": "1"}, content_type="multipart/form-data")
    assert r.status_code == 200 and r.get_json()["valid"] == 20 and len(bank()) == before
    r = admin.post("/api/admin/questions/import", data={"file": (io.BytesIO(csv_bytes), "q.csv"), "dry_run": "0"}, content_type="multipart/form-data")
    assert r.get_json()["imported"] == 20 and len(bank()) == before + 20
    r = admin.post("/api/admin/questions/import", data={"file": (io.BytesIO(csv_bytes), "q.csv"), "dry_run": "0", "skip_invalid": "1"}, content_type="multipart/form-data")
    assert r.get_json()["imported"] == 0 and len(r.get_json()["errors"]) == 20                       # duplicates skipped, nothing lost
    bad = b"Question,Option A,Option B,Correct,Category,Difficulty\nQ?,a,a,A,Aptitude,Easy\nQ2?,x,y,Z,Aptitude,Easy\nQ3?,x,y,B,Aptitude,Silly\n"
    r = admin.post("/api/admin/questions/import", data={"file": (io.BytesIO(bad), "bad.csv"), "dry_run": "0"}, content_type="multipart/form-data")
    assert r.status_code == 422 and len(r.get_json()["errors"]) == 3 and len(bank()) == before + 20
    assert admin.post("/api/admin/questions/import", data={"file": (io.BytesIO(b"x"), "bad.exe")}, content_type="multipart/form-data").status_code == 400
    assert admin.get("/api/admin/questions/template.csv").status_code == 200


def test_question_crud_and_deactivate(admin, student):
    body = {"qtext": "2 + 2 = ?", "opts": ["3", "4", "5"], "correct_index": 1, "category": "Aptitude", "topic": "Arithmetic", "difficulty": "Easy", "explanation": "Basic sum", "level": 1}
    r = admin.post("/api/admin/questions", body)
    assert r.status_code == 201
    qid = r.get_json()["question"]["id"]
    assert admin.post("/api/admin/questions", {**body, "opts": ["3", "3"]}).status_code == 400
    assert admin.post("/api/admin/questions", {**body, "correct_index": 7}).status_code == 400
    assert admin.put("/api/admin/questions/%d" % qid, {"explanation": "Edited"}).get_json()["question"]["explanation"] == "Edited"
    assert admin.put("/api/admin/questions/%d" % qid, {"active": False}).status_code == 200
    assert not bank()[qid]["active"] and len(bank()) >= 451
    assert admin.get("/api/admin/questions?q=2+%2B+2&status=inactive").get_json()["total"] == 1
    assert admin.put("/api/admin/questions/99999", {"active": False}).status_code == 404
    # legacy questions without options cannot be activated blindly
    with db.transaction() as d:
        d["question_bank"].append({"id": 9000, "category": "Aptitude", "difficulty": "Easy", "qtext": "legacy", "opts": [], "correct_index": None, "active": False, "needs_review": True, "level": None, "source": "admin-legacy"})
    assert admin.put("/api/admin/questions/9000", {"active": True}).status_code == 409


# ------------------------------------------------------------------ add user / members
def test_add_new_user_tab(app, admin):
    r = admin.post("/api/admin/users", {**ADULT, "name": "Added By Admin", "username": "added.by", "email": "added@example.com", "password": "Adm1nSets-Pw-99x"})
    assert r.status_code == 201 and "password" not in str(r.get_json()).lower().replace("passwords", "")
    u = db.get_user_by_email("added@example.com")
    assert u["status"] == "active" and u["created_by"].startswith("admin:") and u["password_hash"] != "Adm1nSets-Pw-99x"
    s = Client(app)
    assert s.post("/api/login", {"identifier": "added.by", "password": "Adm1nSets-Pw-99x"}).status_code == 200
    assert admin.post("/api/admin/users", {**ADULT, "username": "z.z", "email": "added@example.com"}).status_code == 409
    assert admin.post("/api/admin/users", {**ADULT, "username": "added.by", "email": "q@example.com"}).status_code == 409
    assert admin.post("/api/admin/users", {**ADULT, "username": "z.z", "email": "q@example.com", "password": "weak"}).status_code == 400
    # under 18 respects the parental workflow
    r = admin.post("/api/admin/users", {**ADULT, "username": "kid.k", "email": "kid@example.com", "dob": "2013-04-04",
                                        "guardian_name": "Parent P", "guardian_relationship": "Father", "guardian_email": "parent@example.com"})
    assert r.status_code == 201 and r.get_json()["pending_consent"] and db.get_user_by_email("kid@example.com")["status"] == "pending_parental_consent"
    assert mails(app, "parent@example.com")
    assert admin.post("/api/admin/users", {**ADULT, "username": "kid.j", "email": "kidj@example.com", "dob": "2013-04-04"}).status_code == 400


def test_member_list_details_and_clickable_profile(app, admin, student):
    play(student, "level", 1)
    student.post("/api/save-feedback", {"rating": 5, "liked": "Great", "problems": "", "suggestions": "", "comments": "Loved it"})
    d = admin.get("/api/admin/users").get_json()
    row = d["users"][0]
    assert row["username"] == "riya.s" and row["name"] == "Riya Sharma" and row["course"] == "BCA" and row["institute"] == "XYZ University"
    assert row["tests"] == 1 and row["levels_cleared"] == 1 and row["avg_percent"] == 100.0 and row["rating"] == 5 and "Loved it" in row["feedback"]
    uid = row["id"]
    det = admin.get("/api/admin/users/%d" % uid).get_json()
    assert det["user"]["username"] == "riya.s" and det["feedback"]["rating"] == 5 and len(det["attempts"]) == 1 and "password_hash" not in str(det)
    assert admin.get("/api/admin/users/9999").status_code == 404
    other = make_student(app, username="second.s", email="second@example.com", name="Second Student")
    assert admin.get("/api/admin/users/%d" % db.get_user_by_email("second@example.com")["id"]).get_json()["user"]["name"] == "Second Student"
    assert admin.get("/admin/users/%d" % uid).status_code == 200
    assert Client(app).get("/admin/users/%d" % uid).status_code == 302                         # login required
    assert admin.get("/api/admin/users?q=second").get_json()["total"] == 1
    assert admin.get("/api/admin/users?sort=name&dir=asc").get_json()["users"][0]["name"] == "Riya Sharma"


def test_suspend_and_reactivate_member(app, admin, student):
    uid = db.get_user_by_email("riya@example.com")["id"]
    assert student.get("/api/me").status_code == 200
    assert admin.put("/api/admin/users/%d/status" % uid, {"status": "suspended"}).status_code == 200
    assert student.get("/api/me").status_code == 401                         # open session ended
    assert Client(app).post("/api/login", {"identifier": "riya.s", "password": ADULT["password"]}).status_code == 403
    assert admin.put("/api/admin/users/%d/status" % uid, {"status": "active"}).status_code == 200
    assert Client(app).post("/api/login", {"identifier": "riya.s", "password": ADULT["password"]}).status_code == 200
