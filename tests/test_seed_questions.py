"""Interview questions are added per role, only for learners preparing for interviews."""

import sqlite3

from eklavya import seed_questions
from eklavya.db import store


def test_a_new_account_has_no_question_bank(tmp_path):
    db = tmp_path / "eklavya.db"
    store.init_db(db)
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0] == 0


def test_add_for_roles_adds_only_that_role_plus_behavioral(tmp_path):
    db = tmp_path / "eklavya.db"
    store.init_db(db)
    conn = sqlite3.connect(db)
    n, unknown = seed_questions.add_for_roles(conn, ["data-scientist"])
    assert n > 50 and unknown == []
    roles = {r[0] for r in conn.execute("SELECT DISTINCT role FROM questions")}
    assert roles <= {"data-scientist", "ds", ""}
    assert conn.execute("SELECT COUNT(*) FROM questions WHERE topic='behavioral'").fetchone()[0] > 0
    assert seed_questions.add_for_roles(conn, ["data-scientist"])[0] == 0   # no duplicates


def test_unknown_roles_are_reported_not_guessed(tmp_path):
    db = tmp_path / "eklavya.db"
    store.init_db(db)
    conn = sqlite3.connect(db)
    assert seed_questions.add_for_roles(conn, ["astronaut"]) == (0, ["astronaut"])


def test_save_baseline_adds_questions_only_when_interviewing(tmp_path, monkeypatch):
    from eklavya import config, tools
    from eklavya.config import _current_home

    token = _current_home.set(tmp_path)
    try:
        config.ensure_home()
        store.init_db()
        assert "interview questions" not in tools.save_baseline(goals=[{"horizon": "long", "text": "Learn to paint"}])
        out = tools.save_baseline(interview_roles=["ml-engineer"])
        assert "interview questions added" in out
    finally:
        _current_home.reset(token)


def test_seed_json_is_honest_and_covers_domains():
    """The shipped bank: honest company tags (each tagged Q has a source) + broad coverage."""
    import json
    items = json.loads(seed_questions._SEED_FILE.read_text())
    assert len(items) >= 200
    tagged = [q for q in items if (q.get("company") or "").strip()]
    assert tagged, "expected some honestly company-attributed questions"
    for q in tagged:
        assert (q.get("source") or "").strip(), "a company-tagged question must carry a source"
    tags = {str(q.get("role", "")) for q in items}
    known = {t for group in seed_questions.ROLE_GROUPS.values() for t in group} | {""}
    assert tags <= known, f"role tags with no group: {tags - known}"
