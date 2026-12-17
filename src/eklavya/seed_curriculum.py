"""A ready-made curriculum (6 extra tracks, the "Foundations A–L" maths/ML tracks, their
concepts, cross-track bridges and baseline ratings) that can be added to ONE account on
purpose: `ensure_curriculum_seeded(conn)`.

It was built for the author's own account (from the learning-system vault and the
Foundations notes). It is NOT applied automatically: a learner's map holds only the tracks
their own onboarding set, so nothing here is added to anyone unless it is run deliberately.

`ensure_curriculum_seeded(conn)` is additive + idempotent:
  - pillars:   INSERT OR IGNORE, keyed on the pillars.name UNIQUE constraint.
  - concepts:  INSERT OR IGNORE, keyed on the curriculum.concept UNIQUE constraint.
  - ratings:   INSERT ... ON CONFLICT DO NOTHING, keyed on (pillar_id, axis, subject).
It only runs on an account whose onboarding is complete, and never raises.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from . import config

log = logging.getLogger("eklavya.seed_curriculum")

_SEED_FILE = Path(__file__).parent / "data" / "seed_curriculum.json"


def _load_file() -> dict:
    try:
        data = json.loads(_SEED_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _onboarding_complete(conn: sqlite3.Connection) -> bool:
    """Mirrors `report.is_first_run()`'s completion check, read straight off the connection
    already open in this migration step (no second connection mid-transaction)."""
    try:
        if not config.paths().profile.exists():
            return False
        row = conn.execute("SELECT COUNT(*) FROM ratings").fetchone()
        return bool(row and row[0])
    except Exception:
        return False


def ensure_curriculum_seeded(conn: sqlite3.Connection) -> dict:
    """Idempotently insert the shipped parity pillars/concepts/ratings; return counts.

    No-ops until onboarding is complete (see module docstring), then safe to call on every
    launch after that — nothing here can duplicate or clobber a row that's already there
    (pillars/concepts dedup on their UNIQUE column, ratings dedup on the (pillar_id, axis,
    subject) UNIQUE constraint). Uses the passed-in connection (does not commit; the caller
    does) — this runs inside `_migrate`'s SAVEPOINT.
    """
    counts = {"pillars": 0, "concepts": 0, "ratings": 0, "bridges": 0}
    if not _onboarding_complete(conn):
        return counts
    data = _load_file()
    if not data:
        return counts

    try:
        for entry in data.get("pillars", []):
            # A plain string is a legacy 'coding' pillar; a dict carries subject, an order
            # (offset after the account's existing pillars, so nothing already there is
            # re-ranked) and soft prerequisite pillars. All of it applies to NEW rows only.
            spec = entry if isinstance(entry, dict) else {"name": entry}
            name = str(spec.get("name", "")).strip()
            if not name:
                continue
            subject = str(spec.get("subject", "coding")).strip() or "coding"
            if "order" in spec:
                seq = conn.execute("SELECT COALESCE(MAX(seq), -1) + 1 FROM pillars").fetchone()[0]
                seq += int(spec["order"])
            else:
                seq = None
            deps = "|".join(str(p).strip() for p in spec.get("prereq_pillars", []) if str(p).strip())
            cur = conn.execute(
                "INSERT OR IGNORE INTO pillars(name, is_custom, subject, seq, prereq_pillars) "
                "VALUES(?, 1, ?, ?, ?)",
                (name, subject, seq, deps),
            )
            if cur.rowcount and cur.rowcount > 0:
                counts["pillars"] += 1

        for c in data.get("concepts", []):
            concept = str(c.get("concept", "")).strip()
            if not concept:
                continue
            cur = conn.execute(
                "INSERT OR IGNORE INTO curriculum(concept, prereqs, pillar, subject) "
                "VALUES(?, ?, ?, ?)",
                (concept, str(c.get("prereqs", "")).strip(), str(c.get("pillar", "")).strip(),
                 str(c.get("subject", "coding")).strip() or "coding"),
            )
            if cur.rowcount and cur.rowcount > 0:
                counts["concepts"] += 1
            for b in c.get("bridges", []):
                to_concept = str(b.get("to", "")).strip()
                if not to_concept:
                    continue
                cur = conn.execute(
                    "INSERT OR IGNORE INTO concept_bridges(concept, to_concept, kind, exercise, breaks_at) "
                    "VALUES(?, ?, ?, ?, ?)",
                    (concept, to_concept, b.get("kind"), b.get("exercise"), b.get("breaks_at")),
                )
                if cur.rowcount and cur.rowcount > 0:
                    counts["bridges"] += 1

        baseline = float(data.get("baseline_rating", 800.0))
        ts = _now()
        for r in data.get("ratings", []):
            pillar = str(r.get("pillar", "")).strip()
            axis = str(r.get("axis", "")).strip()
            subject = str(r.get("subject", "")).strip()
            if not (pillar and axis and subject):
                continue
            row = conn.execute("SELECT id FROM pillars WHERE name = ?", (pillar,)).fetchone()
            if row is None:
                continue  # pillar wasn't seeded (missing from data file) — skip gracefully
            pid = row[0]
            cur = conn.execute(
                "INSERT INTO ratings(pillar_id, axis, subject, rating, confidence, first_seen) "
                "VALUES(?, ?, ?, ?, 0.0, ?) "
                "ON CONFLICT(pillar_id, axis, subject) DO NOTHING",
                (pid, axis, subject, baseline, ts),
            )
            if cur.rowcount and cur.rowcount > 0:
                counts["ratings"] += 1
    except sqlite3.Error:
        log.warning("curriculum seed step failed partway — serving degraded", exc_info=True)
        return counts

    if any(counts.values()):
        log.info("seeded curriculum: +%d pillars, +%d concepts, +%d ratings, +%d bridges",
                  counts["pillars"], counts["concepts"], counts["ratings"], counts["bridges"])
    return counts


def bridges_for(concept: str, conn: sqlite3.Connection | None = None) -> list[dict]:
    """Read-only: the cross-track bridges recorded for `concept`, as dicts with keys
    concept, to_concept, kind, exercise, breaks_at. Bridges only enrich teaching; they never
    gate progress and are never prerequisites. Opens the current account's DB when no
    connection is passed; returns [] if the table is missing."""
    from .db import connect

    own = conn is None
    conn = conn or connect()
    try:
        rows = conn.execute(
            "SELECT concept, to_concept, kind, exercise, breaks_at FROM concept_bridges "
            "WHERE concept = ? ORDER BY id", (concept.strip(),)).fetchall()
        return [dict(zip(("concept", "to_concept", "kind", "exercise", "breaks_at"), r)) for r in rows]
    except sqlite3.Error:
        return []
    finally:
        if own:
            conn.close()
