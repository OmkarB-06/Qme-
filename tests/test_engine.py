from datetime import timedelta

from backend import db, levels as L
from backend.security import iso, utcnow
from conftest import ADULT, Client, bank, make_student, pass_levels, play, start


def test_level_rule_defaults():
    for n in range(1, 11):
        assert L.default_rules(n) == {"question_count": 15, "time_limit_minutes": 15}
    for n in (11, 12, 50, 100):
        assert L.default_rules(n) == {"question_count": 30, "time_limit_minutes": 30}


def test_migrated_levels_follow_the_rules_and_are_all_playable(app):
    lv = db.read()["levels"]
    assert len(lv) == 100
    for l in lv:
        want = L.default_rules(l["number"])
        assert (l["question_count"], l["time_limit_minutes"]) == (want["question_count"], want["time_limit_minutes"]), l["number"]
        assert l["status"] == "published"


def test_engine_uses_rules_for_every_tier(student):
    """Levels 1-10: 15 questions / 15 min; level 11 onward: 30 / 30 -- enforced by the real engine."""
    from backend.security import parse_iso
    pass_levels(student, 9)                      # genuinely clear levels 1-9 so level 10 unlocks
    with db.transaction() as d:                  # unlock further levels directly to keep the test fast
        levels = d["user_progress"][0]["progress"]["levels"]
        for i in range(10, 60):
            levels[str(i)] = {"passed": True, "bestPercent": 100, "attempts": 1}
    for n in (1, 10, 11, 20, 21, 60):
        r, a = start(student, "level", n)
        assert r.status_code == 201, (n, r.get_json())
        count, minutes = (15, 15) if n <= 10 else (30, 30)
        assert (a["question_count"], a["time_limit_minutes"], len(a["questions"])) == (count, minutes, count), n
        ids = [q["id"] for q in a["questions"]]
        assert len(ids) == len(set(ids)), "duplicate question inside one attempt"
        assert abs((parse_iso(a["deadline_at"]) - parse_iso(a["started_at"])).total_seconds() - minutes * 60) < 2
        student.post("/api/attempts/%d/submit" % a["id"])


def test_answer_key_never_sent_before_submission(student):
    r, a = start(student, "level", 1)
    blob = r.get_data(as_text=True)
    assert "correct_index" not in blob and "explanation" not in blob
    assert "correct_index" not in student.get("/api/attempts/%d" % a["id"]).get_data(as_text=True)
    assert student.get("/api/attempts/%d/result" % a["id"]).status_code == 409
    assert "correct_index" not in student.get("/api/progress").get_data(as_text=True)


def test_shuffle_each_new_attempt_and_same_question_set(student):
    orders, sets = [], []
    for _ in range(4):
        a, res = play(student, "level", 1, right=0)           # level 1 has exactly 15 curated questions
        orders.append([q["id"] for q in a["questions"]])
        sets.append(set(orders[-1]))
    assert all(len(o) == 15 for o in orders) and all(s == sets[0] for s in sets)
    assert len({tuple(o) for o in orders}) >= 3, "orders should differ between new attempts"


def test_answer_question_association_preserved_under_shuffle(student):
    r, a = start(student, "level", 1)
    b = bank()
    for q in a["questions"]:
        assert q["qtext"] == b[q["id"]]["qtext"] and q["opts"] == b[q["id"]]["opts"]


def test_resume_restores_order_answers_and_position(student):
    r1, a1 = start(student, "level", 1)
    student.put("/api/attempts/%d/answer" % a1["id"], {"index": 3, "choice": 2, "current_index": 3})
    student.put("/api/attempts/%d/answer" % a1["id"], {"index": 5, "choice": 1, "current_index": 7})
    r2, a2 = start(student, "level", 1)
    assert r2.status_code == 200 and a2["resumed"] and a2["id"] == a1["id"]
    assert [q["id"] for q in a2["questions"]] == [q["id"] for q in a1["questions"]]
    assert a2["answers"] == {"3": 2, "5": 1} and a2["current_index"] == 7
    assert len(db.read()["attempts"]) == 1                                   # no second attempt was created
    assert student.post("/api/attempts/%d/submit" % a1["id"]).status_code == 200
    r3, a3 = start(student, "level", 1)                                       # a genuinely new attempt after submission
    assert r3.status_code == 201 and a3["id"] != a1["id"] and not a3["resumed"]


def test_scoring_is_accurate(student):
    a, res = play(student, "level", 1, right=9, wrong=4)         # 9 right, 4 wrong, 2 unanswered
    r = res["result"]
    assert (r["correct"], r["incorrect"], r["unattempted"], r["total"]) == (9, 4, 2, 15)
    assert r["percent"] == 60.0 and r["grade"] == "B" and r["passed"] is True
    assert sum(1 for x in res["review"] if x["chosen"] == x["correct_index"]) == 9
    assert all(x["explanation"] is not None for x in res["review"])
    a, res = play(student, "level", 2, right=5)                    # 5/15 = 33.3% -> not passed, grade F
    assert res["result"]["passed"] is False and res["result"]["grade"] == "F" and res["result"]["percent"] == 33.3


