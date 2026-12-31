"""The Papers feed: live papers with a picture, a preview, and why each one matters to this learner.

Papers come from alphaXiv (which carries arXiv, bioRxiv, medRxiv and SocArXiv) and from Europe PMC (journal
articles anyone can read). Both are open and need no key. What they return is public and the same for
everyone, so it is kept in memory for a while. "For you" puts them in the Path's order (`path_rank`), next to
the papers the learner's own folders, lists and followed sources already brought into their Path. No model is
called here: what a new paper teaches comes from its subjects.
"""

from __future__ import annotations

import html
import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import quote, urlencode

from . import papers, path_feeds, path_rank
from .path import _now

_log = logging.getLogger(__name__)

KEEP_SECONDS = 2 * 3600
COLLECTED, NEW = 12, 6    # papers a page of "For you" takes from their Path, and from what is new this month
_API = "https://api.alphaxiv.org"
_IMAGES = "https://thumbnails.assets.alphaxiv.org"

# tab -> (its name, alphaXiv subjects, Europe PMC search)
SUBJECTS = {
    "ai": ("AI and computing", ["Computer Science"], ""),
    "maths": ("Maths and statistics", ["Mathematics", "Statistics"], ""),
    "economics": ("Economics and finance", ["Economics", "Quantitative Finance", "economics"], ""),
    "physics": ("Physics", ["Physics"], ""),
    "biology": ("Biology", ["Biology", "Quantitative Biology"], 'JOURNAL:"eLife" OR JOURNAL:"PLoS biology" OR JOURNAL:"Nature"'),
    "medicine": ("Medicine", ["Medicine"], 'JOURNAL:"Nature medicine" OR JOURNAL:"PLoS medicine" OR JOURNAL:"BMJ (Clinical research ed.)"'),
    "chemistry": ("Chemistry", ["physics.chem-ph", "cond-mat.mtrl-sci"],
                  'JOURNAL:"Journal of the American Chemical Society" OR JOURNAL:"Chemical science"'),
    "psychology": ("Psychology", ["psychology"], 'JOURNAL:"Frontiers in psychology" OR JOURNAL:"Nature human behaviour"'),
    "society": ("Society, law and education", ["law", "education", "sociology", "public policy"], ""),
}

READY = 1100    # the Forest rating from which a whole field's new research is worth offering
# words in a Forest topic's name -> the alphaXiv subjects that teach it. The first match counts. A name like
# "math.PR" is a whole field: its new papers are for people who know the field, so they wait for READY.
_TOPICS = [
    (r"retriev|\brag\b|vector|search", ["cs.IR", "embedding-methods"]),
    (r"agent|orchestrat", ["agents", "agentic-frameworks", "tool-use"]),
    (r"mlops|llmops|deploy|serving", ["ml-systems", "model-serving-infrastructure"]),
    (r"llm|language model|deep learning|transformer", ["transformers", "attention-mechanisms", "inference-optimization", "fine-tuning"]),
    (r"genai|generative", ["fine-tuning", "text-generation", "ml-systems"]),
    (r"vision|multimodal|image", ["cs.CV", "multi-modal-learning"]),
    (r"speech|indic|audio", ["speech-recognition", "speech-synthesis", "machine-translation"]),
    (r"\bnlp\b|natural language|representation", ["cs.CL", "embedding-methods"]),
    (r"graph", ["graph-neural-networks"]),
    (r"time.?series|forecast", ["time-series-analysis"]),
    (r"econometric|causal", ["econ.EM", "causal-inference"]),
    (r"finance|quant\b|trading", ["Quantitative Finance"]),
    (r"probab", ["math.PR"]),
    (r"optimi[sz]ation|calculus", ["math.OC"]),
    (r"statistic|experiment", ["stat.ME", "math.ST"]),
    (r"machine learning|ml theory|\bml\b", ["stat.ML"]),
    (r"data structures|algorithm", ["cs.DS"]),
    (r"system design|distributed|cloud|backend", ["cs.DC"]),
    (r"database|\bsql\b|data engineering", ["cs.DB"]),
    (r"software|python|coding", ["cs.SE"]),
    (r"research|frontier", ["reasoning", "reinforcement-learning"]),
]

_kept: dict[str, tuple[float, object]] = {}
_lock = threading.Lock()


