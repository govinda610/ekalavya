"""What the learner's videos, papers and pages actually say: read once, in full, and kept.

Cards, the check of a learner's note, its test and the tutor all work from the same stored text, so
what they say was taught is what was taught. Items are read when first needed; the daily refresh
reads ahead for courses and the top of the Path (`read_ahead`).
"""

from __future__ import annotations

import io
import json
import logging
import re
import time

from . import wsclient
from .path import _conn, _now

_log = logging.getLogger(__name__)

MIN_TEXT = 250               # characters: less than this is a stub, not something to learn from
MAX_TEXT = wsclient.MAX_CHARS
RETRY_DAYS = 14              # something that had nothing to read (no captions yet) is tried again after this
AHEAD_PER_DAY = 40


class Blocked(RuntimeError):
    """The source can't be read right now, but may be later."""


def stored(item_id: int) -> str | None:
    """The kept text; "" when it was tried lately and there was nothing to read; None when not tried."""
    conn = _conn()
    try:
        row = conn.execute("SELECT text FROM path_texts WHERE item_id = ? AND (text <> '' OR fetched_at >= datetime('now', ?))",
                           (item_id, f"-{RETRY_DAYS} days")).fetchone()
    finally:
        conn.close()
    return row["text"] if row else None


def store(item_id: int, text: str) -> str:
    text = (text or "").strip()[:MAX_TEXT]
    text = text if len(text) >= MIN_TEXT else ""
    conn = _conn()
    try:
        conn.execute("INSERT INTO path_texts(item_id, text, fetched_at) VALUES(?, ?, ?) ON CONFLICT(item_id) DO UPDATE SET "
                     "text = excluded.text, fetched_at = excluded.fetched_at", (item_id, text, _now()))
        conn.commit()
    finally:
        conn.close()
    return text


def get(item_id: int) -> str:
    """What the item says, reading it now if it never was. "" if there is nothing to read. Raises Blocked."""
    if (text := stored(item_id)) is not None:
        return text
    conn = _conn()
    try:
        item = dict(conn.execute("SELECT * FROM path_items WHERE id = ?", (item_id,)).fetchone())
    finally:
        conn.close()
    if item["kind"] == "video" and not wsclient.available():
        return ""                                      # not "nothing to read": this account can't read videos yet
    return store(item_id, _read(item))


def _coming_up(limit: int, mode: str = "mixed") -> list[int]:
    """Items not read yet that the learner will reach next: every course they follow, in order, then the top of the Path."""
    from .path_rank import ranked

    conn = _conn()
    try:
        ids = [r["id"] for r in conn.execute(
            "SELECT i.id FROM path_items i JOIN sources s ON s.id = i.source_id WHERE s.kind = 'course' AND s.active = 1 "
            "AND i.status <> 'skipped' ORDER BY s.id DESC, i.position")]
    finally:
        conn.close()
    ids += [it["id"] for it in ranked(limit=limit, mode=mode) if it["url"].startswith("http")]
    return [i for i in dict.fromkeys(ids) if stored(i) is None][:limit]


def read_ahead(limit: int = AHEAD_PER_DAY, mode: str = "mixed", spacing: float = 8.0) -> int:
    """Read what is coming up, a little at a time. Returns how many were read."""
    done = 0
    for item_id in _coming_up(limit, mode):
        if done:
            time.sleep(spacing)                        # a burst of requests gets this server refused
        try:
            get(item_id)
        except Blocked:
            break
        done += 1
    return done


def wanted(limit: int = AHEAD_PER_DAY) -> list[list[str]]:
    """`ws` arguments for videos not read here yet, for the learner's own computer to read: what a note is
    waiting for first, then what is coming up."""
    from . import settings

    conn = _conn()
    try:
        ids = [r["item_id"] for r in conn.execute("SELECT item_id FROM path_notes WHERE state = 'waiting' ORDER BY id")]
        ids = [i for i in ids if stored(i) is None] + _coming_up(limit, settings.get_all()["learning_mode"])
        urls = {r["id"]: r["url"] for r in conn.execute("SELECT id, url FROM path_items WHERE kind = 'video' AND id IN "
                                                       f"({','.join('?' * len(ids))})", ids)}
    finally:
        conn.close()
    return [["transcript", urls[i]] for i in dict.fromkeys(ids) if i in urls][:limit]


def take(reads: list[dict]) -> int:
    """Keep transcripts read on the learner's own computer. Returns how many."""
    kept = 0
    for r in reads:
        if r["args"][0] != "transcript":
            continue
        conn = _conn()
        try:
            row = conn.execute("SELECT id FROM path_items WHERE kind = 'video' AND url = ?", (r["args"][1],)).fetchone()
        finally:
            conn.close()
        kept += bool(row and store(row["id"], r["output"]))
    return kept


