"""Closing a study session on purpose (the learner presses End session, or says they are done and
the tutor ends its reply with the [[end:session]] marker).

Until now a sitting only closed after an idle gap, so a session the learner had clearly finished
had no end time, no transcript the tutor could read later, and no note for next time. Closing:

1. stamps the end (progress.end_session),
2. writes the chat as plain markdown to /workspace/chats/<date>-<thread>.md, so a later session
   can read or grep what was said and agreed (the checkpoint store is not readable by the tutor),
3. starts the background review that writes the note for next time (session_extract), and
4. returns what the learner did, for the wrap-up card: concepts cleared, concepts to revisit,
   and when each review comes back.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import config
from .db import connect


def _window_start(conn, sid: int | None, thread_id: str | None) -> str | None:
    """When "this session" began from the learner's point of view: the web app opens a new
    sitting after each idle gap, so one evening can be several sittings on one chat. Count from
    the first sitting since the last one that was wrapped up (has a note for next time)."""
    last_wrapped = conn.execute(
        "SELECT COALESCE(MAX(id), 0) AS id FROM sessions WHERE carryover_note IS NOT NULL AND carryover_note != ''"
    ).fetchone()["id"]
    if thread_id:
        row = conn.execute("SELECT MIN(started_at) AS s FROM sessions WHERE thread_id = ? AND id > ?",
                           (thread_id, last_wrapped)).fetchone()
        if row and row["s"]:
            return row["s"]
    if sid:
        row = conn.execute("SELECT started_at FROM sessions WHERE id = ?", (sid,)).fetchone()
        return row["started_at"] if row else None
    return None


def _summary(conn, since: str) -> dict:
    """What happened since `since`: per concept, the last graded attempt decides cleared or revisit;
    reviews rescheduled in the window, with their next due date."""
    from fsrs import Card

    last: dict[str, int] = {}
    for r in conn.execute("SELECT COALESCE(NULLIF(curriculum_concept, ''), detail) AS c, correct FROM attempts "
                          "WHERE created_at >= ? ORDER BY created_at, id", (since,)):
        if r["c"]:
            last[r["c"]] = int(r["correct"] or 0)
    since_dt = datetime.fromisoformat(since.replace(" ", "T")).replace(tzinfo=timezone.utc)
    back = []
    for r in conn.execute("SELECT ref, due, state_json FROM cards WHERE state_json IS NOT NULL"):
        lr = Card.from_json(r["state_json"]).last_review
        if lr and lr >= since_dt:
            back.append({"concept": r["ref"], "due": (r["due"] or "")[:10]})
    back.sort(key=lambda x: x["due"])
    return {"cleared": [c for c, ok in last.items() if ok], "revisit": [c for c, ok in last.items() if not ok],
            "comes_back": back}


def _ts(value: str | None) -> datetime | None:
    if not value:
        return None
    t = datetime.fromisoformat(value.replace(" ", "T").replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _minutes(conn, since: str, thread_id: str | None, sid: int | None) -> int | None:
    """Time actually spent: the sum of each sitting's length (start to end, or to its last
    activity), not the wall-clock span, since one session can stretch over idle gaps and days."""
    rows = conn.execute("SELECT started_at, ended_at, last_active FROM sessions WHERE started_at >= ? "
                        "AND (thread_id = ? OR id = ?)", (since, thread_id or "", sid or -1)).fetchall()
    now = datetime.now(timezone.utc)
    total = 0.0
    for r in rows:
        start = _ts(r["started_at"])
        end = _ts(r["ended_at"]) or now
        last = _ts(r["last_active"])
        if last:   # left open and idle: count up to a little after the last activity
            end = min(end, last + timedelta(minutes=10))
        if start and end > start:
            total += (end - start).total_seconds()
    return max(1, round(total / 60)) if total else None


def write_transcript(thread_id: str) -> str | None:
    """The chat as markdown under /workspace/chats/, overwritten on each close. Returns the
    workspace-relative path, or None when there is nothing to write."""
    from .chatstore import get_chat, transcript

    turns = transcript(thread_id)
    if not turns:
        return None
    meta = get_chat(thread_id) or {}
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    rel = f"chats/{day}-{thread_id[:8]}.md"
    path = config.paths().workspace / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"# {meta.get('title') or 'Chat'}", "",
             f"Mode: {meta.get('mode') or 'chat'} · thread {thread_id} · written {day}", ""]
    for t in turns:
        who = "Learner" if t["role"] == "you" else "Tutor"
        lines += [f"## {who}", "", t["text"], ""]
    path.write_text("\n".join(lines), encoding="utf-8")
    return rel


def close_session(thread_id: str | None) -> dict:
    """Close the current sitting and return the wrap-up for the card."""
    from .progress import current_session, end_session

    conn = connect()
    try:
        sid = current_session(conn)
        if sid is None and thread_id:   # already closed by an idle gap: wrap up its last sitting
            row = conn.execute("SELECT id FROM sessions WHERE thread_id = ? ORDER BY id DESC LIMIT 1",
                               (thread_id,)).fetchone()
            sid = row["id"] if row else None
        since = _window_start(conn, sid, thread_id)
        summary = _summary(conn, since) if since else {"cleared": [], "revisit": [], "comes_back": []}
        minutes = _minutes(conn, since, thread_id, sid) if since else None
    finally:
        conn.close()
    end_session()
    conn = connect()
    try:
        if sid:
            conn.execute("UPDATE sessions SET ended_at = COALESCE(ended_at, ?) WHERE id = ?",
                         (datetime.now(timezone.utc).isoformat(timespec="seconds"), sid))
            conn.commit()
        xp = conn.execute("SELECT COALESCE(SUM(amount), 0) AS xp FROM rewards WHERE kind = 'xp' AND created_at >= ?",
                          (since or "9999",)).fetchone()["xp"]
    finally:
        conn.close()
    transcript_path = None
    if thread_id:
        try:
            transcript_path = write_transcript(thread_id)
        except Exception:
            transcript_path = None
    try:
        from .session_extract import maybe_extract

        maybe_extract()   # background: the note for next time arrives a little later
    except Exception:
        pass
    return {"session": sid, "minutes": minutes, "xp": int(xp or 0), "transcript": transcript_path, **summary}


def close_with_note(note: str) -> dict:
    """Close a sitting run by an outside agent (MCP). The app has no transcript of it to review, so
    the agent writes the note for next time itself."""
    from .progress import ensure_session

    sid = ensure_session(30, "agent")
    conn = connect()
    try:
        conn.execute("UPDATE sessions SET carryover_note = ?, extracted_at = ? WHERE id = ?",
                     (" ".join(note.split()), datetime.now(timezone.utc).isoformat(timespec="seconds"), sid))
        conn.commit()
    finally:
        conn.close()
    return close_session(None)


def next_time_note(sid: int) -> str | None:
    """The note for next time once the background review has written it (None while pending)."""
    conn = connect()
    try:
        row = conn.execute("SELECT carryover_note, extracted_at FROM sessions WHERE id = ?", (sid,)).fetchone()
    finally:
        conn.close()
    if not row:
        return ""
    if row["carryover_note"]:
        return " ".join(row["carryover_note"].split())
    return "" if row["extracted_at"] else None
