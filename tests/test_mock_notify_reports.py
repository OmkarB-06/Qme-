import io

from openpyxl import load_workbook

from backend import db
from conftest import ADULT, Client, bank, make_student, play, start


def mock_body(**over):
    body = {"name": "BCA Weekly Mock", "description": "Weekly practice for BCA", "difficulty": "Mixed", "question_count": 10, "duration_minutes": 12,
            "marks_per_question": 2, "negative_marks": 0.5, "passing_percent": 40, "question_categories": ["Aptitude", "Logical Reasoning"],
            "courses": ["BCA"], "student_categories": [], "available_from": "", "available_until": ""}
    body.update(over)
    return body


def setup_students(app):
    bca = make_student(app, username="bca.one", email="bca1@example.com", course="BCA")
    it = make_student(app, username="it.one", email="it1@example.com", course="B.Sc. IT")
    return bca, it


def notes(client):
    return client.get("/api/notifications").get_json()


# ------------------------------------------------------------------ mock tests
def test_mock_create_edit_publish_flow(app, admin):
    bca, it = setup_students(app)
    r = admin.post("/api/admin/mock-tests", mock_body())
    assert r.status_code == 201 and r.get_json()["test"]["status"] == "draft" and r.get_json()["test"]["total_marks"] == 20
    mid = r.get_json()["test"]["id"]
    assert bca.get("/api/mock-tests").get_json()["tests"] == []          # drafts are invisible to students
    assert notes(bca)["notifications"] == []
    assert admin.post("/api/admin/mock-tests", mock_body(question_count=0)).status_code == 400
    assert admin.post("/api/admin/mock-tests", mock_body(negative_marks=5, marks_per_question=1)).status_code == 400
    assert admin.post("/api/admin/mock-tests", mock_body(available_from="2026-02-01T10:00", available_until="2026-01-01T10:00")).status_code == 400
    r = admin.post("/api/admin/mock-tests/%d/status" % mid, {"status": "published"})
    assert r.status_code == 200 and r.get_json()["notified"] == 1
    assert [t["name"] for t in bca.get("/api/mock-tests").get_json()["tests"]] == ["BCA Weekly Mock"]
    assert it.get("/api/mock-tests").get_json()["tests"] == []
    # only the relevant student is notified
    n = notes(bca)
    assert n["unread"] == 1 and "BCA Weekly Mock" in n["notifications"][0]["title"] and n["notifications"][0]["link"] == "/mock-tests#test-%d" % mid
    assert "10 questions" in n["notifications"][0]["body"] and "12 minutes" in n["notifications"][0]["body"]
    assert notes(it)["unread"] == 0 and notes(it)["notifications"] == []
    # a student outside the audience cannot start it
    assert it.post("/api/attempts", {"kind": "mock", "ref": mid}).status_code == 404


def test_no_duplicate_notifications_and_update_notifications(app, admin):
    bca, it = setup_students(app)
    mid = admin.post("/api/admin/mock-tests", mock_body()).get_json()["test"]["id"]
    admin.post("/api/admin/mock-tests/%d/status" % mid, {"status": "published"})
    admin.post("/api/admin/mock-tests/%d/status" % mid, {"status": "published"})            # publish again: no new message
    r = admin.put("/api/admin/mock-tests/%d" % mid, mock_body())                              # save without changes
    assert r.get_json()["notified"] == 0 and len(notes(bca)["notifications"]) == 1
    r = admin.put("/api/admin/mock-tests/%d" % mid, mock_body(duration_minutes=20))
    assert r.get_json()["notified"] == 1
    r = admin.put("/api/admin/mock-tests/%d" % mid, mock_body(duration_minutes=20, question_count=12))
    assert r.get_json()["notified"] == 1
    n = notes(bca)["notifications"]
    assert len(n) == 3 and "duration changed from 12 to 20" in n[1]["body"] and "number of questions changed from 10 to 12" in n[0]["body"]
    assert all("BCA Weekly Mock" in x["title"] for x in n)
    # saving the identical settings again stays silent
    assert admin.put("/api/admin/mock-tests/%d" % mid, mock_body(duration_minutes=20, question_count=12)).get_json()["notified"] == 0
    # unpublish then republish unchanged: students are told it is available again exactly once
    admin.post("/api/admin/mock-tests/%d/status" % mid, {"status": "unpublished"})
    assert it.get("/api/mock-tests").get_json()["tests"] == [] and bca.get("/api/mock-tests").get_json()["tests"] == []
    assert len(notes(bca)["notifications"]) == 3


