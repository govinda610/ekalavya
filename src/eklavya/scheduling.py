"""Spaced repetition via FSRS.

Each concept is a "card." We map how the attempt went to an FSRS rating, review
the card, and persist its state so future sessions surface it exactly when it's
about to be forgotten. The full card is stored as JSON so no state is lost.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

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


def label_key(concept: str) -> str:
    """A concept label reduced to what matters for "is this the same card": case, spaces,
    underscores and hyphens ignored ("first_duplicate_char" = "First-duplicate char")."""
    import re

    return " ".join(re.sub(r"[_\-]+", " ", concept or "").split()).casefold()


def existing_ref(conn, concept: str) -> str:
    """The card this concept label belongs to: an existing card with the same label key, else
    the label itself (so the same idea written two ways never becomes two cards)."""
    key = label_key(concept)
    for r in conn.execute("SELECT ref FROM cards"):
        if label_key(r["ref"]) == key:
            return r["ref"]
    return concept


def curriculum_names(conn) -> list[str]:
    try:
        return [r["concept"] for r in conn.execute("SELECT concept FROM curriculum")]
    except Exception:
        return []


def resolve_review_ref(conn, label: str, curriculum_concept: str = "") -> tuple[str | None, list[str]]:
    """The ONE card a review belongs to. Cards are filed under the learner's curriculum concepts
    (a fixed list), never under a name made up for a single drill, so the same idea can't become
    several cards. Returns (ref, suggestions): ref is None when the learner has a curriculum but
    neither `curriculum_concept` nor `label` names one of its concepts (or an existing card), and
    suggestions are the closest curriculum concepts to choose from. With no curriculum yet (a
    brand-new account) the label itself is used."""
    names = curriculum_names(conn)
    by_key = {label_key(n): n for n in names}
    for cand in (curriculum_concept, label):
        if cand and label_key(cand) in by_key:
            return by_key[label_key(cand)], []
    for r in conn.execute("SELECT ref FROM cards"):
        if label_key(r["ref"]) == label_key(label):
            return r["ref"], []
    if not names:
        return label, []
    words = set(label_key(f"{label} {curriculum_concept}").split())
    ranked = sorted(names, key=lambda n: -len(words & set(label_key(n).split())))
    return None, ranked[:5]


def schedule(concept: str, correct: bool, confidence: int = 2) -> str:
    """Review the concept's card and persist it. Returns the next due date (ISO)."""
    conn = connect()
    try:
        concept = existing_ref(conn, concept)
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


DECK_REPEAT = timedelta(minutes=10)


def deck_result(concept: str, correct: bool) -> dict:
    """One answer from a flashcard or quiz deck the tutor made. "Missed it" files a review under
    the concept's one card (creating it, or bringing it back sooner). "Got it" counts only on a
    card that is already due and never creates one: a self-rated flip is weaker evidence than a
    graded drill. A card already reviewed in the last ten minutes is left alone, so going
    through a deck twice doesn't pile up lapses. Returns {"ok", "ref", "note"} (note is shown to
    the learner inside the deck; empty means nothing changed)."""
    conn = connect()
    try:
        ref, close = resolve_review_ref(conn, concept)
        row = None
        if ref is not None:
            ref = existing_ref(conn, ref)
            row = conn.execute("SELECT due, state_json FROM cards WHERE ref = ?", (ref,)).fetchone()
    finally:
        conn.close()
    if ref is None:
        return {"ok": False, "ref": None, "suggestions": close,
                "note": "This question isn't linked to one of your concepts, so no review was added."}
    now = datetime.now(timezone.utc)
    if row and row["state_json"]:
        last = Card.from_json(row["state_json"]).last_review
        if last and now - last < DECK_REPEAT:
            return {"ok": True, "ref": ref, "note": ""}
    if correct:
        due = datetime.fromisoformat(row["due"]) if row and row["due"] else None
        if due is not None and due.tzinfo is None:
            due = due.replace(tzinfo=timezone.utc)
        if due is None or due > now:
            return {"ok": True, "ref": ref, "note": ""}
        schedule(ref, correct=True)
        return {"ok": True, "ref": ref, "note": f"Review done: {ref}"}
    schedule(ref, correct=False)
    return {"ok": True, "ref": ref, "note": f"Added to your reviews: {ref}"}


def merge_cards_by_concept(conn) -> int:
    """One-time tidy-up of cards made BEFORE reviews were filed by curriculum concept: cards named after single drills whose attempts all practise the same
    curriculum concept become ONE card named after that concept, keeping the most recently
    reviewed state (the freshest evidence) and the summed lapses. Returns how many cards went."""
    import json

    by_concept: dict[str, list] = {}
    for c in conn.execute("SELECT ref, stability, difficulty, due, lapses, state_json, subject FROM cards"):
        tags = {r[0] for r in conn.execute(
            "SELECT DISTINCT curriculum_concept FROM attempts WHERE detail = ? AND curriculum_concept IS NOT NULL",
            (c["ref"],))}
        if len(tags) == 1:
            by_concept.setdefault(tags.pop(), []).append(dict(c))
    removed = 0
    for concept, cards in by_concept.items():
        own = conn.execute("SELECT ref, stability, difficulty, due, lapses, state_json, subject FROM cards "
                           "WHERE ref = ?", (concept,)).fetchone()
        if own and all(c["ref"] != concept for c in cards):
            cards.append(dict(own))
        if len(cards) < 2 and all(c["ref"] == concept for c in cards):
            continue

        def last_review(c):
            try:
                return json.loads(c["state_json"] or "{}").get("last_review") or ""
            except ValueError:
                return ""
        keep = max(cards, key=last_review)
        for c in cards:
            conn.execute("DELETE FROM cards WHERE ref = ?", (c["ref"],))
        conn.execute("INSERT INTO cards(ref, stability, difficulty, due, lapses, state_json, subject) "
                     "VALUES(?, ?, ?, ?, ?, ?, ?)",
                     (concept, keep["stability"], keep["difficulty"], keep["due"],
                      sum(c["lapses"] or 0 for c in cards), keep["state_json"], keep["subject"] or "coding"))
        removed += len(cards) - 1
    return removed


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
SESSION_SIZE = 5    # one review session takes the most overdue five (about 10 minutes), then new
                    # material; the rest wait their turn, so coming back never means an hour of revision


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
            "next review is rescheduled. Teach only where I miss. Treat items that are really the "
            "same idea as one question. When these are done, move on to something NEW from my Now "
            "topics; leave the rest of the queue for later sessions.")
