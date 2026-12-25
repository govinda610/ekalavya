"""Classify Path items once each: is it learning material, which Forest pillars and projects
does it serve, and is it part of a series.

Works from titles, channels and lengths only, in batches, so a backlog of thousands costs a
few dozen model calls. Each item is read exactly once (the cursor is `classified_at`); a failed
call leaves its batch for the next run. The fuller card (key idea, quick check, clip range) is
made later and only for items that reach the top of the feed, from the item's own content.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from .db import connect
from .path import _conn
from .session_extract import _parse, _text_of

BATCH = 20

_SYS = """You sort a learner's saved videos, papers and posts into their skill map.
For each item decide:
- learning: true if it teaches something about the learner's fields (code, AI, maths, research,
  engineering, careers in them); false for music, vlogs, cars, entertainment, unrelated news.
- pillars: up to 3 names copied exactly from PILLARS that the item would teach. [] if none fit.
- projects: names copied exactly from PROJECTS that the item would directly help. Usually [].
- series: a short name if the title shows it is one part of a series (e.g. "Zero to Hero",
  "Give me N minutes", "Tonbi"), else null; position: its part number if shown, else null.
Answer with JSON only: {"items": [{"id": 1, "learning": true, "pillars": [...], "projects": [...],
"series": null, "position": null}, ...]} with one entry per item, same ids."""


def _salvage(raw: str) -> dict | None:
    """The complete item answers from an answer that was cut off (a model that thinks first can
    run out of room mid-list). Items it never reached stay pending for the next batch."""
    import re

    dec, items = json.JSONDecoder(), []
    for m in re.finditer(r'\{\s*"id"\s*:', raw or ""):
        try:
            obj, _ = dec.raw_decode(raw, m.start())
        except ValueError:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("id"), int):
            items.append(obj)
    return {"items": items} if items else None


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def pending_count() -> int:
    conn = _conn()
    try:
        return conn.execute("SELECT COUNT(*) FROM path_items WHERE classified_at IS NULL").fetchone()[0]
    finally:
        conn.close()


def calls_needed() -> int:
    """How many model calls classifying everything pending would take."""
    return -(-pending_count() // BATCH)


def _context() -> tuple[list[str], list[dict]]:
    conn = _conn()
    try:
        pillars = [r["name"] for r in conn.execute("SELECT name FROM pillars ORDER BY seq IS NULL, seq, id")]
        projects = [dict(r) for r in conn.execute(
            "SELECT name, why FROM projects WHERE horizon IN ('now', 'next') ORDER BY rank IS NULL, rank")]
    finally:
        conn.close()
    return pillars, projects


def _prompt(batch: list[dict], pillars: list[str], projects: list[dict]) -> str:
    lines = ["PILLARS:"] + [f"- {p}" for p in pillars]
    lines += ["", "PROJECTS:"] + [f"- {p['name']}" + (f": {p['why']}" if p["why"] else "") for p in projects]
    lines += ["", "ITEMS:"]
    for it in batch:
        extra = ", ".join(x for x in (it["author"], f"{it['minutes']} min" if it["minutes"] else "") if x)
        lines.append(f"{it['id']}. {it['title']}" + (f" ({extra})" if extra else ""))
    return "\n".join(lines)


def _save(batch: list[dict], data: dict, pillars: list[str], projects: list[dict]) -> int:
    known_p, known_proj = set(pillars), {p["name"] for p in projects}
    answers = {a.get("id"): a for a in data.get("items") or [] if isinstance(a, dict)}
    now, done = _now(), 0
    conn = connect()
    try:
        # one spelling per series: "Give me N minutes" and "Give Me N Minutes" are the same series
        series_names = {r["series"].lower(): r["series"] for r in conn.execute(
            "SELECT DISTINCT series FROM path_items WHERE series IS NOT NULL")}
        for it in batch:
            a = answers.get(it["id"])
            if a is None:
                continue   # the model skipped it: it stays pending for the next run
            pos = a.get("position")
            series = " ".join(a["series"].split()) if isinstance(a.get("series"), str) and a["series"].strip() else None
            if series:
                series = series_names.setdefault(series.lower(), series)
            conn.execute(
                "UPDATE path_items SET pillars = ?, projects = ?, series = COALESCE(series, ?), "
                "position = COALESCE(position, ?), status = CASE WHEN ? THEN status ELSE 'skipped' END, "
                "classified_at = ? WHERE id = ?",
                (json.dumps([p for p in a.get("pillars") or [] if p in known_p][:3]),
                 json.dumps([p for p in a.get("projects") or [] if p in known_proj]),
                 series,
                 pos if isinstance(pos, int) else None,
                 bool(a.get("learning", True)), now, it["id"]))
            done += 1
        conn.commit()
    finally:
        conn.close()
    return done


def classify_pending(max_calls: int | None = None, model=None, item_id: int | None = None) -> dict:
    """Classify pending items (or just `item_id`), at most `max_calls` model calls. Returns what happened."""
    from langchain_core.messages import HumanMessage, SystemMessage

    pillars, projects = _context()
    if not pillars:
        return {"calls": 0, "classified": 0, "stopped": "no skill map yet (finish onboarding first)"}
    if model is None:
        from .fallback import build_fallback_chat_model
        model = build_fallback_chat_model()
    calls = classified = 0
    stopped = ""
    while max_calls is None or calls < max_calls:
        conn = _conn()
        try:
            batch = [dict(r) for r in conn.execute(
                "SELECT id, title, author, minutes FROM path_items WHERE classified_at IS NULL "
                "AND (? IS NULL OR id = ?) ORDER BY id LIMIT ?", (item_id, item_id, BATCH))]
        finally:
            conn.close()
        if not batch:
            break
        calls += 1
        try:
            resp = model.invoke([SystemMessage(content=_SYS),
                                 HumanMessage(content=_prompt(batch, pillars, projects))])
            raw = _text_of(resp)
            data = _parse(raw) or _salvage(raw)
        except Exception as exc:  # noqa: BLE001 — a failed call leaves the batch for next time
            stopped = f"model call failed: {type(exc).__name__}"
            break
        if not data:
            stopped = "the model's answer was not JSON"
            break
        n = _save(batch, data, pillars, projects)
        classified += n
        if n == 0:
            stopped = "the model answered none of the items"
            break
    return {"calls": calls, "classified": classified, "pending": pending_count(), "stopped": stopped}
