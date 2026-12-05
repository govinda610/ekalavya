"""Spaced repetition via FSRS.

Each concept is a "card." We map how the attempt went to an FSRS rating, review
the card, and persist its state so future sessions surface it exactly when it's
about to be forgotten. The full card is stored as JSON so no state is lost.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fsrs import Card, Rating, Scheduler

from .db import connect

_scheduler = Scheduler()


def _rating(correct: bool, confidence: int) -> Rating:
    if not correct:
        return Rating.Again
    # Correct: reward calibrated confidence, but don't over-reward a lucky guess.
    if confidence >= 3:
        return Rating.Easy
    if confidence == 2:
        return Rating.Good
    return Rating.Hard


def schedule(concept: str, correct: bool, confidence: int = 2) -> str:
    """Review the concept's card and persist it. Returns the next due date (ISO)."""
    conn = connect()
    try:
        row = conn.execute("SELECT state_json FROM cards WHERE ref = ?", (concept,)).fetchone()
        card = Card.from_json(row["state_json"]) if row and row["state_json"] else Card()
        card, _ = _scheduler.review_card(card, _rating(correct, confidence))
        due = card.due.astimezone(timezone.utc).isoformat(timespec="seconds")
        conn.execute(
            """INSERT INTO cards(ref, stability, difficulty, due, lapses, state_json)
               VALUES(?, ?, ?, ?, ?, ?)
               ON CONFLICT(ref) DO UPDATE SET
                 stability=excluded.stability, difficulty=excluded.difficulty,
                 due=excluded.due, lapses=cards.lapses + (CASE WHEN ?=0 THEN 1 ELSE 0 END),
                 state_json=excluded.state_json""",
            (concept, card.stability, card.difficulty, due, 0 if correct else 1,
             card.to_json(), int(correct)),
        )
        conn.commit()
    finally:
        conn.close()
    return due


def due_now() -> list[str]:
    """Concept refs whose review is due (or overdue) as of now."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn = connect()
    try:
        rows = conn.execute("SELECT ref FROM cards WHERE due IS NOT NULL AND due <= ?", (now,)).fetchall()
    finally:
        conn.close()
    return [r["ref"] for r in rows]


MINUTES_PER_REVIEW = 2
SESSION_SIZE = 10   # one review session takes the most overdue ten; the rest wait their turn


def session_minutes(n_due: int) -> int:
    """Rough length of one review session when `n_due` reviews are waiting."""
    return min(n_due, SESSION_SIZE) * MINUTES_PER_REVIEW


def review_queue(limit: int = 500) -> list[dict]:
    """The reviews due now, most overdue first: concept, due date, days overdue, lapses and
    the track it was last practised on (empty for a gap logged without a graded drill)."""
    now = datetime.now(timezone.utc)
    conn = connect()
    try:
        rows = conn.execute(
            """SELECT c.ref, c.due, c.lapses,
                      (SELECT a.pillar FROM attempts a WHERE a.detail = c.ref
                       ORDER BY a.id DESC LIMIT 1) AS pillar
               FROM cards c WHERE c.due IS NOT NULL AND c.due <= ?
               ORDER BY c.due ASC LIMIT ?""",
            (now.isoformat(timespec="seconds"), int(limit)),
        ).fetchall()
    finally:
        conn.close()
    queue = []
    for r in rows:
        due = datetime.fromisoformat(r["due"])
        if due.tzinfo is None:
            due = due.replace(tzinfo=timezone.utc)
        queue.append({"concept": r["ref"], "due": r["due"], "days_overdue": max(0, (now - due).days),
                      "lapses": r["lapses"] or 0, "pillar": r["pillar"] or ""})
    return queue


def review_kickoff(queue: list[dict]) -> str:
    """The opening message for a review session over the most overdue part of `queue`."""
    names = ", ".join(q["concept"] for q in queue[:SESSION_SIZE])
    rest = len(queue) - SESSION_SIZE
    more = f" ({rest} more stay queued for next time)" if rest > 0 else ""
    return (f"Run my spaced-review session. These are due, most overdue first: {names}{more}. "
            "Take them one at a time: a short question I answer from memory with no hints first, "
            "ask my confidence, grade and record each one under that exact concept name so its "
            "next review is rescheduled. Teach only where I miss.")
