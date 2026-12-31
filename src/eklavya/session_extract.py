"""End-of-session review — one pass over what was said, so nothing the learner said is lost.

When a NEW session starts, the PREVIOUS (now-closed) session is reviewed in the background. The
review reads every message added since the last review, in every chat (onboarding and the
terminal apps included), and writes back into the learner's own DB:

  1. SEMANTICALLY-CLASSIFIED tutor_turns (labeled_by='session_extract'): the prose teaching moves
     the real-time tool middleware can't see, each tagged with the concept it was about.
  2. A short CARRYOVER NOTE on the session row, which report.py folds into the private
     per-turn session-context briefing next time.
  3. The learner's real QUESTIONS (doubts.py), and the PREFERENCES and MISCONCEPTIONS the tutor did not save itself, and
     misconceptions the learner has since shown they understand (cleared).

Each message is read once: chats.reviewed_turns marks how far a chat has been reviewed, and a
review sends only the turns after it (plus the tutor turn just before, as context). A normal
session is one model call; a long backlog is split into several calls, never cut short.

Design:
  • LAZY — triggered at the NEXT session start, so session CLOSE stays zero-latency.
  • OFFLINE-SAFE — no configured LLM provider → clean no-op.
  • NON-BLOCKING — runs on a daemon thread in a COPY of the caller's context (so it reads and
    writes the CURRENT learner's DB), never delaying session start.
  • NEVER RAISES — a failed read or model call leaves the rest for the next start; after
    _MAX_TRIES failures that part is marked reviewed so it is not paid for forever.
  • IDEMPOTENT — each session is reviewed once (sessions.extracted_at), with an in-flight guard
    keyed by db path.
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
    "You review ONE finished tutoring session for a tutor app: its teaching moves, a note for "
    "next time, and what the tutor should have saved about the learner. You output STRICT JSON "
    "only — no prose, no markdown fences. You never invent anything the chat does not show."
)

# Messages sent per model call. A normal session fits in one call; a long backlog (the first
# review of an account's older chats) is split over several, so nothing is dropped.
_CALL_CHARS = 120_000
# A session the model fails on this many times is marked reviewed, so it is not paid for forever.
_MAX_TRIES = 3
_failures: dict[tuple[str, int], int] = {}


def _db_key() -> str:
    try:
        return str(config.paths().db)
    except Exception:
        return ""


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _pending_session(conn):
    """The most recent CLOSED, not-yet-reviewed sitting. Returns (session_id, thread_id) or None
    (thread_id may be None: the review reads every chat with new messages, not one thread)."""
    row = conn.execute(
        "SELECT id, thread_id FROM sessions "
        "WHERE ended_at IS NOT NULL AND extracted_at IS NULL "
        "ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if not row:
        return None
    return row["id"], (row["thread_id"] or None)


def maybe_extract() -> bool:
    """Kick a background review of the most recent unreviewed closed session, if any.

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


# ── What is new since the last review ──────────────────────────────────────────────────────
# Each chat keeps chats.reviewed_turns: how many of its turns a review has read. A review reads
# only the turns after that mark, in every chat (onboarding and the terminal apps included), so
# each message is read once, however many sessions a chat spans.

def _new_turns() -> list[dict]:
    """Every chat's unreviewed turns, as units {thread, mode, idx, role, text, context}. The tutor
    turn just before a chat's first new turn comes along as context (marked, not re-reviewed)."""
    from . import chatstore
    from .db import connect

    conn = connect()
    try:
        chats = conn.execute(
            "SELECT thread_id, mode, reviewed_turns FROM chats ORDER BY updated_at").fetchall()
    finally:
        conn.close()
    units = []
    for c in chats:
        turns = chatstore.transcript(c["thread_id"], strict=True)
        start = min(c["reviewed_turns"] or 0, len(turns))
        if start >= len(turns):
            continue
        if start > 0 and turns[start - 1].get("role") == "ai":
            units.append({"thread": c["thread_id"], "mode": c["mode"], "idx": start - 1,
                          "role": "ai", "text": turns[start - 1].get("text") or "", "context": True})
        for i in range(start, len(turns)):
            units.append({"thread": c["thread_id"], "mode": c["mode"], "idx": i,
                          "role": turns[i].get("role"), "text": turns[i].get("text") or "",
                          "context": False})
    return units


def _batches(units: list[dict]) -> list[list[dict]]:
    """Split the units into calls of about _CALL_CHARS each (one call for a normal session)."""
    out, cur, size = [], [], 0
    for u in units:
        n = len(u["text"]) + 20
        if cur and size + n > _CALL_CHARS:
            out.append(cur)
            cur, size = [], 0
        cur.append(u)
        size += n
    if cur:
        out.append(cur)
    return out