def test_notification_read_unread_and_admin_sync(app, admin):
    bca, it = setup_students(app)
    bca2 = make_student(app, username="bca.two", email="bca2@example.com", course="BCA")
    mid = admin.post("/api/admin/mock-tests", mock_body()).get_json()["test"]["id"]
    admin.post("/api/admin/mock-tests/%d/status" % mid, {"status": "published"})
    row = admin.get("/api/admin/notifications").get_json()["notifications"][0]
    assert row["recipients"] == 2 and row["read_count"] == 0
    nid = notes(bca)["notifications"][0]["id"]
    assert bca.post("/api/notifications/%d/read" % nid).get_json()["unread"] == 0
    n = notes(bca)["notifications"][0]
    assert n["read"] is True and n["read_at"] and notes(bca2)["notifications"][0]["read"] is False
    row = admin.get("/api/admin/notifications").get_json()["notifications"][0]
    assert row["read_count"] == 1                                                                     # admin sees the student's read state
    assert bca2.post("/api/notifications/read-all").get_json()["unread"] == 0
    assert admin.get("/api/admin/notifications").get_json()["notifications"][0]["read_count"] == 2
    # a student cannot mark someone else's targeted notification read
    assert it.post("/api/notifications/%d/read" % nid).get_json()["unread"] == 0
    assert admin.get("/api/admin/notifications").get_json()["notifications"][0]["read_count"] == 2


def test_announcements_and_withdrawal(app, admin):
    bca, it = setup_students(app)
    assert admin.post("/api/admin/notifications", {"title": "", "body": "x"}).status_code == 400
    r = admin.post("/api/admin/notifications", {"title": "Holiday notice", "body": "Closed Friday", "courses": ["B.Sc. IT"]})
    assert r.status_code == 201 and r.get_json()["notification"]["recipients"] == 1
    assert notes(it)["unread"] == 1 and notes(bca)["unread"] == 0
    admin.post("/api/admin/notifications", {"title": "Everyone", "body": "Hello all"})
    assert notes(bca)["unread"] == 1 and notes(it)["unread"] == 2
    nid = [n for n in admin.get("/api/admin/notifications").get_json()["notifications"] if n["title"] == "Everyone"][0]["id"]
    assert admin.delete("/api/admin/notifications/%d" % nid).status_code == 200
    assert notes(bca)["unread"] == 0 and any(n["status"] == "withdrawn" for n in admin.get("/api/admin/notifications").get_json()["notifications"])


def test_mock_test_attempt_scoring_with_negative_marks(app, admin):
    bca, _ = setup_students(app)
    mid = admin.post("/api/admin/mock-tests", mock_body()).get_json()["test"]["id"]
    admin.post("/api/admin/mock-tests/%d/status" % mid, {"status": "published"})
    a, res = play(bca, "mock", mid, right=6, wrong=2)         # 6 right (+12), 2 wrong (-1), 2 skipped
    r = res["result"]
    assert (r["correct"], r["incorrect"], r["unattempted"]) == (6, 2, 2) and r["marks"] == 11.0 and r["total_marks"] == 20 and r["percent"] == 55.0 and r["passed"]
    assert len(a["questions"]) == 10 and a["time_limit_minutes"] == 12
    assert {bank()[q["id"]]["category"] for q in a["questions"]} <= {"Aptitude", "Logical Reasoning"}
    ids = [q["id"] for q in a["questions"]]
    assert len(ids) == len(set(ids))
    hist = bca.get("/api/history").get_json()["history"]
    assert hist[0]["kind"] == "mock" and hist[0]["percent"] == 55.0
    # a mock test never changes level progress
    assert bca.get("/api/progress").get_json()["progress"]["levels"] == {}
    # a new attempt is reshuffled and resume works
    r1, x = start(bca, "mock", mid)
    r2, y = start(bca, "mock", mid)
    assert r1.status_code == 201 and r2.status_code == 200 and y["resumed"] and [q["id"] for q in x["questions"]] == [q["id"] for q in y["questions"]]


