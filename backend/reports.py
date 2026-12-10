"""Report builders, Excel export and analytics aggregation. Everything is computed from stored records."""
import io
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .security import parse_iso, utcnow

REPORTS = {
    "learners": "Learner information",
    "attempts": "Test attempts",
    "level_completion": "Level completion",
    "questions": "Question bank",
    "progress": "Student progress",
    "test_performance": "Test performance",
    "courses_institutes": "Course & institute",
    "feedback": "Feedback & ratings",
}


class Filters:
    """Normalised report/analytics filters (all optional)."""

    def __init__(self, args):
        get = lambda k: (args.get(k) or "").strip()
        self.date_from, self.date_to = self._d(get("from")), self._d(get("to"))
        self.course, self.institute = get("course"), get("institute").lower()
        self.level = int(get("level")) if get("level").isdigit() else None
        self.test = int(get("test")) if get("test").isdigit() else None
        self.student = int(get("student")) if get("student").isdigit() else None
        self.status = get("status").lower()
        self.category = get("category")
        self.test_category = get("test_category")
        self.q = get("q").lower()

    @staticmethod
    def _d(s):
        try:
            return date.fromisoformat(s) if s else None
        except ValueError:
            return None

    def in_range(self, day):
        """day: 'YYYY-MM-DD' string (or ISO timestamp)."""
        if not (self.date_from or self.date_to):
            return True
        try:
            d = date.fromisoformat(str(day)[:10])
        except ValueError:
            return False
        return (not self.date_from or d >= self.date_from) and (not self.date_to or d <= self.date_to)


# ---------------------------------------------------------------- data access
def students(data, f):
    out = []
    for u in data["users"]:
        if f.course and u.get("course") != f.course:
            continue
        if f.institute and f.institute not in (u.get("institute") or "").lower():
            continue
        if f.category and u.get("category") != f.category:
            continue
        if f.student and u["id"] != f.student:
            continue
        out.append(u)
    return out


def attempt_rows(data, f=None, ids=None):
    """Unified list of completed attempts: legacy/level history + submitted mock attempts."""
    mocks = {m["id"]: m for m in data["mock_tests"]}
    rows = []
    for rec in data["user_progress"]:
        if ids is not None and rec["user_id"] not in ids:
            continue
        for a in rec["progress"].get("attempts", []):
            c, i, un = a.get("correct", 0), a.get("incorrect", 0), a.get("unattempted", 0)
            rows.append({"user_id": rec["user_id"], "kind": "level", "level": a.get("level"), "test_id": None,
                         "title": "Level %s" % a.get("level"), "date": str(a.get("date") or "")[:10],
                         "correct": c, "incorrect": i, "unattempted": un, "total": a.get("total") or (c + i + un),
                         "percent": float(a.get("percent", 0) or 0), "grade": a.get("grade", ""), "passed": bool(a.get("passed")),
                         "categories": ["Level assessments"], "attempt_id": a.get("attempt_id"), "time_taken": None})
    for a in data["attempts"]:
        if a["kind"] != "mock" or a["status"] != "submitted" or (ids is not None and a["user_id"] not in ids):
            continue
        r, m = a["result"], mocks.get(a["ref"], {})
        rows.append({"user_id": a["user_id"], "kind": "mock", "level": None, "test_id": a["ref"], "title": a["title"],
                     "date": a["submitted_at"][:10], "correct": r["correct"], "incorrect": r["incorrect"],
                     "unattempted": r["unattempted"], "total": r["total"], "percent": r["percent"], "grade": r["grade"],
                     "passed": r["passed"], "categories": ["Mock tests"] + list(m.get("question_categories") or []),
                     "attempt_id": a["id"], "time_taken": r.get("time_taken_seconds")})
    if f:
        rows = [x for x in rows if f.in_range(x["date"])
                and (f.level is None or x["level"] == f.level)
                and (f.test is None or x["test_id"] == f.test)
                and (not f.test_category or f.test_category in x["categories"])]
    return rows


