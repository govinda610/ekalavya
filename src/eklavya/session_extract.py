"""Session-close knowledge extraction — learn from a just-finished conversation.

When a NEW session starts, the PREVIOUS (now-closed) session is handed to a cheap model in the
background. It reads that session's transcript + structured signals and writes two durable things
back into the learner's own DB:

  1. SEMANTICALLY-CLASSIFIED tutor_turns (labeled_by='session_extract'): the prose teaching moves
     the real-time tool middleware can't see — explain / hint / worked_example / socratic /
     misconception — each tagged with the concept it was about. These are the poolable
     (intervention → outcome) signal, complementing the middleware's tool-turns.
  2. A short CARRYOVER NOTE on the session row: a 1-3 sentence brief for next time ("stalled on
     recursion base-cases; unlocked it with a stack drawing") that report.py folds into the
     private per-turn session-context briefing.

Design (mirrors questions_refresh.maybe_autorefresh):
  • LAZY — triggered at the NEXT session start, so a CLI one-shot that exits immediately still
    gets extracted on the learner's next visit, and session CLOSE stays zero-latency.
  • OFFLINE-SAFE — no configured LLM provider → clean no-op.
  • NON-BLOCKING — the model call runs on a daemon thread in a COPY of the caller's context (so it
    reads/writes the CURRENT learner's DB), never delaying session start.
  • NEVER RAISES — every failure is swallowed; a broken extraction can't break a session.
  • IDEMPOTENT — each session is extracted at most once (guarded by sessions.extracted_at) and an
    in-flight guard (keyed by db path) stops two starts racing on the same DB.
  • ADDITIVE — only writes new tutor_turns rows + the session's own carryover_note/extracted_at;
    it never touches attempts, ratings, or any existing data.

Scope boundary (YAGNI): this writes poolable signal + a SINGLE-learner carryover note. Reading /
aggregating across learners is a later slice.
"""

from __future__ import annotations

import contextvars
import json
import re
import threading
from datetime import datetime, timezone

from . import config

# In-flight guard: at most one extraction per DB at a time (keyed by db path), so two session
# starts in quick succession can't both spawn an extractor for the same learner.
_inflight_lock = threading.Lock()
_inflight: set[str] = set()

# Bounds (cost + context window): how much transcript to feed, and how long a carryover may be.
_MAX_TURNS = 60
_MAX_TURN_CHARS = 1200
_MAX_ATTEMPTS = 40
_CARRYOVER_MAX = 600
_MAX_EXTRACTED_TURNS = 20

# Teaching-move kinds the extractor may assign (kept aligned with the schema.sql comment).
_ALLOWED_KINDS = {
    "explain", "hint", "worked_example", "socratic", "misconception", "feedback", "question",
}

_SYS = (
    "You are a learning-analytics extractor for a coding tutor. You read ONE finished tutoring "
    "session and output STRICT JSON only — no prose, no markdown fences. You never invent facts "
    "that are not supported by the transcript."
)


