"""What the learner asks about: every real question from a chat or a paper, kept so it can be taught to.

A doubt is open until the learner shows they understand it. The tutor sees the open ones at the start of
a chat, and the learner sees them on their Progress page.
"""

from __future__ import annotations

from .db import connect
from .path import _now

_TABLE = """CREATE TABLE IF NOT EXISTS doubts (
    id         INTEGER PRIMARY KEY,
    topic      TEXT NOT NULL,
    question   TEXT NOT NULL,
    origin     TEXT NOT NULL DEFAULT 'chat',
    item_id    INTEGER,
    times      INTEGER NOT NULL DEFAULT 1,
    cleared_at TEXT,
    created_at TEXT NOT NULL,
    asked_at   TEXT NOT NULL
)"""


def _conn():
    conn = connect()
    conn.execute(_TABLE)
    return conn


def _line(text, most: int) -> str:
    return " ".join(str(text or "").split())[:most]


def record(topic: str, question: str, origin: str = "chat", item_id: int | None = None, cleared: bool = False) -> int:
    """Keep a question. Asking it again counts it again and opens it again."""
    topic, question = _line(topic, 80) or "General", _line(question, 400)
    if not question:
        return 0
    now = _now()
    conn = _conn()
    try:
        row = conn.execute("SELECT id FROM doubts WHERE topic = ? COLLATE NOCASE AND question = ? COLLATE NOCASE",
                           (topic, question)).fetchone()
        if row:
            conn.execute("UPDATE doubts SET times = times + 1, asked_at = ?, cleared_at = ? WHERE id = ?",
                         (now, now if cleared else None, row["id"]))
            found = row["id"]
        else:
            found = conn.execute("INSERT INTO doubts(topic, question, origin, item_id, cleared_at, created_at, asked_at) "
                                 "VALUES(?, ?, ?, ?, ?, ?, ?)",
                                 (topic, question, origin, item_id, now if cleared else None, now, now)).lastrowid
        conn.commit()
        return found
    finally:
        conn.close()


def clear(doubt_id: int) -> None:
    conn = _conn()
    try:
        conn.execute("UPDATE doubts SET cleared_at = ? WHERE id = ?", (_now(), doubt_id))
        conn.commit()
    finally:
        conn.close()


def open_doubts(limit: int = 100) -> list[dict]:
    """Questions still open, latest first."""
    conn = _conn()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT id, topic, question, origin, item_id, times, asked_at FROM doubts WHERE cleared_at IS NULL "
            "ORDER BY asked_at DESC, id DESC LIMIT ?", (limit,))]
    finally:
        conn.close()


def by_topic(limit: int = 6) -> list[dict]:
    """Open questions grouped by topic, the most asked about first."""
    topics: dict[str, dict] = {}
    for d in open_doubts():
        t = topics.setdefault(d["topic"].casefold(), {"topic": d["topic"], "asked": 0, "questions": []})
        t["asked"] += d["times"]
        t["questions"].append({"id": d["id"], "question": d["question"]})
    return sorted(topics.values(), key=lambda t: -t["asked"])[:limit]


def block(limit: int = 10) -> str:
    """The open questions, for the tutor. Empty when there are none."""
    found = open_doubts(limit)
    if not found:
        return ""
    return "\n".join(["[questions the learner asked lately and has not shown they understand; return to one when it fits]",
                      *(f"- {d['topic']}: {d['question']}" for d in found)])
