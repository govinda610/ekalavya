"""The skill map colours cells from evidence (graded attempts), using the mastery ladder's rules."""
import os
import tempfile

_TMP = tempfile.mkdtemp(prefix="eklavya-cells-")
os.environ["EKLAVYA_HOME"] = _TMP

import pytest  # noqa: E402

from eklavya import report, tools  # noqa: E402
from eklavya.db import connect, init_db  # noqa: E402
from eklavya.mastery import cell_state  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    from eklavya import config as _cfg
    if _cfg.DB_PATH.exists():
        _cfg.DB_PATH.unlink()
    init_db()
    yield


def _row(day, correct=True, conf=2, ai_off=True):
    return {"correct": correct, "ai_off": ai_off, "confidence": conf, "answers_revealed": 0,
            "pasted_solution": 0, "created_at": f"2026-{day} 10:00:00"}


def test_cell_state_follows_the_ladder():
    assert cell_state([]) == "untested"
    assert cell_state([_row("01-01")]) == "learning"                       # one day only
    assert cell_state([_row("01-01"), _row("01-02")]) == "solid"           # two different days
    assert cell_state([_row("01-01"), _row("01-02", correct=False)]) == "shaky"
    assert cell_state([_row("01-01", ai_off=False), _row("01-02", ai_off=False)]) == "learning"
    month = [_row(d) for d in ("01-01", "01-08", "01-15", "01-24", "02-05")]
    assert cell_state(month) == "mastered"                                 # 5 days over 30+


def test_a_fresh_baseline_is_untested_not_red_and_attempts_drive_the_colour():
    tools.save_baseline(ratings=[{"pillar": "Python Fundamentals", "axis": "recall", "level": "gap"}])
    cell = report.grid()["pillars"]["Python Fundamentals"]["recall"]
    assert cell["state"] == "untested" and cell["level"] == "gap"   # estimate kept, not shown as red
    tools.record_attempt(pillar="Python Fundamentals", axis="recall", concept="dicts",
                         correct=True, confidence=2, seconds=20)
    cell = report.grid()["pillars"]["Python Fundamentals"]["recall"]
    assert cell["state"] == "learning" and cell["attempts"] == 1


def test_older_attempts_are_backfilled_from_the_rating_log():
    from eklavya.db.store import _backfill_attempt_cells
    tools.record_attempt(pillar="DS&A", axis="application", concept="heaps",
                         correct=True, confidence=2, seconds=20)
    c = connect()
    try:
        c.execute("UPDATE attempts SET pillar = NULL, axis = NULL")   # as an older db would be
        _backfill_attempt_cells(c)
        c.commit()
        row = c.execute("SELECT pillar, axis FROM attempts").fetchone()
        assert (row["pillar"], row["axis"]) == ("DS&A", "application")
    finally:
        c.close()