def test_mock_cannot_publish_without_enough_questions(admin):
    mid = admin.post("/api/admin/mock-tests", mock_body(question_count=150, question_categories=["Web Development"], courses=[])).get_json()["test"]["id"]
    r = admin.post("/api/admin/mock-tests/%d/status" % mid, {"status": "published"})
    assert r.status_code == 409 and "usable questions" in r.get_json()["error"]


# ------------------------------------------------------------------ reports / exports
def sheet(resp):
    assert resp.status_code == 200 and "spreadsheetml" in resp.mimetype
    ws = load_workbook(io.BytesIO(resp.data)).worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    return rows[0], rows[1:]


def populate(app):
    a = make_student(app, username="ann.a", email="ann@example.com", name="Ann A", course="BCA", institute="Alpha College")
    b = make_student(app, username="bob.b", email="bob@example.com", name="Bob B", course="B.Sc. IT", institute="Beta Institute")
    play(a, "level", 1)
    play(a, "level", 2, right=4)
    play(b, "level", 1, right=15)
    a.post("/api/save-feedback", {"rating": 5, "liked": "good", "problems": "", "suggestions": "", "comments": ""})
    b.post("/api/save-feedback", {"rating": 3, "liked": "", "problems": "slow", "suggestions": "", "comments": ""})
    return a, b


def test_member_and_feedback_excel_exports(app, admin):
    populate(app)
    head, rows = sheet(admin.get("/api/admin/export/members.xlsx"))
    assert head[:4] == ("User ID", "Username", "Full name", "Email") and len(rows) == 2
    by = {r[1]: r for r in rows}
    assert by["ann.a"][head.index("Tests attempted")] == 2 and by["ann.a"][head.index("Levels cleared")] == 1 and by["ann.a"][head.index("Star rating")] == 5
    assert "password" not in " ".join(str(h).lower() for h in head)
    head, rows = sheet(admin.get("/api/admin/export/members.xlsx?course=BCA"))
    assert [r[1] for r in rows] == ["ann.a"]
    head, rows = sheet(admin.get("/api/admin/export/feedback.xlsx"))
    assert "Star rating" in head and sorted(r[head.index("Star rating")] for r in rows) == [3, 5]


