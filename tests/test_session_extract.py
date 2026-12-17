"""Session-close extraction: distil a finished session into poolable tutor_turns + a carryover
note for next time, lazily and in the background, without ever blocking or breaking a session.

The model call is stubbed throughout — these tests cover the wiring (thread binding, eligibility,
idempotency, persistence, offline-safety, and how the carryover surfaces + is hidden), not the LLM.
"""

import json
import os
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="eklavya-extract-")
os.environ["EKLAVYA_HOME"] = _TMP
os.environ["EKLAVYA_PROFILE"] = str(Path(_TMP) / "profile.md")

import pytest  # noqa: E402

from eklavya import progress, report, session_extract  # noqa: E402
from eklavya.chatstore import _strip_ctx  # noqa: E402
from eklavya.db import connect, init_db  # noqa: E402


@pytest.fixture(autouse=True)
def fresh():
    from eklavya import config
    if config.DB_PATH.exists():
        config.DB_PATH.unlink()
    init_db()
    yield


def _one(sql, args=()):
    c = connect()
    try:
        return c.execute(sql, args).fetchone()
    finally:
        c.close()


def _closed_session_on_thread(thread_id: str) -> int:
    """Open a sitting, bind a thread to it, then close it — the state extraction consumes."""
    sid = progress.start_session(10, mode="practice")
    progress.note_thread(thread_id)        # bind while it's the current sitting
    progress.end_session()                 # stamps ended_at
    return sid


class _FakeResp:
    def __init__(self, content: str):
        self.content = content
        self.response_metadata = {"model_name": "fake-cheap"}


class _FakeModel:
    def __init__(self, payload: str):
        self._payload = payload

    def invoke(self, messages):
        return _FakeResp(self._payload)


def _stub_llm(monkeypatch, transcript, payload):
    monkeypatch.setattr("eklavya.chatstore.transcript", lambda tid: transcript)
    monkeypatch.setattr("eklavya.fallback.build_fallback_chat_model",
                        lambda *a, **k: _FakeModel(payload))


# --- schema is additive ------------------------------------------------------------------

def test_migration_adds_session_columns():
    cols = {r["name"] for r in connect().execute("PRAGMA table_info(sessions)")}
    assert {"thread_id", "carryover_note", "extracted_at"} <= cols


# --- thread binding ----------------------------------------------------------------------

def test_note_thread_binds_the_open_sitting():
    sid = progress.start_session(10, mode="practice")
    progress.note_thread("thread-abc")
    assert _one("SELECT thread_id FROM sessions WHERE id=?", (sid,))["thread_id"] == "thread-abc"


def test_note_thread_is_a_noop_without_an_open_sitting():
    # no current session → binding must not raise and must touch nothing
    progress.note_thread("thread-xyz")
    assert _one("SELECT COUNT(*) AS n FROM sessions WHERE thread_id IS NOT NULL")["n"] == 0


# --- eligibility -------------------------------------------------------------------------

def test_pending_selects_only_closed_bound_unextracted_sessions():
    _closed_session_on_thread("t1")
    conn = connect()
    try:
        pending = session_extract._pending_session(conn)
    finally:
        conn.close()
    assert pending is not None and pending[1] == "t1"


def test_open_session_is_not_pending():
    progress.start_session(10, mode="practice")
    progress.note_thread("t-open")  # bound but NOT closed
    conn = connect()
    try:
        assert session_extract._pending_session(conn) is None
    finally:
        conn.close()


# --- extraction persists signal + carryover, idempotently --------------------------------

_PAYLOAD = (
    '{"turns": ['
    '{"turn_kind": "explain", "concept": "recursion base case", "detail": "drew the call stack"},'
    '{"turn_kind": "chitchat", "concept": "x", "detail": "ignored — not an allowed kind"},'
    '{"turn_kind": "hint", "concept": "recursion", "detail": "nudged toward the smaller subproblem"}'
    '], "carryover_note": "Was stuck on recursion base cases; the stack drawing unlocked it. '
    'Next: try factorial unaided."}'
)


def test_run_extract_writes_turns_and_carryover(monkeypatch):
    sid = _closed_session_on_thread("t-learn")
    _stub_llm(monkeypatch,
              [{"role": "ai", "text": "let's trace the stack"}, {"role": "you", "text": "ok"}],
              _PAYLOAD)

    session_extract._run_extract(sid, "t-learn")

    rows = connect().execute(
        "SELECT turn_kind, concept FROM tutor_turns WHERE labeled_by='session_extract' "
        "AND session_id=? ORDER BY id", (sid,)
    ).fetchall()
    kinds = [r["turn_kind"] for r in rows]
    assert kinds == ["explain", "hint"]                 # the bogus 'chitchat' kind was dropped
    sess = _one("SELECT carryover_note, extracted_at FROM sessions WHERE id=?", (sid,))
    assert sess["extracted_at"] is not None             # marked extracted
    assert "recursion base cases" in sess["carryover_note"]


