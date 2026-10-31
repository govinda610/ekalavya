"""Slice 3 (minimal, reuse-first): error-pattern surfacing + graph-aware interleaving.

No new mastery model — Elo + FSRS already cover that. These cover the two genuine gaps:
`suggest_focus` surfacing RECURRING unresolved misconceptions (the error pattern), and the
shared INTERLEAVE principle rotating across related concepts in the curriculum/prereq graph.
"""

import os
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="eklavya-focus-")
os.environ["EKLAVYA_HOME"] = _TMP
os.environ["EKLAVYA_PROFILE"] = str(Path(_TMP) / "profile.md")

import pytest  # noqa: E402

from eklavya import prompts, tools  # noqa: E402
from eklavya.db import connect, init_db  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    from eklavya import config as _cfg
    db = _cfg.DB_PATH
    if db.exists():
        db.unlink()
    init_db()
    yield


def _log(concept, resolved=None):
    conn = connect()
    try:
        conn.execute(
            "INSERT INTO misconceptions(concept, wrong_model, identified, resolved) "
            "VALUES(?, ?, datetime('now'), ?)",
            (concept, "note", resolved),
        )
        conn.commit()
    finally:
        conn.close()


def test_suggest_focus_surfaces_recurring_but_not_one_off_or_resolved():
    _log("Cypher planning"); _log("Cypher planning")   # fumbled twice, unresolved → pattern
    _log("B-tree splits")                                # one-off → not a pattern
    _log("Big-O", resolved="2026-10-01"); _log("Big-O", resolved="2026-10-02")  # resolved → excluded

    out = tools.suggest_focus(minutes=30)
    assert "Recurring gaps" in out
    assert "Cypher planning (×2)" in out
    assert "B-tree splits" not in out
    assert "Big-O" not in out


def test_suggest_focus_omits_recurring_block_when_none():
    out = tools.suggest_focus(minutes=30)
    assert "Recurring gaps" not in out


def test_interleave_principle_rotates_across_related_concepts():
    # The shared teaching block (so every mode gets it) interleaves across graph neighbours.
    assert "INTERLEAVE" in prompts.TEACHING_PRINCIPLES
    assert "curriculum/prereq graph" in prompts.TEACHING_PRINCIPLES
    assert "curriculum/prereq graph" in prompts.SESSION