def _get(url: str):
    """The JSON at a public address, kept for two hours. When the site is down, the last copy it gave."""
    with _lock:
        found = _kept.get(url)
    if found and time.monotonic() - found[0] < KEEP_SECONDS:
        return found[1]
    try:
        data = json.loads(path_feeds.fetch(url)[0])
    except Exception as exc:  # noqa: BLE001 — one source down must not empty the feed
        _log.warning("paper source failed: %s", type(exc).__name__)
        return found[1] if found else None
    with _lock:
        if len(_kept) > 300:
            _kept.pop(next(iter(_kept)))
        _kept[url] = (time.monotonic(), data)
    return data


# --- one address, one picture and one PDF per paper --------------------------------------------


def _paper_id(url: str) -> str:
    """alphaXiv's name for the paper at this address, with its version. "" when it is not a preprint."""
    if m := re.match(r"https://arxiv\.org/abs/(.+)$", url):
        return m[1] + "v1"
    if m := re.search(r"(?:biorxiv|medrxiv)\.org/content/(10\.\d+/[\w.\-]+v\d+)", url):
        return m[1]
    if m := re.search(r"osf\.io/preprints/socarxiv/(\w+)_v(\d+)", url):
        return f"socarxiv:{m[1]}v{m[2]}"
    m = re.search(r"alphaxiv\.org/abs/([\w.\-/:]+v\d+)$", url)
    return m[1] if m else ""


def _address(paper_id: str, source: str) -> str:
    """Where a paper lives on its own site, from alphaXiv's name for it."""
    if source == "arXiv":
        return papers._abs_url(f"https://arxiv.org/abs/{paper_id}")
    if source in ("bioRxiv", "medRxiv"):
        return f"https://www.{source.lower()}.org/content/{paper_id}"
    if m := re.fullmatch(r"socarxiv:(\w+)v(\d+)", paper_id):
        return f"https://osf.io/preprints/socarxiv/{m[1]}_v{m[2]}"
    return f"https://www.alphaxiv.org/abs/{paper_id}"


def first_page(url: str) -> str:
    """A picture of the paper's first page, or ""."""
    found = _paper_id(url)
    return f"{_IMAGES}/{quote(found, safe='/:')}.png" if found else ""


def pdf(url: str) -> str:
    """The PDF of a preprint whose own site does not let the app read it, or ""."""
    found = "" if url.startswith("https://arxiv.org/") else _paper_id(url)
    return f"https://pdfs.assets.alphaxiv.org/{quote(found, safe='/:')}.pdf" if found else ""


# --- the sources ----------------------------------------------------------------------------------


def _plain(text) -> str:
    return " ".join(re.sub(r"</?[a-zA-Z][^>]*>", "", html.unescape(re.sub(r"</?(?:p|h\d|title)[^>]*>", " ", str(text or "")))).split())


def _card(url: str, title, by: list, date, source: str, line="", abstract="", figure: str = "", topics=()) -> dict:
    names = [_plain(n) for n in by if n]
    return {"url": url, "title": _plain(title), "date": str(date or "")[:10], "source": source, "line": _plain(line),
            "by": ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else ""),
            "abstract": _plain(abstract), "figure": figure, "page": first_page(url), "topics": list(topics)}


def _alphaxiv(topics: list[str], page: int = 0) -> list[dict]:
    """The papers people are reading this month on these subjects."""
    data = _get(f"{_API}/papers/v3/feed?" + urlencode({"pageNum": page, "pageSize": 30, "sort": "Hot",
                                                       "interval": "30 Days", "topics": json.dumps(topics)}))
    out = []
    for p in (data or {}).get("papers") or []:
        if p.get("withdrawn") or p.get("source_name") == "alphaXiv" or not p.get("canonical_id"):   # its own uploads cannot be opened here
            continue
        blob = p.get("card_preview_blob_id")
        out.append(_card(_address(p["canonical_id"], p.get("source_name") or ""), p.get("title"), p.get("authors") or [],
                         p.get("publication_date"), p.get("source_name") or "",
                         p.get("feed_description") or (p.get("paper_summary") or {}).get("feedDescription"),
                         p.get("abstract"), f"{_IMAGES}/card-previews/{blob}.webp" if blob else "", p.get("topics") or ()))
    return out


