"""Chat-inferred AI-assist signals: the tutor reports hints/reveals/pastes per attempt, we derive
an assist level, and compare it with the learner's own ai_off WITHOUT ever overwriting it."""

import inspect
import sqlite3

import pytest

from eklavya import effectiveness, prompts, report, tools
from eklavya.db import connect, init_db, store
from eklavya.dashboard import render


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    home = tmp_path / "eklavya"
    (home / "workspace").mkdir(parents=True)
    monkeypatch.setenv("EKLAVYA_HOME", str(home))
    monkeypatch.setenv("EKLAVYA_PROFILE", str(home / "workspace" / "profile.md"))
    monkeypatch.setenv("EKLAVYA_DATA_ROOT", str(tmp_path / "data"))
    init_db()
    yield


def _row(concept):
    conn = connect()
    try:
        return conn.execute("SELECT * FROM attempts WHERE detail = ?", (concept,)).fetchone()
    finally:
        conn.close()


def test_migration_adds_nullable_columns_and_legacy_rows_stay_null():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE attempts (id INTEGER PRIMARY KEY, ai_off INTEGER NOT NULL DEFAULT 1)")
    conn.execute("INSERT INTO attempts(ai_off) VALUES (1)")
    store._add_col(conn, "attempts", "hints_given", "INTEGER")
    store._add_col(conn, "attempts", "hints_given", "INTEGER")  # idempotent
    assert conn.execute("SELECT hints_given FROM attempts").fetchone()[0] is None
    # attempts recorded now store explicit zeros (the tutor reported "no help")
    tools.record_attempt("P", "recall", "plain", 2, True)
    r = _row("plain")
    assert (r["hints_given"], r["answers_revealed"], r["pasted_solution"]) == (0, 0, 0)


def test_legacy_rows_without_help_data_are_excluded_from_the_inferred_rate():
    tools.record_attempt("P", "recall", "new_clean", 2, True)
    conn = connect()
    try:  # an attempt from before the help signal existed
        conn.execute("UPDATE attempts SET hints_given = NULL, answers_revealed = NULL, "
                     "pasted_solution = NULL WHERE detail = 'new_clean'")
        conn.commit()
    finally:
        conn.close()
    tools.record_attempt("P", "recall", "new_heavy", 2, True, answers_revealed=1)
    gap = report.ai_gap()
    assert gap["tracked_n"] == 1            # only the post-signal attempt has chat data
    assert gap["unaided_rate_inferred"] is None
    assert gap["unaided_n_inferred"] == 0


def test_record_attempt_stores_help_signals():
    tools.record_attempt("P", "recall", "helped", 2, True, hints_given=2,
                         answers_revealed=1, pasted_solution=True)
    r = _row("helped")
    assert (r["hints_given"], r["answers_revealed"], r["pasted_solution"]) == (2, 1, 1)


def test_assist_level_thresholds():
    assert report.assist_level(0, 0, 0) == "none"
    assert report.assist_level(1, 0, 0) == "light"
    assert report.assist_level(report.HEAVY_HINTS_MIN - 1, 0, 0) == "light"
    assert report.assist_level(report.HEAVY_HINTS_MIN, 0, 0) == "heavy"
    assert report.assist_level(0, 1, 0) == "heavy"
    assert report.assist_level(0, 0, 1) == "heavy"


def test_mismatch_flag():
    assert report.is_mismatch(True, "heavy")
    assert not report.is_mismatch(True, "light")
    assert not report.is_mismatch(True, "none")
    assert not report.is_mismatch(False, "none")   # said aided, chat shows none: ignored
    assert not report.is_mismatch(False, "heavy")


def test_mismatch_never_overwrites_ai_off_and_nudges_tutor():
    out = tools.record_attempt("P", "recall", "claimed", 2, True, ai_off=True, answers_revealed=1)
    assert _row("claimed")["ai_off"] == 1
    assert "Ask ONCE" in out
    quiet = tools.record_attempt("P", "recall", "honest", 2, True, ai_off=False, answers_revealed=1)
    assert "Ask ONCE" not in quiet
    assert _row("honest")["ai_off"] == 0


def test_unaided_exposes_self_and_inferred_numbers():
    tools.record_attempt("P", "recall", "a", 2, True, ai_off=True)                      # none
    tools.record_attempt("P", "recall", "b", 2, False, ai_off=True, pasted_solution=True)  # mismatch
    u = effectiveness.unaided()
    assert u["unaided_rate_self"] == u["unaided_rate"] == 50
    assert u["unaided_rate_inferred"] == 100 and u["unaided_n_inferred"] == 1
    assert u["mismatch_n"] == 1


def test_dashboard_panel_shows_both_numbers_and_mismatch_note():
    tools.record_attempt("P", "recall", "a", 2, True, ai_off=True)
    tools.record_attempt("P", "recall", "b", 2, False, ai_off=True, answers_revealed=1)
    html = render(report.overview())
    assert "you reported 50% on your own" in html and "your chats show 100%" in html
    assert "1 attempts where your account and the chat disagreed" in html


def test_onboarding_prompt_has_honesty_norm():
    text = prompts.ONBOARDING
    assert "HONESTY NORM" in text and "no penalty" in text
    assert "AI-generated" in text  # the existing question stays


def test_tool_schema_exposes_help_args():
    for fn in (tools.record_attempt, tools.grade_and_record, tools.grade_and_record_subject):
        params = inspect.signature(fn).parameters
        for name in ("hints_given", "answers_revealed", "pasted_solution"):
            assert name in params and not params[name].default
        assert "hints_given" in fn.__doc__ or fn is tools.record_attempt


def test_tutor_prompt_has_the_answer_ladder_and_its_exceptions():
    text = prompts.TEACHING_PRINCIPLES
    assert "WHEN THEY ASK FOR THE ANSWER" in text
    assert "STRONGER step" in text and "Second ask" in text          # the two rungs
    assert "answers_revealed" in text and "ai_off=False" in text     # a reveal is recorded as assisted
    assert "no spoilers" in text and "mock interview" in text        # the exceptions
    assert "benchmark sitting" in text


def test_prompts_have_no_quotable_tone_directions():
    # The model once echoed "(say it warmly, ...)" as "said warmly:" in the learner's chat.
    from eklavya import prompts
    assert "say it warmly" not in prompts.ONBOARDING
    assert "Never narrate your own tone" in prompts.PERSONA
