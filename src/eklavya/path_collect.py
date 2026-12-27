"""The daily refresh: pull what is new from every source a learner follows, through their own
web-search profile (`ws`), then sort the new items into the skill map and make a few cards.

Each source kind maps to one `ws` call whose plain-text output is parsed here; blogs and
newsletters are read from their feeds instead (path_feeds). A source that
fails (a site blocking reads, a deleted account) records its error and the rest carry on. Items
already known are skipped by id, so a refresh never resets progress.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from datetime import datetime, timezone

from . import path_feeds, wsclient
from .path import _conn, add_items, add_source, order_course

_log = logging.getLogger(__name__)

# kind -> how many entries to ask for per refresh
FETCH_N = {"youtube_playlist": 30, "course": 200, "youtube_channel": 20, "reddit": 15, "x": 15, "arxiv_query": 10,
           "papers_trending": 10, "substack": 20, "rss": 20}
NOT_YET = {"instagram": "Instagram is not read yet", "local_folder": "local folders are read by `eklavya sync-local` on your computer",
           "link": "single links are added once, not refreshed"}

# "- URL · title · channel · m:ss" on playlists; channel pages leave the channel out ("- URL · title · m:ss")
_YT_LINE = re.compile(r"^- (https?://\S*youtube\.com/watch\?v=([\w-]{11})\S*) · (.+?)(?: · (.*?))? · ([\d:]+)\s*$")
_YT_CHANNEL = re.compile(r"^YouTube (.+?) - Videos:")   # a channel page's header names the channel
_YT_ID = re.compile(r"[?&]v=([\w-]{11})")


def _minutes(clock: str) -> int | None:
    parts = [int(x) for x in clock.split(":") if x.isdigit()]
    if not parts:
        return None
    secs = 0
    for x in parts:
        secs = secs * 60 + x
    return max(1, round(secs / 60))


def parse_youtube(text: str) -> list[dict]:
    """`ws social <playlist or channel>`: lines "- URL · title · channel · m:ss" (a channel page
    leaves the channel out of each line and names it once in its header)."""
    out, channel = [], ""
    for line in text.splitlines():
        h = _YT_CHANNEL.match(line.strip())
        if h:
            channel = h.group(1).strip()
        m = _YT_LINE.match(line.strip())
        if m:
            out.append({"kind": "video", "external_id": m.group(2), "title": m.group(3).strip(),
                        "url": f"https://www.youtube.com/watch?v={m.group(2)}", "author": (m.group(4) or channel).strip(),
                        "minutes": _minutes(m.group(5))})
    return out


def parse_posts(text: str) -> list[dict]:
    """`ws social r/sub`: blocks of "- title", an indented URL, then "(u/x, score, …, date)"."""
    out, cur = [], None
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.startswith("- "):
            if cur and cur.get("url"):
                out.append(cur)
            cur = {"kind": "post", "title": line[2:].strip(), "body": ""}
        elif cur is not None and line.strip().startswith("http") and "url" not in cur:
            cur["url"] = line.strip()
            cur["external_id"] = cur["url"].split("?")[0].rstrip("/")
        elif cur is not None and line.strip().startswith("(") and "author" not in cur:
            meta = line.strip().strip("()")
            cur["author"] = meta.split(",")[0].strip()
            date = re.search(r"\d{4}-\d{2}-\d{2}", meta)
            cur["published"] = date.group(0) if date else None
        elif cur is not None and line.strip():
            cur["body"] = (cur["body"] + " " + line.strip()).strip()[:4000]
    if cur and cur.get("url"):
        out.append(cur)
    return out


_X_POST = re.compile(r"^--- (\w{3} \w{3} \d+ [\d:]+ \+0000 \d{4}) (https://x\.com/\S+)$")


def parse_x(text: str) -> list[dict]:
    """`ws social @handle`: a line about the account, then each post as "--- date URL" and its text."""
    account = re.match(r"@\w+", text.strip())
    out: list[dict] = []
    for line in text.splitlines():
        m = _X_POST.match(line)
        if m:
            day = datetime.strptime(m.group(1), "%a %b %d %H:%M:%S %z %Y").date().isoformat()
            out.append({"kind": "post", "external_id": m.group(2), "url": m.group(2), "title": "", "body": "",
                        "author": account.group(0) if account else "", "published": day})
        elif out and line.strip():
            post = out[-1]
            post["title"] = post["title"] or line.strip()[:140]
            post["body"] = (post["body"] + " " + line.strip()).strip()[:4000]
    return [p for p in out if p["title"]]


def parse_papers(text: str) -> list[dict]:
    """`ws knowledge Q --sites huggingface_papers`: title, URL, "date | arXiv id …", abstract."""
    out, cur = [], None
    for raw in text.splitlines():
        if not raw.strip() or raw.startswith("==") or raw.startswith("sources:"):
            continue
        if not raw.startswith(" "):
            if cur and cur.get("url"):
                out.append(cur)
            cur = {"kind": "paper", "title": raw.strip(), "body": ""}
            continue
        line = raw.strip()
        if cur is None:
            continue
        if line.startswith("http") and "url" not in cur:
            cur["url"] = line.split()[0]
            cur["external_id"] = cur["url"].rstrip("/").rsplit("/", 1)[-1]
        elif re.match(r"\d{4}-\d{2}-\d{2} \|", line):
            cur["published"] = line[:10]
        else:
            cur["body"] = (cur["body"] + " " + line).strip()[:4000]
    if cur and cur.get("url"):
        out.append(cur)
    return out


def _target(src: dict) -> list[str] | None:
    """The `ws` arguments that read a source, or None when the source can't be read this way."""
    kind, ref, n = src["kind"], src["ref"], str(FETCH_N.get(src["kind"], 10))
    if kind == "youtube_playlist" or (kind == "course" and "/" not in ref):
        return ["social", f"https://www.youtube.com/playlist?list={ref}", "-n", n]
    if kind == "youtube_channel":
        if ref.startswith("UC"):
            return ["social", f"https://www.youtube.com/channel/{ref}/videos", "-n", n]
        if ref.startswith("@"):
            return ["social", f"https://www.youtube.com/{ref}/videos", "-n", n]
        return None                      # followed by name only (a flag): no handle to read
    if kind == "reddit":
        return ["social", ref if ref.startswith("r/") else f"r/{ref}", "-n", n]
    if kind == "x":
        return ["social", ref if ref.startswith("@") else f"@{ref}", "-n", n]
    if kind in ("arxiv_query", "papers_trending"):
        return ["knowledge", ref, "--sites", "huggingface_papers"]
    return None