def _journals(query: str, page: int = 0, size: int = 8, sort: str = "P_PDATE_D desc") -> list[dict]:
    """Journal articles free to read in full, from Europe PMC."""
    data = _get("https://www.ebi.ac.uk/europepmc/webservices/rest/search?" + urlencode({
        "query": f"({query}) AND OPEN_ACCESS:Y AND HAS_FT:Y AND HAS_ABSTRACT:Y AND SRC:MED", "format": "json",
        "resultType": "core", "pageSize": size * (page + 1), **({"sort": sort} if sort else {})}))
    found = ((data or {}).get("resultList") or {}).get("result") or []
    return [_card(f"https://pmc.ncbi.nlm.nih.gov/articles/{r['pmcid']}/", str(r.get("title") or "").rstrip("."),
                  str(r.get("authorString") or "").rstrip(".").split(", "), r.get("firstPublicationDate"),
                  ((r.get("journalInfo") or {}).get("journal") or {}).get("title", "Europe PMC").split(" : ")[0], "",
                  re.sub(r"</h\d>", ": ", r.get("abstractText") or ""))
            for r in found[size * page:] if r.get("pmcid")]


def _paper(paper_id: str) -> dict | None:
    """One paper with its abstract, by alphaXiv's name for it (an arXiv number will do)."""
    p = _get(f"{_API}/papers/v3/{quote(paper_id, safe='')}")
    if not p or not p.get("title") or p.get("sourceName") == "alphaXiv":
        return None
    by = re.search(r"author=\{(.+?)\}", p.get("citationBibtex") or "", re.S)
    when = p.get("firstPublicationDate") or p.get("publicationDate")
    date = datetime.fromtimestamp(int(when) / 1000, timezone.utc).strftime("%Y-%m-%d") if when else ""
    return _card(_address(f"{p['universalId']}{p.get('versionLabel') or 'v1'}", p.get("sourceName") or ""), p["title"],
                 re.split(r"\s+and\s+", by[1]) if by else [], date, p.get("sourceName") or "", "", p.get("abstract"))


def _hits(words: str) -> list[dict] | None:
    return _get(f"{_API}/search/v2/paper/fast?" + urlencode({"q": words, "includePrivate": "false"}))


def _search(words: str, most: int = 10) -> list[dict]:
    """Papers on alphaXiv that match these words, with their abstracts."""
    ids = [h["paperId"] for h in _hits(words) or [] if h.get("paperId")][:most]
    with ThreadPoolExecutor(5) as pool:
        return [card for card in pool.map(_paper, ids) if card]


# --- what matters to this learner -------------------------------------------------------------------


def _learning() -> list[tuple[str, str, list[str]]]:
    """(topic, "Now" or "Next", alphaXiv subjects) for each Forest topic they are on, Now first."""
    conn = path_rank._conn()
    try:
        horizons = path_rank._pillar_horizons(conn)
        rating = {x["name"]: x["rating"] or 0 for x in conn.execute(
            "SELECT p.name, AVG(r.rating) AS rating FROM pillars p JOIN ratings r ON r.pillar_id = p.id GROUP BY p.id")}
    finally:
        conn.close()
    out = []
    for horizon in ("now", "next"):
        for name in (n for n, h in horizons.items() if h == horizon):
            topics = next((t for words, t in _TOPICS if re.search(words, name, re.I)), [])
            if rating.get(name, 0) < READY:
                topics = [t for t in topics if not re.fullmatch(r"[a-z]+\.[A-Z]{2}", t)]
            if topics:
                out.append((name, horizon.title(), topics))
    return out


def _reasons(card: dict, learning, reading: list[tuple[str, str]]) -> list[str]:
    """Why this paper, in a few words each: a paper on their lists that it names, or a topic they are on."""
    text = f"{card['title']} {card['abstract']}"
    why = [f"Works with {name}, {where}" for name, where in reading if re.search(rf"\b{re.escape(name)}\b", text)][:1]
    topics = set(card["topics"])
    why += [f"{name} is on your {horizon} list" for name, horizon, wanted in learning if topics & set(wanted)][:2]
    return why


def _reading(mine: dict) -> list[tuple[str, str]]:
    """The short names of papers on their lists ("LoRA" from "LoRA: Low-Rank Adaptation")."""
    said = {"now": "which you are reading", "want": "which you saved", "done": "which you have read"}
    return [(short, said[s]) for s in said for p in mine[s] if ":" in p["title"]
            and len(short := p["title"].split(":")[0].strip()) >= 4 and len(short.split()) <= 2]


