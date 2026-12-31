"""The Papers feed: cards from the live sources, why each one is there, and what happens when a source is down."""

import json

import pytest

from eklavya import doubts, paper_feed, papers, path_feeds, path_rank
from eklavya.db import init_db
from eklavya.paper_html import from_jats, from_text

LIVE = {"papers": [
    {"canonical_id": "2612.00001v2", "source_name": "arXiv", "title": "Faster <i>Agents</i>", "authors": ["A", "B", "C", "D", "E"],
     "publication_date": "2026-12-30T10:00:00Z", "feed_description": "Agents plan faster.", "abstract": "We extend LoRA to agents.",
     "card_preview_blob_id": "abc", "topics": ["agents", "Computer Science"]},
    {"canonical_id": "10.64898/2026.12.29.1v1", "source_name": "medRxiv", "title": "Sleep", "abstract": "x", "topics": ["Medicine"]},
    {"canonical_id": "socarxiv:abcdev1", "source_name": "SocArXiv", "title": "Schools", "abstract": "x", "topics": []},
    {"canonical_id": "2612.own-uploadv1", "source_name": "alphaXiv", "title": "Cannot be opened", "topics": []},
    {"canonical_id": "2612.00009v1", "source_name": "arXiv", "title": "Taken back", "withdrawn": True, "topics": []}]}
JOURNAL = {"resultList": {"result": [
    {"pmcid": "PMC42", "title": "A trial of O&lt;sub&gt;2&lt;/sub&gt;.", "authorString": "Rao A, Sen B.", "firstPublicationDate": "2026-12-01",
     "abstractText": "<h4>Background</h4>Air matters.", "journalInfo": {"journal": {"title": "eLife : a journal"}}},
    {"title": "No free copy"}]}}
FOUND = {"universalId": "2601.00002", "versionLabel": "v1", "sourceName": "arXiv", "title": "Rank explained", "abstract": "Ranks.",
         "firstPublicationDate": 1767225600000, "citationBibtex": "@misc{x,\n author={Asha Rao and Bo Sen},\n}"}


@pytest.fixture(autouse=True)
def web(tmp_path, monkeypatch):
    monkeypatch.setenv("EKLAVYA_HOME", str(tmp_path))
    init_db()
    paper_feed._kept.clear()
    asked = []

    def fetch(url):
        asked.append(url)
        if "/search/v2/" in url:
            return json.dumps([{"paperId": "2601.00002"}]).encode(), url
        if "europepmc" in url:
            return json.dumps(JOURNAL).encode(), url
        return json.dumps(LIVE if "/feed?" in url else FOUND).encode(), url

    monkeypatch.setattr(path_feeds, "fetch", fetch)
    yield asked
    paper_feed._kept.clear()


def test_a_card_shows_the_paper_before_it_is_opened():
    agents, sleep, schools = paper_feed.feed("ai")["cards"]
    assert agents["title"] == "Faster Agents" and agents["by"] == "A, B, C and 2 more" and agents["date"] == "2026-12-30"
    assert agents["url"] == "https://arxiv.org/abs/2612.00001" and agents["figure"].endswith("/card-previews/abc.webp")
    assert agents["line"] == "Agents plan faster." and agents["abstract"].startswith("We extend")
    assert sleep["url"] == "https://www.medrxiv.org/content/10.64898/2026.12.29.1v1" and sleep["page"].endswith("/10.64898/2026.12.29.1v1.png")
    assert schools["url"] == "https://osf.io/preprints/socarxiv/abcde_v1"
    assert paper_feed.pdf(schools["url"]).endswith("/socarxiv:abcdev1.pdf") and not paper_feed.pdf(agents["url"])


def test_every_subject_answers_and_journals_come_with_it():
    for tab in paper_feed.SUBJECTS:
        assert paper_feed.feed(tab)["cards"], tab
    trial = next(c for c in paper_feed.feed("medicine")["cards"] if c["source"] == "eLife")
    assert trial["title"] == "A trial of O2" and trial["abstract"] == "Background: Air matters." and trial["url"].endswith("/PMC42/")


