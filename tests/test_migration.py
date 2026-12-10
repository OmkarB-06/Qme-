import glob
import json
import os

from backend import db
from backend.app import create_app
from conftest import Client

OLD_HASH = None


def legacy_file(path):
    from werkzeug.security import generate_password_hash
    global OLD_HASH
    OLD_HASH = generate_password_hash("OldPassw0rd!x")
    data = {
        "users": [
            {"id": 1, "name": "Old User", "email": "old@example.com", "password_hash": OLD_HASH, "created_at": "2025-01-10T08:00:00+00:00",
             "reset_token_hash": None, "reset_token_expires": None, "course": "BCA", "category": "College / University", "institute": "Old College", "institute_type": "Affiliated College"},
            {"id": 2, "name": "Second Person", "email": "second@example.com", "password_hash": OLD_HASH, "created_at": "2025-02-11T08:00:00+00:00",
             "reset_token_hash": None, "reset_token_expires": None, "course": "B.Sc. IT", "category": "Training Institute", "institute": "Coach Hub", "institute_type": "Coaching Institute"},
        ],
        "next_id": 3,
        "user_reasons": [{"user_id": 1, "reasons": ["To improve my logical thinking"], "other_reason": "", "submitted_at": "2025-01-10T09:00:00+00:00"}],
        "user_feedback": [{"user_id": 1, "rating": 4, "liked": "Nice", "problems": "", "suggestions": "More levels", "comments": "", "submitted_at": "2025-03-01T09:00:00+00:00"}],
        "user_progress": [{"user_id": 1, "progress": {"levels": {"1": {"bestPercent": 80, "bestCorrect": 12, "bestIncorrect": 3, "attempts": 2, "passed": True, "lastDate": "2025-02-01"}},
                                                      "attempts": [{"level": 1, "date": "2025-01-20", "correct": 7, "incorrect": 8, "unattempted": 0, "percent": 46.7, "grade": "C", "passed": True},
                                                                   {"level": 1, "date": "2025-02-01", "correct": 12, "incorrect": 3, "unattempted": 0, "percent": 80, "grade": "A", "passed": True}]},
                           "updated_at": "2025-02-01T10:00:00+00:00"}],
        "user_profiles": [{"user_id": 1, "name": "Old User", "bio": "Hello bio", "updated_at": "2025-01-11T00:00:00+00:00"}],
        "admin_content": {
            "questions": [{"id": 1, "question": "Legacy free-text question?", "category": "Aptitude", "topic": "Misc", "difficulty": "Easy", "answer": "42", "explanation": "because", "status": "Published"}],
            "categories": [{"id": 1, "name": "Aptitude"}], "materials": [{"id": 1, "title": "Cheat sheet"}],
            "tests": [{"id": 1, "title": "Legacy Weekly Test", "description": "old", "category": "Aptitude", "question_count": 10, "duration": 20, "passing_percent": 50, "status": "Published"}],
            "notifications": [{"id": 1, "title": "Legacy announcement", "message": "Welcome back everyone", "audience": "All learners", "status": "Published", "created_at": "2025-03-02T10:00:00+00:00"}],
            "activity_logs": [{"id": 1, "actor": "old-admin", "action": "Something", "detail": "x", "at": "2025-03-03T00:00:00+00:00"}],
            "admin_members": [{"id": 1, "name": "Old Admin", "email": "oldadmin@example.com", "role": "admin", "password_hash": OLD_HASH, "active": True},
                              {"id": 2, "name": "Analyst", "email": "analyst@example.com", "role": "analyst", "password_hash": OLD_HASH, "active": True}],
            "level_settings": {},
        },
    }
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    return data


