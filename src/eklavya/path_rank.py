"""The Path's order: which items to look at next, and why.

Every candidate item (new or saved, classified as learning material) gets a score from parts
that each come with a plain-English reason, so the feed can say *why* a card is in front of you:

  priority  it teaches a pillar on your Now (or Next) list; more if that topic leads today
  project   the item helps one of your projects; "now" projects count most, by rank
  gap       it teaches a pillar where your Forest rating is low (or not yet measured)
  series    it is the next unseen part of a series you have started
  flagged   it comes from a channel or account you flagged
  saved     you saved it to your Path yourself
  fresh     it was published in the last two weeks
  help      it explains something the learner said was unclear in, or lost them in, another item

The learning mode sets the weights: "need" puts priorities, projects and gaps first, "course"
puts series first, "mixed" balances them.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from .path import _conn

HORIZON_WEIGHT = {"now": 3.0, "next": 1.5, "later": 0.3, "paused": 0.0}
MODE_WEIGHTS = {
    "need":   {"priority": 2.0, "project": 2.0, "gap": 1.5, "series": 0.6, "flagged": 0.8, "saved": 1.0, "fresh": 0.4},
    "course": {"priority": 0.6, "project": 0.6, "gap": 0.6, "series": 3.0, "flagged": 0.8, "saved": 1.0, "fresh": 0.3},
    "mixed":  {"priority": 1.2, "project": 1.2, "gap": 1.0, "series": 1.5, "flagged": 0.8, "saved": 1.0, "fresh": 0.4},
}
TODAY_BONUS = 2.0                        # extra for the Now topics leading today (priorities.todays_focus)
STRONG_RATING, WEAK_RATING = 1300, 900   # Forest ratings between these map to a gap of 0..1


def _project_weights(conn) -> dict[str, float]:
    weights = {}
    for r in conn.execute("SELECT name, rank, horizon FROM projects"):
        base = HORIZON_WEIGHT.get(r["horizon"], 0.0)
        weights[r["name"]] = base * (1.0 + 1.0 / r["rank"]) if r["rank"] else base
    return weights


def _pillar_horizons(conn) -> dict[str, str]:
    """Pillar name -> the learner's Now / Next / Later / paused choice (none set: empty)."""
    try:
        return {r["name"]: r["horizon"] for r in conn.execute(
            "SELECT p.name, pp.horizon FROM pillar_priorities pp JOIN pillars p ON p.id = pp.pillar_id")}
    except Exception:   # the priorities table is made on first use; a learner without it has none
        return {}


def _pillar_gaps(conn) -> dict[str, float]:
    """1.0 = weak or untested, 0.0 = strong, from the learner's average rating per pillar."""
    gaps = {}
    rows = conn.execute("SELECT p.name, AVG(r.rating) AS rating FROM pillars p "
                        "LEFT JOIN ratings r ON r.pillar_id = p.id GROUP BY p.id")
    for r in rows:
        if r["rating"] is None:
            gaps[r["name"]] = 0.7          # never measured: probably worth a look, not top priority
        else:
            gaps[r["name"]] = min(1.0, max(0.0, (STRONG_RATING - r["rating"]) / (STRONG_RATING - WEAK_RATING)))
    return gaps


def _series_next(conn) -> set[int]:
    """Ids of the next unseen part of every series the learner has started, or follows as a course."""
    started = {r["series"] for r in conn.execute(
        "SELECT DISTINCT series FROM path_items WHERE series IS NOT NULL AND status IN ('seen', 'proved') "
        "UNION SELECT i.series FROM path_items i JOIN sources s ON s.id = i.source_id "
        "WHERE s.kind = 'course' AND s.active = 1 AND i.series IS NOT NULL")}
    nxt = set()
    for series in started:
        row = conn.execute(
            "SELECT id FROM path_items WHERE series = ? AND status IN ('new', 'queued') "
            "ORDER BY position IS NULL, position, id LIMIT 1", (series,)).fetchone()
        if row:
            nxt.add(row["id"])
    return nxt


