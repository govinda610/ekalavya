"""The mastery ladder: levels need unaided correct answers that survive longer gaps."""

import os
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="eklavya-ladder-")
os.environ["EKLAVYA_HOME"] = _TMP
os.environ["EKLAVYA_PROFILE"] = str(Path(_TMP) / "profile.md")

import pytest  # noqa: E402

from eklavya import mastery, report, tools  # noqa: E402
from eklavya.db import connect, init_db  # noqa: E402


def row(day, correct=1, ai_off=1, conf=2, revealed=0, pasted=0):
    return {"correct": correct, "ai_off": ai_off, "confidence": conf, "answers_revealed": revealed,
            "pasted_solution": pasted, "created_at": f"2026-{day} 10:00:00"}


def test_rungs():
    assert mastery.level_from([]) == 0
    assert mastery.level_from([row("01-01")]) == 1
    assert mastery.level_from([row("01-01"), row("01-01")]) == 1          # same day
    assert mastery.level_from([row("01-01"), row("01-02")]) == 2
    assert mastery.level_from([row("01-01"), row("01-02"), row("01-09")]) == 3
    assert mastery.level_from([row("01-01"), row("01-02"), row("01-09"), row("01-23")]) == 4
    five = [row("01-01"), row("01-02"), row("01-09"), row("01-23"), row("02-01")]
    assert mastery.level_from(five) == 5


def test_assisted_work_never_moves_you_up():
    assert mastery.level_from([row("01-01", ai_off=0), row("01-02", revealed=1),
                               row("01-03", pasted=1)]) == 0


def test_a_confident_miss_drops_a_level():
    rows = [row("01-01"), row("01-02"), row("01-03", correct=0, conf=3)]
    assert mastery.level_from(rows) == 1


@pytest.fixture()
def db():
    from eklavya import config
    if config.DB_PATH.exists():
        config.DB_PATH.unlink()
    init_db()


GOOD = "def f(x):\n    return x * 2"


def test_grade_tags_the_curriculum_concept_and_the_map_counts_it(db):
    tools.save_baseline(pillars=["Python Fundamentals"],
                        curriculum=[{"concept": "Functions and scopes", "pillar": "Python Fundamentals"}])
    out = tools.grade("Python Fundamentals", "application", "double it", "code", GOOD, 2,
                      tests="assert f(2) == 4", reference=GOOD, curriculum_concept="functions and SCOPES")
    assert "counted toward: Functions and scopes" in out
    conn = connect()
    assert conn.execute("SELECT curriculum_concept FROM attempts").fetchone()[0] == "Functions and scopes"
    # a second correct attempt on another day → level 2 (learned)
    conn.execute("INSERT INTO attempts(confidence, correct, ai_off, detail, curriculum_concept, created_at) "
                 "VALUES(2, 1, 1, 'double it again', 'Functions and scopes', datetime('now', '-3 days'))")
    conn.commit()
    conn.close()
    g = next(x for x in report.forest_map()["groves"] if x["pillar"] == "Python Fundamentals")
    c = g["concepts"][0]
    assert c["level"] == 2 and c["level_en"] == "Practitioner" and c["status"] == "done"
    assert g["learned"] == 1


def test_unknown_curriculum_concept_is_reported_not_stored(db):
    tools.save_baseline(pillars=["Python Fundamentals"],
                        curriculum=[{"concept": "Functions and scopes", "pillar": "Python Fundamentals"}])
    out = tools.grade("Python Fundamentals", "application", "d", "code", GOOD, 2,
                      tests="assert f(2) == 4", reference=GOOD, curriculum_concept="Nope")
    # refused before grading: nothing recorded, and the tutor is shown the real concept names
    assert out.startswith("Not graded yet") and "Functions and scopes" in out
    conn = connect()
    assert conn.execute("SELECT COUNT(*) FROM attempts").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM cards").fetchone()[0] == 0
    conn.close()


def test_many_right_answers_in_one_sitting_count_once():
    assert mastery.level_from([row("01-01"), row("01-01"), row("01-01"), row("01-24")]) == 2
