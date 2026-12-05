"""The mastery ladder: how well a learner knows one curriculum concept, from 0 to 5.

A level only counts work done unaided (no AI, no revealed answer, no pasted solution), and the
higher rungs need the knowledge to survive longer gaps, because retention is what spacing research
says actually lasts:

    0 Not started  —
    1 Student       Śiṣya        correct on 1 day
    2 Practitioner  Abhyāsī      correct on 2 different days   (counts as "learned" on the map)
    3 Archer        Dhanurdhara  correct on 3 different days, at least 7 days apart end to end
    4 Marksman      Lakṣyavedhī  correct on 4 different days, at least 21 days apart end to end
    5 Master        Siddha       correct on 5 different days, at least 30 days apart end to end,
                                 and no confident miss in the last three tries
Each rung needs one more separate day: several right answers in one sitting count once.

A confident miss (they said "certain" and were wrong) on the most recent try drops one level.
Attempts count toward a concept when the tutor tagged them with it (`curriculum_concept`), or when
the drill's own name is the concept's name.
"""

from __future__ import annotations

from datetime import datetime

LEVELS = [
    ("Not started", ""),
    ("Student", "Śiṣya"),
    ("Practitioner", "Abhyāsī"),
    ("Archer", "Dhanurdhara"),
    ("Marksman", "Lakṣyavedhī"),
    ("Master", "Siddha"),
]
LEARNED = 2  # level at which a concept counts as learned on the map


def norm(s: str | None) -> str:
    return " ".join((s or "").lower().split())


def _day(ts: str) -> datetime:
    return datetime.fromisoformat(ts[:19].replace("T", " "))


def level_from(rows: list) -> int:
    """rows: this concept's attempts, oldest first, each with correct, ai_off, confidence,
    answers_revealed, pasted_solution, created_at."""
    unaided = [r for r in rows if r["correct"] and r["ai_off"]
               and not (r["answers_revealed"] or 0) and not (r["pasted_solution"] or 0)]
    n = len(unaided)
    level = 0
    if n >= 1:
        level = 1
        days = sorted({_day(r["created_at"]).date() for r in unaided})
        span = (days[-1] - days[0]).days
        if len(days) >= 2:
            level = 2
        if level == 2 and len(days) >= 3 and span >= 7:
            level = 3
        if level == 3 and len(days) >= 4 and span >= 21:
            level = 4
        recent = rows[-3:]
        no_confident_miss = not any((r["confidence"] or 0) >= 3 and not r["correct"] for r in recent)
        if level == 4 and len(days) >= 5 and span >= 30 and no_confident_miss:
            level = 5
    last = rows[-1] if rows else None
    if last is not None and not last["correct"] and (last["confidence"] or 0) >= 3 and level > 0:
        level -= 1
    return level


# Skill-map cell states, weakest to strongest. A cell is coloured from evidence (its graded
# attempts) by the same ladder rules as a concept, never from the Elo rating alone:
#   untested  no graded attempt yet (an onboarding estimate may exist, shown only as a hint)
#   learning  attempted, not yet correct unaided on two different days
#   shaky     the most recent attempt was wrong
#   solid     correct unaided on 2+ different days (ladder level 2+)
#   mastered  the top rung: 5 days over 30+ days, no recent confident miss (ladder level 5)
CELL_STATES = ("untested", "learning", "shaky", "solid", "mastered")


def cell_state(rows: list) -> str:
    """State of one skill-map cell from its attempts (oldest first; same fields as level_from)."""
    if not rows:
        return "untested"
    if not rows[-1]["correct"]:
        return "shaky"
    level = level_from(rows)
    if level >= 5:
        return "mastered"
    if level >= LEARNED:
        return "solid"
    return "learning"


def cell_states(conn) -> dict[tuple[str, str], tuple[str, int]]:
    """(pillar, axis) -> (state, graded attempts) for every cell that has attempts."""
    rows = conn.execute(
        "SELECT pillar, axis, correct, ai_off, confidence, answers_revealed, pasted_solution, "
        "created_at FROM attempts WHERE pillar IS NOT NULL ORDER BY created_at, id").fetchall()
    by_cell: dict[tuple[str, str], list] = {}
    for r in rows:
        by_cell.setdefault((r["pillar"], r["axis"]), []).append(r)
    return {k: (cell_state(v), len(v)) for k, v in by_cell.items()}


def concept_levels(conn, concepts: list[str]) -> dict[str, int]:
    """Level for each curriculum concept name given, from the attempts table."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(attempts)")}
    tag = "curriculum_concept" if "curriculum_concept" in cols else "NULL"
    rows = conn.execute(
        f"SELECT detail, {tag} AS cc, correct, ai_off, confidence, answers_revealed, "
        "pasted_solution, created_at FROM attempts ORDER BY created_at, id").fetchall()
    by_concept: dict[str, list] = {}
    wanted = {norm(c): c for c in concepts}
    for r in rows:
        key = norm(r["cc"]) if r["cc"] else norm(r["detail"])
        if key in wanted:
            by_concept.setdefault(key, []).append(r)
    return {c: level_from(by_concept.get(norm(c), [])) for c in concepts}


def describe(level: int) -> dict:
    en, sa = LEVELS[max(0, min(5, level))]
    return {"level": level, "level_en": en, "level_sa": sa}
