"""Feed cards: one idea per item, with a quick check that proves it was understood.

A card is made once per item, only when the item is near the top of the learner's Path, and
from the item's own content (a video's transcript), never from its title alone: a check
question written from a title would be invented. With no content to read, the card has no
check; it can still be watched and saved, but it cannot grow the Forest.

A right answer to the check is an ordinary recall attempt on the item's main pillar, so the
rating, the spaced review and the Forest grove all update the way they always do.
"""

from __future__ import annotations

import json
import re

from . import wsclient
from .path import _conn, set_item_status
from .session_extract import _parse, _text_of

MAX_TRANSCRIPT = 14_000      # characters of transcript the card model reads

_SYS = """You turn one video, paper or post into a single feed card for a learner, using ONLY its
content below (a video's transcript, a paper's abstract, a post's text).
Return JSON only:
{"hook": "one line, under 100 characters, that makes them want to watch",
 "idea": "the single most useful idea in it, in 2-3 plain sentences",
 "check": {"q": "one question that tests that idea (not trivia, not the speaker's name)",
           "options": ["four", "short", "answer", "options"], "answer": 0,
           "explain": "one or two sentences: why the right option is right"},
 "clip": {"start": 0, "end": 60}}
The three wrong options must be plausible: what someone who half-understood the video would
pick, never jokes or obviously absurd answers.
clip: for a video, the start and end, in seconds, of the 30-120 second stretch that best shows
the idea, read from the [m:ss] marks; null for a paper or post. If the transcript does not teach anything checkable, set "check"
to null. Never use facts that are not in the content."""


class RateLimited(RuntimeError):
    """The transcript source is refusing requests for now: stop this run, try later."""


SPACING = 8.0                # seconds between transcript requests, so YouTube doesn't block the server


def _seconds(mark) -> int | None:
    if isinstance(mark, (int, float)) and mark >= 0:
        return int(mark)
    m = re.fullmatch(r"(?:(\d+):)?(\d+):(\d{2})", str(mark or "").strip())
    if not m:
        return None
    h, mins, s = int(m.group(1) or 0), int(m.group(2)), int(m.group(3))
    return h * 3600 + mins * 60 + s


def _valid(card: dict) -> dict | None:
    """The card in its stored shape, or None if the model's answer is unusable."""
    if not isinstance(card, dict) or not str(card.get("hook") or "").strip():
        return None
    out = {"hook": str(card["hook"]).strip()[:160], "idea": str(card.get("idea") or "").strip()[:800],
           "check": None, "clip": None, "from": "transcript"}
    chk = card.get("check")
    if isinstance(chk, dict):
        opts = [str(o).strip() for o in chk.get("options") or [] if str(o).strip()]
        ans = chk.get("answer")
        if str(chk.get("q") or "").strip() and 2 <= len(opts) <= 5 and isinstance(ans, int) and 0 <= ans < len(opts):
            out["check"] = {"q": str(chk["q"]).strip()[:300], "options": [o[:160] for o in opts],
                            "answer": ans, "explain": str(chk.get("explain") or "").strip()[:500]}
    clip = card.get("clip")
    if isinstance(clip, dict):
        start, end = _seconds(clip.get("start")), _seconds(clip.get("end"))
        if start is not None and end is not None and end > start:
            out["clip"] = {"start": start, "end": end}
    return out


def _shuffle(card: dict, seed: int) -> dict:
    """Put the right answer in a seat that varies by item (models favour the first option)."""
    import random

    chk = card.get("check")
    if chk:
        order = list(range(len(chk["options"])))
        random.Random(seed).shuffle(order)
        chk["options"] = [chk["options"][i] for i in order]
        chk["answer"] = order.index(chk["answer"])
    return card


