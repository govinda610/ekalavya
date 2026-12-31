"""Structured read-only views of the learner's state.

Shared by the dashboard (and usable by the TUI/CLI). Pure queries — no writes.
"""

from __future__ import annotations

import sqlite3

from . import config, progress, subjects
from .db import connect
from .scoring import level_of


def grid(subject: str | None = None) -> dict:
    """The mastery grid as {pillar: {axis: {level, rating}}} plus the axis order.

    Subject-aware (subject framework §4.5): without `subject` it returns the whole grid
    across every subject (axes = the union of CORE + every extension seen). With a
    `subject` it filters to that subject's pillars and reports that subject's declared
    axis order (CORE subset + extensions). Legacy single-subject callers keep working —
    with no subject the coding pillars still appear and the coding axes are included.
    """
    conn = connect()
    try:
        if subject:
            rows = conn.execute(
                """SELECT p.name AS pillar, r.axis AS axis, r.rating AS rating
                   FROM ratings r JOIN pillars p ON p.id = r.pillar_id
                   WHERE r.subject = ? ORDER BY p.name""",
                (subject,),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT p.name AS pillar, r.axis AS axis, r.rating AS rating
                   FROM ratings r JOIN pillars p ON p.id = r.pillar_id
                   ORDER BY p.name"""
            ).fetchall()
        from .mastery import cell_states

        try:
            states = cell_states(conn)
        except Exception:  # an older db without attempt cells: everything reads as untested
            states = {}
    finally:
        conn.close()
    pillars: dict[str, dict] = {}
    for r in rows:
        state, n = states.get((r["pillar"], r["axis"]), ("untested", 0))
        pillars.setdefault(r["pillar"], {})[r["axis"]] = {
            "level": level_of(r["rating"]),   # the rating band: picks drill difficulty
            "rating": round(r["rating"]),
            "state": state,                   # the evidence: what the skill map shows
            "attempts": n,
        }
    if subject:
        axes = list(subjects.axes_for(subject))
    else:
        # union: CORE first (canonical order), then any extension axis present, in a
        # stable registry order, so the whole-grid view has a sensible column order.
        seen = {ax for row in pillars.values() for ax in row}
        axes = [ax for ax in subjects.CORE_AXES if ax in seen or not pillars]
        for s in subjects.all_subjects():
            for ax in s.ext_axes:
                if ax in seen and ax not in axes:
                    axes.append(ax)
        if not axes:  # no ratings yet — show the default coding grid shape
            axes = list(subjects.axes_for(subjects.DEFAULT_SUBJECT))
    return {"axes": axes, "pillars": pillars, "subject": subject}


def goals() -> list[dict]:
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT id, horizon, text, deadline FROM goals WHERE status='active' "
            "ORDER BY CASE horizon WHEN 'vision' THEN -1 WHEN 'long' THEN 0 WHEN 'medium' THEN 1 "
            "WHEN 'short' THEN 2 ELSE 3 END"
        ).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def active_pillar() -> str | None:
    """The pillar currently in focus — the most-recently-practised one. Used as a fallback
    to auto-tag an artifact's pillar when the guru saves one without naming it."""
    conn = connect()
    try:
        r = conn.execute(
            "SELECT p.name AS name FROM ratings r JOIN pillars p ON p.id = r.pillar_id "
            "WHERE r.last_practiced IS NOT NULL ORDER BY r.last_practiced DESC LIMIT 1"
        ).fetchone()
        return r["name"] if r else None
    finally:
        conn.close()


def recent_sessions(limit: int = 10) -> list[dict]:
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT planned_min, xp, mode, started_at, ended_at "
            "FROM sessions ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def due_count() -> int:
    from .scheduling import due_now

    return len(due_now())


def is_first_run() -> bool:
    """True until onboarding has actually COMPLETED — keyed off our own completion
    artifact, not a shared teacher-mode profile.

    Onboarding is done only when BOTH exist: at least one graded rating AND the
    profile.md the tutor writes at the end of onboarding. Gating on ratings alone
    left a hole: a learner who got one graded rating but never finished onboarding
    (no profile.md) would permanently skip onboarding. Requiring the completion
    artifact closes that hole.
    """
    from . import config
    from .db import connect, schema_version

    if schema_version() is None:
        return True
    if not config.paths().profile.exists():
        return True
    conn = connect()
    try:
        return conn.execute("SELECT COUNT(*) AS c FROM ratings").fetchone()["c"] == 0
    finally:
        conn.close()


# assist_level thresholds. "none": no hints, no reveals, no paste. "heavy": the tutor had to
# reveal an answer, the learner pasted a solution they couldn't explain, or it took
# HEAVY_HINTS_MIN or more hint levels. Anything in between is "light".
HEAVY_HINTS_MIN = 3


def assist_level(hints_given: int = 0, answers_revealed: int = 0, pasted_solution: int = 0) -> str:
    """How much help the chat shows an attempt got: "none" | "light" | "heavy"."""
    if answers_revealed or pasted_solution or hints_given >= HEAVY_HINTS_MIN:
        return "heavy"
    if hints_given:
        return "light"
    return "none"


def is_mismatch(ai_off: bool, level: str) -> bool:
    """True when the learner said unaided but the chat shows heavy help. The reverse
    (said aided, chat shows none) is not a concern. Never used to change ai_off."""
    return bool(ai_off) and level == "heavy"


def ai_gap(subject: str | None = None) -> dict:
    """Unaided vs AI-assisted accuracy — the gap you're closing (Atrophy's idea).

    Returns the overall unaided/assisted success rates and a recent unaided-accuracy
    trend (per-day buckets), so the dashboard can show whether unaided skill is
    actually rising. Scoped to one `subject` when given (per-subject guardrail).
    """
    conn = connect()
    try:
        if subject:
            rows = conn.execute(
                "SELECT ai_off, correct, hints_given, answers_revealed, pasted_solution, "
                "substr(created_at, 1, 10) AS day FROM attempts "
                "WHERE subject = ? ORDER BY created_at", (subject,)
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT ai_off, correct, hints_given, answers_revealed, pasted_solution, "
                "substr(created_at, 1, 10) AS day FROM attempts "
                "ORDER BY created_at"
            ).fetchall()
    finally:
        conn.close()

    def rate(items):
        return round(100 * sum(r["correct"] for r in items) / len(items)) if items else None

    unaided = [r for r in rows if r["ai_off"]]
    assisted = [r for r in rows if not r["ai_off"]]

    # recent unaided accuracy per day (last 10 active days)
    days: dict[str, list] = {}
    for r in unaided:
        days.setdefault(r["day"], []).append(r)
    trend = [{"day": d, "rate": rate(days[d]), "n": len(days[d])}
             for d in sorted(days)][-10:]

    # Only attempts recorded after the help signal existed (hints_given not NULL) have chat data.
    tracked = [r for r in rows if r["hints_given"] is not None]
    levels = [assist_level(r["hints_given"], r["answers_revealed"], r["pasted_solution"])
              for r in tracked]
    inferred_unaided = [r for r, lv in zip(tracked, levels) if lv == "none"]
    mismatch_n = sum(is_mismatch(r["ai_off"], lv) for r, lv in zip(tracked, levels))

    ur, ar = rate(unaided), rate(assisted)
    return {
        # self-reported (ai_off) stays primary; chat-inferred sits beside it.
        "unaided_rate_self": ur, "unaided_rate_inferred": rate(inferred_unaided), "tracked_n": len(tracked),
        "unaided_n_inferred": len(inferred_unaided), "mismatch_n": mismatch_n,
        "unaided_rate": ur, "unaided_n": len(unaided),
        "assisted_rate": ar, "assisted_n": len(assisted),
        "gap": (ar - ur) if (ur is not None and ar is not None) else None,
        "trend": trend,
    }


def _norm_concept(s: str) -> str:
    """Normalise a concept name for matching curriculum nodes to recorded attempts
    (lower-cased, whitespace-collapsed) so trivial wording drift doesn't leave a
    mastered node stuck 'locked'."""
    return " ".join((s or "").lower().split())


def _parse_prereqs_factory(concepts: list[str]):
    """Build a prereq parser closed over the known concept names.

    Prereqs are stored as free text that names other concepts. Concept names can
    contain commas (e.g. "Core data structures (list, dict, set, tuple)"), so we
    can't split on ",". The new format is pipe-delimited EXACT names; the legacy
    format is free text in which we detect known concept names (longest first, so
    a short name can't shadow a longer one).
    """
    by_len = sorted(concepts, key=len, reverse=True)

    def parse(text: str, own: str) -> list[str]:
        text = (text or "").strip()
        if "|" in text:
            return [p.strip() for p in text.split("|") if p.strip() and p.strip() != own]
        found: list[str] = []
        for name in by_len:
            if name != own and name in text and name not in found:
                found.append(name)
        return found

    return parse


def _toposort_concepts(concepts: list[str], prereqs: dict[str, list[str]]) -> list[str]:
    """Order concepts so every prerequisite comes BEFORE what depends on it (Kahn's
    algorithm). Stable in the original order among independents; if the curriculum has a
    prereq cycle, its leftovers keep the original order at the end. Only prereqs that are
    known concept names constrain the order. This is what makes the forest read in true
    learning order (foundations → advanced) instead of raw insertion order."""
    from collections import deque

    known = set(concepts)
    indeg = {c: 0 for c in concepts}
    dependents: dict[str, list[str]] = {c: [] for c in concepts}
    for c in concepts:
        for p in prereqs.get(c, ()):  # p must be learned before c
            if p in known:
                dependents[p].append(c)
                indeg[c] += 1
    ready = deque(c for c in concepts if indeg[c] == 0)  # seed in original order → stable
    order: list[str] = []
    while ready:
        c = ready.popleft()
        order.append(c)
        for d in dependents[c]:
            indeg[d] -= 1
            if indeg[d] == 0:
                ready.append(d)
    if len(order) < len(concepts):  # a cycle left some out — append them as-is
        seen = set(order)
        order += [c for c in concepts if c not in seen]
    return order


def forest_map(pillar: str | None = None) -> dict:
    """The curriculum as a DATA-DRIVEN forest map, derived live from the db.

    Everything here comes from the curriculum + attempts — nothing is hard-coded,
    so the map auto-updates as pillars/concepts are added and as the learner
    progresses. A concept is:
      • done   — it has a correct attempt (matched on a normalised name so trivial
                 wording drift doesn't leave a mastered node stuck locked);
      • avail  — not done, but all its prereqs are done (so it's unlocked);
      • lock   — some prereq isn't done yet.

    Each pillar becomes a GROVE with a status:
      • blossoming — every concept done;
      • active     — the current focus: the most-recently-practised grove that
                     isn't fully mastered (falls back to the first grove that has
                     any unlocked concept when nothing has been practised);
      • unlocked   — has at least one available (unlocked) concept but isn't active;
      • locked     — a bare sapling: no concept is unlocked yet.

    Without `pillar` this returns the full forest (one grove per pillar) plus a
    winding-path layout that scales/wraps for any number of groves. With `pillar`
    it returns that one grove's ordered concepts as a sub-path (same data shape,
    for the drill-in).
    """
    conn = connect()
    try:
        rows = conn.execute("SELECT concept, prereqs, pillar FROM curriculum ORDER BY id").fetchall()
        # The mastery ladder (mastery.py): a concept counts as done ("learned") at level 2+.
        from . import mastery
        levels = mastery.concept_levels(conn, [r["concept"] for r in rows])
        mastered = {_norm_concept(c) for c, lv in levels.items() if lv >= mastery.LEARNED}
        # A dependent concept opens once its prerequisites are at least started (level 1), so a
        # learner can move on; "done" (learned) still needs the ladder's level 2.
        started = {_norm_concept(c) for c, lv in levels.items() if lv >= 1}
        # Recency of practice per pillar → which grove is the current focus. We take
        # the newest of (a) a rating's last_practiced and (b) an attempt whose concept
        # maps into that pillar, so a fresh attempt lights the right grove immediately.
        recency: dict[str, str] = {}
        for r in conn.execute(
            "SELECT p.name AS pillar, MAX(r.last_practiced) AS ts FROM ratings r "
            "JOIN pillars p ON p.id = r.pillar_id WHERE r.last_practiced IS NOT NULL "
            "GROUP BY p.name"
        ):
            if r["ts"]:
                recency[(r["pillar"] or "").strip()] = r["ts"]
        # The tutor-defined pillar order (task #89): per-pillar seq hint + the explicit
        # dependency DAG (prereq_pillars). Read here so forest_map can order by the real
        # DAG (topological), not the sparse concept-derived heuristic.
        pillar_seq, pillar_deps = _pillar_order_state(conn)
        # Once the pillar dependencies have been curated (meta flag), only the explicit
        # prereq_pillars count: loose concept-name matches no longer invent pillar links.
        curated = bool(conn.execute(
            "SELECT 1 FROM meta WHERE key = 'pillar_deps_curated' AND value = '1'").fetchone())
        # Extra context for the Atlas map (overview only, additive): practice evidence per
        # pillar, the learner's priorities, and the cross-track teaching bridges.
        evidence = _practice_evidence(conn) if not pillar else {}
        priority_of = _priority_of(conn) if not pillar else {}
        bridge_rows = _bridge_rows(conn) if not pillar else []
    finally:
        conn.close()

    pillars = sorted({(r["pillar"] or "").strip() for r in rows} - {""})
    if not rows or not pillars:
        return {"empty": True, "groves": [], "pillars": pillars, "viewbox": [0, 0, 900, 640]}

    concepts = [r["concept"] for r in rows]
    pillar_of = {r["concept"]: (r["pillar"] or "").strip() for r in rows}
    parse_prereqs = _parse_prereqs_factory(concepts)
    prereqs = {r["concept"]: parse_prereqs(r["prereqs"], r["concept"]) for r in rows}

    def status(c: str) -> str:
        if _norm_concept(c) in mastered:
            return "done"
        return "avail" if all(_norm_concept(p) in started for p in prereqs[c]) else "lock"

    concept_status = {c: status(c) for c in concepts}
    ordered = _toposort_concepts(concepts, prereqs)  # prereqs before dependents → true order
    concepts_by_pillar: dict[str, list[str]] = {p: [] for p in pillars}
    for c in ordered:
        concepts_by_pillar[pillar_of[c]].append(c)

    def grove_status(p: str) -> str:
        cs = concepts_by_pillar[p]
        if cs and all(concept_status[c] == "done" for c in cs):
            return "blossoming"
        if any(concept_status[c] != "lock" for c in cs):
            return "unlocked"   # has a mastered or available concept, but not all done
        if p in recency:
            return "unlocked"   # already practised: never show a track you work on as locked
        return "locked"

    statuses = {p: grove_status(p) for p in pillars}

    # The pillar dependency DAG (task #89): a pillar depends on another when the tutor marked
    # it a prereq (explicit `prereq_pillars`) OR when a concept in it lists a prereq that lives
    # in the other pillar (the legacy concept-derived edge). Explicit deps draw the branches the
    # tutor intends; concept-derived ones keep older curricula working. Independent pillars
    # (incl. across subjects) depend on nothing → free to sit on parallel branches.
    dep: dict[str, set[str]] = {p: set() for p in pillars}
    for c in concepts if not curated else ():
        pa = pillar_of[c]
        for pr in prereqs[c]:
            pb = pillar_of.get(pr)
            if pb and pb != pa:
                dep[pa].add(pb)                 # A depends on B
    for p in pillars:
        for pb in pillar_deps.get(p, ()):       # explicit tutor-marked prereq pillars
            if pb in dep and pb != p:
                dep[p].add(pb)

    # Deterministic tie-break key for the DAG order: (seq hint, legacy structural depth, name).
    structural_rank = {p: i for i, p in enumerate(
        _grove_order(pillars, concepts_by_pillar, prereqs, pillar_of))}
    # Base journey order with NO active anchoring — used to pick the fallback-active grove so
    # "where the learner should start" follows the tutor's order, not raw alphabetical.
    base_order = _pillar_dag_order(pillars, dep, pillar_seq, structural_rank, active=None)

    # The single ACTIVE grove = the most-recently-practised grove that isn't fully mastered.
    # If nothing's been practised, the FIRST non-locked grove in journey order leads the way.
    non_mastered = [p for p in base_order if statuses[p] != "blossoming"]
    active = None
    practised = [p for p in non_mastered if p in recency]
    # The learner's own order wins: with priorities set, the first "now" grove (by their rank)
    # is where they are, not whichever grove a stray old attempt happened to touch last.
    pc = connect()
    try:
        now_first = [r["name"] for r in pc.execute(
            "SELECT p.name FROM pillar_priorities pp JOIN pillars p ON p.id = pp.pillar_id "
            "WHERE pp.horizon = 'now' ORDER BY pp.rank, p.name")]
    except sqlite3.OperationalError:  # an older database without the priorities table
        now_first = []
    finally:
        pc.close()
    now_first = [p for p in now_first if p in non_mastered]
    if now_first:
        active = now_first[0]
    elif practised:
        active = max(practised, key=lambda p: recency[p])
    else:
        unlocked = [p for p in non_mastered if statuses[p] == "unlocked"]
        active = unlocked[0] if unlocked else (non_mastered[0] if non_mastered else None)

    def grove(p: str) -> dict:
        cs = concepts_by_pillar[p]
        done = sum(1 for c in cs if concept_status[c] == "done")
        st = "active" if p == active else statuses[p]
        return {
            "pillar": p,
            "status": st,
            "done": done,
            "total": len(cs),
            "learned": done,
            "concepts": [{"name": c, "status": concept_status[c], **mastery.describe(levels.get(c, 0))}
                         for c in cs],
        }

    if pillar:
        # Drill-in: one grove's ordered concepts + the prerequisite EDGES between them.
        # Direct prereqs that live in OTHER pillars are surfaced as read-only CONTEXT
        # nodes so the sub-graph shows what unlocked this grove (and where it came from).
        if pillar not in concepts_by_pillar:
            return {"empty": True, "groves": [], "pillars": pillars, "viewbox": [0, 0, 900, 640]}
        cs = concepts_by_pillar[pillar]
        # dependency-order the concepts (topological within the pillar) so the sub-path
        # reads as a progression, and expose intra-pillar edges for the drill-in graph.
        cs = _topo_order(cs, prereqs)
        nodes = [{"name": c, "status": concept_status[c], **mastery.describe(levels.get(c, 0))}
                 for c in cs]
        idx = {c: i for i, c in enumerate(cs)}
        c_edges = [{"from": pr, "to": c} for c in cs for pr in prereqs[c] if pr in idx]
        layout = _forest_layout(len(nodes))
        return {
            "empty": False, "pillar": pillar, "pillars": pillars,
            "grove": grove(pillar), "concepts": nodes, "edges": c_edges,
            "layout": layout, "viewbox": layout["viewbox"],
        }

    # Journey order: a TOPOLOGICAL sort of the pillar DAG (a pillar comes after all its
    # prereqs), with the ACTIVE pillar anchored at the entrance (index 0) and ties broken
    # deterministically by (seq hint, structural depth, name). Independent pillars are NOT
    # forced into a false linear order. the Forest Atlas renders groves in this array order.
    ordered_pillars = _pillar_dag_order(pillars, dep, pillar_seq, structural_rank, active)
    index_of = {p: i for i, p in enumerate(ordered_pillars)}

    # Prerequisite EDGES between groves (B → A: prereq → dependent) so the renderer can draw
    # branches for parallel tracks. Combines the concept-derived and explicit tutor deps.
    edge_set = {(b, a) for a in pillars for b in dep[a]}
    edges = [{"from": b, "to": a} for (b, a) in sorted(edge_set, key=lambda e: (index_of.get(e[0], 0), index_of.get(e[1], 0)))]

    groves = [grove(p) for p in ordered_pillars]
    for g in groves:
        g["order"] = index_of[g["pillar"]]
        _add_atlas_fields(g, prereqs, pillar_of, concept_status, evidence, priority_of)
    layout = _forest_layout(len(groves))
    total = sum(g["total"] for g in groves)
    done = sum(g["done"] for g in groves)
    # Pillars with practice evidence (ratings) but no curriculum rows: real growth that has no
    # grove yet. Listed separately so the map can show it without changing `groves`.
    practised_only = [{"pillar": p, "priority": priority_of.get(p), **evidence[p]}
                      for p in sorted(evidence, key=lambda p: evidence[p]["last_practiced"] or "",
                                      reverse=True)
                      if p not in concepts_by_pillar and evidence[p]["last_practiced"]]
    return {
        "empty": False, "pillars": ordered_pillars, "active": active,
        "groves": groves, "edges": edges, "order": ordered_pillars,
        "layout": layout, "viewbox": layout["viewbox"],
        "atlas": _atlas_layout(pillars, concepts, prereqs, pillar_of, pillar_deps,
                               {p: (pillar_seq.get(p, 10**6), structural_rank.get(p, 0)) for p in pillars},
                               curated=curated),
        "bridges": _bridges(bridge_rows, pillar_of, concept_status),
        "practised_only": practised_only,
        "totals": {"done": done, "total": total, "left": total - done},
    }


def _practice_evidence(conn) -> dict[str, dict]:
    """Per pillar: the mean rating over the axes actually practised, its level, how many rating
    updates (practice reps) it has had, and when it was last practised."""
    out: dict[str, dict] = {}
    for r in conn.execute(
        "SELECT p.name AS pillar, AVG(r.rating) AS rating, MAX(r.last_practiced) AS ts "
        "FROM ratings r JOIN pillars p ON p.id = r.pillar_id "
        "WHERE r.last_practiced IS NOT NULL GROUP BY p.name"
    ):
        name = (r["pillar"] or "").strip()
        out[name] = {"rating": round(r["rating"]), "level": level_of(r["rating"]),
                     "reps": 0, "last_practiced": r["ts"]}
    for r in conn.execute("SELECT pillar, COUNT(*) AS n FROM rating_history GROUP BY pillar"):
        name = (r["pillar"] or "").strip()
        if name in out:
            out[name]["reps"] = r["n"]
    return out


def _priority_of(conn) -> dict[str, str]:
    """{pillar: now|next|later|paused} from the priorities table (absent on older databases)."""
    try:
        rows = conn.execute("SELECT p.name, pp.horizon FROM pillar_priorities pp "
                            "JOIN pillars p ON p.id = pp.pillar_id").fetchall()
    except Exception:  # noqa: BLE001 - table not created yet
        return {}
    return {r["name"]: r["horizon"] for r in rows}


def _bridge_rows(conn) -> list:
    try:
        return conn.execute("SELECT concept, to_concept, kind, exercise, breaks_at "
                            "FROM concept_bridges ORDER BY id").fetchall()
    except Exception:  # noqa: BLE001 - table not created yet
        return []


def _bridges(rows, pillar_of, concept_status) -> list[dict]:
    """Cross-track bridges whose two concepts both exist in this curriculum, with their pillars."""
    out = []
    for r in rows:
        a, b = r["concept"], r["to_concept"]
        if a in pillar_of and b in pillar_of and pillar_of[a] != pillar_of[b]:
            out.append({"from": a, "to": b, "from_pillar": pillar_of[a], "to_pillar": pillar_of[b],
                        "kind": r["kind"] or "", "exercise": r["exercise"] or "",
                        "breaks_at": r["breaks_at"] or "",
                        "open": concept_status[a] != "lock" and concept_status[b] != "lock"})
    return out


def _add_atlas_fields(g: dict, prereqs, pillar_of, concept_status, evidence, priority_of) -> None:
    """Additive per-grove fields for the Atlas map: priority, practice evidence, the next ready
    concept, what a locked concept still needs, and (for a locked grove) the shortest way in."""
    p = g["pillar"]
    g["priority"] = priority_of.get(p)
    ev = evidence.get(p)
    g["practice"] = ev
    g["last_practiced"] = ev["last_practiced"] if ev else None
    nxt = None
    best = None
    for c in g["concepts"]:
        if c["status"] == "avail" and nxt is None:
            nxt = c["name"]
        if c["status"] == "lock":
            missing = [pr for pr in prereqs[c["name"]] if concept_status.get(pr) != "done"]
            c["needs"] = missing
            if best is None or len(missing) < len(best):
                best = missing
    g["next"] = nxt
    g["unlock_by"] = ([{"concept": m, "pillar": pillar_of.get(m, "")} for m in best]
                      if g["status"] == "locked" and best else [])


def _atlas_layout(pillars, concepts, prereqs, pillar_of, pillar_deps, rank, curated=False) -> dict:
    """A layered layout of the pillar graph for the Atlas map.

    Edges are weighted: an explicit tutor-marked prereq pillar is strong; a concept-derived
    edge weighs as many concept links as point that way. Older curricula contain two-way
    links (A needs B and B needs A); we keep the dominant direction (greedy, heaviest first,
    skipping any edge that would close a cycle) and report the rest as `mutual`.

    Rows: a pillar sits one row below its deepest prerequisite. A pillar with no prerequisites
    sits just above its nearest dependent, so roots are spread instead of piling into row 0.
    Within a row, pillars are ordered by the mean position of their neighbours (a few sweeps)
    to cut edge crossings. `edges` is the transitive reduction (what the map draws); `links`
    is every kept direct prerequisite (what a selected grove highlights)."""
    weight: dict[tuple[str, str], int] = {}
    for c in concepts if not curated else ():
        for pr in prereqs[c]:
            a, b = pillar_of.get(pr), pillar_of[c]
            if a and a != b:
                weight[(a, b)] = weight.get((a, b), 0) + 1
    explicit = set()
    for b, deps in pillar_deps.items():
        for a in deps:
            if a in pillar_of.values() and b in pillar_of.values() and a != b:
                explicit.add((a, b))
                weight[(a, b)] = weight.get((a, b), 0) + 1000

    out_adj: dict[str, set[str]] = {p: set() for p in pillars}

    def reaches(src: str, dst: str) -> bool:
        stack, seen = [src], {src}
        while stack:
            x = stack.pop()
            if x == dst:
                return True
            for y in out_adj[x]:
                if y not in seen:
                    seen.add(y)
                    stack.append(y)
        return False

    kept, mutual = [], []
    # heaviest first; on a tie the direction that follows the tutor's tackle order wins
    for (a, b), w in sorted(weight.items(), key=lambda kv: (-kv[1], rank[kv[0][0]] > rank[kv[0][1]], kv[0])):
        if reaches(b, a):
            mutual.append({"from": a, "to": b, "weight": w})
        else:
            out_adj[a].add(b)
            kept.append((a, b))
    in_adj: dict[str, set[str]] = {p: set() for p in pillars}
    for a, b in kept:
        in_adj[b].add(a)

    row: dict[str, int] = {}

    def depth(p: str) -> int:
        if p not in row:
            row[p] = max((depth(a) + 1 for a in in_adj[p]), default=0)
        return row[p]

    for p in pillars:
        depth(p)
    for p in pillars:  # roots sit just above their nearest dependent
        if not in_adj[p] and out_adj[p]:
            row[p] = max(0, min(row[c] for c in out_adj[p]) - 1)

    n_rows = max(row.values(), default=-1) + 1
    rows = [sorted((p for p in pillars if row[p] == i), key=lambda p: (rank[p], p))
            for i in range(n_rows)]

    def reorder(neigh) -> None:
        pos = {p: (i + .5) / len(r) for r in rows for i, p in enumerate(r)}
        for r in rows:
            def bary(p: str, r=r) -> float:
                ns = [pos[q] for q in neigh[p]]
                return sum(ns) / len(ns) if ns else pos[p]
            r.sort(key=lambda p: (bary(p), p))
            for i, p in enumerate(r):
                pos[p] = (i + .5) / len(r)

    for _ in range(4):
        reorder(in_adj)
        reorder(out_adj)

    def implied(a: str, b: str) -> bool:  # is a→b also reachable through another path?
        stack, seen = [x for x in out_adj[a] if x != b], set()
        while stack:
            x = stack.pop()
            if x == b:
                return True
            if x not in seen:
                seen.add(x)
                stack.extend(out_adj[x])
        return False

    links = [{"from": a, "to": b, "weight": weight[(a, b)] % 1000 or 1,
              "explicit": (a, b) in explicit, "drawn": not implied(a, b)} for a, b in kept]
    return {"rows": rows, "links": links, "mutual": mutual}


def _grove_order(pillars, concepts_by_pillar, prereqs, pillar_of) -> list[str]:
    """Order pillars along the journey: a pillar's 'depth' is how deep its shallowest
    concept sits in the cross-pillar prerequisite chain — root pillars (whose earliest
    concept has no out-of-pillar prereqs) lead, frontier pillars trail. Ties break by a
    small size heuristic (bigger, more foundational pillars earlier) then name, so the
    walk is deterministic and re-derives identically as pillars are added/removed."""
    # cross-pillar dependency between pillars (A depends on B)
    dep: dict[str, set[str]] = {p: set() for p in pillars}
    for p in pillars:
        for c in concepts_by_pillar[p]:
            for pr in prereqs[c]:
                pb = pillar_of.get(pr)
                if pb and pb != p:
                    dep[p].add(pb)
    # longest-path depth in the pillar DAG (memoised; cycles guarded)
    depth: dict[str, int] = {}

    def d(p: str, stack: frozenset) -> int:
        if p in depth:
            return depth[p]
        if p in stack:
            return 0                              # break any accidental cycle
        ds = [d(b, stack | {p}) + 1 for b in dep[p] if b in dep]
        depth[p] = max(ds) if ds else 0
        return depth[p]

    for p in pillars:
        d(p, frozenset())
    return sorted(pillars, key=lambda p: (depth[p], -len(concepts_by_pillar[p]), p))


def _pillar_order_state(conn) -> tuple[dict[str, int], dict[str, list[str]]]:
    """Read the tutor-defined pillar ordering (task #89) from the pillars table:
    {name: seq} (the tackle-order HINT; missing when unset) and {name: [prereq pillar names]}
    (the explicit dependency DAG). Guarded — tolerates databases that predate these columns."""
    seq: dict[str, int] = {}
    deps: dict[str, list[str]] = {}
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(pillars)")}
    has_seq = "seq" in cols
    has_deps = "prereq_pillars" in cols
    if not (has_seq or has_deps):
        return seq, deps
    sel = "name" + (", seq" if has_seq else "") + (", prereq_pillars" if has_deps else "")
    for r in conn.execute(f"SELECT {sel} FROM pillars"):
        name = (r["name"] or "").strip()
        if has_seq and r["seq"] is not None:
            seq[name] = r["seq"]
        if has_deps and r["prereq_pillars"]:
            deps[name] = [p.strip() for p in r["prereq_pillars"].split("|")
                          if p.strip() and p.strip() != name]
    return seq, deps


def _pillar_dag_order(pillars, dep, pillar_seq, structural_rank, active) -> list[str]:
    """Topological order of the pillar dependency DAG, anchored so the ACTIVE pillar is the
    entrance (index 0). A pillar is emitted only after all its (in-set) prereq pillars; among
    the pillars whose prereqs are all satisfied we pick deterministically by
    (NOT-active, seq hint, structural depth, name) — so the active pillar wins the very first
    pick, and independents keep a stable order without being forced into a false line.

    Kahn's algorithm with a sorted 'ready' frontier. Cycles (shouldn't happen) are broken by
    dropping the offending back-edges: any pillar left unemitted is appended in the same
    deterministic key order, so the function is total and never loses a pillar."""
    _BIG = len(pillars) + 1

    def key(p: str) -> tuple:
        return (0 if p == active else 1,
                pillar_seq.get(p, _BIG),
                structural_rank.get(p, _BIG),
                p)

    remaining = set(pillars)
    indeg = {p: len({b for b in dep[p] if b in remaining}) for p in pillars}
    order: list[str] = []
    while remaining:
        ready = [p for p in remaining if indeg[p] == 0]
        if not ready:                              # cycle: force the best-keyed one through
            ready = list(remaining)
        nxt = min(ready, key=key)
        order.append(nxt)
        remaining.discard(nxt)
        for p in remaining:
            if nxt in dep[p]:
                indeg[p] -= 1
    return order


def legacy_grove_order(conn) -> list[str]:
    """The PRE-#89 structural journey order over EVERY pillar — used once, by the migration,
    to backfill `seq` so a database created before task #89 reproduces its old map order until
    the tutor sets an explicit one. Derives the concept DAG from the curriculum, orders the
    pillars that have concepts via `_grove_order`, then appends any pillar with no curriculum
    rows (ordered by name) so the result covers the whole pillars table deterministically."""
    rows = conn.execute("SELECT concept, prereqs, pillar FROM curriculum ORDER BY id").fetchall()
    all_pillars = [(r["name"] or "").strip() for r in
                   conn.execute("SELECT name FROM pillars ORDER BY id")]
    curric_pillars = sorted({(r["pillar"] or "").strip() for r in rows} - {""})
    concepts = [r["concept"] for r in rows]
    pillar_of = {r["concept"]: (r["pillar"] or "").strip() for r in rows}
    parse = _parse_prereqs_factory(concepts)
    prereqs = {r["concept"]: parse(r["prereqs"], r["concept"]) for r in rows}
    concepts_by_pillar: dict[str, list[str]] = {p: [] for p in curric_pillars}
    for c in concepts:
        p = pillar_of[c]
        if p in concepts_by_pillar:
            concepts_by_pillar[p].append(c)
    ordered = _grove_order(curric_pillars, concepts_by_pillar, prereqs, pillar_of)
    seen = set(ordered)
    ordered += sorted(p for p in all_pillars if p and p not in seen)
    return ordered


def _topo_order(items: list[str], prereqs: dict[str, list[str]]) -> list[str]:
    """Stable topological order of `items` by their (in-set) prereqs — a concept comes
    after every prereq that is also in `items`. Preserves original order among peers and
    is robust to cycles (falls back to original position). Used for the grove drill-in."""
    inset = set(items)
    pos = {c: i for i, c in enumerate(items)}
    out: list[str] = []
    seen: set[str] = set()

    def visit(c: str, stack: frozenset) -> None:
        if c in seen or c in stack:
            return
        for pr in sorted((p for p in prereqs.get(c, []) if p in inset), key=lambda p: pos[p]):
            visit(pr, stack | {c})
        seen.add(c)
        out.append(c)

    for c in items:
        visit(c, frozenset())
    return out



def _forest_layout(n: int) -> dict:
    """Place N nodes along a winding path that CLIMBS and WRAPS as N grows.

    Returns {viewbox:[x,y,w,h], points:[{x,y}...] bottom→top in walk order}. The
    path serpentines up the canvas in horizontal rows (boustrophedon), so it reads
    as one continuous trail whether there are 5 groves or 50 — the canvas just gets
    taller. Column count adapts to N so a handful of groves don't sprawl.
    """
    W = 900
    if n <= 0:
        return {"viewbox": [0, 0, W, 640], "points": [], "rows": 0, "cols": 0}
    # Aim for a comfortable density: ~3–5 groves per row.
    import math

    cols = max(2, min(5, math.ceil(math.sqrt(n * 1.4))))
    rows = math.ceil(n / cols)
    row_h = 180                      # vertical spacing between rows
    margin_x, margin_top, margin_bot = 130, 90, 120
    H = margin_top + margin_bot + (rows - 1) * row_h
    H = max(H, 560)
    usable_w = W - 2 * margin_x
    points: list[dict] = []
    for i in range(n):
        row = i // cols
        col = i % cols
        # bottom row is the start of the walk → invert row index for y (climb up)
        y = H - margin_bot - row * row_h
        # serpentine: even rows L→R, odd rows R→L
        in_row = min(cols, n - row * cols)     # groves on this row (last row may be short)
        span = usable_w if in_row > 1 else 0
        t = col / (in_row - 1) if in_row > 1 else 0.5
        x = margin_x + (t if row % 2 == 0 else (1 - t)) * span
        if in_row == 1:
            x = W / 2
        points.append({"x": round(x, 1), "y": round(y, 1)})
    return {"viewbox": [0, 0, W, round(H)], "points": points, "rows": rows, "cols": cols}


def _gap_phrase(days: float) -> str:
    if days < 0.5:
        return "last visit a few hours ago"
    if days < 1.5:
        return "last visit yesterday"
    if days < 14:
        return f"last visit {round(days)} days ago"
    if days < 60:
        return f"last visit ~{round(days / 7)} weeks ago"
    return f"last visit ~{round(days / 30)} months ago"


def session_context() -> dict:
    """Temporal state for the tutor: current-sitting clock, gap since last visit, and a
    recap of last time (topics derived from the previous session's recorded attempts).

    Everything is derived live from the sessions/attempts tables — no clock is baked into
    the (cached) system prompt, so injecting this each turn keeps the agent's sense of time
    fresh. `last_topics` uses the previous session's `session_id`-tagged attempts, which
    sidesteps timestamp-format mismatches entirely. (Richer narrative continuity lives in
    the learner's profile.md, which the tutor reads each session.)
    """
    from datetime import datetime, timezone

    from .progress import _parse_ts, stats
    from .scheduling import due_now

    conn = connect()
    try:
        cur = conn.execute(
            "SELECT id, planned_min, started_at, last_active FROM sessions ORDER BY id DESC LIMIT 1"
        ).fetchone()
        total = conn.execute("SELECT COUNT(*) AS c FROM sessions").fetchone()["c"]
        # The previous visit by TIME, not by row id: sessions merged in from another copy of
        # the data get new, higher ids, so "id < current" can pick a months-old session.
        prev = conn.execute(
            "SELECT id, started_at, last_active, ended_at FROM sessions WHERE id != ? "
            "ORDER BY datetime(COALESCE(last_active, started_at)) DESC LIMIT 1", (cur["id"],)
        ).fetchone() if cur else None
        last_topics: list[str] = []
        if prev:
            last_topics = [r["detail"] for r in conn.execute(
                "SELECT DISTINCT detail FROM attempts WHERE session_id = ? "
                "AND detail IS NOT NULL AND detail != '' ORDER BY id DESC LIMIT 6", (prev["id"],)
            )]
    finally:
        conn.close()

    now = datetime.now(timezone.utc)
    from .settings import learner_tz

    local = now.astimezone(learner_tz())   # "today" is the learner's day, not the server's
    elapsed = None
    if cur and (st := _parse_ts(cur["started_at"])):
        elapsed = max(0, round((now - st).total_seconds() / 60))
    gap_days = None
    if prev and (pt := _parse_ts(prev["ended_at"] or prev["last_active"] or prev["started_at"])):
        gap_days = (now - pt).total_seconds() / 86400
    s = stats()
    return {
        "date": local.strftime("%Y-%m-%d"), "weekday": local.strftime("%a"),
        "session_elapsed_min": elapsed,
        "planned_min": cur["planned_min"] if cur else None,
        "gap_days": round(gap_days, 1) if gap_days is not None else None,
        "sessions_total": total, "streak": s["streak"],
        "last_topics": last_topics, "due_count": len(due_now()),
    }


def recent_variety(last_sessions: int = 3) -> dict:
    """How much of the learner's recent practice was new versus repeat: over their last few
    sessions that had graded drills, the concepts drilled for the first time ever vs again."""
    from .scheduling import label_key

    conn = connect()
    try:
        rows = conn.execute("SELECT session_id, detail, curriculum_concept FROM attempts ORDER BY id").fetchall()
        # a session opened with the review button is revision, whatever its drills are called
        review_sessions = {r["id"] for r in conn.execute(
            "SELECT s.id FROM sessions s JOIN chats c ON c.thread_id = s.thread_id "
            "WHERE c.title LIKE 'Run my spaced-review session%'")}
    except Exception:   # an older database without these columns
        review_sessions = set()
    finally:
        conn.close()
    def key(r):   # the curriculum concept groups differently named drills of one idea
        return label_key(r["curriculum_concept"] or r["detail"] or "")

    first_seen: dict[str, int | None] = {}
    for r in rows:
        first_seen.setdefault(key(r), r["session_id"])
    recent = []
    for r in reversed(rows):
        if r["session_id"] is None:
            continue
        if r["session_id"] not in recent:
            if len(recent) == last_sessions:
                break
            recent.append(r["session_id"])
    seen_new, seen_old = set(), set()
    for r in rows:
        if r["session_id"] in recent:
            k = key(r)
            is_new = first_seen[k] == r["session_id"] and r["session_id"] not in review_sessions
            (seen_new if is_new else seen_old).add(k)
    return {"sessions": len(recent), "new": len(seen_new), "repeat": len(seen_old - seen_new)}


def session_context_line() -> str:
    """A compact one-line temporal briefing to prepend to the tutor's turn context."""
    c = session_context()
    parts: list[str] = []
    if c["session_elapsed_min"] is not None and c["planned_min"]:
        parts.append(f"{c['session_elapsed_min']}m elapsed of a planned {c['planned_min']}m")
    if c["gap_days"] is not None:
        parts.append(_gap_phrase(c["gap_days"]))
    if c["sessions_total"]:
        parts.append(f"session #{c['sessions_total']}")
    if c["streak"]:
        parts.append(f"{c['streak']}-day streak")
    if c["last_topics"]:
        parts.append("last time: " + ", ".join(c["last_topics"][:5])[:160])
    if c["due_count"]:
        parts.append(f"{c['due_count']} review(s) due")
    v = recent_variety()
    if v["sessions"] and v["repeat"] > v["new"]:
        parts.append(f"last {v['sessions']} session(s) drilled {v['new']} new concept(s) and {v['repeat']} "
                     "repeat(s): mostly revision, so lead with something NEW today")
    parts.append(f"today is {c['weekday']} {c['date']}")
    return "[session context — " + " · ".join(parts) + "]"


def preferences_block() -> str:
    """A 'Learner preferences:' block of every durable teaching preference the learner has
    saved (via remember_preference), so every session honours them, just as the profile is
    loaded. Nothing is clipped or dropped: a cut-off preference loses the instruction. Empty
    string when none are set, so it adds nothing to the turn."""
    conn = connect()
    try:
        rows = conn.execute("SELECT key, value FROM learning_prefs ORDER BY key").fetchall()
    finally:
        conn.close()
    # one line (a newline inside a value would break the block apart)
    items = "; ".join(f"{r['key']}: {' '.join((r['value'] or '').split())}"
                      for r in rows if (r["value"] or "").strip())
    from . import settings

    if not settings.get_all()["guru_voice"]:   # the "Guru voice" switch in Settings
        plain = "voice: a plain, friendly mentor; no archery, forest, guru or epic language"
        items = f"{plain}; {items}" if items else plain
    if not items:
        return ""
    return "[Learner preferences — " + items + "]"


def carryover_note() -> str:
    """The private carryover brief distilled from the learner's PREVIOUS session (session-close
    extraction, see session_extract.py). Empty string when none — so it adds nothing to the turn.
    Collapsed to one line, never clipped."""
    conn = connect()
    try:
        row = conn.execute(
            "SELECT carryover_note FROM sessions "
            "WHERE carryover_note IS NOT NULL AND carryover_note != '' "
            "ORDER BY id DESC LIMIT 1"
        ).fetchone()
    finally:
        conn.close()
    note = " ".join(((row["carryover_note"] if row else "") or "").split())
    if not note:
        return ""
    return "[carryover — (\"you\" here is the learner) " + note + "]"


def open_misconceptions_block() -> str:
    """Misconceptions the learner still holds (recorded, not yet cleared), so the tutor clears
    them instead of building on top of them. Empty string when there are none."""
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT concept, wrong_model FROM misconceptions WHERE resolved IS NULL "
            "AND concept IS NOT NULL AND TRIM(concept) <> '' ORDER BY id").fetchall()
    finally:
        conn.close()
    if not rows:
        return ""
    lines = ["[open misconceptions — not cleared yet; clear the ones this chat touches, "
             "then call clear_misconception]"]
    for r in rows:
        wrong = f": {r['wrong_model']}" if r["wrong_model"] else ""
        lines.append(" ".join(f"- {r['concept']}{wrong}".split()))
    return "\n".join(lines)