def _advance(batch: list[dict]) -> None:
    """Mark the batch's turns as reviewed (never moves a chat's mark backwards)."""
    from .db import connect

    upto: dict[str, int] = {}
    for u in batch:
        if not u["context"]:
            upto[u["thread"]] = max(upto.get(u["thread"], 0), u["idx"] + 1)
    conn = connect()
    try:
        for thread, n in upto.items():
            conn.execute("UPDATE chats SET reviewed_turns = MAX(reviewed_turns, ?) "
                         "WHERE thread_id = ?", (n, thread))
        conn.commit()
    finally:
        conn.close()


def _memory() -> tuple[dict, list[str], list[str]]:
    """Saved preferences, misconceptions still open, and ones already cleared."""
    from .db import connect

    conn = connect()
    try:
        prefs = {r["key"]: (r["value"] or "") for r in conn.execute(
            "SELECT key, value FROM learning_prefs ORDER BY key")}
        rows = conn.execute(
            "SELECT concept, resolved FROM misconceptions "
            "WHERE concept IS NOT NULL AND TRIM(concept) <> ''").fetchall()
    finally:
        conn.close()
    open_wrong = sorted({" ".join(r["concept"].split()) for r in rows if r["resolved"] is None})
    cleared = sorted({" ".join(r["concept"].split()) for r in rows if r["resolved"] is not None}
                     - set(open_wrong))
    return prefs, open_wrong, cleared


def _run_extract(session_id: int, thread_id: str | None) -> None:
    """Review everything new since the last review, save what it finds, and mark the session
    reviewed. Runs on a daemon thread under a COPY of the caller's context. Never raises; always
    releases the guard. A failed read or model call leaves the rest for the next start."""
    try:
        units = _new_turns()
        if not any(u["role"] == "you" and not u["context"] for u in units):
            for b in _batches(units):
                _advance(b)      # only tutor kickoffs: nothing to review
            _stamp_extracted(session_id)
            return

        attempts = _session_attempts(session_id)

        from .fallback import build_fallback_chat_model
        from langchain_core.messages import HumanMessage, SystemMessage

        model = build_fallback_chat_model()
        note = ""
        model_name = None
        for batch in _batches(units):
            prefs, open_wrong, cleared = _memory()
            try:
                resp = model.invoke([
                    SystemMessage(content=_SYS),
                    HumanMessage(content=_build_prompt(batch, attempts, prefs, open_wrong, cleared)),
                ])
                data = _parse(_text_of(resp))
            except Exception:
                data = None
            if data is None:
                key = (_db_key(), session_id)
                _failures[key] = _failures.get(key, 0) + 1
                if _failures[key] < _MAX_TRIES:
                    return   # transient → retried at the next start, from this batch on
                _advance(batch)   # give up on this part rather than pay for it forever
                continue
            model_name = _model_name(resp) or model_name
            _save_memory(data, prefs, open_wrong, cleared)
            _write_turns(session_id, thread_id or batch[0]["thread"], data, model_name)
            note = " ".join((data.get("carryover_note") or "").split()) or note
            _advance(batch)
        _failures.pop((_db_key(), session_id), None)
        _finish(session_id, note)
    except Exception:
        return  # review must never surface an error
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


_MODE_NAMES = {"onboard": "onboarding"}