def _classics(lists: dict) -> list[dict]:
    return [{**_card(p["url"], p["title"], [p["by"]], p["year"], "", p["why"], p.get("abstract")), "verdict": p["verdict"],
             "group": g["group"], "ilya": bool(p["ilya"]), "lab": p["lab"], "why": []} for g in lists["list"] for p in g["papers"]]


def _plain_title(title: str) -> str:
    return re.sub(r"\W+", "", title).lower()


def _find(item: dict) -> str | None:
    """The web address of a paper known only as a file on the learner's computer: "" when it has none, None when
    the search did not answer. Its arXiv number is printed on its first page or in its name; otherwise its exact
    title is looked up. Books have neither."""
    number = r"(\d{4}\.\d{4,5})"
    if m := re.search(rf"arXiv:\s*{number}v\d", item["body"] or "") or re.match(rf"{number}\b", item["title"]):
        return f"https://arxiv.org/abs/{m[1]}"
    if len(item["title"].split()) < 3:
        return ""
    hits = _hits(item["title"])
    if hits is None:
        return None
    same = next((h for h in hits if _plain_title(h.get("title") or "") == _plain_title(item["title"])), None)
    return f"https://arxiv.org/abs/{same['paperId']}" if same and re.fullmatch(number, same.get("paperId") or "") else ""


def _addresses(items: list[dict]) -> list[str]:
    """Where each Path paper can be read. A file's address is looked up once and remembered."""
    conn = _own_conn()
    try:
        known = {r["item_id"]: r["url"] for r in conn.execute("SELECT item_id, url FROM paper_links")}
        new = [it for it in items if it["url"].startswith("file:") and it["id"] not in known]
        with ThreadPoolExecutor(5) as pool:
            for it, url in zip(new, pool.map(_find, new)):
                known[it["id"]] = url or ""
                if url is not None:
                    conn.execute("INSERT OR REPLACE INTO paper_links(item_id, url) VALUES(?, ?)", (it["id"], url))
        conn.commit()
    finally:
        conn.close()
    return [known[it["id"]] if it["url"].startswith("file:")
            else papers._abs_url(it["url"].replace("https://huggingface.co/papers/", "https://arxiv.org/abs/")) for it in items]


def _collected(page: int, skip: set[str]) -> list[dict]:
    """Papers already in their Path (their folders, lists and followed sources), in the Path's order."""
    ranked = path_rank.ranked(limit=300, mode="need", kind="paper")
    picked, seen, wanted = [], set(skip), (page + 1) * COLLECTED
    for start in range(0, len(ranked), COLLECTED):
        some = ranked[start:start + COLLECTED]
        for item, url in zip(some, _addresses(some)):
            if url.startswith("http") and url not in seen:
                seen.add(url)
                picked.append((item, url))
        if len(picked) >= wanted:
            break
    picked = picked[page * COLLECTED:wanted]
    with ThreadPoolExecutor(5) as pool:
        full = list(pool.map(lambda x: _paper(x[1].rsplit("/", 1)[1]) if x[1].startswith("https://arxiv.org/abs/") else None, picked))
    return [{**(card or _card(url, it["title"], [it["author"]], it["published"], "", "", it["body"])), "url": url, "why": it["why"]}
            for (it, url), card in zip(picked, full)]


def _new(page: int, learning) -> list[dict]:
    """What people are reading this month on their topics, in the same order the Path would give it."""
    with ThreadPoolExecutor(8) as pool:
        lists = list(pool.map(lambda t: _alphaxiv(t, page), [t for _, _, t in learning[:8]] or [["Computer Science"]]))
    cards = _in_turn(lists, 300)
    if not learning:
        return cards
    # below 0, so no id is that of a Path item; equal scores keep the order people read them in
    rows = [{"id": i - len(cards), "status": "new", "series": None, "position": None, "minutes": None, "author": c["by"], "published": c["date"],
             "projects": "[]", "pillars": json.dumps([name for name, _, wanted in learning if set(c["topics"]) & set(wanted)])}
            for i, c in enumerate(cards)]
    return [{**cards[r["id"]], "why": r["why"]} for r in path_rank.ranked(limit=NEW, mode="need", rows=rows)]


