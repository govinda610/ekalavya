"""A starter interview-question bank, added per role: `add_for_roles` loads only the questions
for the roles a learner is preparing for (never the whole bank into every account).

`data/seed_questions.json` includes 218 questions from the learning-system parity work
(recovered from `scripts/seed_questions_expansion.py` on a stale branch — MCP/DSPy/
LangGraph internals, evals engineering, mechanistic interpretability, and more), on top
of the original starter bank. Each question carries a role tag; see ROLE_GROUPS.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

_SEED_FILE = Path(__file__).parent / "data" / "seed_questions.json"
_FIELDS = ("question", "topic", "difficulty", "role", "company", "source")


def _load_file() -> list[dict]:
    try:
        data = json.loads(_SEED_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _insert_items(conn: sqlite3.Connection, items: list[dict]) -> int:
    """INSERT OR IGNORE each item (deduped on the question text UNIQUE index). Returns
    #inserted. Never raises; a bad row is skipped, not fatal. Commits.
    """
    inserted = 0
    cur = conn.cursor()
    for q in items:
        text = str(q.get("question", "")).strip()
        if not text:
            continue
        try:
            cur.execute(
                "INSERT OR IGNORE INTO questions(question, topic, difficulty, role, company, source) "
                "VALUES(?, ?, ?, ?, ?, ?)",
                (
                    text,
                    str(q.get("topic", "")).strip(),
                    str(q.get("difficulty", "")).strip().lower(),
                    str(q.get("role", "")).strip(),
                    str(q.get("company", "")).strip(),
                    str(q.get("source", "")).strip(),
                ),
            )
            inserted += cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
        except sqlite3.Error:
            continue
    try:
        conn.commit()
    except sqlite3.Error:
        return 0
    return inserted


# The roles a learner can prepare for, and the role tags in the seed file that belong to each.
ROLE_GROUPS = {
    "data-scientist": ("data-scientist", "ds"),
    "ml-engineer": ("ml-engineer", "ml"),
    "ai-engineer": ("ai-engineer", "ai-eng"),
    "software-engineer": ("swe", "senior-swe"),
    "forward-deployed-engineer": ("fde",),
    "research": ("research",),
}


def add_for_roles(conn: sqlite3.Connection, roles: list[str]) -> tuple[int, list[str]]:
    """Add the seed questions for these roles (plus the behavioral ones, which suit any
    interview). Returns (#inserted, unknown role names). Additive; dedupes on question text."""
    tags, unknown = set(), []
    for r in roles:
        key = str(r).strip().lower()
        if key in ROLE_GROUPS:
            tags.update(ROLE_GROUPS[key])
        elif key:
            unknown.append(str(r))
    if not tags:
        return 0, unknown
    items = [q for q in _load_file()
             if str(q.get("role", "")).strip() in tags or str(q.get("topic", "")) == "behavioral"]
    return _insert_items(conn, items), unknown
