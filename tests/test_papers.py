"""Papers: the lists, the safe page, the guide, questions on highlighted text, and doubts that reach the tutor."""

import json

import pytest

from eklavya import doubts, exercises, learned, papers, path_feeds, path_texts
from eklavya.db import init_db
from eklavya.paper_html import clean

PAGE = ("<html><head><title>[1234.5678] Tiny Nets</title></head><body><nav>menu</nav><article class='ltx_document'>"
        "<h1 class='ltx_title_document'>Tiny Nets</h1><h2><span>1 </span>The method</h2>"
        "<p onclick='steal()'>We use a <em>rank bottleneck</em> of size <math display='inline'><semantics><mi>r</mi>"
        "<annotation>r</annotation></semantics></math>. " + "Small models learn well. " * 120 + "</p>"
        "<script>alert(1)</script><img src='x1.png' onerror='bad()'><a href='javascript:bad()'>x</a><a href='#S2'>later</a></article></body></html>")
GUIDE = {"minute": "It makes nets small.", "know_first": ["matrices"], "sections": [{"name": "The method", "why": "the idea"}],
         "terms": [{"term": "rank bottleneck", "means": "a thin middle"}, {"term": "never written", "means": "not in the paper"}]}


class Model:
    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def invoke(self, messages):
        self.seen.append(messages)
        return self.replies.pop(0)


@pytest.fixture(autouse=True)
def web(tmp_path, monkeypatch):
    monkeypatch.setenv("EKLAVYA_HOME", str(tmp_path))
    init_db()
    monkeypatch.setattr(path_feeds, "fetch", lambda url: (PAGE.encode(), url))


def test_a_page_keeps_its_words_and_maths_and_nothing_that_runs():
    out = clean(PAGE, "https://arxiv.org/html/1234.5678")
    assert "rank bottleneck" in out and "<mi>r</mi>" in out and "menu" not in out
    for bad in ("script", "onclick", "onerror", "javascript", "annotation", "steal"):
        assert bad not in out
    assert 'src="https://arxiv.org/html/x1.png"' in out and 'href="#pp-S2"' in out


def test_text_cannot_become_markup():
    assert clean("<p>&lt;img src=x onerror=bad()&gt;</p>", "https://a.b/") == "<p>&lt;img src=x onerror=bad()&gt;</p>"
    assert "<b" not in clean("<p title='\"><b>'>x</p><textarea><b>y</b></textarea>", "https://a.b/")


def test_every_paper_on_the_list_is_complete_and_its_lab_exists():
    found = [p for g in papers._curated() for p in g["papers"]]
    assert len({p["url"] for p in found}) == len(found)
    labs = {p.name for p in exercises.LABS_DIR.iterdir()}
    for p in found:
        assert p["verdict"] in ("read", "idea", "skip") and p["why"] and p["url"].startswith("https://")
        assert not p["lab"] or p["lab"] in labs


def test_a_paper_moves_through_the_lists():
    p = papers.add("https://arxiv.org/pdf/1706.03762v7")
    assert p["url"] == "https://arxiv.org/abs/1706.03762" and p["title"] == "Attention Is All You Need"
    assert papers.add("https://arxiv.org/abs/1706.03762", "now")["id"] == p["id"]
    assert [r["id"] for r in papers.lists()["mine"]["want"]] == [p["id"]]
    papers.open_paper(p["id"])
    mine = papers.lists()["mine"]
    assert not mine["want"] and [r["id"] for r in mine["now"]] == [p["id"]]
    papers.move(p["id"], "done")
    assert papers.lists()["mine"]["done"] and "reading now" not in papers.block()
    papers.move(p["id"], "")
    assert not any(papers.lists()["mine"].values())
    with pytest.raises(ValueError):
        papers.move(p["id"], "elsewhere")


def test_the_guide_is_written_once_and_names_only_words_in_the_paper():
    p = papers.add("https://arxiv.org/abs/1234.5678")
    assert papers.open_paper(p["id"])["title"] == "Tiny Nets"
    model = Model(json.dumps(GUIDE))
    found = papers.guide(p["id"], model)
    assert [t["term"] for t in found["terms"]] == ["rank bottleneck"]
    assert papers.guide(p["id"], Model()) == found and papers.open_paper(p["id"])["guide"] == found
    assert "Small models learn well" in path_texts.get(p["id"])       # what the tutor reads


def test_a_question_is_kept_with_its_answer_and_becomes_a_doubt():
    p = papers.add("https://arxiv.org/abs/1234.5678")
    papers.open_paper(p["id"])
    m = papers.ask(p["id"], "rank bottleneck", "Is rank the number of rows?", model=Model("No, it is...\nTOPIC: matrix rank"))
    assert m["asked"] == [{"q": "Is rank the number of rows?", "a": "No, it is..."}]
    follow = Model("Usually 8.")
    m = papers.ask(p["id"], "", "What size?", mark_id=m["id"], model=follow)
    assert len(m["asked"]) == 2 and [x.content for x in follow.seen[0]][2:] == ["No, it is...", "What size?"]
    assert papers.marks(p["id"]) == [m]
    assert doubts.by_topic()[-1]["topic"] in ("matrix rank", "Tiny Nets")
    assert "Is rank the number of rows?" in doubts.block()
    papers.unmark(p["id"], m["id"])
    assert papers.marks(p["id"]) == []


def test_a_note_that_passes_its_test_finishes_the_paper():
    p = papers.add("https://arxiv.org/abs/1234.5678", "now")
    from eklavya.path import set_item_status
    set_item_status(p["id"], "proved")
    assert [r["id"] for r in papers.lists()["mine"]["done"]] == [p["id"]]
    assert learned.for_item(p["id"]) is None


def test_asking_again_counts_and_clearing_closes():
    first = doubts.record("Softmax", "Why divide by the root of d?")
    assert doubts.record("softmax", "why divide by the root of d?") == first
    assert doubts.by_topic() == [{"topic": "Softmax", "asked": 2, "questions": [{"id": first, "question": "Why divide by the root of d?"}]}]
    doubts.clear(first)
    assert not doubts.open_doubts() and doubts.block() == ""
    doubts.record("softmax", "Why divide by the root of d?")
    assert doubts.open_doubts()