def test_extraction_is_idempotent(monkeypatch):
    sid = _closed_session_on_thread("t-once")
    _stub_llm(monkeypatch, [{"role": "ai", "text": "hi"}], _PAYLOAD)

    session_extract._run_extract(sid, "t-once")
    # once extracted_at is stamped, it's no longer pending → a second start won't re-extract
    conn = connect()
    try:
        assert session_extract._pending_session(conn) is None
    finally:
        conn.close()
    n = _one("SELECT COUNT(*) AS n FROM tutor_turns WHERE session_id=? "
             "AND labeled_by='session_extract'", (sid,))["n"]
    assert n == 2   # not doubled


def test_empty_transcript_stamps_extracted_without_calling_model(monkeypatch):
    sid = _closed_session_on_thread("t-empty")
    monkeypatch.setattr("eklavya.chatstore.transcript", lambda tid: [])
    # if the model were built here it'd raise; prove it isn't reached
    monkeypatch.setattr("eklavya.fallback.build_fallback_chat_model",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not run")))

    session_extract._run_extract(sid, "t-empty")
    assert _one("SELECT extracted_at FROM sessions WHERE id=?", (sid,))["extracted_at"] is not None


# --- offline safety ----------------------------------------------------------------------

def test_maybe_extract_is_noop_when_no_provider(monkeypatch):
    _closed_session_on_thread("t-offline")
    monkeypatch.setattr("eklavya.providers.configured_providers", lambda: [])
    assert session_extract.maybe_extract() is False


# --- carryover surfaces into the agent's context, hidden from the learner ----------------

def test_carryover_folds_into_context_and_is_stripped_for_display():
    sid = _closed_session_on_thread("t-surface")
    connect_ = connect()
    try:
        connect_.execute("UPDATE sessions SET carryover_note=? WHERE id=?",
                         ("Pick up with list comprehensions.", sid))
        connect_.commit()
    finally:
        connect_.close()

    assert report.carryover_note() == "[carryover — Pick up with list comprehensions.]"
    folded = report.with_session_context("my question")
    assert "[carryover — Pick up with list comprehensions.]" in folded
    # the learner-facing transcript stripper removes it along with the other private blocks
    assert _strip_ctx(folded).strip() == "my question"


def test_carryover_note_empty_when_none():
    assert report.carryover_note() == ""


# --- memory sweep: what the tutor forgot to save is caught per chat --------------------------

def _chat(thread_id):
    c = connect()
    try:
        c.execute("INSERT OR IGNORE INTO chats(thread_id, mode) VALUES(?, 'onboard')", (thread_id,))
        c.commit()
    finally:
        c.close()


def test_sweep_saves_missed_preferences_and_misconceptions(monkeypatch):
    from eklavya import tools
    _chat("onb-1")
    tools.schedule_review("joins", "thinks LEFT JOIN drops unmatched rows")
    _stub_llm(monkeypatch,
              [{"role": "you", "text": "I get bored reading, give me an example then test me"},
               {"role": "ai", "text": "Locked in."}],
              json.dumps({"preferences": [{"key": "teaching_style", "value": "example first, then test her"}],
                          "misconceptions": [{"concept": "p-value", "wrong_model": "level of significance"}],
                          "cleared": ["joins"]}))
    done = session_extract.sweep_chat("onb-1")
    assert done == {"preferences": 1, "misconceptions": 1, "cleared": 1}
    c = connect()
    try:
        assert c.execute("SELECT value FROM learning_prefs WHERE key='teaching_style'").fetchone()[0] \
            == "example first, then test her"
        open_ = [r[0] for r in c.execute("SELECT concept FROM misconceptions WHERE resolved IS NULL")]
        assert open_ == ["p-value"]
        assert c.execute("SELECT memory_swept_at FROM chats WHERE thread_id='onb-1'").fetchone()[0]
    finally:
        c.close()
    assert session_extract._chats_to_sweep(connect()) == []   # swept, nothing new since


def test_sweep_keeps_the_chat_pending_when_the_model_fails(monkeypatch):
    _chat("onb-2")
    _stub_llm(monkeypatch, [{"role": "you", "text": "hello"}], payload=None)
    session_extract.sweep_chat("onb-2")
    assert "onb-2" in session_extract._chats_to_sweep(connect())
