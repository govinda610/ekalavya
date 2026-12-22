"""One review card per idea: drills tagged with the same curriculum concept share one card, and old
drill-named duplicates are merged once. Review sessions are short and lead on to new material."""

import os
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="eklavya-cards-")
os.environ["EKLAVYA_HOME"] = _TMP
os.environ["EKLAVYA_PROFILE"] = str(Path(_TMP) / "profile.md")

import pytest  # noqa: E402

from eklavya import scheduling, tools  # noqa: E402
from eklavya.db import connect, init_db  # noqa: E402


@pytest.fixture(autouse=True)
def fresh():
    from eklavya import config
    if config.DB_PATH.exists():
        config.DB_PATH.unlink()
    init_db()
    conn = connect()
    conn.execute("INSERT INTO curriculum(concept, prereqs, pillar) VALUES('variables and basic data types', '', 'Python')")
    conn.commit()
    conn.close()
    yield


def _attempt(drill, concept=None, correct=1):
    conn = connect()
    conn.execute("INSERT INTO attempts(confidence, correct, seconds, ai_off, detail, curriculum_concept) "
                 "VALUES(2, ?, 10, 1, ?, ?)", (correct, drill, concept))
    conn.commit()
    conn.close()


def _cards():
    conn = connect()
    refs = sorted(r["ref"] for r in conn.execute("SELECT ref FROM cards"))
    conn.close()
    return refs


def test_two_drills_for_one_idea_share_one_card_from_the_start():
    # graded drills for one idea: the card is the curriculum concept's from the first attempt
    for drill in ("coffee-shop-receipt-variables", "gym-membership-variables"):
        out = tools.grade("Python", "recall", drill, "numeric", "4", 2, key="4",
                          curriculum_concept="variables and basic data types")
        assert "Not graded" not in out, out
        assert _cards() == ["variables and basic data types"]


def test_an_unknown_concept_is_refused_with_the_closest_curriculum_names():
    out = tools.grade("Python", "recall", "gym-membership-variables", "numeric", "4", 2, key="4")
    assert out.startswith("Not graded yet") and "variables and basic data types" in out
    assert _cards() == []
    flagged = tools.schedule_review("mixing up a variable and its value")
    assert "NOT scheduled" in flagged and _cards() == []
    ok = tools.schedule_review("mixing up a variable and its value", curriculum_concept="variables and basic data types")
    assert "scheduled its review under 'variables and basic data types'" in ok


def test_the_same_label_written_differently_is_one_card():
    scheduling.schedule("first_duplicate_char", True)
    scheduling.schedule("First-duplicate char", False)
    assert _cards() == ["first_duplicate_char"]


def test_old_drill_named_duplicates_merge_once_keeping_the_freshest_state():
    scheduling.schedule("gym-membership-variables", False)        # older review
    scheduling.schedule("coffee-shop-receipt-variables", True)    # newer review
    scheduling.schedule("unrelated drill", True)
    _attempt("gym-membership-variables", "variables and basic data types")
    _attempt("coffee-shop-receipt-variables", "variables and basic data types")
    conn = connect()
    newest = conn.execute("SELECT due FROM cards WHERE ref = 'coffee-shop-receipt-variables'").fetchone()["due"]
    assert scheduling.merge_cards_by_concept(conn) == 1
    conn.commit()
    merged = conn.execute("SELECT due FROM cards WHERE ref = 'variables and basic data types'").fetchone()["due"]
    conn.close()
    assert _cards() == ["unrelated drill", "variables and basic data types"] and merged == newest


def test_a_review_session_is_short_and_moves_on_to_new_material():
    queue = [{"concept": f"c{i}"} for i in range(12)]
    kick = scheduling.review_kickoff(queue)
    assert "c4" in kick and "c5" not in kick and "7 more stay queued" in kick
    assert "something NEW" in kick


def test_mostly_revision_is_flagged_so_the_tutor_leads_with_something_new():
    from eklavya import report

    conn = connect()
    for sid in (1, 2, 3):
        conn.execute("INSERT INTO sessions(id, planned_min, mode, last_active) VALUES(?, 30, 'practice', datetime('now'))", (sid,))
    conn.commit()
    conn.close()
    _attempt("dict counting", "Core data structures")                    # first seen, no session
    for sid, drill in ((1, "dict accumulator"), (2, "hash map frequency"), (3, "two-pass dict")):
        conn = connect()
        conn.execute("INSERT INTO attempts(session_id, confidence, correct, seconds, ai_off, detail, curriculum_concept) "
                     "VALUES(?, 2, 1, 10, 1, ?, 'Core data structures')", (sid, drill))
        conn.commit()
        conn.close()
    v = report.recent_variety()
    assert v["new"] == 0 and v["repeat"] == 1
    assert "mostly revision" in report.session_context_line()
