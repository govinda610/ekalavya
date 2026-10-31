"""Cross-learner learning spine: stable item identity + tutor-turn capture.

Two non-backfillable gaps are closed here:
  1. record_attempt no longer writes item_id=NULL for graded drills — it links the attempt
     to a stable `items` row (get-or-create by a content hash that is identical across DBs,
     so shared drills pool across learners).
  2. tutor_turns captures each teaching move; record_attempt stamps the attempt outcome onto
     the session's still-unlinked turns, turning them into (move → result) pairs.
"""

import os
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="eklavya-spine-")
os.environ["EKLAVYA_HOME"] = _TMP
os.environ["EKLAVYA_PROFILE"] = str(Path(_TMP) / "profile.md")

import pytest  # noqa: E402

from eklavya import tools  # noqa: E402
from eklavya.db import connect, init_db  # noqa: E402


@pytest.fixture(autouse=True)
def fresh():
    from eklavya import config
    if config.DB_PATH.exists():
        config.DB_PATH.unlink()
    init_db()
    yield


_GOOD = "def is_even(n):\n    return n % 2 == 0"
_TESTS = "assert is_even(4) and not is_even(3)"


def _one(sql, args=()):
    c = connect()
    try:
        return c.execute(sql, args).fetchone()
    finally:
        c.close()


def test_item_key_is_deterministic_and_content_sensitive():
    k1 = tools.item_key("coding", "Python", "debugging", "evenness", "hidden_tests", _TESTS)
    k2 = tools.item_key("coding", "Python", "debugging", "evenness", "hidden_tests", _TESTS)
    k3 = tools.item_key("coding", "Python", "debugging", "evenness", "hidden_tests", "assert True")
    assert k1 == k2              # same content → same key (poolable across DBs)
    assert k1 != k3              # different grader content → different item


def test_graded_attempt_links_to_a_stable_item():
    tools.grade_and_record("Python idioms", "debugging", "evenness",
                           _GOOD, _TESTS, confidence=2, reference=_GOOD)
    att = _one("SELECT item_id FROM attempts WHERE detail = ?", ("evenness",))
    assert att["item_id"] is not None                     # no longer NULL
    item = _one("SELECT item_key, grader FROM items WHERE id = ?", (att["item_id"],))
    assert item["grader"] == "hidden_tests"
    assert item["item_key"] == tools.item_key(
        "coding", "Python idioms", "debugging", "evenness", "hidden_tests", _TESTS)


def test_same_drill_dedupes_to_one_item():
    for _ in range(3):
        tools.grade_and_record("Python idioms", "debugging", "evenness",
                               _GOOD, _TESTS, confidence=2, reference=_GOOD)
    n_items = _one("SELECT COUNT(*) AS n FROM items WHERE item_key = ?",
                   (tools.item_key("coding", "Python idioms", "debugging", "evenness",
                                   "hidden_tests", _TESTS),))["n"]
    n_att = _one("SELECT COUNT(*) AS n FROM attempts WHERE detail = ?", ("evenness",))["n"]
    assert n_items == 1          # one drill, deduped
    assert n_att == 3            # but every attempt on it is still recorded


def test_bare_record_attempt_keeps_legacy_null_item():
    tools.add_pillar("Python Fundamentals")
    tools.record_attempt("Python Fundamentals", "recall", "no_item_drill", 3, True)
    att = _one("SELECT item_id FROM attempts WHERE detail = ?", ("no_item_drill",))
    assert att["item_id"] is None    # back-compat: no item params → NULL, as before


def test_tutor_turn_is_linked_to_the_attempt_it_led_to():
    from eklavya import progress
    progress.ensure_session(10)
    # a teaching move happens first (as the middleware would log it)...
    tools.log_tutor_turn("explain", labeled_by="session_extract",
                         subject="coding", pillar="Python idioms",
                         axis="debugging", concept="evenness")
    # ...then the learner attempts the concept and passes.
    tools.grade_and_record("Python idioms", "debugging", "evenness",
                           _GOOD, _TESTS, confidence=3, reference=_GOOD)
    turn = _one("SELECT attempt_id, led_to_correct FROM tutor_turns WHERE turn_kind = 'explain'")
    assert turn["attempt_id"] is not None     # the move is now tied to an outcome
    assert turn["led_to_correct"] == 1        # it preceded a correct attempt