def _parse(kind: str, text: str) -> list[dict]:
    if kind.startswith("youtube") or kind == "course":
        return parse_youtube(text)
    if kind == "x":
        return parse_x(text)
    if kind == "reddit":
        return parse_posts(text)
    return parse_papers(text)


def _mark(source_id: int, error: str | None) -> None:
    conn = _conn()
    try:
        conn.execute("UPDATE sources SET last_checked = ?, last_error = ? WHERE id = ?",
                     (datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"), error, source_id))
        conn.commit()
    finally:
        conn.close()


def _active_sources() -> list[dict]:
    conn = _conn()
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM sources WHERE active = 1 ORDER BY flagged DESC, id")]
    finally:
        conn.close()


def refresh_sources(run=None, sources: list[dict] | None = None) -> list[dict]:
    """Read every active source once (or just `sources`). Returns one {source, new, error} per source."""
    run = run or wsclient.run
    report = []
    for src in _active_sources() if sources is None else sources:
        label = src["label"] or src["ref"]
        is_feed = src["kind"] in ("rss", "substack")
        args = _target(src)
        if args is None and not is_feed:
            why = NOT_YET.get(src["kind"]) if src["kind"] in NOT_YET else (
                "followed by name: add its @handle to fetch new videos" if src["kind"] == "youtube_channel" else "not readable")
            report.append({"source": label, "new": 0, "error": None, "skipped": why})
            continue
        try:
            text = "" if is_feed else run(*args)
            items = path_feeds.read(src["ref"], FETCH_N[src["kind"]]) if is_feed else _parse(src["kind"], text)
            if src["kind"] == "course" and not src["label"] and (named := re.search(r"^YouTube (.+): \d+ items", text, re.M)):
                label = named[1]
                add_source("course", src["ref"], label)
            new = add_items(src["id"], [i for i in items if i.get("external_id") and i.get("title")])
            if src["kind"] == "course":
                order_course(src["id"], label, items)
            _mark(src["id"], None)
            report.append({"source": label, "new": new, "error": None})
        except Exception as exc:  # noqa: BLE001 — one failing source never stops the rest
            _mark(src["id"], str(exc)[:300])
            report.append({"source": label, "new": 0, "error": str(exc)[:160]})
    return report


def failed_reads() -> list[list[str]]:
    """The `ws` arguments of every source whose last read failed here. Some sites refuse servers but
    not the learner's own computer, which can read these instead (deploy/eklavya-fetch-here)."""
    from . import path_texts

    return [args for src in _active_sources() if src["last_error"] and (args := _target(src))] + path_texts.wanted()


def store_reads(reads: list[dict]) -> list[dict]:
    """Take in what the learner's computer read: [{"args": [...], "output": text}]. Same report as a refresh."""
    outputs = {tuple(r["args"]): r["output"] for r in reads}
    sources = [s for s in _active_sources() if tuple(_target(s) or ()) in outputs]
    return refresh_sources(run=lambda *args: outputs[args], sources=sources)


def readable_kinds() -> list[str]:
    """What this learner can follow and have read. Blogs and single links are fetched directly; the rest
    needs a web-search connection, which not every account has."""
    direct = ["rss", "link"]
    return ["course", "youtube_channel", "youtube_playlist", "rss", "reddit", "x", "arxiv_query", "link"] if wsclient.available() else direct


def read_now(source_id: int) -> None:
    """A source just followed: read it and sort what it brought, without waiting for the daily refresh."""
    from . import path_classify, path_texts

    refresh_sources(sources=[s for s in _active_sources() if s["id"] == source_id and s["kind"] != "link"])
    path_classify.classify_pending(max_calls=2)
    path_texts.read_ahead(limit=30)      # a course just followed: the tutor should know what it teaches


CLASSIFY_CALLS_PER_DAY = 10   # about 250 new items a day; the rest wait for tomorrow
CARDS_PER_DAY = 10


def _for_user(uid: str, now: datetime, dry_run: bool, force: bool) -> str:
    from . import config, learned, oss, path_cards, path_classify, path_texts, settings

    home = config.user_home(uid)
    if not (home / "workspace").exists():
        return "skipped: no data yet"
    config.set_current_home(home)
    today = now.astimezone(settings.learner_tz()).date().isoformat()
    if settings.last_collect() == today and not force:
        return "skipped: already refreshed today"
    issues = "" if dry_run else oss.daily()      # needs no web-search profile
    sources = _active_sources()
    if not wsclient.available():   # blogs and newsletters need no web search
        sources = [s for s in sources if s["kind"] in ("rss", "substack")]
        if not sources:
            return issues or "skipped: nothing to read without a web-search profile"
    if dry_run:
        return f"would refresh {len(sources)} sources"
    report = refresh_sources(sources=sources)
    new = sum(r["new"] for r in report)
    errors = [f"{r['source']}: {r['error']}" for r in report if r.get("error")]
    sorted_out = path_classify.classify_pending(max_calls=CLASSIFY_CALLS_PER_DAY)
    learned.retry_waiting()             # before the cards: what the learner is waiting for gets the transcripts first
    mode = settings.get_all()["learning_mode"]
    cards = path_cards.prepare(n=CARDS_PER_DAY, mode=mode)
    path_texts.read_ahead(mode=mode)
    settings.mark_collected(today)
    return (f"{new} new items from {len(report)} sources; sorted {sorted_out['classified']}; {cards} new cards"
            + (f"; {issues}" if issues else "")
            + (f"; {len(errors)} source errors ({'; '.join(errors)[:300]})" if errors else ""))


def collect_all(dry_run: bool = False, force: bool = False, now: datetime | None = None) -> list[tuple[str, str]]:
    """Refresh every active learner once (each in their own context). (masked email, outcome)."""
    import contextvars

    from . import auth
    from .reminders import _mask

    now = now or datetime.now(timezone.utc)
    results = []
    for user in auth.list_users():
        if user.get("status", "active") != "active":
            continue
        try:
            outcome = contextvars.copy_context().run(_for_user, user["id"], now, dry_run, force)
        except Exception as exc:  # noqa: BLE001 — one broken account must not stop the rest
            outcome = f"error: {type(exc).__name__}"
        results.append((_mask(user.get("email") or ""), outcome))
    return results


def keep_fresh(every: float = 120) -> None:
    """`eklavya serve` on the learner's own computer has no timer to run the daily refresh, so the app does
    it on a thread while it is open, and reads a source they just followed within a few minutes."""
    tried: set = set()

    def loop():
        while True:
            time.sleep(every)
            catch_up(tried)

    threading.Thread(target=loop, daemon=True, name="eklavya-keep-fresh").start()


def catch_up(tried: set) -> None:
    """One round of `keep_fresh`. `tried` remembers what already ran, so a failure waits for the next day."""
    import contextvars

    from . import auth

    for user in auth.list_users():
        if user.get("status", "active") != "active":
            continue
        try:
            contextvars.copy_context().run(_catch_up_user, user["id"], tried)
        except Exception:  # noqa: BLE001 — a background job never takes the app down
            _log.warning("the daily refresh failed", exc_info=True)


def _catch_up_user(uid: str, tried: set) -> None:
    from . import config, report, settings
    from .providers import configured_providers

    home = config.user_home(uid)
    if not (home / "workspace").exists():
        return
    config.set_current_home(home)
    if report.is_first_run() or not configured_providers():   # new items are sorted into their map, by a model
        return
    now = datetime.now(timezone.utc)
    today = (uid, now.astimezone(settings.learner_tz()).date())
    if today not in tried and _active_sources():
        tried.add(today)
        _for_user(uid, now, dry_run=False, force=False)
    for src in _active_sources():
        if (src["kind"] in ("rss", "substack") or wsclient.available()) and not src["last_checked"] and (uid, src["id"]) not in tried:
            tried.add((uid, src["id"]))
            read_now(src["id"])
