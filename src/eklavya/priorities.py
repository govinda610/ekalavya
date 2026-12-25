"""The learner's priorities: which pillars (tracks) they are working on now, next, later, or have
paused. Several pillars can be "now" at once — tracks that don't depend on each other run in
parallel. A pillar without a row has no priority set, which behaves exactly as before.

The table is created on first use (additive; nothing existing is altered).
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from .db import connect

HORIZONS = ("now", "next", "later", "paused")
_LABELS = {"now": "Now", "next": "Next", "later": "Later", "paused": "Paused"}

_TABLE = """CREATE TABLE IF NOT EXISTS pillar_priorities (
    pillar_id  INTEGER PRIMARY KEY REFERENCES pillars(id),
    horizon    TEXT NOT NULL CHECK (horizon IN ('now', 'next', 'later', 'paused')),
    rank       INTEGER NOT NULL DEFAULT 0,
    note       TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
)"""


def _conn():
    conn = connect()
    conn.execute(_TABLE)
    return conn


def _split(prereqs: str | None) -> list[str]:
    return [p.strip() for p in (prereqs or "").split("|") if p.strip()]


def list_priorities() -> list[dict]:
    """Every pillar with its priority (horizon/rank, or None when unset), its prerequisite pillars,
    whether it has been practised, and a warning when it sits ahead of an unprioritised or
    later prerequisite."""
    conn = _conn()
    try:
        rows = conn.execute(
            """SELECT p.id, p.name, p.subject, p.seq, p.prereq_pillars, pp.horizon, pp.rank, pp.note
               FROM pillars p LEFT JOIN pillar_priorities pp ON pp.pillar_id = p.id
               ORDER BY p.seq IS NULL, p.seq, p.id"""
        ).fetchall()
        practised = {r["pillar"] for r in conn.execute("SELECT DISTINCT pillar FROM rating_history")}
    finally:
        conn.close()
    order = {h: i for i, h in enumerate(HORIZONS)}
    by_name = {r["name"]: r for r in rows}
    out = []
    for r in rows:
        warnings = []
        if r["horizon"] in ("now", "next"):
            for pre in _split(r["prereq_pillars"]):
                p = by_name.get(pre)
                if p is None:
                    continue
                # The card's reason already names this prerequisite (e.g. "starts before
                # Foundations D on purpose"), so the order is deliberate: no warning.
                if pre.split(":")[0].strip().lower() in (r["note"] or "").lower():
                    continue
                if p["horizon"] is None and pre not in practised:
                    warnings.append(f"builds on {pre}, which you haven't started")
                elif p["horizon"] is not None and order[p["horizon"]] > order[r["horizon"]]:
                    warnings.append(f"builds on {pre}, which is set to {_LABELS[p['horizon']]}")
        out.append({"name": r["name"], "subject": r["subject"], "horizon": r["horizon"],
                    "rank": r["rank"], "note": r["note"] or "",
                    "prereqs": _split(r["prereq_pillars"]), "practised": r["name"] in practised,
                    "warnings": warnings})
    return out


def save_priorities(items: list[dict]) -> int:
    """Upsert priorities. Each item: {"pillar": name, "horizon": now|next|later|paused|none,
    "rank"?: int, "note"?: str}. horizon "none" clears the pillar's priority. Unknown pillar
    names raise ValueError so a typo is never silently ignored. Returns the number changed."""
    conn = _conn()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    changed = 0
    try:
        for i, it in enumerate(items):
            name = str(it.get("pillar") or it.get("name") or "").strip()
            horizon = str(it.get("horizon") or "").strip().lower()
            row = conn.execute("SELECT id FROM pillars WHERE name = ?", (name,)).fetchone()
            if row is None:
                raise ValueError(f"unknown pillar '{name}'")
            if horizon in ("none", "", "unset"):
                changed += conn.execute("DELETE FROM pillar_priorities WHERE pillar_id = ?",
                                        (row["id"],)).rowcount
                continue
            if horizon not in HORIZONS:
                raise ValueError(f"horizon must be one of {', '.join(HORIZONS)} or none (got '{horizon}')")
            old = conn.execute("SELECT horizon, note FROM pillar_priorities WHERE pillar_id = ?", (row["id"],)).fetchone()
            note = str(it.get("note") or "")
            if not note and old:     # moved on the page: the reason is kept, marked with where it was written
                note = re.sub(r"^\(from \w+\) ", "", old["note"] or "")
                if note and old["horizon"] != horizon:
                    note = f"(from {old['horizon'].capitalize()}) {note}"
            rank = it.get("rank")
            if rank is None:         # a single move goes to the end; a whole list is in the order given
                rank = i if len(items) > 1 else conn.execute(
                    "SELECT COALESCE(MAX(rank), -1) + 1 FROM pillar_priorities WHERE horizon = ? AND pillar_id <> ?",
                    (horizon, row["id"])).fetchone()[0]
            conn.execute(
                "INSERT INTO pillar_priorities(pillar_id, horizon, rank, note, updated_at) "
                "VALUES(?, ?, ?, ?, ?) ON CONFLICT(pillar_id) DO UPDATE SET horizon = excluded.horizon, "
                "rank = excluded.rank, updated_at = excluded.updated_at, note = excluded.note",
                (row["id"], horizon, int(rank), note, now),
            )
            changed += 1
        conn.commit()
    finally:
        conn.close()
    return changed


def focus_pillars() -> list[str] | None:
    """The pillars practice should draw from: the "now" pillars when any are set; otherwise the
    pillars already practised (so newly seeded, untouched tracks don't take over); None when
    neither exists (fresh account → no restriction)."""
    conn = _conn()
    try:
        now = [r["name"] for r in conn.execute(
            "SELECT p.name FROM pillar_priorities pp JOIN pillars p ON p.id = pp.pillar_id "
            "WHERE pp.horizon = 'now' ORDER BY pp.rank, p.name")]
        if now:
            return now
        practised = [r["pillar"] for r in conn.execute("SELECT DISTINCT pillar FROM rating_history")]
    finally:
        conn.close()
    return practised or None


def todays_focus(today=None) -> list[str]:
    """The Now topics that lead today, when the learner wants a few at a time: `daily_topics`
    of them, taken evenly spaced through the Now list (by rank) and moving on by one each day,
    so the day's topics come from different parts of the list (e.g. one coding, one ML) and
    every Now topic gets its days. Empty when rotation is off or Now is no longer than that."""
    from . import settings

    k = int(settings.get_all().get("daily_topics") or 0)
    conn = _conn()
    try:
        now = [r["name"] for r in conn.execute(
            "SELECT p.name FROM pillar_priorities pp JOIN pillars p ON p.id = pp.pillar_id "
            "WHERE pp.horizon = 'now' ORDER BY pp.rank, p.name")]
    finally:
        conn.close()
    if k <= 0 or len(now) <= k:
        return []
    day = (today or settings.learner_today()).toordinal()
    n = len(now)
    return [now[(day + i * n // k) % n] for i in range(k)]


def summary_line() -> str:
    """One line for the tutor's per-session context; empty when no priorities are set."""
    groups: dict[str, list[str]] = {}
    ranked = sorted(list_priorities(), key=lambda p: (p["rank"] is None, p["rank"] or 0))   # the learner's order
    for p in ranked:
        if p["horizon"]:
            groups.setdefault(p["horizon"], []).append(p["name"])
    if not groups:
        return ""
    parts = [f"{_LABELS[h]}: {', '.join(groups[h])}" for h in HORIZONS if groups.get(h)]
    today = todays_focus()
    if today:
        parts.append("Today's focus (Now topics take turns, a new set each day): " + ", ".join(today))
    return "Priorities — " + " · ".join(parts)
