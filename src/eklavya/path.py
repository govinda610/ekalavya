"""The Path: what a learner should consume and do next, drawn from the sources they follow and
the projects they work on (see docs/plans/2026-12-22-path-and-feed.md).

Five tables, created on first use (additive; nothing existing is altered):
  sources     what the learner follows: a YouTube playlist or channel, a subreddit, an X or
              Instagram account, a Substack, a paper feed, a local folder, a course
  path_items  single things from those sources: a video, a paper, a post, a course unit
  projects    the learner's own projects, in priority order, with why they matter
  path_notes  what the learner got out of an item they watched or read (see learned.py)
  path_texts  what an item actually says, read once and kept (see path_texts.py)

Items are tied to Forest pillars. Reading an item does not grow the Forest; answering its quick
check does, through the ordinary attempts table.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from .db import connect

SOURCE_KINDS = ("youtube_playlist", "youtube_channel", "reddit", "x", "instagram", "substack", "rss",
                "papers_trending", "arxiv_query", "local_folder", "course", "link")
ITEM_KINDS = ("video", "paper", "post", "article", "course_unit")
ITEM_STATUSES = ("new", "queued", "seen", "proved", "skipped")
HORIZONS = ("now", "next", "later", "paused")
ADDED_BY = ("learner", "tutor", "import")

_TABLES = (
    """CREATE TABLE IF NOT EXISTS sources (
        id           INTEGER PRIMARY KEY,
        kind         TEXT NOT NULL,
        ref          TEXT NOT NULL,
        label        TEXT NOT NULL DEFAULT '',
        flagged      INTEGER NOT NULL DEFAULT 0,
        added_by     TEXT NOT NULL DEFAULT 'learner',
        active       INTEGER NOT NULL DEFAULT 1,
        last_checked TEXT,
        last_error   TEXT,
        created_at   TEXT NOT NULL,
        UNIQUE(kind, ref)
    )""",
    """CREATE TABLE IF NOT EXISTS path_items (
        id            INTEGER PRIMARY KEY,
        source_id     INTEGER REFERENCES sources(id),
        kind          TEXT NOT NULL,
        external_id   TEXT NOT NULL,
        title         TEXT NOT NULL,
        url           TEXT NOT NULL DEFAULT '',
        author        TEXT NOT NULL DEFAULT '',
        published     TEXT,
        minutes       INTEGER,
        series        TEXT,
        position      INTEGER,
        pillars       TEXT NOT NULL DEFAULT '[]',
        projects      TEXT NOT NULL DEFAULT '[]',
        card          TEXT,
        status        TEXT NOT NULL DEFAULT 'new',
        classified_at TEXT,
        created_at    TEXT NOT NULL,
        UNIQUE(kind, external_id)
    )""",
    """CREATE TABLE IF NOT EXISTS projects (
        id           INTEGER PRIMARY KEY,
        name         TEXT NOT NULL UNIQUE,
        path         TEXT NOT NULL DEFAULT '',
        rank         INTEGER,
        horizon      TEXT NOT NULL DEFAULT 'next',
        why          TEXT NOT NULL DEFAULT '',
        goal         TEXT NOT NULL DEFAULT '',
        last_active  TEXT,
        sessions_30d INTEGER NOT NULL DEFAULT 0,
        needs        TEXT NOT NULL DEFAULT '[]',
        updated_at   TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS path_notes (
        id         INTEGER PRIMARY KEY,
        item_id    INTEGER NOT NULL UNIQUE REFERENCES path_items(id),
        understood TEXT NOT NULL DEFAULT '',
        takeaway   TEXT NOT NULL DEFAULT '',
        unclear    TEXT NOT NULL DEFAULT '',
        rev        INTEGER NOT NULL DEFAULT 0,
        acted_rev  INTEGER NOT NULL DEFAULT -1,
        state      TEXT NOT NULL DEFAULT 'saved',
        reason     TEXT NOT NULL DEFAULT '',
        feedback   TEXT,
        gap        TEXT,
        helps      TEXT,
        questions  TEXT,
        answers    TEXT,
        asked      TEXT,
        result     TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS path_texts (
        item_id    INTEGER PRIMARY KEY REFERENCES path_items(id),
        text       TEXT NOT NULL,
        fetched_at TEXT NOT NULL
    )""",
)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _conn():
    conn = connect()
    for table in _TABLES:
        conn.execute(table)
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(path_items)")}
    if "body" not in cols:   # added later: a paper's abstract or a post's text, for its card
        conn.execute("ALTER TABLE path_items ADD COLUMN body TEXT")
    return conn


# --- sources -------------------------------------------------------------------------


def add_source(kind: str, ref: str, label: str = "", *, flagged: bool = False, added_by: str = "learner") -> dict:
    """Follow a source (or update the label/flag of one already followed). Returns it."""
    kind, ref = kind.strip(), ref.strip()
    if kind not in SOURCE_KINDS:
        raise ValueError(f"kind must be one of {', '.join(SOURCE_KINDS)} (got '{kind}')")
    if not ref:
        raise ValueError("a source needs a ref: a playlist id, a channel or account handle, a URL or a folder")
    if added_by not in ADDED_BY:
        raise ValueError(f"added_by must be one of {', '.join(ADDED_BY)}")
    conn = _conn()
    try:
        conn.execute(
            "INSERT INTO sources(kind, ref, label, flagged, added_by, created_at) VALUES(?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(kind, ref) DO UPDATE SET active = 1, flagged = MAX(sources.flagged, excluded.flagged), "
            "label = CASE WHEN excluded.label <> '' THEN excluded.label ELSE sources.label END",
            (kind, ref, label.strip(), int(flagged), added_by, _now()))
        row = conn.execute("SELECT * FROM sources WHERE kind = ? AND ref = ?", (kind, ref)).fetchone()
        if kind == "youtube_channel" and ref[:1] in ("@", "U") and row["label"]:
            # A channel first known only by name (a flag from an import) is now followed by its
            # handle or id: the name-only entry is retired and its flag carried over.
            name = row["label"].lower()
            olds = conn.execute(
                "SELECT id, flagged FROM sources WHERE kind = 'youtube_channel' AND active = 1 AND id <> ? "
                "AND substr(ref, 1, 1) NOT IN ('@', 'U') AND (lower(ref) = ? OR ? LIKE lower(ref) || '%')",
                (row["id"], name, name)).fetchall()
            for old in olds:
                conn.execute("UPDATE sources SET active = 0 WHERE id = ?", (old["id"],))
                if old["flagged"] and not row["flagged"]:
                    conn.execute("UPDATE sources SET flagged = 1 WHERE id = ?", (row["id"],))
            row = conn.execute("SELECT * FROM sources WHERE id = ?", (row["id"],)).fetchone()
        conn.commit()
    finally:
        conn.close()
    return dict(row)


_ADDRESSES = {   # what people paste, and the part of it a source is known by
    "youtube_playlist": r"[?&]list=([\w-]+)", "course": r"[?&]list=([\w-]+)", "youtube_channel": r"youtube\.com/(?:channel/)?(@[\w.-]+|UC[\w-]{22})",
    "reddit": r"reddit\.com/(r/\w+)", "x": r"(?:twitter|x)\.com/@?(\w+)"}
_VALID = {
    "youtube_playlist": (r"[\w-]{2,}", "Paste the playlist's link from YouTube."),
    "course": (r"[\w-]{12,}", "Paste the link of the course's YouTube playlist. For a course elsewhere, add its page as one page."),
    "youtube_channel": (r"@[\w.-]+|UC[\w-]{22}", "Paste the channel's link, or its @handle."),
    "reddit": (r"r/\w+", "Write the subreddit as r/name, or paste its link."),
    "x": (r"@\w+", "Write the account as @handle, or paste its link."),
    "rss": (r"https?://\S+\.\S+", "Paste the address of the blog or newsletter."),
    "link": (r"https?://\S+\.\S+", "Paste the full link of the page or video.")}


def follow(kind: str, ref: str, label: str = "", *, flagged: bool = False, added_by: str = "learner") -> dict:
    """Follow what a person typed or pasted: a link becomes the handle or id it holds, and something that
    could never be read is refused with what to type instead. A single link goes into the Path at once."""
    import hashlib
    import re

    ref = ref.strip()
    if (found := re.search(_ADDRESSES.get(kind, "(?!)"), ref, re.ASCII)):
        ref = found[1]
    if kind == "x" and re.fullmatch(r"\w+", ref, re.ASCII):
        ref = "@" + ref
    if kind == "reddit":
        ref = "r/" + re.sub(r"^/?r/", "", ref).strip("/")
    if kind in ("rss", "substack", "link") and "." in ref and "://" not in ref:
        ref = "https://" + ref
    pattern, hint = _VALID.get("rss" if kind == "substack" else kind, (r".+", ""))
    if ref and not re.fullmatch(pattern, ref, re.ASCII if kind in _ADDRESSES else 0):
        raise ValueError(hint)
    src = add_source(kind, ref, label, flagged=flagged, added_by=added_by)
    if kind == "link":
        src["added"] = add_items(src["id"], [{"kind": "article", "url": ref, "title": label.strip() or ref,
                                              "external_id": "link:" + hashlib.sha1(ref.encode()).hexdigest()[:16]}])
    return src


def list_sources(active_only: bool = True) -> list[dict]:
    conn = _conn()
    try:
        rows = conn.execute(
            "SELECT s.*, (SELECT COUNT(*) FROM path_items i WHERE i.source_id = s.id) AS items "
            "FROM sources s" + (" WHERE s.active = 1" if active_only else "") +
            " ORDER BY s.flagged DESC, s.kind, s.label").fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def set_source_active(source_id: int, active: bool) -> None:
    """Stop (or resume) following a source. Its items stay; only refreshing stops."""
    conn = _conn()
    try:
        conn.execute("UPDATE sources SET active = ? WHERE id = ?", (int(active), source_id))
        conn.commit()
    finally:
        conn.close()


# --- items ---------------------------------------------------------------------------


def add_items(source_id: int | None, items: list[dict]) -> int:
    """Store items from a source. Items already known (same kind and external_id) are left as
    they are, so a refresh never resets progress. Each item: kind, external_id, title, and
    optionally url, author, published, minutes, series, position. Returns how many were new."""
    conn = _conn()
    now = _now()
    added = 0
    try:
        for it in items:
            kind = it.get("kind", "video")
            if kind not in ITEM_KINDS:
                raise ValueError(f"item kind must be one of {', '.join(ITEM_KINDS)} (got '{kind}')")
            if not it.get("external_id") or not it.get("title"):
                raise ValueError("an item needs an external_id and a title")
            added += conn.execute(
                "INSERT OR IGNORE INTO path_items(source_id, kind, external_id, title, url, author, published, "
                "minutes, series, position, body, created_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (source_id, kind, str(it["external_id"]), str(it["title"])[:300], it.get("url") or "",
                 it.get("author") or "", it.get("published"), it.get("minutes"), it.get("series"),
                 it.get("position"), (it.get("body") or None), now)).rowcount
        conn.commit()
    finally:
        conn.close()
    return added


def order_course(source_id: int, name: str, items: list[dict]) -> None:
    """Make items the numbered parts of a course, including any the learner already had from elsewhere."""
    conn = _conn()
    try:
        for n, it in enumerate(items, 1):
            conn.execute("UPDATE path_items SET source_id = ?, series = ?, position = ? WHERE kind = ? AND external_id = ? "
                         "AND (position IS NULL OR series = ?)", (source_id, name, n, it["kind"], it["external_id"], name))
        conn.commit()
    finally:
        conn.close()


def set_item_status(item_id: int, status: str) -> None:
    if status not in ITEM_STATUSES:
        raise ValueError(f"status must be one of {', '.join(ITEM_STATUSES)}")
    conn = _conn()
    try:
        # what you proved stays proved: watching or saving it again never takes that back
        conn.execute("UPDATE path_items SET status = ? WHERE id = ? AND (status <> 'proved' OR ? = 'skipped')",
                     (status, item_id, status))
        conn.commit()
    finally:
        conn.close()


def search_items(query: str, limit: int = 40) -> list[dict]:
    """Items whose title, author or series contains every word of `query`, newest first."""
    words = query.lower().split()
    if not words:
        return []
    where = " AND ".join(["lower(title || ' ' || author || ' ' || COALESCE(series, '')) LIKE ? ESCAPE '\\'"] * len(words))
    like = ["%" + w.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%" for w in words]
    conn = _conn()
    try:
        rows = conn.execute(f"SELECT id, kind, title, author, url, minutes, series, position, status FROM path_items WHERE {where} "
                            "ORDER BY COALESCE(published, created_at) DESC LIMIT ?", (*like, limit)).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def item_counts() -> dict:
    """How many items there are in each status, and how many still await classification."""
    conn = _conn()
    try:
        by_status = {r["status"]: r["n"] for r in conn.execute(
            "SELECT status, COUNT(*) AS n FROM path_items GROUP BY status")}
        unclassified = conn.execute("SELECT COUNT(*) FROM path_items WHERE classified_at IS NULL").fetchone()[0]
    finally:
        conn.close()
    return {"by_status": by_status, "total": sum(by_status.values()), "unclassified": unclassified}


# --- projects ------------------------------------------------------------------------


def save_projects(projects: list[dict]) -> int:
    """Upsert the learner's projects. Each: name, and optionally path, rank, horizon, why, goal,
    last_active, sessions_30d. Fields left out keep their saved value (a scan that only knows
    activity never wipes the reasons the learner gave). Returns how many were saved."""
    conn = _conn()
    now = _now()
    try:
        for p in projects:
            name = str(p.get("name") or "").strip()
            if not name:
                raise ValueError("a project needs a name")
            horizon = p.get("horizon")
            if horizon is not None and horizon not in HORIZONS:
                raise ValueError(f"horizon must be one of {', '.join(HORIZONS)} (got '{horizon}')")
            row = conn.execute("SELECT * FROM projects WHERE name = ?", (name,)).fetchone()
            merged = dict(row) if row else {"path": "", "rank": None, "horizon": "next", "why": "", "goal": "",
                                            "last_active": None, "sessions_30d": 0}
            for key in ("path", "rank", "horizon", "why", "goal", "last_active", "sessions_30d"):
                if p.get(key) is not None:
                    merged[key] = p[key]
            conn.execute(
                "INSERT INTO projects(name, path, rank, horizon, why, goal, last_active, sessions_30d, updated_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(name) DO UPDATE SET path = excluded.path, "
                "rank = excluded.rank, horizon = excluded.horizon, why = excluded.why, goal = excluded.goal, "
                "last_active = excluded.last_active, sessions_30d = excluded.sessions_30d, updated_at = excluded.updated_at",
                (name, merged["path"], merged["rank"], merged["horizon"], merged["why"], merged["goal"],
                 merged["last_active"], int(merged["sessions_30d"] or 0), now))
        conn.commit()
    finally:
        conn.close()
    return len(projects)


def list_projects() -> list[dict]:
    """Projects in priority order (ranked first, then the rest by recent activity)."""
    conn = _conn()
    try:
        rows = conn.execute(
            "SELECT * FROM projects ORDER BY CASE horizon WHEN 'now' THEN 0 WHEN 'next' THEN 1 "
            "WHEN 'later' THEN 2 ELSE 3 END, rank IS NULL, rank, sessions_30d DESC, name").fetchall()
    finally:
        conn.close()
    return [{**dict(r), "needs": json.loads(r["needs"] or "[]")} for r in rows]


# --- importing what a learner already has ---------------------------------------------


def import_ytdlp_playlist(data: dict, *, label: str = "", flagged_authors: set[str] = frozenset()) -> tuple[dict, int]:
    """Import a playlist read by `yt-dlp --flat-playlist -J URL` (titles and lengths only, no
    downloads). The playlist becomes a source; each video an item (a video saved in several
    playlists is stored once). Channels named in `flagged_authors` are followed as flagged
    sources. Returns (the source, how many videos were new)."""
    pid = str(data.get("id") or "").strip()
    if not pid:
        raise ValueError("not a yt-dlp playlist dump: no playlist id")
    kind = "youtube_channel" if pid.startswith("UC") or data.get("_type") == "channel" else "youtube_playlist"
    src = add_source(kind, pid, label or str(data.get("title") or pid), added_by="import")
    items, flagged_seen = [], set()
    for e in data.get("entries") or []:
        if not e or not e.get("id") or not e.get("title") or e.get("title") in ("[Private video]", "[Deleted video]"):
            continue
        author = e.get("channel") or e.get("uploader") or data.get("channel") or ""
        items.append({"kind": "video", "external_id": e["id"], "title": e["title"],
                      "url": e.get("url") or f"https://www.youtube.com/watch?v={e['id']}",
                      "author": author, "minutes": round(e["duration"] / 60) if e.get("duration") else None})
        for name in flagged_authors:
            if name.lower() in author.lower():
                flagged_seen.add(name)
    added = add_items(src["id"], items)
    for name in sorted(flagged_seen):
        add_source("youtube_channel", name, name, flagged=True, added_by="import")
    return src, added


def import_project_scan(scan: dict, *, ranked: list[str] = (), min_sessions_90d: int = 2) -> int:
    """Import activity from the cross-agent project scan (scan.json: name -> {d30, d90, last,
    path}). `ranked` is the learner's own priority order: those become "now"/"next" with that rank;
    other projects keep any rank they have, and ones seen for the first time go to "later". Projects with fewer than `min_sessions_90d` sessions
    in 90 days are left out unless ranked. Returns how many were saved."""
    order = {name: i + 1 for i, name in enumerate(ranked)}
    known = {p["name"] for p in list_projects()}
    rows = []
    for name, r in scan.items():
        if name.startswith("(") or (name not in order and (r.get("d90") or 0) < min_sessions_90d):
            continue
        row = {"name": name, "path": r.get("path") or "", "last_active": r.get("last"),
               "sessions_30d": int(r.get("d30") or 0)}
        if name in order:
            row["rank"], row["horizon"] = order[name], ("now" if order[name] <= 3 else "next")
        elif name not in known:
            row["horizon"] = "later"   # found by the scan, not chosen by the learner: out of the way
        rows.append(row)
    for name in ranked:
        if name not in scan:
            rows.append({"name": name, "rank": order[name], "horizon": "now" if order[name] <= 3 else "next"})
    return save_projects(rows)
