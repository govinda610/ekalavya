"""Closing a session on purpose: the end is stamped, the wrap-up lists what was cleared, what to
revisit and when reviews come back (across the several idle-gap sittings of one evening), the chat
is saved as markdown for later sessions, and the note for next time is polled until written."""

import os
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="eklavya-close-")
os.environ["EKLAVYA_HOME"] = _TMP
os.environ["EKLAVYA_PROFILE"] = str(Path(_TMP) / "profile.md")

import pytest  # noqa: E402

from eklavya import scheduling, session_close  # noqa: E402
from eklavya.db import connect, init_db  # noqa: E402

T = "thread-close-test-0001"


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    from eklavya import config
    if config.DB_PATH.exists():
        config.DB_PATH.unlink()
    init_db()
    monkeypatch.setattr("eklavya.session_extract.maybe_extract", lambda: False)   # no model calls
    yield


def _sitting(started, ended=None, note=None, current=False):
    conn = connect()
    cur = conn.execute("INSERT INTO sessions(started_at, ended_at, thread_id, carryover_note, mode) VALUES(?, ?, ?, ?, 'practice')",
                       (started, ended, T, note))
    sid = cur.lastrowid
    if current:
        conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('current_session', ?)", (str(sid),))
    conn.commit()
    conn.close()
    return sid


def _attempt(at, concept, correct):
    conn = connect()
    conn.execute("INSERT INTO attempts(confidence, correct, seconds, ai_off, detail, curriculum_concept, created_at) "
                 "VALUES(2, ?, 30, 1, ?, ?, ?)", (correct, concept + " drill", concept, at))
    conn.commit()
    conn.close()


def test_close_summarises_the_whole_evening_and_stamps_the_end():
    _sitting("2026-12-21 10:00:00", "2026-12-21 11:00:00", note="older, already wrapped")
    _sitting("2026-12-22 14:00:00", "2026-12-22 15:00:00")          # first sitting of the evening
    sid = _sitting("2026-12-22 16:00:00", current=True)              # the open one
    _attempt("2026-12-21 10:30:00", "Old concept", 1)                # before the window: not counted
    _attempt("2026-12-22 14:10:00", "Sorting with keys", 0)
    _attempt("2026-12-22 16:10:00", "Sorting with keys", 1)          # last attempt decides: cleared
    _attempt("2026-12-22 16:20:00", "Shallow copies", 0)
    scheduling.schedule("Sorting with keys", correct=True)

    out = session_close.close_session(T)
    assert out["session"] == sid
    assert out["cleared"] == ["Sorting with keys"]
    assert out["revisit"] == ["Shallow copies"]
    assert [b["concept"] for b in out["comes_back"]] == ["Sorting with keys"]
    conn = connect()
    assert conn.execute("SELECT ended_at FROM sessions WHERE id = ?", (sid,)).fetchone()["ended_at"]
    assert conn.execute("SELECT value FROM meta WHERE key = 'current_session'").fetchone()["value"] == ""
    conn.close()


def test_the_note_for_next_time_is_pending_then_ready():
    sid = _sitting("2026-12-22 16:00:00", current=True)
    session_close.close_session(T)
    assert session_close.next_time_note(sid) is None          # not written yet
    conn = connect()
    conn.execute("UPDATE sessions SET carryover_note = 'Start with  graphs.', extracted_at = 'x' WHERE id = ?", (sid,))
    conn.commit()
    conn.close()
    assert session_close.next_time_note(sid) == "Start with graphs."


def test_the_chat_is_saved_as_markdown(monkeypatch):
    from eklavya import config

    monkeypatch.setattr("eklavya.chatstore.transcript",
                        lambda t: [{"role": "you", "text": "end session"}, {"role": "ai", "text": "Done. Next: graphs."}])
    monkeypatch.setattr("eklavya.chatstore.get_chat", lambda t: {"title": "Review session", "mode": "practice"})
    rel = session_close.write_transcript(T)
    text = (config.paths().workspace / rel).read_text()
    assert rel.startswith("chats/") and rel.endswith(f"-{T[:8]}.md")
    assert "# Review session" in text and "## Learner" in text and "Next: graphs." in text


def test_close_endpoint_and_page():
    from starlette.testclient import TestClient

    from eklavya.webapp import _INDEX, create_app

    sid = _sitting("2026-12-22 16:00:00", current=True)
    c = TestClient(create_app())
    out = c.post("/api/session/close", json={"thread": T}).json()
    assert out["session"] == sid
    assert c.get(f"/api/session/{sid}/next").json() == {"ready": False, "note": ""}
    for needle in ('id="wrapcard"', "function closeSession", "[[end:session]]", "_pollNext"):
        assert needle in _INDEX, needle