def saved_onboarding_block() -> str:
    """What onboarding already saved: active goals (exact texts, so the guru can drop or reword
    them), the map in tackle order, and the set priorities. Empty when nothing is saved yet, so a
    first-time onboarding sees nothing; an existing learner's onboarding chat updates instead of
    starting over."""
    conn = connect()
    try:
        goals = conn.execute(
            "SELECT horizon, text, deadline FROM goals WHERE status = 'active' ORDER BY "
            "CASE horizon WHEN 'vision' THEN 0 WHEN 'long' THEN 1 WHEN 'medium' THEN 2 "
            "WHEN 'short' THEN 3 ELSE 4 END, id").fetchall()
        pillars = [r["name"] for r in conn.execute(
            "SELECT name FROM pillars ORDER BY seq IS NULL, seq, id")]
        rated = conn.execute(
            "SELECT p.name, AVG(r.rating) AS avg FROM ratings r JOIN pillars p ON p.id = r.pillar_id "
            "GROUP BY p.id ORDER BY p.seq IS NULL, p.seq, p.id").fetchall()
    finally:
        conn.close()
    if not goals and not pillars:
        return ""
    from . import priorities

    from .settings import learner_today

    today = learner_today().isoformat()
    lines = ["[saved onboarding — private, what this learner's onboarding already saved]"]
    for g in goals:
        due = f" (by {g['deadline']})" if g["deadline"] else ""
        if g["deadline"] and _deadline_passed(g["deadline"], today):
            due = f" (by {g['deadline']} — that date has passed)"
        lines.append(f"- goal [{g['horizon']}]: \"{g['text']}\"{due}")
    if not any(g["horizon"] == "vision" for g in goals):
        lines.append("- vision: none saved yet")
    if pillars:
        lines.append("- map, in tackle order: " + ", ".join(pillars))
    if rated:  # so the opening turn knows whether a topic is new to them (teach first) or known
        from .scoring import level_of

        lines.append("- assessed levels: " + ", ".join(f"{r['name']}: {level_of(r['avg'])}" for r in rated))
    order = {h: i for i, h in enumerate(priorities.HORIZONS)}
    set_prios = [f"{p['name']}: {p['horizon']}" for p in sorted(
        (p for p in priorities.list_priorities() if p["horizon"]),
        key=lambda p: (order[p["horizon"]], p["rank"] is None, p["rank"] or 0))]   # Now first, in their order
    lines.append("- priorities: " + (", ".join(set_prios) if set_prios else "none set yet"))
    return "\n".join(lines)