def test_reports_preview_equals_export_and_filters_apply(app, admin):
    populate(app)
    for kind in ("learners", "attempts", "level_completion", "questions", "progress", "test_performance", "courses_institutes", "feedback"):
        p = admin.get("/api/admin/reports/%s?per_page=100" % kind).get_json()
        head, rows = sheet(admin.get("/api/admin/reports/%s/export.xlsx" % kind))
        assert list(head) == p["headers"], kind
        assert len(rows) == p["total"], kind
    att = admin.get("/api/admin/reports/attempts?per_page=100").get_json()
    assert att["total"] == 3
    assert admin.get("/api/admin/reports/attempts?course=BCA").get_json()["total"] == 2
    assert admin.get("/api/admin/reports/attempts?course=BCA&level=2").get_json()["total"] == 1
    assert admin.get("/api/admin/reports/attempts?institute=beta").get_json()["total"] == 1
    assert admin.get("/api/admin/reports/attempts?status=failed").get_json()["total"] == 1
    assert admin.get("/api/admin/reports/attempts?from=2999-01-01").get_json()["total"] == 0
    head, rows = sheet(admin.get("/api/admin/reports/attempts/export.xlsx?course=BCA&level=2"))
    assert len(rows) == 1 and rows[0][head.index("Level / test")] == "Level 2"
    assert admin.get("/api/admin/reports/level_completion?level=1").get_json()["total"] == 2
    q = admin.get("/api/admin/reports/questions?category=Aptitude&per_page=100").get_json()
    assert q["total"] > 0 and all(r[2] == "Aptitude" for r in q["rows"])
    assert admin.get("/api/admin/reports/nonsense").status_code == 404
    # no duplicated attempt rows
    rows_ = admin.get("/api/admin/reports/attempts?per_page=100").get_json()["rows"]
    assert len({tuple(r) for r in rows_}) == len(rows_)


def test_report_permission(app, admin):
    from test_admin import new_admin, login_admin
    e, p = new_admin(admin, "limited", ["dashboard.view"], "noreports@example.com")
    c = login_admin(app, e, p)
    assert c.get("/api/admin/reports/learners/export.xlsx").status_code == 403 and c.get("/api/admin/export/members.xlsx").status_code == 403


def test_analytics_uses_real_records_and_filters(app, admin):
    empty = admin.get("/api/admin/analytics").get_json()
    assert empty["kpis"]["registered_students"] == 0 and empty["kpis"]["completed_tests"] == 0 and empty["kpis"]["average_performance"] is None
    assert empty["registration"]["labels"] == [] and sum(empty["courses"]["values"]) == 0
    populate(app)
    d = admin.get("/api/admin/analytics").get_json()
    k = d["kpis"]
    assert k["registered_students"] == 2 and k["active_students"] == 2 and k["completed_tests"] == 3 and k["total_attempts"] == 3
    assert k["levels_cleared"] == 2 and k["feedback_received"] == 2 and k["average_rating"] == 4.0
    assert k["average_performance"] == round((100.0 + 26.7 + 100.0) / 3, 1)
    assert dict(zip(d["courses"]["labels"], d["courses"]["values"])) == {"BCA": 1, "B.Sc. IT": 1}
    assert dict(zip(d["institutes"]["labels"], d["institutes"]["values"])) == {"Alpha College": 1, "Beta Institute": 1}
    assert d["ratings"]["values"] == [0, 0, 1, 0, 1] and d["results"]["passed"] == 2 and d["results"]["not_passed"] == 1
    assert dict(zip(d["level_completion"]["labels"], d["level_completion"]["values"])) == {"Level 1": 2}
    assert sum(d["activity"]["attempts"]) == 3 and sum(d["registration"]["new"]) == 2
    f = admin.get("/api/admin/analytics?course=BCA").get_json()["kpis"]
    assert f["registered_students"] == 1 and f["completed_tests"] == 2 and f["levels_cleared"] == 1 and f["feedback_received"] == 1 and f["average_rating"] == 5.0
    f = admin.get("/api/admin/analytics?level=2").get_json()["kpis"]
    assert f["completed_tests"] == 1 and f["levels_cleared"] == 0
    f = admin.get("/api/admin/analytics?from=2999-01-01&to=2999-12-31").get_json()
    assert f["kpis"]["completed_tests"] == 0 and f["kpis"]["feedback_received"] == 0 and f["kpis"]["average_rating"] is None and f["activity"]["labels"] == []
    f = admin.get("/api/admin/analytics?test_category=Mock%20tests").get_json()["kpis"]
    assert f["completed_tests"] == 0
    f = admin.get("/api/admin/analytics?institute=alpha").get_json()["kpis"]
    assert f["registered_students"] == 1


