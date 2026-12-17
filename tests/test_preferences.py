"""First-class PREFERENCES memory (task #88): remember/recall + per-session injection."""

import os
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="eklavya-prefs-")
os.environ["EKLAVYA_HOME"] = _TMP
os.environ["EKLAVYA_PROFILE"] = str(Path(_TMP) / "profile.md")

import pytest  # noqa: E402

from eklavya import report, tools  # noqa: E402
from eklavya.db import connect, init_db  # noqa: E402


@pytest.fixture(autouse=True)
def fresh():
    from eklavya import config
    if config.DB_PATH.exists():
        config.DB_PATH.unlink()
    init_db()
    yield


def test_remember_and_recall_roundtrip():
    tools.remember_preference("teaching_style", "teach by typing code in, not pasting")
    tools.remember_preference("spoilers", "no spoilers")
    from eklavya import report

    out = report.preferences_block()
    assert "teaching_style: teach by typing code in, not pasting" in out
    assert "spoilers: no spoilers" in out


def test_remember_is_an_upsert_on_key():
    tools.remember_preference("pace", "slow")
    tools.remember_preference("pace", "fast, one drill after another")
    conn = connect()
    rows = conn.execute("SELECT key, value FROM learning_prefs").fetchall()
    conn.close()
    assert len(rows) == 1                                   # updated, not duplicated
    assert rows[0]["value"] == "fast, one drill after another"


def test_empty_key_ignored():
    from eklavya import report

    tools.remember_preference("   ", "whatever")
    assert report.preferences_block() == ""


def test_preferences_block_when_none():
    from eklavya import report

    assert report.preferences_block() == ""


def test_tools_registered_in_shared_toolset():
    assert tools.remember_preference in tools.AGENT_TOOLS
    assert not hasattr(tools, "recall_preferences")  # surfaced every turn instead of fetched


def test_preferences_injected_into_session_context():
    # no prefs yet → no preferences block, session context unaffected
    assert report.preferences_block() == ""
    plain = report.with_session_context("write a generator")
    assert "[Learner preferences" not in plain

    tools.remember_preference("examples", "examples-first")
    tools.remember_preference("spoilers", "no spoilers")
    block = report.preferences_block()
    assert block.startswith("[Learner preferences —")
    assert "examples: examples-first" in block and "spoilers: no spoilers" in block

    # every surface's turn now carries the prefs block right after the session-context line
    turn = report.with_session_context("write a generator")
    assert turn.startswith("[session context —")
    assert "[Learner preferences —" in turn
    assert turn.rstrip().endswith("write a generator")


def test_injected_block_is_stripped_from_transcript_and_titles():
    """The private preferences block, like the session-context line, must never leak into the
    learner-visible transcript or a chat title."""
    from eklavya import chatstore
    ctx = "[session context — session #3 · today is Fri 2026-08-01]"
    prefs = "[Learner preferences — examples: examples-first]"
    combined = ctx + "\n" + prefs + "\n\nExplain closures."
    assert chatstore._strip_ctx(combined) == "Explain closures."
    # prefs-only (no session line) is also stripped
    assert chatstore._strip_ctx(prefs + "\n\nExplain closures.") == "Explain closures."


def test_saved_onboarding_note_is_stripped_from_transcript_and_titles():
    # The onboarding-only note of what is already saved (one line per goal) is for the guru alone.
    from eklavya import chatstore
    turn = ("[session context — session #3 · today is Fri 2026-08-01]\n"
            "[saved onboarding — private, what this learner's onboarding already saved]\n"
            '- goal [short]: "ship the RAG demo" (by 2027-01)\n'
            "- map, in tackle order: Python Fundamentals, RAG\n"
            "[Learner preferences — examples: examples-first]\n\n"
            "I'd like to update my onboarding: some things have changed.")
    assert chatstore._strip_ctx(turn) == "I'd like to update my onboarding: some things have changed."


def test_preferences_are_never_clipped_or_dropped():
    long_style = ("Examples first with relatable real-world examples; never long reading blocks; "
                  "after explaining any concept, test her on it straight away before moving on. ") * 4
    tools.remember_preference("teaching_style", long_style)
    for i in range(20):
        tools.remember_preference(f"pref_{i:02d}", f"value {i}")
    block = report.preferences_block()
    assert " ".join(long_style.split()) in block      # whole note, no "…" cut
    assert all(f"pref_{i:02d}: value {i}" in block for i in range(20))