def _build_prompt(batch: list[dict], attempts: list[tuple], prefs: dict, open_wrong: list[str],
                  cleared: list[str]) -> str:
    lines, current = [], None
    for u in batch:
        if u["thread"] != current:
            current = u["thread"]
            mode = _MODE_NAMES.get(u["mode"] or "", u["mode"] or "chat")
            lines.append(f"\n--- chat ({mode}) ---")
        who = "learner" if u["role"] == "you" else "tutor"
        tag = " (earlier, already reviewed, for context only)" if u["context"] else ""
        lines.append(f"{who}{tag}: " + " ".join(u["text"].split()))
    transcript_text = "\n".join(lines).strip()

    if attempts:
        att_text = "\n".join(
            f"- {(c or 'drill')}: {'correct' if ok else 'incorrect'}" for c, ok in attempts
        )
    else:
        att_text = "(none this session)"
    saved = "\n".join(f"- {k}: {v}" for k, v in prefs.items()) or "(none)"
    wrong = "\n".join(f"- {c}" for c in open_wrong) or "(none)"
    done_wrong = "\n".join(f"- {c}" for c in cleared) or "(none)"

    return (
        "Here is what the learner and tutor said since the last review (one or more chats).\n\n"
        "TRANSCRIPT (learner = the student, tutor = the AI tutor):\n"
        f"{transcript_text}\n\n"
        "GRADED ATTEMPTS THIS SESSION:\n"
        f"{att_text}\n\n"
        "PREFERENCES ALREADY SAVED (key: value):\n" + saved + "\n\n"
        "MISCONCEPTIONS ALREADY RECORDED AND NOT YET CLEARED:\n" + wrong + "\n\n"
        "MISCONCEPTIONS ALREADY CLEARED (never list these again):\n" + done_wrong + "\n\n"
        "Extract, grounded ONLY in the above:\n"
        '1. "turns": the tutor\'s distinct teaching MOVES, each as\n'
        '   {"turn_kind": one of explain|hint|worked_example|socratic|misconception|feedback|question,\n'
        '    "concept": short concept label the move was about,\n'
        '    "detail": <=140 chars on what the move did / what unlocked understanding}.\n'
        "   Only moves clearly present in the transcript. Omit chit-chat.\n"
        '2. "carryover_note": 1-3 sentences for the START of the learner\'s NEXT session — what they\n'
        "   were working on, what stalled them, what unlocked it, and the single best next step.\n"
        "   The learner reads it too: address them as \"you\", never as he, she or by name.\n"
        "   Empty string if there is nothing worth carrying over.\n"
        '3. "preferences": durable things the LEARNER said about how they want to be taught or how '
        "they learn (style, pace, examples, hints, language, revision, what bores or overwhelms "
        "them) that the saved list does not already cover. Each {\"key\": short_snake_case, "
        "\"value\": the preference in plain words}. To extend an existing key, reuse its key and "
        "give the FULL merged value (keep everything from the old value that is still true).\n"
        '4. "misconceptions": wrong ideas the learner showed that are in neither misconception list '
        "above. Each {\"concept\": short label, \"wrong_model\": what they believe, in a few "
        "words}. Leave out simple slips and things they fixed themselves straight away.\n"
        '5. "cleared": labels from the not-yet-cleared list that the learner showed they now '
        "understand correctly in their own words or work, without being handed the answer.\n"
        '6. "questions": what the LEARNER asked because they did not know or were unsure, about a subject. '
        'Each {"topic": the idea in 1-4 words, "question": their question in their own words, complete enough '
        'to make sense alone, "understood": true only if they later showed they understood it}. Leave out '
        "requests (give me a drill, next), questions about the app, and answers to the tutor.\n\n"
        'Output ONLY this JSON: {"turns": [...], "carryover_note": "...", "preferences": [...], '
        '"misconceptions": [...], "cleared": [...], "questions": [...]}'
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


def _write_turns(session_id: int, thread_id: str | None, data: dict,
                 model_name: str | None) -> None:
    from .db import connect

    turns = data.get("turns") or []
    if not isinstance(turns, list):
        return
    conn = connect()
    try:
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
        conn.commit()
    finally:
        conn.close()


def _save_memory(data: dict, seen_prefs: dict, open_wrong: list[str], cleared: list[str]) -> None:
    """Save the preferences and misconceptions the tutor missed, and clear the fixed ones."""
    from . import doubts, tools
    from .db import connect

    for p in data.get("preferences") or []:
        if not isinstance(p, dict):
            continue
        k, v = str(p.get("key") or "").strip(), str(p.get("value") or "").strip()
        if not (k and v) or seen_prefs.get(k, "").strip() == v:
            continue
        conn = connect()
        try:
            row = conn.execute("SELECT value FROM learning_prefs WHERE key = ?", (k,)).fetchone()
        finally:
            conn.close()
        if ((row["value"] or "") if row else "") != seen_prefs.get(k, ""):
            continue  # the tutor saved this key while we were reading: its value wins
        tools.remember_preference(k, v)
    for q in data.get("questions") or []:
        if isinstance(q, dict):
            doubts.record(q.get("topic"), q.get("question"), cleared=q.get("understood") is True)
    known = {c.casefold() for c in open_wrong} | {c.casefold() for c in cleared}
    for m in data.get("misconceptions") or []:
        if not isinstance(m, dict):
            continue
        concept = " ".join(str(m.get("concept") or "").split())
        if concept and concept.casefold() not in known:
            tools.schedule_review(concept, str(m.get("wrong_model") or "").strip())
            known.add(concept.casefold())
    still_open = {c.casefold() for c in open_wrong}
    for c in data.get("cleared") or []:
        label = " ".join(str(c).split()) if isinstance(c, str) else ""
        if label and label.casefold() in still_open:
            tools.clear_misconception(label, "shown correctly in a later chat")
            still_open.discard(label.casefold())


def _finish(session_id: int, note: str) -> None:
    from .db import connect

    conn = connect()
    try:
        conn.execute("UPDATE sessions SET carryover_note=?, extracted_at=? WHERE id=?",
                     (note or None, _utcnow(), session_id))
        conn.commit()
    finally:
        conn.close()


def _stamp_extracted(session_id: int) -> None:
    """Mark a session reviewed without a model call (nothing new to read), so it isn't
    re-selected on every subsequent session start."""
    _finish(session_id, "")


def clamp_reviewed(thread_id: str) -> None:
    """After a rewind shortens a chat, pull its reviewed mark back so new turns are read."""
    from . import chatstore
    from .db import connect

    try:
        n = len(chatstore.transcript(thread_id, strict=True))
        conn = connect()
        try:
            conn.execute("UPDATE chats SET reviewed_turns = MIN(reviewed_turns, ?) "
                         "WHERE thread_id = ?", (n, thread_id))
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass
