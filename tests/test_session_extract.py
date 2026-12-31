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
    from eklavya.chatstore import touch_chat
    sid = progress.start_session(10, mode="practice")
    touch_chat(thread_id, mode="practice")  # the chat exists, as it does after any turn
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
    monkeypatch.setattr("eklavya.chatstore.transcript", lambda tid, strict=False: transcript)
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
    _stub_llm(monkeypatch, [{"role": "ai", "text": "hi"}, {"role": "you", "text": "hello"}], _PAYLOAD)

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
    monkeypatch.setattr("eklavya.chatstore.transcript", lambda tid, strict=False: [])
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

    assert report.carryover_note() == "[carryover — (\"you\" here is the learner) Pick up with list comprehensions.]"
    folded = report.with_session_context("my question")
    assert "[carryover — (\"you\" here is the learner) Pick up with list comprehensions.]" in folded
    # the learner-facing transcript stripper removes it along with the other private blocks
    assert _strip_ctx(folded).strip() == "my question"


def test_carryover_note_empty_when_none():
    assert report.carryover_note() == ""


# --- one review per session: every chat, each message once --------------------------------

def _chat(thread_id, mode="onboard"):
    from eklavya.chatstore import touch_chat
    touch_chat(thread_id, mode=mode)


class _Recorder:
    """A fake model that answers `payload` and records every prompt it was sent."""
    def __init__(self, payload):
        self.payload, self.prompts = payload, []

    def invoke(self, messages):
        self.prompts.append(messages[-1].content)
        return _FakeResp(self.payload)


def _stub(monkeypatch, chats: dict, payload):
    monkeypatch.setattr("eklavya.chatstore.transcript",
                        lambda tid, strict=False: list(chats.get(tid, [])))
    model = _Recorder(payload)
    monkeypatch.setattr("eklavya.fallback.build_fallback_chat_model", lambda *a, **k: model)
    return model


def _reviewed(thread_id):
    return _one("SELECT reviewed_turns AS n FROM chats WHERE thread_id=?", (thread_id,))["n"]


_EMPTY = json.dumps({"turns": [], "carryover_note": "", "preferences": [],
                     "misconceptions": [], "cleared": []})


def test_review_reads_onboarding_and_every_chat_in_one_call(monkeypatch):
    _chat("onb")
    sid = _closed_session_on_thread("t-prac")
    chats = {"onb": [{"role": "ai", "text": "How do you like to learn?"},
                     {"role": "you", "text": "examples first please"}],
             "t-prac": [{"role": "ai", "text": "What is a p-value?"},
                        {"role": "you", "text": "the significance level"}]}
    model = _stub(monkeypatch, chats, _EMPTY)
    session_extract._run_extract(sid, "t-prac")
    assert len(model.prompts) == 1
    assert "examples first please" in model.prompts[0] and "the significance level" in model.prompts[0]
    assert "chat (onboarding)" in model.prompts[0]
    assert _reviewed("onb") == 2 and _reviewed("t-prac") == 2


def test_each_message_is_reviewed_once(monkeypatch):
    sid = _closed_session_on_thread("t1")
    chats = {"t1": [{"role": "ai", "text": "Q1?"}, {"role": "you", "text": "OLD ANSWER"}]}
    _stub(monkeypatch, chats, _EMPTY)
    session_extract._run_extract(sid, "t1")
    chats["t1"] += [{"role": "ai", "text": "Q2?"}, {"role": "you", "text": "NEW ANSWER"}]
    sid2 = _closed_session_on_thread("t1")
    model = _stub(monkeypatch, chats, _EMPTY)
    session_extract._run_extract(sid2, "t1")
    assert "NEW ANSWER" in model.prompts[0] and "OLD ANSWER" not in model.prompts[0]
    assert _reviewed("t1") == 4


def test_the_tutor_question_before_new_answers_comes_along_as_context(monkeypatch):
    sid = _closed_session_on_thread("t1")
    chats = {"t1": [{"role": "you", "text": "hi"}, {"role": "ai", "text": "What does LEFT JOIN keep?"}]}
    _stub(monkeypatch, chats, _EMPTY)
    session_extract._run_extract(sid, "t1")
    chats["t1"].append({"role": "you", "text": "only matching rows"})
    sid2 = _closed_session_on_thread("t1")
    model = _stub(monkeypatch, chats, _EMPTY)
    session_extract._run_extract(sid2, "t1")
    assert "already reviewed, for context only): What does LEFT JOIN keep?" in model.prompts[0]


def test_a_chat_with_nothing_new_costs_no_call(monkeypatch):
    sid = _closed_session_on_thread("t1")
    chats = {"t1": [{"role": "you", "text": "hi"}]}
    _stub(monkeypatch, chats, _EMPTY)
    session_extract._run_extract(sid, "t1")
    sid2 = _closed_session_on_thread("t1")
    model = _stub(monkeypatch, chats, _EMPTY)
    session_extract._run_extract(sid2, "t1")
    assert model.prompts == []
    assert _one("SELECT extracted_at FROM sessions WHERE id=?", (sid2,))["extracted_at"]


def test_review_saves_missed_preferences_and_misconceptions(monkeypatch):
    from eklavya import tools
    sid = _closed_session_on_thread("t1")
    tools.schedule_review("joins", "thinks LEFT JOIN drops unmatched rows")
    _stub(monkeypatch, {"t1": [{"role": "you", "text": "I get bored reading, give me an example"},
                               {"role": "ai", "text": "Locked in."}]},
          json.dumps({"turns": [], "carryover_note": "",
                      "preferences": [{"key": "teaching_style", "value": "example first, then test"}],
                      "misconceptions": [{"concept": "p-value", "wrong_model": "significance level"}],
                      "cleared": ["joins"]}))
    session_extract._run_extract(sid, "t1")
    c = connect()
    try:
        assert c.execute("SELECT value FROM learning_prefs WHERE key='teaching_style'").fetchone()[0] \
            == "example first, then test"
        assert [r[0] for r in c.execute(
            "SELECT concept FROM misconceptions WHERE resolved IS NULL")] == ["p-value"]
    finally:
        c.close()


def test_review_does_not_bring_back_a_cleared_misconception(monkeypatch):
    from eklavya import tools
    sid = _closed_session_on_thread("t1")
    tools.schedule_review("closures", "thinks a closure copies the variable")
    tools.clear_misconception("closures")
    _stub(monkeypatch, {"t1": [{"role": "you", "text": "a closure copies the value, right?"}]},
          json.dumps({"misconceptions": [{"concept": "Closures", "wrong_model": "copies"}]}))
    session_extract._run_extract(sid, "t1")
    assert _one("SELECT COUNT(*) AS n FROM misconceptions WHERE resolved IS NULL")["n"] == 0


def test_review_never_overwrites_a_preference_saved_while_it_ran(monkeypatch):
    from eklavya import tools
    sid = _closed_session_on_thread("t1")
    tools.remember_preference("pace", "slow")

    class _Racing(_Recorder):
        def invoke(self, messages):
            tools.remember_preference("pace", "fast now")   # the tutor saves mid-review
            return super().invoke(messages)

    monkeypatch.setattr("eklavya.chatstore.transcript",
                        lambda tid, strict=False: [{"role": "you", "text": "go slow please"}])
    monkeypatch.setattr("eklavya.fallback.build_fallback_chat_model",
                        lambda *a, **k: _Racing(json.dumps(
                            {"preferences": [{"key": "pace", "value": "slow, step by step"}]})))
    session_extract._run_extract(sid, "t1")
    assert _one("SELECT value FROM learning_prefs WHERE key='pace'")["value"] == "fast now"


def test_a_failed_model_call_retries_then_gives_up(monkeypatch):
    sid = _closed_session_on_thread("t1")
    _stub(monkeypatch, {"t1": [{"role": "you", "text": "hello"}]}, payload=None)
    for _ in range(session_extract._MAX_TRIES - 1):
        session_extract._run_extract(sid, "t1")
        assert _reviewed("t1") == 0
        assert _one("SELECT extracted_at FROM sessions WHERE id=?", (sid,))["extracted_at"] is None
    session_extract._run_extract(sid, "t1")
    assert _reviewed("t1") == 1
    assert _one("SELECT extracted_at FROM sessions WHERE id=?", (sid,))["extracted_at"]


def test_a_failed_transcript_read_leaves_everything_pending(monkeypatch):
    sid = _closed_session_on_thread("t1")

    def broken(tid, strict=False):
        raise RuntimeError("checkpoint locked")
    monkeypatch.setattr("eklavya.chatstore.transcript", broken)
    session_extract._run_extract(sid, "t1")
    assert _one("SELECT extracted_at FROM sessions WHERE id=?", (sid,))["extracted_at"] is None


def test_a_long_backlog_is_split_across_calls_not_cut(monkeypatch):
    _chat("onb")
    sid = _closed_session_on_thread("t1")
    monkeypatch.setattr(session_extract, "_CALL_CHARS", 200)
    long = [{"role": "you" if i % 2 else "ai", "text": f"message {i} " + "x" * 80} for i in range(10)]
    model = _stub(monkeypatch, {"onb": long, "t1": long[:4]}, _EMPTY)
    session_extract._run_extract(sid, "t1")
    assert len(model.prompts) > 1
    sent = "\n".join(model.prompts)
    assert all(f"message {i} " in sent for i in range(10))
    assert _reviewed("onb") == 10 and _reviewed("t1") == 4


def test_rewind_pulls_the_reviewed_mark_back(monkeypatch):
    _chat("t1", "practice")
    c = connect()
    try:
        c.execute("UPDATE chats SET reviewed_turns = 6 WHERE thread_id='t1'")
        c.commit()
    finally:
        c.close()
    monkeypatch.setattr("eklavya.chatstore.transcript",
                        lambda tid, strict=False: [{"role": "you", "text": "a"}] * 2)
    session_extract.clamp_reviewed("t1")
    assert _reviewed("t1") == 2


def test_what_the_learner_asked_is_kept_as_doubts(monkeypatch):
    from eklavya import doubts

    sid = _closed_session_on_thread("t-ask")
    payload = json.dumps({"questions": [
        {"topic": "Softmax", "question": "Why divide by the root of d?", "understood": False},
        {"topic": "Hashing", "question": "What is a collision?", "understood": True}, "noise"]})
    _stub_llm(monkeypatch, [{"role": "you", "text": "why divide by the root of d?"}], payload)
    session_extract._run_extract(sid, "t-ask")
    assert [d["question"] for d in doubts.open_doubts()] == ["Why divide by the root of d?"]