def test_each_card_says_why_it_is_there(monkeypatch):
    doubts.record("LoRA rank", "What rank?")
    assert not paper_feed.feed()["topics"]
    monkeypatch.setattr(path_rank, "_pillar_horizons", lambda conn: {"AI Agents": "now", "Pottery": "now", "SQL": "later"})
    you = paper_feed.feed()
    why = {c["title"]: c["why"] for c in you["cards"]}
    assert you["topics"] and why["Rank explained"] == ["You asked about LoRA rank"] and why["Faster Agents"] == ["AI Agents is on your Now list"]
    assert not why["Sleep"]                                        # nothing is claimed when there is no reason
    papers.add("https://arxiv.org/abs/2106.09685")
    assert "Works with LoRA, which you saved" in next(c for c in paper_feed.feed()["cards"] if c["title"] == "Faster Agents")["why"]


def test_saving_and_not_for_me():
    card = paper_feed.feed("ai")["cards"][0]
    papers.add(card["url"], title=card["title"], by=card["by"])
    assert papers.lists()["mine"]["want"][0]["title"] == "Faster Agents"
    assert paper_feed.feed("ai")["cards"][0]["shelf"] == "want" and card["url"] not in [c["url"] for c in paper_feed.feed()["cards"]]
    paper_feed.hide(card["url"])
    assert card["url"] not in [c["url"] for c in paper_feed.feed("ai")["cards"]]
    paper_feed.hide(card["url"], False)
    assert card["url"] in [c["url"] for c in paper_feed.feed("ai")["cards"]]


def test_search_and_the_older_papers():
    found = paper_feed.feed("search", words="rank")
    assert [c["title"] for c in found["cards"]] == ["Rank explained", "A trial of O2"] and found["cards"][0]["by"] == "Asha Rao, Bo Sen"
    with pytest.raises(ValueError):
        paper_feed.feed("search")
    with pytest.raises(ValueError):
        paper_feed.feed("nonsense")
    old = paper_feed.feed("classics")
    assert len(old["cards"]) == sum(len(g["papers"]) for g in papers._curated()) and all(c["verdict"] and c["line"] for c in old["cards"])


def test_answers_are_kept_and_a_source_that_is_down_leaves_the_rest(web, monkeypatch):
    paper_feed.feed("medicine")
    asked = len(web)
    paper_feed.feed("medicine")
    assert len(web) == asked

    def down(url):
        raise RuntimeError("down")

    monkeypatch.setattr(path_feeds, "fetch", down)
    monkeypatch.setattr(paper_feed, "KEEP_SECONDS", 0)
    assert paper_feed.feed("medicine")["cards"]                    # the last copy
    paper_feed._kept.clear()
    assert not paper_feed.feed("medicine")["cards"] and paper_feed.feed()["cards"]      # the older papers are always there


def test_a_robot_check_is_never_kept_as_the_paper(monkeypatch):
    p = papers.add("https://example.org/paper")
    monkeypatch.setattr(path_feeds, "fetch", lambda url: (b"<html><body><p>Enable cookies to continue.</p></body></html>", url))
    with pytest.raises(ValueError):
        papers.open_paper(p["id"])
    assert papers._row(p["id"])["html"] is None


def test_a_journal_article_keeps_its_sections_and_nothing_that_runs():
    xml = ("<article><abstract><title>Abstract</title><sec><title>Background</title><p>Why.</p></sec></abstract><body><sec><title>Methods</title><p>We <italic>ran</italic> it."
           "<svg version='1'><metadata>junk</metadata></svg></p><sec><title>People</title><fig><label>Fig. 1</label><caption><title>The plan</title></caption></fig>"
           "<mml:math><mml:mi>x</mml:mi></mml:math><script>bad()</script></sec></sec></body></article>")
    out = from_jats(xml)
    assert "<h2>Abstract</h2>" in out and "<h3>Background</h3>" in out and "<h2>Methods</h2>" in out and "<h3>People</h3>" in out
    assert "<em>ran</em>" in out and "<mi>x</mi>" in out and "<figcaption><p>The plan</p></figcaption>" in out
    assert "junk" not in out and "bad()" not in out


def test_pdf_text_loses_stamps_and_line_numbers():
    text = "Methods\nWe ran it in 2024.\nThe copyright holder for this preprint is the author\nIt worked."
    assert from_text(text) == "<h2>Methods</h2><p>We ran it in 2024.</p><p>It worked.</p>"
    numbered = "\n".join(f"word number of the line {i}" for i in range(1, 80))
    assert "79" not in from_text(numbered)
