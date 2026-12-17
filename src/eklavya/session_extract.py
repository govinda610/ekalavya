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

        turns = chatstore.transcript(thread_id)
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
            "SELECT detail, correct FROM attempts WHERE session_id = ? ORDER BY id",
            (session_id,),
        ).fetchall()
    finally:
        conn.close()
    return [(r["detail"], r["correct"]) for r in rows]


def _build_prompt(turns: list[dict], attempts: list[tuple]) -> str:
    lines = []
    for t in turns:
        who = "learner" if t.get("role") == "you" else "tutor"
        body = (t.get("text") or "").strip().replace("\n", " ")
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
        f"   Only moves clearly present in the transcript. Omit chit-chat.\n"
        '2. "carryover_note": 1-3 sentences for the START of the learner\'s NEXT session — what they\n'
        "   were working on, what stalled them, what unlocked it, and the single best next step.\n"
        "   Empty string if there is nothing worth carrying over.\n\n"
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
    note = " ".join((data.get("carryover_note") or "").split())

    conn = connect()
    try:
        if isinstance(turns, list):
            for t in turns:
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


# ── Memory sweep: a backstop so what the learner said is never lost ─────────────────────────
# The tutor is told to save preferences (remember_preference) and misconceptions
# (schedule_review) as they come up, but a model can say "locked in" and not call the tool.
# So every chat that changed since it was last swept (onboarding included, which has no
# session row) is re-read once, and anything the tutor missed is written. Same rules as above:
# background, offline-safe, never raises.

_MEM_SYS = (
    "You read ONE tutoring chat and list what the tutor should have saved about the learner. "
    "Output STRICT JSON only. Never invent anything the learner did not say or show."
)


def _chats_to_sweep(conn) -> list[str]:
    try:
        rows = conn.execute(
            "SELECT thread_id FROM chats WHERE memory_swept_at IS NULL "
            "OR memory_swept_at < updated_at ORDER BY updated_at").fetchall()
    except Exception:
        return []  # older DB without the column yet
    return [r["thread_id"] for r in rows if r["thread_id"]]


def maybe_sweep_memory() -> bool:
    """Start a background sweep of every chat changed since its last sweep. True if started."""
    try:
        from .providers import configured_providers

        if not configured_providers():
            return False
        from .db import connect

        conn = connect()
        try:
            threads = _chats_to_sweep(conn)
        finally:
            conn.close()
        if not threads:
            return False
        key = "memory:" + _db_key()
        with _inflight_lock:
            if key in _inflight:
                return False
            _inflight.add(key)
        ctx = contextvars.copy_context()
        threading.Thread(target=ctx.run, args=(_sweep, threads, key),
                         name="eklavya-memory-sweep", daemon=True).start()
        return True
    except Exception:
        return False


def _sweep(threads: list[str], key: str) -> None:
    try:
        for thread_id in threads:
            try:
                sweep_chat(thread_id)
            except Exception:
                continue  # one bad chat must not stop the rest
    finally:
        with _inflight_lock:
            _inflight.discard(key)


def _memory_prompt(turns: list[dict], prefs: list[tuple], open_wrong: list[str]) -> str:
    lines = []
    for t in turns:
        who = "learner" if t.get("role") == "you" else "tutor"
        lines.append(f"{who}: " + " ".join((t.get("text") or "").split()))
    saved = "\n".join(f"- {k}: {v}" for k, v in prefs) or "(none)"
    wrong = "\n".join(f"- {c}" for c in open_wrong) or "(none)"
    return (
        "CHAT:\n" + "\n".join(lines) + "\n\n"
        "PREFERENCES ALREADY SAVED (key: value):\n" + saved + "\n\n"
        "MISCONCEPTIONS ALREADY RECORDED AND NOT YET CLEARED:\n" + wrong + "\n\n"
        "Return JSON with three lists:\n"
        '1. "preferences": durable things the LEARNER said about how they want to be taught or how '
        "they learn (style, pace, examples, hints, language, revision, what bores or overwhelms "
        "them) that the saved list does not already cover. Each {\"key\": short_snake_case, "
        "\"value\": the preference in plain words}. To extend an existing key, reuse its key and "
        "give the FULL merged value (keep everything from the old value that is still true).\n"
        '2. "misconceptions": wrong ideas the learner showed in this chat that are not in the '
        "recorded list. Each {\"concept\": short label, \"wrong_model\": what they believe, in a "
        "few words}. Leave out simple slips and things they fixed themselves straight away.\n"
        '3. "cleared": labels from the recorded list that the learner, in this chat, showed they '
        "now understand correctly in their own words or work, without being handed the answer.\n"
        'Output ONLY: {"preferences": [...], "misconceptions": [...], "cleared": [...]}'
    )


def sweep_chat(thread_id: str) -> dict:
    """Read one chat and save the preferences/misconceptions the tutor missed. Stamps the chat
    as swept only when the model answered, so a failed sweep is retried next time."""
    from . import chatstore, tools
    from .db import connect

    started = _sqlite_now()
    turns = chatstore.transcript(thread_id)
    conn = connect()
    try:
        prefs = [(r["key"], r["value"]) for r in conn.execute(
            "SELECT key, value FROM learning_prefs ORDER BY key")]
        open_wrong = [r["concept"] for r in conn.execute(
            "SELECT DISTINCT concept FROM misconceptions WHERE resolved IS NULL "
            "AND concept IS NOT NULL AND TRIM(concept) <> ''")]
    finally:
        conn.close()
    done = {"preferences": 0, "misconceptions": 0, "cleared": 0}
    if any(t.get("role") == "you" for t in turns):
        from .fallback import build_fallback_chat_model
        from langchain_core.messages import HumanMessage, SystemMessage

        resp = build_fallback_chat_model().invoke([
            SystemMessage(content=_MEM_SYS),
            HumanMessage(content=_memory_prompt(turns, prefs, open_wrong)),
        ])
        data = _parse(_text_of(resp))
        if data is None:
            return done  # leave the chat unswept so it is tried again
        current = dict(prefs)
        for p in data.get("preferences") or []:
            if not isinstance(p, dict):
                continue
            k, v = str(p.get("key") or "").strip(), str(p.get("value") or "").strip()
            if k and v and current.get(k, "").strip() != v:
                tools.remember_preference(k, v)
                done["preferences"] += 1
        known = {c.lower().strip() for c in open_wrong}
        for m in data.get("misconceptions") or []:
            if not isinstance(m, dict):
                continue
            concept = str(m.get("concept") or "").strip()
            if concept and concept.lower() not in known:
                tools.schedule_review(concept, str(m.get("wrong_model") or "").strip())
                known.add(concept.lower())
                done["misconceptions"] += 1
        for c in data.get("cleared") or []:
            if isinstance(c, str) and c.strip().lower() in {w.lower().strip() for w in open_wrong}:
                tools.clear_misconception(c.strip(), "shown correctly in a later chat")
                done["cleared"] += 1
    conn = connect()
    try:
        conn.execute("UPDATE chats SET memory_swept_at = ? WHERE thread_id = ?", (started, thread_id))
        conn.commit()
    finally:
        conn.close()
    return done


def _sqlite_now() -> str:
    """Same format as chats.updated_at (sqlite datetime('now')), so the two compare correctly."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