def make_card(item_id: int, model=None, fetch=None) -> dict:
    """Make and store the card for one item. Returns the card ({"from": "title"} if no content)."""
    conn = _conn()
    try:
        it = dict(conn.execute("SELECT * FROM path_items WHERE id = ?", (item_id,)).fetchone())
    finally:
        conn.close()
    text = it.get("body") or ""                         # a paper's abstract or a post's text
    if it["kind"] == "video" and it["url"]:
        try:
            text = (fetch or wsclient.transcript)(it["url"])
        except Exception as exc:  # noqa: BLE001
            # YouTube blocks bursts of transcript requests, and a video may simply have no captions
            # yet. Either way, make no card now and try again on a later run, rather than storing a
            # title-only card for good. A video that says it has no captions at all gets one.
            if "blocking" in str(exc).lower() or "too many" in str(exc).lower() or "timed out" in str(exc).lower():
                raise RateLimited(str(exc)[:200]) from exc
            text = ""
    card = None
    if len(text) > (400 if it["kind"] == "video" else 250):
        if model is None:
            from .fallback import build_fallback_chat_model
            model = build_fallback_chat_model(max_tokens=16_000)  # room to think, then answer in full
        from langchain_core.messages import HumanMessage, SystemMessage
        try:
            resp = model.invoke([SystemMessage(content=_SYS), HumanMessage(
                content=f"TITLE: {it['title']}\nBY: {it['author']}\nKIND: {it['kind']}\n\n"
                        f"{'TRANSCRIPT' if it['kind'] == 'video' else 'CONTENT'}:\n{text[:MAX_TRANSCRIPT]}")])
            card = _valid(_parse(_text_of(resp)) or {})
            if card:
                card = _shuffle(card, item_id)
        except Exception:  # noqa: BLE001 — leave it for the next run
            return {}
    if card is None:
        if text and len(text) > (400 if it["kind"] == "video" else 250):
            return {}                                   # the model failed: try again later
        card = {"hook": it["title"], "idea": "", "check": None, "clip": None, "from": "title"}
    conn = _conn()
    try:
        conn.execute("UPDATE path_items SET card = ? WHERE id = ?", (json.dumps(card), item_id))
        conn.commit()
    finally:
        conn.close()
    return card


def prepare(n: int = 10, mode: str = "mixed", model=None, fetch=None) -> int:
    """Make cards for the top `n` items of the Path that don't have one yet. Returns how many."""
    import time

    from .path_rank import ranked

    made = tried = 0
    videos_blocked = False
    for it in ranked(limit=n * 6, mode=mode):
        if made >= n:
            break
        if it.get("card") or (videos_blocked and it["kind"] == "video"):
            continue
        if tried and fetch is None and it["kind"] == "video":
            time.sleep(SPACING)
        tried += 1
        try:
            if make_card(it["id"], model=model, fetch=fetch):
                made += 1
        except RateLimited:
            videos_blocked = True       # YouTube is refusing transcripts: skip videos, keep making
                                        # cards for papers and posts, which carry their own text
    return made


def answer(item_id: int, choice: int, confidence: int = 2) -> dict:
    """The learner answered an item's quick check. A right answer is a recall attempt on the
    item's main pillar (so the Forest grows) and marks the item proved; a wrong one is recorded
    too, and the item stays on the Path. Returns {correct, answer, explain}."""
    from .tools import record_attempt

    conn = _conn()
    try:
        row = conn.execute("SELECT i.card, i.pillars, i.title, p.subject FROM path_items i "
                           "LEFT JOIN pillars p ON p.name = json_extract(i.pillars, '$[0]') WHERE i.id = ?",
                           (item_id,)).fetchone()
    finally:
        conn.close()
    if row is None:
        raise ValueError("no such item")
    card = json.loads(row["card"] or "{}")
    chk = card.get("check")
    if not chk:
        raise ValueError("this item has no check to answer")
    correct = int(choice) == chk["answer"]
    pillars = json.loads(row["pillars"] or "[]")
    if pillars:
        record_attempt(pillars[0], "recall", f"{row['title']}: {chk['q']}"[:200], confidence=confidence,
                       correct=correct, subject=row["subject"] or "coding", answer_type="choice",
                       item_grader="choice", item_content=json.dumps(chk, sort_keys=True))
    set_item_status(item_id, "proved" if correct else "seen")
    return {"correct": correct, "answer": chk["answer"], "explain": chk.get("explain", "")}