def passages(text: str, find: str, room: int = 12_000) -> str:
    """The parts of `text` that mention the words of `find`, best first in choosing, in order when shown."""
    words = [w for w in re.findall(r"[\w-]{3,}", find.lower())]
    parts = [p.strip() for p in re.split(r"\n(?=\[\d+:)|\n\s*\n", text) if p.strip()]
    parts = [p[i:i + 1500] for p in parts for i in range(0, len(p), 1500)]
    scored = sorted(((sum(w in p.lower() for w in words), -i) for i, p in enumerate(parts)), reverse=True)
    chosen, used = [], 0
    for score, i in scored:
        if not score or used + len(parts[-i]) > room:
            break
        chosen.append(-i)
        used += len(parts[-i])
    return "\n…\n".join(parts[i] for i in sorted(chosen))


# --- reading --------------------------------------------------------------------------------


def _page_text(content: bytes) -> tuple[str, str]:
    """(title, readable text) of a fetched page or PDF."""
    from .path_feeds import _plain

    if content[:5] == b"%PDF-":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(content))
        return "", "\n".join(p.extract_text() or "" for p in reader.pages)
    page = content.decode("utf-8", "replace")
    title = re.search(r"(?is)<title[^>]*>(.*?)</title>", page)
    body = re.sub(r"(?is)<!--.*?-->|<(script|style|noscript|nav|header|footer|aside|form|svg)\b.*?</\1>", " ", page)
    for tag in ("article", "main", "body"):
        if (m := re.search(rf"(?is)<{tag}\b[^>]*>(.*)</{tag}>", body)) and len(text := _plain(m[1])) >= MIN_TEXT:
            return _plain(title[1]) if title else "", text
    return _plain(title[1]) if title else "", _plain(body)


def _read_video(item: dict) -> str:
    try:
        text = wsclient.transcript(item["url"])
        problem = text if text.startswith("Error") else ""
    except Exception as exc:  # noqa: BLE001
        text, problem = "", str(exc)
    if any(w in problem.lower() for w in ("blocking", "too many", "timed out")):
        raise Blocked("YouTube is not giving out this video's words right now.")
    return "" if problem else text


def _read_page(url: str) -> tuple[str, str]:
    from . import path_feeds

    title = text = ""
    try:
        if (m := re.search(r"arxiv\.org/(?:abs|pdf|html)/([\w.\-/]+?)(?:\.pdf)?/?$", url)):
            url = f"https://arxiv.org/pdf/{m[1]}"    # the whole paper; its name is on the page about it
            title = _page_text(path_feeds.fetch(f"https://arxiv.org/abs/{m[1]}")[0])[0]
            title = re.sub(r"^\[[^\]]*\]\s*", "", title)
        name, text = _page_text(path_feeds.fetch(url)[0])
        title = title or name
    except Exception as exc:  # noqa: BLE001
        _log.info("could not read a page directly: %s", type(exc).__name__)
    if len(text) < MIN_TEXT and wsclient.available():   # built by scripts, or refuses plain readers
        try:
            text = wsclient.page(url)
            text = "" if text.startswith("Error") else text
        except Exception:  # noqa: BLE001
            text = ""
    return title, text


def _read(item: dict) -> str:
    """The item's own words, or "" when it can't be read. Fills in the title of a pasted link."""
    title = author = ""
    if item["kind"] == "video":
        if item["title"] == item["url"] or item["title"].startswith("http"):
            title, author = _video_title(item["url"])
            _name_item(item, title, author)
        return _read_video(item)
    text = item["body"] or ""
    if item["url"].startswith(("http://", "https://")) and (item["kind"] != "post" or len(text) < MIN_TEXT):
        title, page = _read_page(item["url"])
        if item["title"].startswith("http"):
            _name_item(item, title, "")
        text = max(text, page, key=len)
    return text


def _video_title(url: str) -> tuple[str, str]:
    from urllib.parse import quote

    from .path_feeds import fetch

    try:
        d = json.loads(fetch("https://www.youtube.com/oembed?format=json&url=" + quote(url, safe=""))[0])
        return str(d.get("title") or ""), str(d.get("author_name") or "")
    except Exception:  # noqa: BLE001 — a private or removed video keeps its link as its name
        return "", ""


def _name_item(item: dict, title: str, author: str) -> None:
    if not title:
        return
    conn = _conn()
    try:
        conn.execute("UPDATE path_items SET title = ?, author = CASE WHEN author = '' THEN ? ELSE author END WHERE id = ?",
                     (title[:300], author, item["id"]))
        conn.commit()
    finally:
        conn.close()
    item["title"] = title[:300]
