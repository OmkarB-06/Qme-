"""Server-side test engine: question selection, shuffling, timing, scoring and progress mirroring.

The browser never receives the answer key while a test is running. Questions are drawn and
shuffled on the server for every new attempt, the order is stored with the attempt (so a resumed
attempt restores it), and scoring is done here, not in JavaScript.
"""
import random
from datetime import timedelta

from . import db
from .levels import grade_for
from .security import iso, parse_iso, utcnow

_rng = random.SystemRandom()
GRACE_SECONDS = 3   # tolerance for network latency when the timer reaches zero


class EngineError(Exception):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


# ---------------------------------------------------------------- questions
def question_usable(q):
    opts = q.get("opts") or []
    ci = q.get("correct_index")
    return bool(q.get("active")) and len(opts) >= 2 and isinstance(ci, int) and 0 <= ci < len(opts) and bool(q.get("qtext"))


def level_pool_stats(data, level):
    """Return (assigned_ids, topup_ids) of usable questions for a level."""
    assigned = [q["id"] for q in data["question_bank"] if question_usable(q) and q.get("level") == level["number"]]
    diff = level.get("difficulty", "Mixed")
    others = [q["id"] for q in data["question_bank"]
              if question_usable(q) and q.get("level") != level["number"] and (diff == "Mixed" or q.get("difficulty") == diff)]
    return assigned, others


def level_capacity(data, level):
    assigned, others = level_pool_stats(data, level)
    return len(assigned) + len(others)


def pick_level_questions(data, level):
    count = level["question_count"]
    assigned, others = level_pool_stats(data, level)
    if len(assigned) >= count:
        chosen = _rng.sample(assigned, count)
    else:
        chosen = list(assigned) + _rng.sample(others, min(len(others), count - len(assigned)))
    if len(chosen) < count:
        raise EngineError("not_enough_questions", "This level does not have enough questions yet. Please try another level.", 409)
    _rng.shuffle(chosen)       # fresh random order for every new attempt
    return chosen


def mock_pool(data, mock):
    cats = [c.lower() for c in mock.get("question_categories") or []]
    diff = mock.get("difficulty", "Mixed")
    return [q["id"] for q in data["question_bank"]
            if question_usable(q) and (not cats or q.get("category", "").lower() in cats)
            and (diff == "Mixed" or q.get("difficulty") == diff)]


def pick_mock_questions(data, mock):
    pool = mock_pool(data, mock)
    if len(pool) < mock["question_count"]:
        raise EngineError("not_enough_questions", "This test does not have enough questions yet.", 409)
    chosen = _rng.sample(pool, mock["question_count"])
    _rng.shuffle(chosen)
    return chosen


def _bank_index(data):
    return {q["id"]: q for q in data["question_bank"]}


# ----------------------------------------------------------------- unlocking
def published_levels(data):
    return sorted((lv for lv in data["levels"] if lv.get("status") == "published"), key=lambda lv: lv["number"])


def level_state_map(data, user_id):
    """Return {level_number: 'locked'|'available'|'passed'|'unavailable'} for the published levels.

    A level unlocks when the previous *published, available* level has been passed.
    """
    uid_ = db.uid(user_id)
    rec = next((p for p in data["user_progress"] if p["user_id"] == uid_), None)
    levels = rec["progress"].get("levels", {}) if rec else {}
    out, prev_passed = {}, True
    for lv in published_levels(data):
        if not lv.get("available", True):
            out[lv["number"]] = "unavailable"
            continue
        if levels.get(str(lv["number"]), {}).get("passed"):
            out[lv["number"]] = "passed"
            prev_passed = True
        elif prev_passed:
            out[lv["number"]] = "available"
            prev_passed = False
        else:
            out[lv["number"]] = "locked"
    return out


def mock_visible_to(mock, user, now=None):
    now = now or utcnow()
    if mock.get("status") != "published":
        return False
    start, end = parse_iso(mock.get("available_from")), parse_iso(mock.get("available_until"))
    if start and now < start:
        return False
    if end and now > end:
        return False
    courses = mock.get("courses") or []
    cats = mock.get("student_categories") or []
    if courses and user.get("course") not in courses:
        return False
    if cats and user.get("category") not in cats:
        return False
    return True


# ------------------------------------------------------------------ attempts
def _find_attempt(data, attempt_id, user_id):
    attempt_id, user_id = db.uid(attempt_id), db.uid(user_id)
    a = next((x for x in data["attempts"] if x["id"] == attempt_id), None)
    if not a or a["user_id"] != user_id:
        raise EngineError("not_found", "Attempt not found.", 404)
    return a


def _config_for_level(level):
    return {"question_count": level["question_count"], "time_limit_minutes": level["time_limit_minutes"],
            "passing_percent": level.get("passing_percent", 40), "marks_per_question": 1, "negative_marks": 0}