def _db_key() -> str:
    try:
        return str(config.paths().db)
    except Exception:
        return ""


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _pending_session(conn):
    """The most recent CLOSED, not-yet-extracted sitting that has a thread to read.
    Returns (session_id, thread_id) or None."""
    row = conn.execute(
        "SELECT id, thread_id FROM sessions "
        "WHERE ended_at IS NOT NULL AND extracted_at IS NULL "
        "AND thread_id IS NOT NULL AND thread_id != '' "
        "ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if not row:
        return None
    return row["id"], row["thread_id"]


def maybe_extract() -> bool:
    """Kick a background extraction of the most recent unextracted closed session, if any.

    Returns True if a worker was launched, False otherwise (offline / nothing pending / already
    in flight / any error). Never raises.
    """
    try:
        from .providers import configured_providers

        if not configured_providers():
            return False  # no LLM configured → clean no-op (offline-safe)

        from .db import connect

        conn = connect()
        try:
            pending = _pending_session(conn)
        finally:
            conn.close()
        if not pending:
            return False
        session_id, thread_id = pending

        key = _db_key()
        with _inflight_lock:
            if key in _inflight:
                return False
            _inflight.add(key)

        ctx = contextvars.copy_context()
        thread = threading.Thread(
            target=ctx.run,
            args=(_run_extract, session_id, thread_id),
            name="eklavya-session-extract",
            daemon=True,
        )
        thread.start()
        return True
    except Exception:
        try:
            with _inflight_lock:
                _inflight.discard(_db_key())
        except Exception:
            pass
        return False


def _run_extract(session_id: int, thread_id: str) -> None:
    """Read the closed session, ask the model to classify it, and persist the result. Runs on a
    daemon thread under a COPY of the caller's context. Never raises; always releases the guard."""
    try:
        from . import chatstore

        turns = chatstore.transcript(thread_id)[:_MAX_TURNS]
        if not turns:
            _stamp_extracted(session_id)  # nothing to read → don't keep retrying this session
            return

        attempts = _session_attempts(session_id)

        from .fallback import build_fallback_chat_model
        from langchain_core.messages import HumanMessage, SystemMessage

        model = build_fallback_chat_model()
        resp = model.invoke([
            SystemMessage(content=_SYS),
            HumanMessage(content=_build_prompt(turns, attempts)),
        ])
        data = _parse(_text_of(resp))
        if data is None:
            return  # transient / parse failure → leave eligible to retry at the next start
        _write(session_id, thread_id, data, _model_name(resp))
    except Exception:
        return  # extraction must never surface an error
    finally:
        with _inflight_lock:
            _inflight.discard(_db_key())


def _session_attempts(session_id: int) -> list[tuple]:
    from .db import connect

    conn = connect()
    try:
        rows = conn.execute(
            "SELECT detail, correct FROM attempts WHERE session_id = ? ORDER BY id LIMIT ?",
            (session_id, _MAX_ATTEMPTS),
        ).fetchall()
    finally:
        conn.close()
    return [(r["detail"], r["correct"]) for r in rows]


def _build_prompt(turns: list[dict], attempts: list[tuple]) -> str:
    lines = []
    for t in turns:
        who = "learner" if t.get("role") == "you" else "tutor"
        body = (t.get("text") or "").strip().replace("\n", " ")
        if len(body) > _MAX_TURN_CHARS:
            body = body[:_MAX_TURN_CHARS].rstrip() + "…"
        lines.append(f"{who}: {body}")
    transcript_text = "\n".join(lines)

    if attempts:
        att_text = "\n".join(
            f"- {(c or 'drill')}: {'correct' if ok else 'incorrect'}" for c, ok in attempts
        )
    else:
        att_text = "(none this session)"

    return (
        "Here is a finished tutoring session.\n\n"
        "TRANSCRIPT (learner = the student, tutor = the AI tutor):\n"
        f"{transcript_text}\n\n"
        "GRADED ATTEMPTS THIS SESSION:\n"
        f"{att_text}\n\n"
        "Extract, grounded ONLY in the above:\n"
        '1. "turns": the tutor\'s distinct teaching MOVES, each as\n'
        '   {"turn_kind": one of explain|hint|worked_example|socratic|misconception|feedback|question,\n'
        '    "concept": short concept label the move was about,\n'
        '    "detail": <=140 chars on what the move did / what unlocked understanding}.\n'
        f"   Only moves clearly present in the transcript. Omit chit-chat. Max {_MAX_EXTRACTED_TURNS}.\n"
        '2. "carryover_note": 1-3 sentences for the START of the learner\'s NEXT session — what they\n'
        "   were working on, what stalled them, what unlocked it, and the single best next step.\n"
        f"   <= {_CARRYOVER_MAX} chars. Empty string if there is nothing worth carrying over.\n\n"
        'Output ONLY this JSON: {"turns": [...], "carryover_note": "..."}'
    )


def _text_of(resp) -> str:
    content = getattr(resp, "content", resp)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for b in content:
            if isinstance(b, dict):
                parts.append(b.get("text") or b.get("content") or "")
            else:
                parts.append(str(b))
        return "".join(parts)
    return str(content or "")


def _model_name(resp) -> str | None:
    meta = getattr(resp, "response_metadata", None) or {}
    if isinstance(meta, dict):
        return meta.get("model_name") or meta.get("model")
    return None


def _parse(raw: str):
    """Lenient JSON parse: pull the outermost {...} even if the model wrapped it in fences/prose."""
    m = re.search(r"\{.*\}", raw or "", re.DOTALL)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _write(session_id: int, thread_id: str, data: dict, model_name: str | None) -> None:
    from .db import connect

    turns = data.get("turns") or []
    note = " ".join((data.get("carryover_note") or "").split())[:_CARRYOVER_MAX]

    conn = connect()
    try:
        if isinstance(turns, list):
            for t in turns[:_MAX_EXTRACTED_TURNS]:
                if not isinstance(t, dict):
                    continue
                kind = (t.get("turn_kind") or "").strip().lower()
                if kind not in _ALLOWED_KINDS:
                    continue
                detail = (t.get("detail") or "").strip()[:140] or None
                conn.execute(
                    "INSERT INTO tutor_turns(session_id, thread_id, turn_kind, labeled_by, "
                    "concept, detail, model) VALUES(?, ?, ?, 'session_extract', ?, ?, ?)",
                    (session_id, thread_id, kind, (t.get("concept") or None), detail, model_name),
                )
        conn.execute(
            "UPDATE sessions SET carryover_note=?, extracted_at=? WHERE id=?",
            (note or None, _utcnow(), session_id),
        )
        conn.commit()
    finally:
        conn.close()


def _stamp_extracted(session_id: int) -> None:
    """Mark a session extracted without a model call (used when its transcript is empty), so it
    isn't re-selected on every subsequent session start."""
    from .db import connect

    conn = connect()
    try:
        conn.execute("UPDATE sessions SET extracted_at=? WHERE id=?", (_utcnow(), session_id))
        conn.commit()
    finally:
        conn.close()