def projects_block() -> str:
    """The learner's projects, and where the copy of each one's code is, for the tutor."""
    from . import path, project_code

    lines = []
    for p in path.list_projects():
        if p["horizon"] in ("now", "next"):
            n = len(project_code.files(p["name"]))
            lines.append(f"- {p['name']} [{p['horizon']}]" + (f": {' '.join(p['why'].split())}" if p["why"] else "")
                         + (f" (code: {n} files in /workspace/projects/{project_code.slug(p['name'])}/, read with read_code)" if n else ""))
    return "\n".join(["[their projects — private]", *lines[:12]]) if lines else ""


def onboarding_facts() -> str:
    """What the interview would otherwise have to run a command to find out."""
    from .resume import _resume_path

    return ("[setup — private: " + ("their résumé is in /workspace/resume.txt" if _resume_path().is_file() else "no résumé uploaded")
            + "; Ekalavya runs " + ("on a hosted site, so folders on their computer cannot be reached" if config.DEPLOYED
                                    else "on their own computer, so you can copy in a project folder they name") + "]")


def _deadline_passed(deadline: str, today: str) -> bool:
    """True when a goal's YYYY-MM-DD or YYYY-MM date is before `today` (a month counts until its
    end). Free-text dates like "6 months" can't be checked and count as not passed."""
    d = deadline.strip()
    if len(d) == 7 and d[4] == "-" and d[:4].isdigit() and d[5:].isdigit():
        return d < today[:7]
    if len(d) == 10 and d[4] == "-" and d[7] == "-":
        return d < today
    return False