def ranked(limit: int = 20, mode: str = "mixed", now: datetime | None = None, pillar: str | None = None,
           kind: str | None = None, rows: list[dict] | None = None) -> list[dict]:
    """The top `limit` items with their score and the reasons behind it (only those teaching
    `pillar`, when given: what a Forest grove shows under "Learn it from what you follow"; only
    videos, papers and so on when `kind` is given). `rows` ranks these instead of the stored items."""
    from . import learned
    from .priorities import todays_focus

    w = MODE_WEIGHTS.get(mode, MODE_WEIGHTS["mixed"])
    now = now or datetime.now(timezone.utc)
    try:
        today = set(todays_focus())
    except Exception:    # no priorities table yet
        today = set()
    conn = _conn()
    try:
        project_w = _project_weights(conn)
        horizons = _pillar_horizons(conn)
        gaps = _pillar_gaps(conn)
        series_next = _series_next(conn)
        helps, held = learned.standing(conn)
        flagged = [s["label"].lower() for s in conn.execute(
            "SELECT label FROM sources WHERE flagged = 1 AND label <> ''")]
        if rows is None:
            rows = [dict(r) for r in conn.execute(
                "SELECT * FROM path_items WHERE status IN ('new', 'queued') AND classified_at IS NOT NULL "
                "AND (? IS NULL OR kind = ?)", (kind, kind))]
    finally:
        conn.close()
    fresh_after = (now - timedelta(days=14)).strftime("%Y-%m-%d")
    first_open: dict[str, int] = {}       # a series is offered from its first part not yet done
    for it in rows:
        if it["series"] and it["position"] is not None:
            first_open[it["series"]] = min(first_open.get(it["series"], it["position"]), it["position"])
    out = []
    for it in rows:
        if (it["series"] and it["position"] is not None and it["status"] != "queued"
                and it["position"] > first_open[it["series"]]):
            continue                                     # a later part waits until the earlier ones are done
        if it["status"] != "queued" and it["id"] not in helps and learned.waits(it, held):
            continue                                     # an earlier part lost them: help with that comes first
        pillars, projects = json.loads(it["pillars"] or "[]"), json.loads(it["projects"] or "[]")
        if pillar is not None and pillar not in pillars:
            continue
        if not pillars and not projects:
            continue                                     # learning, but nothing of yours it serves
        score, why = 0.0, []
        if it["id"] in helps:
            score, reason = helps[it["id"]]
            why.append(reason)
        top = max(pillars, key=lambda p: HORIZON_WEIGHT.get(horizons.get(p), 0.0), default=None)
        if top and horizons.get(top) in ("now", "next"):
            score += w["priority"] * HORIZON_WEIGHT[horizons[top]]
            why.append(f"{top} is on your {horizons[top].title()} list")
        lead = next((p for p in pillars if p in today), None)
        if lead:
            score += w["priority"] * TODAY_BONUS
            if lead == top and why and why[-1] == f"{top} is on your Now list":
                why[-1] = f"{lead} leads today (a Now topic)"     # one reason, not two, for the same topic
            else:
                why.append(f"{lead} leads today")
        best = max(projects, key=lambda p: project_w.get(p, 0.0), default=None)
        if best and project_w.get(best, 0.0) > 0:
            score += w["project"] * project_w[best]
            why.append(f"for {best}")
        if pillars:
            gap = max(gaps.get(p, 0.0) for p in pillars)
            weakest = max(pillars, key=lambda p: gaps.get(p, 0.0))
            score += w["gap"] * gap * 2
            if gap >= 0.5 and not any(weakest in reason for reason in why):
                why.append(f"builds {weakest}")              # unless that topic is already named
        if it["id"] in series_next:
            score += w["series"] * 2
            why.append(f"next in {it['series']}")
        author = (it["author"] or "").lower()
        if author and any(f in author or author in f for f in flagged):
            score += w["flagged"] * 2
            why.append(f"from {it['author']}")
        if it["status"] == "queued":
            score += w["saved"] * 2
            why.append("you saved it")
        if it["published"] and it["published"] >= fresh_after:
            score += w["fresh"] * 2
            why.append("new this fortnight")
        focus = lead or (top if top and horizons.get(top) in ("now", "next") else (pillars[0] if pillars else None))
        out.append({**it, "pillars": pillars, "projects": projects, "focus": focus,
                    "score": round(score, 3), "why": why})
    out.sort(key=lambda x: (-x["score"], x["minutes"] or 999, x["id"]))
    return _varied(out, limit)


def _varied(items: list[dict], limit: int, same_project: float = 1.5, same_author: float = 1.2,
            same_pillar: float = 3.0) -> list[dict]:
    """Pick the top `limit` greedily, docking points each time a project, channel or topic
    repeats, so one project, one favourite channel or one topic never fills the whole feed
    (an item's topic is the Now / Next pillar that earned its place, else its first pillar)."""
    pool, picked = _spread_pool(items, limit), []
    used_project: dict[str, int] = {}
    used_author: dict[str, int] = {}
    used_pillar: dict[str, int] = {}
    while pool and len(picked) < limit:
        def adjusted(it):
            proj = next((p for p in it["projects"]), None)
            pil = it.get("focus")
            return (it["score"] - same_project * used_project.get(proj, 0) * (proj is not None)
                    - same_author * used_author.get(it["author"] or "", 0) * bool(it["author"])
                    - same_pillar * used_pillar.get(pil, 0) * (pil is not None))
        best = max(pool, key=adjusted)
        pool.remove(best)
        picked.append(best)
        if best["projects"]:
            used_project[best["projects"][0]] = used_project.get(best["projects"][0], 0) + 1
        if best["author"]:
            used_author[best["author"]] = used_author.get(best["author"], 0) + 1
        if best.get("focus"):
            used_pillar[best["focus"]] = used_pillar.get(best["focus"], 0) + 1
    return picked


def _spread_pool(items: list[dict], limit: int) -> list[dict]:
    """The candidates `_varied` chooses from: the top of the list plus the best few of every
    pillar, so a topic with fewer, lower-scored items can still win a place."""
    pool = items[: max(limit * 8, 50)]
    seen = {id(it) for it in pool}
    per_pillar: dict[str, int] = {}
    for it in items:
        pil = it.get("focus")
        if pil is None or per_pillar.get(pil, 0) >= 3:
            continue
        per_pillar[pil] = per_pillar.get(pil, 0) + 1
        if id(it) not in seen:
            pool.append(it)
            seen.add(id(it))
    return pool


def pillar_counts(pillar: str) -> dict:
    """How many Path items teach `pillar`, and how many of those the learner has proved."""
    conn = _conn()
    try:
        rows = conn.execute("SELECT status FROM path_items, json_each(path_items.pillars) j "
                            "WHERE j.value = ?", (pillar,)).fetchall()
    finally:
        conn.close()
    return {"total": sum(r["status"] != "skipped" for r in rows), "proved": sum(r["status"] == "proved" for r in rows)}