def _for_you(page: int, learning, lists: dict, skip: set[str]) -> list[list[dict]]:
    """One list per reason to read: each question about a paper, what they collected, what is new, the classics."""
    from . import doubts

    # only what they asked while reading a paper: a question like "what is a heap?" needs practice, not papers
    asked = [] if page else list(dict.fromkeys(d["topic"] for d in doubts.open_doubts() if d["origin"] == "paper"))[:3]
    groups = [[{**c, "why": [f"You asked about {topic}"]} for c in _search(topic, 3)] for topic in asked]
    classics = [c for c in _classics(lists) if c["verdict"] == "read"]
    return groups + [_collected(page, skip), _new(page, learning), classics[page * 2:page * 2 + 2]]


def _in_turn(groups: list[list[dict]], most: int) -> list[dict]:
    """The first of each list, then the second of each, and so on, each paper once."""
    out, seen = [], set()
    for i in range(max(map(len, groups), default=0)):
        for card in (g[i] for g in groups if i < len(g)):
            if card["url"] not in seen:
                seen.add(card["url"])
                out.append(card)
    return out[:most]


def feed(tab: str = "you", page: int = 0, words: str = "") -> dict:
    """One page of the feed. `tab` is "you", "classics", "search" (with `words`), or one of SUBJECTS."""
    lists, learning = papers.lists(), _learning()
    page = max(0, min(page, 20))
    shelf_of = {p["url"].rstrip("/"): p for s in papers.SHELVES for p in lists["mine"][s]}
    gone, reading = _hidden(), _reading(lists["mine"])
    if tab == "classics":
        groups, most = ([_classics(lists)] if page == 0 else []), 200
    elif tab == "search":
        words = " ".join(words.split())[:200]
        if not words:
            raise ValueError("Type what the paper is about.")
        with ThreadPoolExecutor(2) as pool:
            ours = pool.submit(_search, words)
            theirs = pool.submit(_journals, re.sub(r"[^\w\s\-]", " ", words), 0, 5, "")
            groups, most = ([ours.result(), theirs.result()] if page == 0 else []), 20
    elif tab in SUBJECTS:
        _, topics, journals = SUBJECTS[tab]
        with ThreadPoolExecutor(2) as pool:
            ours = pool.submit(_alphaxiv, topics, page)
            groups, most = [_journals(journals, page) if journals else [], ours.result()], 40
    elif tab == "you":
        groups, most = _for_you(page, learning, lists, gone | set(shelf_of)), 40
    else:
        raise ValueError("There is no such list of papers.")
    cards = []
    for card in _in_turn(groups, most):
        mine = shelf_of.get(card["url"].rstrip("/"))
        if tab == "you" and mine or card["url"] in gone and tab not in ("classics", "search"):
            continue
        card = {**card, "shelf": mine["shelf"] if mine else "", "id": mine["id"] if mine else 0,
                "why": card.get("why") or _reasons(card, learning, [r for r in reading if not card["title"].startswith(r[0])])}
        card.pop("topics")
        cards.append(card)
    return {"cards": cards, "more": tab not in ("classics", "search") and any(groups[:-1] if tab == "you" else groups),
            "topics": bool(learning)}


def subjects() -> list[dict]:
    return [{"id": key, "name": name} for key, (name, _, _) in SUBJECTS.items()]


# --- what this page remembers ---------------------------------------------------------------------


def _own_conn():
    conn = papers._conn()
    conn.execute("CREATE TABLE IF NOT EXISTS paper_hidden (url TEXT PRIMARY KEY, created_at TEXT NOT NULL)")
    conn.execute("CREATE TABLE IF NOT EXISTS paper_links (item_id INTEGER PRIMARY KEY, url TEXT NOT NULL)")
    return conn


def _hidden() -> set[str]:
    conn = _own_conn()
    try:
        return {r["url"] for r in conn.execute("SELECT url FROM paper_hidden")}
    finally:
        conn.close()


def hide(url: str, hidden: bool = True) -> None:
    """Keep a paper out of the feed, or let it back in."""
    conn = _own_conn()
    try:
        if hidden:
            conn.execute("INSERT OR IGNORE INTO paper_hidden(url, created_at) VALUES(?, ?)", (url[:500], _now()))
        else:
            conn.execute("DELETE FROM paper_hidden WHERE url = ?", (url[:500],))
        conn.commit()
    finally:
        conn.close()