def _by_user(rows):
    d = defaultdict(list)
    for r in rows:
        d[r["user_id"]].append(r)
    return d


def _feedback_by_user(data):
    return {fb["user_id"]: fb for fb in data["user_feedback"]}


def _avg(values):
    values = list(values)
    return round(sum(values) / len(values), 1) if values else None


def _fmt_dt(s):
    return (s or "")[:19].replace("T", " ")


# --------------------------------------------------------------- the reports
def build_report(data, kind, f):
    """Return (headers, rows) for a report type, honouring the filters."""
    users = students(data, f)
    ids = {u["id"] for u in users}
    umap = {u["id"]: u for u in users}
    fb = _feedback_by_user(data)
    if kind == "learners":
        att = _by_user(attempt_rows(data, None, ids))
        prog = {r["user_id"]: r["progress"] for r in data["user_progress"]}
        headers = ["User ID", "Username", "Full name", "Email", "Registered on", "Age group", "Course", "Category", "Institute type",
                   "Institute", "Account status", "Tests attempted", "Levels cleared", "Average score %", "Last activity", "Star rating"]
        rows = []
        for u in users:
            if f.status and u.get("status", "").lower() != f.status:
                continue
            if not f.in_range((u.get("created_at") or "")[:10]):
                continue
            mine = att.get(u["id"], [])
            cleared = sum(1 for v in prog.get(u["id"], {}).get("levels", {}).values() if v.get("passed"))
            last = max([x["date"] for x in mine] + [(u.get("last_login_at") or "")[:10]] or [""])
            rows.append([u["id"], u.get("username", ""), u["name"], u["email"], (u.get("created_at") or "")[:10],
                         "Under 18" if u.get("is_minor") else "18+", u.get("course", ""), u.get("category", ""), u.get("institute_type", ""),
                         u.get("institute", ""), u.get("status", ""), len(mine), cleared, _avg(x["percent"] for x in mine), last or "",
                         fb.get(u["id"], {}).get("rating")])
        return headers, rows
    if kind == "attempts":
        headers = ["User ID", "Name", "Course", "Institute", "Type", "Level / test", "Date", "Correct", "Incorrect", "Unattempted",
                   "Total questions", "Score %", "Grade", "Result", "Time taken (s)"]
        rows = []
        for a in sorted(attempt_rows(data, f, ids), key=lambda x: (x["date"], x["user_id"]), reverse=True):
            if f.status in ("passed", "failed") and a["passed"] != (f.status == "passed"):
                continue
            u = umap.get(a["user_id"], {})
            rows.append([a["user_id"], u.get("name", ""), u.get("course", ""), u.get("institute", ""), "Mock test" if a["kind"] == "mock" else "Level",
                         a["title"], a["date"], a["correct"], a["incorrect"], a["unattempted"], a["total"], a["percent"], a["grade"],
                         "Passed" if a["passed"] else "Not passed", a["time_taken"] if a["time_taken"] is not None else ""])
        return headers, rows
    if kind == "level_completion":
        headers = ["User ID", "Name", "Course", "Institute", "Level", "Cleared", "Best score %", "Attempts", "Last attempt"]
        rows = []
        for rec in data["user_progress"]:
            if rec["user_id"] not in ids:
                continue
            u = umap[rec["user_id"]]
            for lvl, info in sorted(rec["progress"].get("levels", {}).items(), key=lambda kv: int(kv[0])):
                if f.level is not None and int(lvl) != f.level:
                    continue
                if f.status in ("cleared", "not cleared") and bool(info.get("passed")) != (f.status == "cleared"):
                    continue
                if not f.in_range(info.get("lastDate") or "") and (f.date_from or f.date_to):
                    continue
                rows.append([u["id"], u["name"], u.get("course", ""), u.get("institute", ""), int(lvl),
                             "Yes" if info.get("passed") else "No", info.get("bestPercent", 0), info.get("attempts", 0), info.get("lastDate", "")])
        return headers, rows
    if kind == "questions":
        usage = Counter()
        right = Counter()
        for a in data["attempts"]:
            if a["status"] == "submitted" and a.get("review"):
                for item in a["review"]:
                    usage[item["id"]] += 1
                    if item.get("chosen") is not None and item["chosen"] == item.get("correct_index"):
                        right[item["id"]] += 1
        headers = ["Question ID", "Level", "Category", "Topic", "Difficulty", "Source", "Status", "Question", "Times asked", "Answered correctly %"]
        rows = []
        for q in data["question_bank"]:
            if f.level is not None and q.get("level") != f.level:
                continue
            if f.category and q.get("category") != f.category:
                continue
            if f.status and ("active" if q.get("active") else "inactive") != f.status:
                continue
            if f.q and f.q not in (q.get("qtext", "") + q.get("topic", "")).lower():
                continue
            n = usage.get(q["id"], 0)
            rows.append([q["id"], q.get("level") or "", q.get("category", ""), q.get("topic", ""), q.get("difficulty", ""), q.get("source", ""),
                         "Active" if q.get("active") else ("Needs review" if q.get("needs_review") else "Inactive"),
                         (q.get("qtext") or "").replace("\n", " ")[:300], n, round(right.get(q["id"], 0) / n * 100, 1) if n else ""])
        return headers, rows
    if kind == "progress":
        att = _by_user(attempt_rows(data, f, ids))
        prog = {r["user_id"]: r["progress"] for r in data["user_progress"]}
        headers = ["User ID", "Name", "Course", "Institute", "Levels cleared", "Highest level cleared", "Level attempts", "Mock attempts",
                   "Average score %", "Best score %", "Last activity"]
        rows = []
        for u in users:
            mine = att.get(u["id"], [])
            lv = [int(k) for k, v in prog.get(u["id"], {}).get("levels", {}).items() if v.get("passed")]
            if (f.date_from or f.date_to) and not mine:
                continue
            rows.append([u["id"], u["name"], u.get("course", ""), u.get("institute", ""), len(lv), max(lv) if lv else 0,
                         sum(1 for x in mine if x["kind"] == "level"), sum(1 for x in mine if x["kind"] == "mock"),
                         _avg(x["percent"] for x in mine), max((x["percent"] for x in mine), default=""), max((x["date"] for x in mine), default="")])
        return headers, rows
    if kind == "test_performance":
        groups = defaultdict(list)
        for a in attempt_rows(data, f, ids):
            groups[(a["kind"], a["title"])].append(a)
        headers = ["Type", "Level / test", "Attempts", "Students", "Average score %", "Highest score %", "Lowest score %", "Pass rate %"]
        rows = [["Mock test" if k == "mock" else "Level", t, len(v), len({x["user_id"] for x in v}), _avg(x["percent"] for x in v),
                 max(x["percent"] for x in v), min(x["percent"] for x in v), round(sum(1 for x in v if x["passed"]) / len(v) * 100, 1)]
                for (k, t), v in sorted(groups.items(), key=lambda kv: (kv[0][0], int(kv[0][1].split()[-1]) if kv[0][1].startswith("Level") else 0, kv[0][1]))]
        return headers, rows
    if kind == "courses_institutes":
        att = _by_user(attempt_rows(data, f, ids))
        groups = defaultdict(list)
        for u in users:
            groups[(u.get("course") or "(not set)", u.get("institute") or "(not set)")].append(u)
        headers = ["Course", "Institute", "Students", "Active accounts", "Tests attempted", "Average score %", "Average star rating"]
        rows = []
        for (course, inst), us in sorted(groups.items()):
            allatt = [a for u in us for a in att.get(u["id"], [])]
            rows.append([course, inst, len(us), sum(1 for u in us if u.get("status") == "active"), len(allatt),
                         _avg(a["percent"] for a in allatt), _avg(fb[u["id"]]["rating"] for u in us if u["id"] in fb)])
        return headers, rows
    if kind == "feedback":
        headers = ["User ID", "Name", "Email", "Course", "Institute", "Star rating", "Ease of use (1-5)", "Question quality (1-5)",
                   "Time limit", "Recommend (0-10)", "Features used", "What they liked", "Problems", "Suggestions", "Other comments", "Submitted at"]
        rows = []
        for item in sorted(data["user_feedback"], key=lambda x: x.get("submitted_at", ""), reverse=True):
            u = umap.get(item["user_id"])
            if not u or not f.in_range(item.get("submitted_at", "")):
                continue
            if f.status.isdigit() and item.get("rating") != int(f.status):
                continue
            text = " ".join(str(item.get(k, "")) for k in ("liked", "problems", "suggestions", "comments")).lower()
            if f.q and f.q not in text and f.q not in u["name"].lower():
                continue
            rows.append([u["id"], u["name"], u["email"], u.get("course", ""), u.get("institute", ""), item.get("rating"), item.get("ease"), item.get("question_quality"),
                         (item.get("time_limit") or "").replace("_", " "),
                         item.get("recommend"), ", ".join(item.get("features") or []), item.get("liked", ""),
                         item.get("problems", ""), item.get("suggestions", ""), item.get("comments", ""), _fmt_dt(item.get("submitted_at"))])
        return headers, rows
    raise KeyError(kind)