def _config_for_mock(mock):
    return {"question_count": mock["question_count"], "time_limit_minutes": mock["duration_minutes"],
            "passing_percent": mock.get("passing_percent", 40), "marks_per_question": mock.get("marks_per_question", 1),
            "negative_marks": mock.get("negative_marks", 0)}


def start_attempt(data, user, kind, ref):
    """Start (or resume) an attempt inside an open transaction. Returns (attempt, resumed)."""
    finalize_expired(data, user_id=user["id"])
    now = utcnow()
    if kind == "level":
        level = next((lv for lv in data["levels"] if lv["number"] == ref), None)
        if not level or level.get("status") != "published" or not level.get("available", True):
            raise EngineError("unavailable", "This level is not available.", 404)
        if level_state_map(data, user["id"]).get(level["number"]) not in ("available", "passed"):
            raise EngineError("locked", "Complete the previous level to unlock this one.", 403)
        title, config = "Level %d — %s" % (level["number"], level["name"]), _config_for_level(level)
    elif kind == "mock":
        mock = next((m for m in data["mock_tests"] if m["id"] == ref), None)
        if not mock or not mock_visible_to(mock, user, now):
            raise EngineError("unavailable", "This mock test is not available to you.", 404)
        title, config = mock["name"], _config_for_mock(mock)
    else:
        raise EngineError("bad_request", "Unknown test type.", 400)

    existing = next((a for a in data["attempts"] if a["user_id"] == user["id"] and a["status"] == "in_progress"
                     and a["kind"] == kind and a["ref"] == ref), None)
    if existing:
        return existing, True          # resume: same stored question order

    if kind == "level":
        qids = pick_level_questions(data, level)
    else:
        qids = pick_mock_questions(data, mock)
    attempt = {
        "id": db.next_counter(data, "attempts"), "user_id": user["id"], "kind": kind, "ref": ref,
        "level": ref if kind == "level" else None, "title": title, "question_ids": qids, "answers": {},
        "current_index": 0, "started_at": iso(now), "deadline_at": iso(now + timedelta(minutes=config["time_limit_minutes"])),
        "submitted_at": None, "status": "in_progress", "auto_submitted": False, "config": config,
        "total_marks": config["question_count"] * config["marks_per_question"], "result": None, "review": None,
    }
    data["attempts"].append(attempt)
    return attempt, False


def public_attempt(data, attempt):
    """Payload for the test page. Never includes correct answers or explanations."""
    bank = _bank_index(data)
    questions = []
    for qid in attempt["question_ids"]:
        q = bank.get(qid, {})
        questions.append({"id": qid, "qtext": q.get("qtext", ""), "code": q.get("code"), "opts": q.get("opts", []),
                          "category": q.get("category", ""), "topic": q.get("topic", ""), "difficulty": q.get("difficulty", "")})
    cfg = attempt["config"]
    return {
        "id": attempt["id"], "kind": attempt["kind"], "level": attempt.get("level"), "title": attempt["title"],
        "status": attempt["status"], "question_count": cfg["question_count"], "time_limit_minutes": cfg["time_limit_minutes"],
        "marks_per_question": cfg["marks_per_question"], "negative_marks": cfg["negative_marks"],
        "started_at": attempt["started_at"], "deadline_at": attempt["deadline_at"], "server_now": iso(),
        "current_index": attempt.get("current_index", 0), "answers": attempt["answers"], "questions": questions,
    }


def save_answer(data, user_id, attempt_id, index, choice, current_index=None):
    attempt = _find_attempt(data, attempt_id, user_id)
    if attempt["status"] != "in_progress":
        raise EngineError("closed", "This test has already been submitted.", 409)
    deadline = parse_iso(attempt["deadline_at"])
    if utcnow() > deadline + timedelta(seconds=GRACE_SECONDS):
        # Grade now and return a marker; raising here would roll the transaction back and lose the submission.
        submit_attempt(data, user_id, attempt_id, auto=True)
        return "expired"
    n = len(attempt["question_ids"])
    if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < n:
        raise EngineError("bad_request", "Invalid question number.", 400)
    bank = _bank_index(data)
    q = bank.get(attempt["question_ids"][index], {})
    if choice is None:
        attempt["answers"].pop(str(index), None)
    else:
        if not isinstance(choice, int) or isinstance(choice, bool) or not 0 <= choice < len(q.get("opts", [])):
            raise EngineError("bad_request", "Invalid option.", 400)
        attempt["answers"][str(index)] = choice
    if isinstance(current_index, int) and 0 <= current_index < n:
        attempt["current_index"] = current_index
    return None


def save_position(data, user_id, attempt_id, current_index):
    attempt = _find_attempt(data, attempt_id, user_id)
    if attempt["status"] == "in_progress" and isinstance(current_index, int) and 0 <= current_index < len(attempt["question_ids"]):
        attempt["current_index"] = current_index
    return attempt


