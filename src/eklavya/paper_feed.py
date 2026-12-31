"""The Papers feed: live papers with a picture, a preview, and why each one matters to this learner.

Papers come from alphaXiv (which carries arXiv, bioRxiv, medRxiv and SocArXiv) and from Europe PMC (journal
articles anyone can read). Both are open and need no key. What they return is public and the same for
everyone, so it is kept in memory for a while. No model is called: the reasons come from the learner's own
Now and Next topics, open questions and reading lists.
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

from . import papers, path_feeds
from .path import _now

_log = logging.getLogger(__name__)

KEEP_SECONDS = 2 * 3600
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

# words in a Forest topic's name -> the alphaXiv subjects that teach it. The first match counts.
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
    (r"optimi[sz]ation|calculus", ["math.OC", "optimization-methods"]),
    (r"statistic|experiment", ["stat.ME", "math.ST"]),
    (r"machine learning|ml theory|\bml\b", ["stat.ML", "optimization-methods"]),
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


def _search(words: str, most: int = 10) -> list[dict]:
    """Papers on alphaXiv that match these words, with their abstracts."""
    hits = _get(f"{_API}/search/v2/paper/fast?" + urlencode({"q": words, "includePrivate": "false"})) or []
    ids = [h["paperId"] for h in hits if h.get("paperId")][:most]
    out = []
    with ThreadPoolExecutor(5) as pool:
        for p in pool.map(lambda i: _get(f"{_API}/papers/v3/{quote(i, safe='')}"), ids):
            if not p or not p.get("title") or p.get("sourceName") == "alphaXiv":
                continue
            by = re.search(r"author=\{(.+?)\}", p.get("citationBibtex") or "", re.S)
            when = p.get("firstPublicationDate") or p.get("publicationDate")
            date = datetime.fromtimestamp(int(when) / 1000, timezone.utc).strftime("%Y-%m-%d") if when else ""
            out.append(_card(_address(f"{p['universalId']}{p.get('versionLabel') or 'v1'}", p.get("sourceName") or ""), p["title"],
                             re.split(r"\s+and\s+", by[1]) if by else [], date, p.get("sourceName") or "", "", p.get("abstract")))
    return out


# --- what matters to this learner -------------------------------------------------------------------


def _learning() -> list[tuple[str, str, list[str]]]:
    """(topic, "Now" or "Next", alphaXiv subjects) for each Forest topic they are on, Now first."""
    from .path_rank import _conn, _pillar_horizons

    conn = _conn()
    try:
        horizons = _pillar_horizons(conn)
    finally:
        conn.close()
    out = []
    for horizon in ("now", "next"):
        for name in (n for n, h in horizons.items() if h == horizon):
            if topics := next((t for words, t in _TOPICS if re.search(words, name, re.I)), None):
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


def _for_you(page: int, learning, lists: dict) -> list[list[dict]]:
    """One list per reason to read: each question they asked, each topic they are on, the classics."""
    from . import doubts

    asked = [] if page else [t["topic"] for t in doubts.by_topic(3)]
    with ThreadPoolExecutor(8) as pool:
        found = [pool.submit(_search, topic, 3) for topic in asked]
        live = [pool.submit(_alphaxiv, topics, page) for _, _, topics in learning[:6]] or [pool.submit(_alphaxiv, ["Computer Science"], page)]
        groups = []
        for topic, job in zip(asked, found):
            groups.append([{**c, "why": [f"You asked about {topic}"]} for c in job.result()])
        groups += [job.result() for job in live]
    classics = [c for c in _classics(lists) if c["verdict"] == "read"]
    return groups + [classics[page * 2:page * 2 + 2]]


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
        groups, most = _for_you(page, learning, lists), 30
    else:
        raise ValueError("There is no such list of papers.")
    shelf_of = {p["url"].rstrip("/"): p for s in papers.SHELVES for p in lists["mine"][s]}
    gone, reading = _hidden(), _reading(lists["mine"])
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


# --- "Not for me" ---------------------------------------------------------------------------------


def _hidden_conn():
    conn = papers._conn()
    conn.execute("CREATE TABLE IF NOT EXISTS paper_hidden (url TEXT PRIMARY KEY, created_at TEXT NOT NULL)")
    return conn


def _hidden() -> set[str]:
    conn = _hidden_conn()
    try:
        return {r["url"] for r in conn.execute("SELECT url FROM paper_hidden")}
    finally:
        conn.close()


def hide(url: str, hidden: bool = True) -> None:
    """Keep a paper out of the feed, or let it back in."""
    conn = _hidden_conn()
    try:
        if hidden:
            conn.execute("INSERT OR IGNORE INTO paper_hidden(url, created_at) VALUES(?, ?)", (url[:500], _now()))
        else:
            conn.execute("DELETE FROM paper_hidden WHERE url = ?", (url[:500],))
        conn.commit()
    finally:
        conn.close()