# --------------------------------------------------------------------- xlsx
def to_xlsx(sheet_name, headers, rows, title=None):
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name[:31]
    ws.append(headers)
    for row in rows:
        ws.append([("" if v is None else v) for v in row])
    head_fill = PatternFill("solid", fgColor="9381FF")
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = head_fill
        c.alignment = Alignment(vertical="center", wrap_text=True)
    ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = "A1:%s%d" % (get_column_letter(len(headers)), len(rows) + 1)
    for idx, h in enumerate(headers, 1):
        longest = max([len(str(h))] + [len(str(r[idx - 1])) for r in rows[:300] if idx - 1 < len(r)])
        ws.column_dimensions[get_column_letter(idx)].width = min(60, max(10, longest + 2))
    info = wb.create_sheet("About")
    info.append(["Report", title or sheet_name])
    info.append(["Generated (UTC)", utcnow().strftime("%Y-%m-%d %H:%M")])
    info.append(["Records", len(rows)])
    info.append(["Source", "Question Me live database"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ----------------------------------------------------------------- analytics
def _bucket(rows_dates, start, end):
    """Group ISO dates by day (short ranges) or month (long ranges)."""
    span = (end - start).days if start and end else 999
    fmt = (lambda d: d[:10]) if span <= 62 else (lambda d: d[:7])
    return Counter(fmt(d) for d in rows_dates if d), ("day" if span <= 62 else "month")


def analytics(data, f):
    users = students(data, f)
    ids = {u["id"] for u in users}
    today = date.today()
    f_to = f.date_to or today
    attempts = attempt_rows(data, f, ids)
    completed_ids = {a["attempt_id"] for a in attempts if a["attempt_id"]}
    started_open = sum(1 for a in data["attempts"] if a["user_id"] in ids and a["status"] == "in_progress" and f.in_range(a["started_at"][:10])
                       and (f.level is None or a.get("level") == f.level) and (f.test is None or (a["kind"] == "mock" and a["ref"] == f.test)))
    reg_users = [u for u in users if (not f.date_to or (u.get("created_at") or "")[:10] <= f.date_to.isoformat())]
    window_start = f.date_from or (today - timedelta(days=30))
    active_ids = set()
    for u in users:
        if u.get("status") == "active" and (u.get("last_login_at") or "")[:10] >= window_start.isoformat():
            active_ids.add(u["id"])
    for a in attempts:
        if a["date"] >= window_start.isoformat():
            active_ids.add(a["user_id"])
    active_ids &= {u["id"] for u in users if u.get("status") == "active"}
    prog = {r["user_id"]: r["progress"] for r in data["user_progress"]}
    cleared = 0
    per_level = Counter()
    for uid_ in ids:
        for lvl, info in prog.get(uid_, {}).get("levels", {}).items():
            if info.get("passed") and (f.level is None or int(lvl) == f.level) and (not (f.date_from or f.date_to) or f.in_range(info.get("lastDate") or "")):
                cleared += 1
                per_level[int(lvl)] += 1
    fb_all = [x for x in data["user_feedback"] if x["user_id"] in ids and f.in_range(x.get("submitted_at", ""))]
    ratings = Counter(x["rating"] for x in fb_all)
    # registration growth
    reg_in_range = [u for u in users if f.in_range((u.get("created_at") or "")[:10])]
    reg_counts, reg_unit = _bucket([(u.get("created_at") or "")[:10] for u in reg_in_range], f.date_from or (today - timedelta(days=365)), f_to)
    reg_series = sorted(reg_counts.items())
    running, cumulative = 0, []
    before = sum(1 for u in users if f.date_from and (u.get("created_at") or "")[:10] < f.date_from.isoformat())
    running = before
    for label, n in reg_series:
        running += n
        cumulative.append(running)
    act_counts, act_unit = _bucket([a["date"] for a in attempts], f.date_from or (today - timedelta(days=365)), f_to)
    course_counts = Counter(u.get("course") or "(not set)" for u in users)
    inst_counts = Counter(u.get("institute") or "(not set)" for u in users)
    top_inst = inst_counts.most_common(10)
    other = sum(inst_counts.values()) - sum(n for _, n in top_inst)
    if other:
        top_inst.append(("Others", other))
    per_student = defaultdict(list)
    for a in attempts:
        per_student[a["user_id"]].append(a["percent"])
    dist = Counter()
    for vals in per_student.values():
        avg = sum(vals) / len(vals)
        dist["0–39%" if avg < 40 else "40–59%" if avg < 60 else "60–74%" if avg < 75 else "75–89%" if avg < 90 else "90–100%"] += 1
    grades = Counter(a["grade"] for a in attempts if a["grade"])
    levels_sorted = sorted(per_level.items())
    return {
        "filters_applied": bool(f.date_from or f.date_to or f.course or f.institute or f.level or f.test_category),
        "kpis": {
            "registered_students": len(reg_users), "active_students": len(active_ids), "total_attempts": len(attempts) + started_open,
            "completed_tests": len(attempts), "levels_cleared": cleared,
            "average_performance": _avg(a["percent"] for a in attempts), "feedback_received": len(fb_all),
            "average_rating": _avg(x["rating"] for x in fb_all),
        },
        "registration": {"unit": reg_unit, "labels": [k for k, _ in reg_series], "new": [n for _, n in reg_series], "cumulative": cumulative},
        "activity": {"unit": act_unit, "labels": sorted(act_counts), "attempts": [act_counts[k] for k in sorted(act_counts)]},
        "courses": {"labels": [k for k, _ in course_counts.most_common()], "values": [n for _, n in course_counts.most_common()]},
        "institutes": {"labels": [k for k, _ in top_inst], "values": [n for _, n in top_inst]},
        "level_completion": {"labels": ["Level %d" % k for k, _ in levels_sorted], "values": [n for _, n in levels_sorted]},
        "performance": {"labels": ["0–39%", "40–59%", "60–74%", "75–89%", "90–100%"], "values": [dist.get(k, 0) for k in ["0–39%", "40–59%", "60–74%", "75–89%", "90–100%"]]},
        "results": {"passed": sum(1 for a in attempts if a["passed"]), "not_passed": sum(1 for a in attempts if not a["passed"]),
                    "grades": {g: grades.get(g, 0) for g in ["A+", "A", "B", "C", "F"]}},
        "ratings": {"labels": ["1★", "2★", "3★", "4★", "5★"], "values": [ratings.get(i, 0) for i in range(1, 6)]},
    }