def _grade(data, attempt):
    bank = _bank_index(data)
    cfg = attempt["config"]
    correct = incorrect = unattempted = 0
    review = []
    for i, qid in enumerate(attempt["question_ids"]):
        q = bank.get(qid, {})
        chosen = attempt["answers"].get(str(i))
        right = q.get("correct_index")
        if chosen is None:
            unattempted += 1
        elif chosen == right:
            correct += 1
        else:
            incorrect += 1
        review.append({"id": qid, "qtext": q.get("qtext", ""), "code": q.get("code"), "opts": q.get("opts", []),
                       "category": q.get("category", ""), "topic": q.get("topic", ""), "difficulty": q.get("difficulty", ""),
                       "correct_index": right, "explanation": q.get("explanation", ""), "chosen": chosen})
    total = cfg["question_count"]
    marks = max(0.0, correct * cfg["marks_per_question"] - incorrect * cfg["negative_marks"])
    total_marks = total * cfg["marks_per_question"]
    percent = round(marks / total_marks * 100, 1) if total_marks else 0.0
    return review, {
        "correct": correct, "incorrect": incorrect, "unattempted": unattempted, "total": total,
        "marks": round(marks, 2), "total_marks": total_marks, "percent": percent, "grade": grade_for(percent),
        "passed": percent >= cfg["passing_percent"],
    }


def submit_attempt(data, user_id, attempt_id, auto=False):
    """Grade an attempt (idempotent) and mirror level attempts into the learner's progress record."""
    attempt = _find_attempt(data, attempt_id, user_id)
    if attempt["status"] != "in_progress":
        return attempt
    review, result = _grade(data, attempt)
    now = utcnow()
    started = parse_iso(attempt["started_at"])
    result["time_taken_seconds"] = max(0, int((min(now, parse_iso(attempt["deadline_at"])) - started).total_seconds()))
    attempt.update({"status": "submitted", "submitted_at": iso(now), "auto_submitted": bool(auto), "result": result, "review": review})
    if attempt["kind"] == "level":
        _mirror_progress(data, attempt)
    return attempt


def _mirror_progress(data, attempt):
    """Keep the long-standing progress structure (levels/attempts) up to date for existing pages."""
    rec = db.progress_record(data, attempt["user_id"])
    prog, res, lvl = rec["progress"], attempt["result"], attempt["level"]
    date_str = attempt["submitted_at"][:10]
    prog["attempts"].append({
        "level": lvl, "date": date_str, "correct": res["correct"], "incorrect": res["incorrect"],
        "unattempted": res["unattempted"], "percent": res["percent"], "grade": res["grade"], "passed": res["passed"],
        "total": res["total"], "time_limit_minutes": attempt["config"]["time_limit_minutes"], "attempt_id": attempt["id"],
        "submitted_at": attempt["submitted_at"], "kind": "level",
    })
    info = prog["levels"].get(str(lvl)) or {"bestPercent": 0, "bestCorrect": 0, "bestIncorrect": 0, "attempts": 0, "passed": False}
    info["attempts"] = int(info.get("attempts", 0)) + 1
    info["lastDate"] = date_str
    if res["percent"] >= info.get("bestPercent", 0):
        info.update({"bestPercent": res["percent"], "bestCorrect": res["correct"], "bestIncorrect": res["incorrect"],
                     "bestTotal": res["total"]})
    if res["passed"]:
        info["passed"] = True
    prog["levels"][str(lvl)] = info
    rec["updated_at"] = iso()


def has_expired(data, user_id=None):
    """Cheap read-only check so callers only open a write transaction when something must be finalised."""
    now = utcnow()
    uid_ = db.uid(user_id) if user_id is not None else None
    return any(a["status"] == "in_progress" and (uid_ is None or a["user_id"] == uid_)
               and now > parse_iso(a["deadline_at"]) + timedelta(seconds=GRACE_SECONDS) for a in data["attempts"])


def finalize_expired(data, user_id=None):
    """Auto-submit in-progress attempts whose deadline has passed. Returns the number finalized."""
    now = utcnow()
    count = 0
    for a in list(data["attempts"]):
        if a["status"] != "in_progress" or (user_id is not None and a["user_id"] != db.uid(user_id)):
            continue
        if now > parse_iso(a["deadline_at"]) + timedelta(seconds=GRACE_SECONDS):
            submit_attempt(data, a["user_id"], a["id"], auto=True)
            count += 1
    return count


def result_payload(attempt):
    if attempt["status"] != "submitted":
        raise EngineError("not_submitted", "Submit the test to see the result.", 409)
    return {"id": attempt["id"], "kind": attempt["kind"], "ref": attempt["ref"], "level": attempt.get("level"), "title": attempt["title"],
            "submitted_at": attempt["submitted_at"], "auto_submitted": attempt.get("auto_submitted", False),
            "config": attempt["config"], "result": attempt["result"], "review": attempt["review"]}


def get_attempt(data, user_id, attempt_id):
    return _find_attempt(data, attempt_id, user_id)