def test_existing_data_is_preserved_by_migration(tmp_path, monkeypatch):
    from backend import config
    monkeypatch.setattr(config, "MAIL_BACKEND", "file")
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    original = legacy_file(str(tmp_path / "users.json"))
    app = create_app(data_dir=str(tmp_path), secret_key="x" * 40)
    new = db.read()
    # backup written before migrating
    assert glob.glob(str(tmp_path / "users.json.bak-v1-*"))
    assert new["schema_version"] == 6 and [h["version"] for h in new["migration_history"]] == [2, 3, 4, 5, 6]
    # users, feedback, reasons, profiles, progress are untouched
    assert [u["email"] for u in new["users"]] == ["old@example.com", "second@example.com"]
    assert all(u["password_hash"] == OLD_HASH for u in new["users"])
    assert new["user_feedback"] == original["user_feedback"] and new["user_reasons"] == original["user_reasons"]
    assert new["user_progress"] == original["user_progress"] and new["user_profiles"] == original["user_profiles"]
    assert new["next_id"] == 3
    assert {u["username"] for u in new["users"]} == {"old", "second"} and all(u["status"] == "active" and u["login_count"] == 1 for u in new["users"])
    # legacy admin content is kept AND carried into the new stores
    assert new["admin_content"]["questions"] == original["admin_content"]["questions"] and new["admin_content"]["tests"] == original["admin_content"]["tests"]
    legacy_q = [q for q in new["question_bank"] if q.get("legacy_id") == 1][0]
    assert legacy_q["needs_review"] and not legacy_q["active"] and legacy_q["legacy_answer"] == "42"
    assert [m["name"] for m in new["mock_tests"]] == ["Legacy Weekly Test"] and new["mock_tests"][0]["duration_minutes"] == 20
    assert new["notifications"][0]["title"] == "Legacy announcement" and new["notifications"][0]["audience"] == {"type": "all"}
    roles = {m["email"]: m["role"] for m in new["admin_content"]["admin_members"]}
    assert roles == {"oldadmin@example.com": "manager", "analyst@example.com": "limited"}
    analyst = [m for m in new["admin_content"]["admin_members"] if m["role"] == "limited"][0]
    assert "reports.view" in analyst["permissions"] and "levels.manage" not in analyst["permissions"]
    assert len(new["question_bank"]) == 285 + 165 + 1 and len(new["levels"]) == 100
    # old learner can still log in with the old password and sees old history + the legacy announcement
    c = Client(app)
    r = c.post("/api/login", {"identifier": "old@example.com", "password": "OldPassw0rd!x"})
    assert r.status_code == 200 and r.get_json()["message"] == "Welcome back, Old User!"
    assert len(c.get("/api/history").get_json()["history"]) == 2
    assert c.get("/api/trail").get_json()["levels"][1]["state"] == "available"      # level 1 was already passed
    assert [n["title"] for n in c.get("/api/notifications").get_json()["notifications"]] == ["Legacy announcement"]
    # old admin accounts still sign in
    a = Client(app)
    assert a.post("/api/admin/login", {"email": "oldadmin@example.com", "password": "OldPassw0rd!x"}).status_code == 200


def test_migration_is_idempotent_and_never_loses_new_data(tmp_path, monkeypatch):
    from backend import config
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    legacy_file(str(tmp_path / "users.json"))
    create_app(data_dir=str(tmp_path), secret_key="x" * 40)
    before = db.read()
    create_app(data_dir=str(tmp_path), secret_key="x" * 40)
    after = db.read()
    assert before == after and len(glob.glob(str(tmp_path / "users.json.bak-*"))) == 1


def test_corrupt_file_is_never_overwritten(tmp_path, monkeypatch):
    import pytest
    from backend import config
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    (tmp_path / "users.json").write_text('{"users": [ {"id": 1, ', encoding="utf-8")
    with pytest.raises(RuntimeError):
        create_app(data_dir=str(tmp_path), secret_key="x" * 40)
    assert (tmp_path / "users.json").read_text(encoding="utf-8").startswith('{"users"') and (tmp_path / "users.json.corrupt").exists()