def with_session_context(text: str, mode: str | None = None, first_turn: bool = False,
                         surface: str | None = None) -> str:
    """Prepend the fresh private session-context briefing (any saved learner preferences, and the
    previous session's carryover brief; what onboarding saved — on every onboarding turn, and on
    the FIRST turn of any other chat so the tutor knows the learner before its opening line)
    to a user turn (no-op on error).

    Shared by every surface (web/CLI/TUI) so temporal awareness, durable preferences AND the
    carryover from last session are uniform — the same `[session context — …]` line the web
    injects, plus `[Learner preferences — …]` and `[carryover — …]` blocks, also reach CLI/TUI.
    """
    try:
        line = session_context_line()
    except Exception:
        # Never send a turn without today's date: without it the tutor invents dates.
        from .settings import learner_now

        line = f"[session context — today is {learner_now().strftime('%a %Y-%m-%d')}]"
    if surface and line.endswith("]"):   # which app they are in (the controls differ)
        line = line[:-1] + f" · {surface}]"
    try:
        prefs = preferences_block()
    except Exception:
        prefs = ""
    try:
        carry = carryover_note()
    except Exception:
        carry = ""
    # Onboarding starts from what is already saved; any other chat gets it once, on its opening
    # turn (the session prompts open before any tool call, so without it the first reply is blind).
    if mode == "onboard" or first_turn:
        try:
            saved = saved_onboarding_block()
        except Exception:
            saved = ""
        if saved:
            line = f"{line}\n{saved}"
        try:
            facts = [projects_block(), onboarding_facts() if mode == "onboard" else ""]
        except Exception:
            facts = []
        line = "\n".join([line, *filter(None, facts)])
        try:
            wrong = open_misconceptions_block()
        except Exception:
            wrong = ""
        if wrong:
            line = f"{line}\n{wrong}"
        try:
            from . import doubts, learned, online_test, oss, papers

            lately = "\n".join(b for b in (doubts.block(), learned.block(), papers.block(), oss.block(), online_test.block()) if b)
        except Exception:
            lately = ""
        if lately:
            line = f"{line}\n{lately}"
    head = line
    if prefs:
        head = f"{head}\n{prefs}"
    if carry:
        head = f"{head}\n{carry}"
    return f"{head}\n\n{text}" if (text and text.strip()) else head


def mastered_groves() -> int:
    """How many groves are fully MASTERED — the same 'blossoming' count the forest map
    shows (every concept in the grove has a correct attempt).

    Single source of truth for the Overview headline so it can't diverge from the forest.
    The active grove is a rendering overlay only; a grove that IS blossoming still counts
    even while it's the current focus (forest_map relabels it 'active'), so we read the
    underlying status via `done == total`, which is what 'blossoming' means.
    """
    fm = forest_map()
    if fm.get("empty"):
        return 0
    return sum(1 for g in fm.get("groves", [])
               if g.get("total", 0) > 0 and g.get("done", 0) == g["total"])


def overview() -> dict:
    return {
        "stats": progress.stats(),
        "grid": grid(),
        "goals": goals(),
        "sessions": recent_sessions(),
        "due": due_count(),
        "ai_gap": ai_gap(),
        "mastered_groves": mastered_groves(),
    }