def test_overview_counts(admin, app):
    populate(app)
    s = admin.get("/api/admin/overview").get_json()["stats"]
    assert s["students"] == 2 and s["levels_total"] == 100 and s["levels_published"] == 100 and s["completed_tests"] == 3 and s["feedback"] == 2


def test_structured_feedback_questions_saved_validated_and_exported(app, admin):
    s = make_student(app, username="fb.user", email="fb@example.com")
    bad = [{"ease": 6}, {"recommend": 11}, {"time_limit": "huge"}, {"features": ["Hacking"]}, {"question_quality": "x"}]
    for extra in bad:
        assert s.post("/api/save-feedback", {"rating": 4, **extra}).status_code == 400, extra
    r = s.post("/api/save-feedback", {"rating": 4, "ease": 5, "question_quality": 4, "time_limit": "about_right", "recommend": 9,
                                       "features": ["Level Trail", "Progress", "Level Trail"], "liked": "Clean", "suggestions": "More levels"})
    assert r.status_code == 200
    rec = db.read()["user_feedback"][0]
    assert rec["ease"] == 5 and rec["recommend"] == 9 and rec["features"] == ["Level Trail", "Progress"]
    assert not {"explanations", "difficulty", "device"} & set(rec)                  # removed questions are not stored
    head, rows = sheet(admin.get("/api/admin/export/feedback.xlsx"))
    row = dict(zip(head, rows[0]))
    assert row["Ease of use (1-5)"] == 5 and row["Time limit"] == "about right" and row["Recommend (0-10)"] == 9 and row["Features used"] == "Level Trail, Progress"
    assert not {"Explanations (1-5)", "Difficulty", "Device"} & set(head)
    item = admin.get("/api/admin/feedback").get_json()["feedback"][0]
    assert item["recommend"] == 9 and item["features"] == "Level Trail, Progress"
    s2 = make_student(app, username="fb.two", email="fb2@example.com")                  # old-style submission still works
    assert s2.post("/api/save-feedback", {"rating": 5, "liked": "ok"}).status_code == 200
    assert len(admin.get("/api/admin/feedback").get_json()["feedback"]) == 2


def test_feedback_returns_user_to_the_page_they_came_from(app):
    s = make_student(app, username="back.u", email="back@example.com")
    page = s.get("/feedback?from=/progress").get_data(as_text=True)
    assert 'data-back="/progress"' in page and 'href="/progress"' in page and "10 quick questions" in page
    assert 'data-back="/result?attempt=7"' in s.get("/feedback?from=%2Fresult%3Fattempt%3D7").get_data(as_text=True)
    for evil in ("https://evil.example", "//evil.example", "javascript:alert(1)", "/feedback?from=/x"):
        html = s.get("/feedback?from=" + evil).get_data(as_text=True)
        assert 'data-back=""' in html and "evil.example" not in html, evil
    assert 'href="/dashboard"' in s.get("/feedback").get_data(as_text=True)             # no origin known -> dashboard
    # the redirect after submitting is the same safe path
    assert s.post("/api/save-feedback", {"rating": 5, "return_to": "https://evil.example"}).get_json()["redirect"] == "/dashboard"
    r = s.post("/api/save-feedback", {"rating": 5, "return_to": "/progress"})
    assert r.status_code == 409 and r.get_json()["redirect"] == "/progress"              # already submitted -> still sent back
    again = s.get("/feedback?from=/progress")
    assert again.status_code == 200 and "already shared your feedback" in again.get_data(as_text=True)


def test_feedback_redirect_after_first_submit(app):
    s = make_student(app, username="back.two", email="back2@example.com")
    r = s.post("/api/save-feedback", {"rating": 4, "return_to": "/result?attempt=3"})
    assert r.status_code == 200 and r.get_json()["redirect"] == "/result?attempt=3"
    assert make_student(app, username="back.three", email="back3@example.com").post("/api/save-feedback", {"rating": 4}).get_json()["redirect"] == "/dashboard"