def test_level_unlock_chain_and_history(student):
    assert student.post("/api/attempts", {"kind": "level", "ref": 3}).status_code == 403
    a, res = play(student, "level", 1, right=3)                    # fail
    assert student.post("/api/attempts", {"kind": "level", "ref": 2}).status_code == 403
    play(student, "level", 1)                                       # pass
    assert student.post("/api/attempts", {"kind": "level", "ref": 2}).status_code == 201
    prog = student.get("/api/progress").get_json()["progress"]
    assert prog["levels"]["1"]["passed"] and prog["levels"]["1"]["attempts"] == 2 and len(prog["attempts"]) == 2
    hist = student.get("/api/history").get_json()["history"]
    assert len(hist) == 2 and {h["percent"] for h in hist} == {20.0, 100.0}


def test_timer_is_enforced_by_server(student):
    r, a = start(student, "level", 1)
    student.put("/api/attempts/%d/answer" % a["id"], {"index": 0, "choice": bank()[a["questions"][0]["id"]]["correct_index"], "current_index": 0})
    with db.transaction() as d:
        d["attempts"][0]["deadline_at"] = iso(utcnow() - timedelta(seconds=30))
    r = student.put("/api/attempts/%d/answer" % a["id"], {"index": 1, "choice": 0})
    assert r.status_code == 410 and "/result" in r.get_json()["redirect"]
    rec = db.read()["attempts"][0]
    assert rec["status"] == "submitted" and rec["auto_submitted"] and rec["result"]["correct"] == 1 and rec["result"]["unattempted"] == 14
    assert db.get_user_progress(1)["attempts"][-1]["attempt_id"] == a["id"]


def test_expired_attempt_finalised_on_next_visit(student):
    r, a = start(student, "level", 1)
    with db.transaction() as d:
        d["attempts"][0]["deadline_at"] = iso(utcnow() - timedelta(minutes=2))
    d = student.get("/api/attempts/%d" % a["id"]).get_json()
    assert d["status"] == "submitted" and d["redirect"].startswith("/result")
    assert student.get("/api/attempts/%d/result" % a["id"]).get_json()["auto_submitted"] is True


def test_attempts_are_private_to_their_owner(app, student):
    r, a = start(student, "level", 1)
    other = make_student(app, username="other.u", email="other@example.com")
    assert other.get("/api/attempts/%d" % a["id"]).status_code == 404
    assert other.put("/api/attempts/%d/answer" % a["id"], {"index": 0, "choice": 0}).status_code == 404
    assert other.post("/api/attempts/%d/submit" % a["id"]).status_code == 404
    assert other.get("/api/attempts/%d/result" % a["id"]).status_code == 404


def test_invalid_inputs(student):
    r, a = start(student, "level", 1)
    for bad in ({"index": -1, "choice": 0}, {"index": 99, "choice": 0}, {"index": "x", "choice": 0}, {"index": 0, "choice": 9}, {"index": 0, "choice": "a"}):
        assert student.put("/api/attempts/%d/answer" % a["id"], bad).status_code == 400, bad
    assert student.post("/api/attempts", {"kind": "level", "ref": "1"}).status_code == 400
    assert student.post("/api/attempts", {"kind": "level", "ref": 9999}).status_code == 404
    assert student.get("/test?level=abc").status_code == 404


def test_double_submit_is_idempotent(student):
    r, a = start(student, "level", 1)
    assert student.post("/api/attempts/%d/submit" % a["id"]).status_code == 200
    assert student.post("/api/attempts/%d/submit" % a["id"]).status_code == 200
    assert len(db.get_user_progress(1)["attempts"]) == 1


def test_trail_only_lists_published_levels(student):
    assert student.get("/api/trail").get_json()["total"] == 100
    with db.transaction() as d:
        for l in d["levels"]:
            if l["number"] in (2, 3):
                l["status"] = "unpublished"
            if l["number"] == 4:
                l["status"] = "draft"
    t = student.get("/api/trail").get_json()
    nums = [x["number"] for x in t["levels"]]
    assert 2 not in nums and 3 not in nums and 4 not in nums and t["total"] == 97
    assert student.post("/api/attempts", {"kind": "level", "ref": 2}).status_code == 404
    pass_levels(student, 1)
    states = {x["number"]: x["state"] for x in student.get("/api/trail").get_json()["levels"]}
    assert states[5] == "available"                  # level 5 unlocks after 1 because 2-4 are not published