def test_updating_a_preference_shows_what_it_replaced():
    tools.remember_preference("teaching_style", "examples first")
    out = tools.remember_preference("teaching_style", "full micro-lesson first, then a test")
    assert "replaced: examples first" in out
    assert "remembered preference" in tools.remember_preference("pace", "slow")


def test_open_misconceptions_reach_the_first_turn_and_can_be_cleared():
    from eklavya import chatstore
    tools.schedule_review("p-value", "thinks 5% is just 'the level of significance'")
    turn = report.with_session_context("hi", "practice", first_turn=True)
    assert "[open misconceptions" in turn and "p-value: thinks 5%" in turn
    assert chatstore._strip_ctx(turn) == "hi"                 # never shown to the learner
    assert "[open misconceptions" not in report.with_session_context("next", "practice")
    assert "cleared" in tools.clear_misconception("P-Value", "explained it as the false-positive rate")
    assert "[open misconceptions" not in report.with_session_context("hi", "practice", first_turn=True)
    assert "no open misconception" in tools.clear_misconception("recursion")


def test_surface_is_named_in_the_session_context():
    turn = report.with_session_context("hi", surface="terminal app: Ctrl+R run")
    first = turn.splitlines()[0]
    assert first.startswith("[session context —") and first.endswith("· terminal app: Ctrl+R run]")


def test_private_blocks_are_stripped_even_when_the_turn_text_is_empty():
    from eklavya import chatstore
    tools.remember_preference("pace", "slow")
    tools.schedule_review("closures", "thinks a closure copies the variable")
    turn = report.with_session_context("", "practice", first_turn=True)
    assert "[open misconceptions" in turn
    assert chatstore._strip_ctx(turn).strip() == ""


def test_a_misconception_flagged_twice_stays_one_open_row():
    tools.schedule_review("list comp", "thinks it is lazy")
    tools.schedule_review("List  Comp", "thinks it returns a generator")
    c = connect()
    try:
        rows = c.execute("SELECT wrong_model FROM misconceptions WHERE resolved IS NULL").fetchall()
    finally:
        c.close()
    assert [r[0] for r in rows] == ["thinks it returns a generator"]


def test_clear_matches_the_label_as_the_tutor_sees_it():
    tools.schedule_review("list\ncomprehension", "thinks it is lazy")
    assert "cleared" in tools.clear_misconception("List comprehension")


def test_free_text_and_past_deadlines_are_not_saved_but_the_goal_is():
    assert "not a YYYY-MM-DD date" in tools.add_goal("short", "Ship the project", "end of May")
    assert "in the past" in tools.add_goal("medium", "Pass the exam", "2020-01-31")
    listed = tools.list_goals()
    assert "Ship the project" in listed and "Pass the exam" in listed and "(by" not in listed
    assert "saved" in tools.add_goal("long", "Get the job", "2099-09-30")
    assert "(by 2099-09-30)" in tools.list_goals()


def test_the_date_is_sent_even_if_the_session_line_fails(monkeypatch):
    def boom():
        raise RuntimeError("db locked")
    monkeypatch.setattr(report, "session_context_line", boom)
    turn = report.with_session_context("hi")
    assert turn.splitlines()[0].startswith("[session context — today is ")
    from eklavya import chatstore
    assert chatstore._strip_ctx(turn) == "hi"


def test_end_command_sends_the_end_session_request():
    from eklavya.commands import END_SESSION_TEXT, SEND, handle_slash
    assert handle_slash("/end") == SEND + END_SESSION_TEXT


def test_today_is_the_learners_day_not_the_servers(monkeypatch):
    from datetime import datetime, timezone
    from eklavya import settings

    class _Clock(datetime):
        @classmethod
        def now(cls, tz=None):   # 20:00 UTC on 16 Dec = 01:30 on 17 Dec in India
            t = datetime(2026, 12, 16, 20, 0, tzinfo=timezone.utc)
            return t.astimezone(tz) if tz else t.replace(tzinfo=None)
    monkeypatch.setattr("datetime.datetime", _Clock)
    settings.update(timezone="Asia/Kolkata")
    assert settings.learner_today().isoformat() == "2026-12-17"
    assert "today is Thu 2026-12-17" in report.with_session_context("hi")
    assert settings.learner_day("2026-12-16 20:00:00") == "2026-12-17"
    settings.update(timezone="Not/AZone")                     # ignored, keeps the valid one
    assert settings.get_all()["timezone"] == "Asia/Kolkata"
