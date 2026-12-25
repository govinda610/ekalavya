"""What the learner already watched or read: the note, its check against the source, its test, and what follows."""

import json
from types import SimpleNamespace

import pytest

from eklavya import learned, path, path_rank, path_texts, tools, verify
from eklavya.db import connect, init_db

TEXT = "[0:04] Attention lets every token look at every other token and weigh it. " * 12
ANSWER = {
    "right": ["Tokens look at each other."], "missed": ["The weights add up to one."],
    "misread": [{"said": "It sorts tokens", "actually": "It weighs them"}],
    "gap": {"name": "softmax weights", "belief": "not sure why they add up to one", "curriculum": "self-attention"},
    "helps": [2, 999],
    "questions": [
        {"kind": "choice", "q": "What does a token do?", "options": ["Weighs others", "Sorts", "Hashes", "Sleeps"],
         "answer": 0, "explain": "It weighs them.", "curriculum": "Self-attention"},
        {"kind": "choice", "q": "Why softmax?", "options": ["Adds to one", "Faster", "Random"], "answer": 0, "explain": "So."},
        {"kind": "open", "q": "Explain attention.", "reference": "Each token weighs the others.", "must": ["weighing", "all tokens"]}]}


class Model:
    def __init__(self, data):
        self.data, self.prompts = data, []

    def invoke(self, messages):
        self.prompts.append(messages[-1].content)
        return SimpleNamespace(content=self.data if isinstance(self.data, str) else json.dumps(self.data))


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("EKLAVYA_HOME", str(tmp_path))
    init_db()
    path.add_items(None, [{"kind": "video", "external_id": f"vid0000000{n}", "title": title, "url": f"https://www.youtube.com/watch?v=vid0000000{n}",
                           "series": series, "position": pos}
                          for n, title, series, pos in [(1, "Attention, visually", "Deep", 2), (2, "Vectors for beginners", None, None),
                                                        (3, "Multi-head attention", "Deep", 3), (4, "Cooking", None, None)]])
    conn = path._conn()
    conn.execute("INSERT INTO pillars(name, subject) VALUES('Transformers', 'coding')")
    conn.execute("INSERT INTO curriculum(pillar, concept) VALUES('Transformers', 'Self-attention')")
    conn.execute("UPDATE path_items SET classified_at = 'x', pillars = '[\"Transformers\"]' WHERE id < 4")
    conn.execute("UPDATE path_items SET classified_at = 'x', pillars = '[]' WHERE id = 4")
    conn.commit()
    conn.close()
    monkeypatch.setattr(path_texts.wsclient, "available", lambda: True)
    monkeypatch.setattr(path_texts.wsclient, "transcript", lambda url: TEXT)
    monkeypatch.setattr(learned, "start", lambda note_id: None)
    return tmp_path


def rows(sql):
    conn = connect()
    try:
        return [tuple(r) for r in conn.execute(sql)]
    finally:
        conn.close()


def status(item):
    return rows(f"SELECT status FROM path_items WHERE id = {item}")[0][0]


def judge(monkeypatch, verdict=1.0, ok=True):
    monkeypatch.setattr(verify, "rubric_judge", lambda p, a, ref, rubric, **k: {
        "ok": ok, "score": verdict, "criteria": [{"fraction": verdict} for _ in rubric]})


def finish(note, right=True):
    for i, q in enumerate(note["questions"]):
        value = (q["answer"] if right else (q["answer"] + 1) % len(q["options"])) if q["kind"] == "choice" else "my words"
        out = learned.answer(note["id"], i, value)
    return out


def test_just_watched_leaves_the_feed_and_costs_nothing(home):
    note = learned.save(1, "got")
    assert note["state"] == "saved" and status(1) == "seen"
    assert rows("SELECT COUNT(*) FROM attempts") == [(0,)] and rows("SELECT COUNT(*) FROM misconceptions") == [(0,)]
    assert 1 not in [i["id"] for i in path_rank.ranked()] and 3 in [i["id"] for i in path_rank.ranked()]   # the series moves on


def test_the_note_is_compared_with_the_source_and_the_gap_gets_a_review(home):
    model = Model(ANSWER)
    note = learned.work(learned.save(1, "partly", "It sorts tokens", "why softmax")["id"], model=model)
    assert note["state"] == "ready" and "weigh it" in model.prompts[0] and "why softmax" in model.prompts[0]
    assert note["feedback"]["misread"][0]["actually"] == "It weighs them"
    assert note["gap"] == {"label": "softmax weights (from “Attention, visually”)", "name": "softmax weights", "review": True}
    assert rows("SELECT ref FROM cards") == [("Self-attention",)]
    assert note["helps"] == [2]                                       # an id the model made up is dropped
    top = path_rank.ranked()
    assert top[0]["id"] == 2 and "helps with what was unclear in “Attention, visually”" in top[0]["why"]
    assert rows("SELECT COUNT(*) FROM attempts") == [(0,)]            # saying so never raises a level


def test_lost_brings_easier_items_first_and_holds_the_series_until_one_is_done(home):
    learned.work(learned.save(1, "lost")["id"], model=Model(ANSWER))
    ids = [i["id"] for i in path_rank.ranked()]
    assert ids[0] == 2 and 3 not in ids
    assert learned.public(learned.for_item(1))["holds_series"] is True
    path.set_item_status(3, "queued")                                 # one they saved themselves is never held back
    assert 3 in [i["id"] for i in path_rank.ranked()]
    path.set_item_status(3, "new")
    path.set_item_status(2, "seen")
    assert 3 in [i["id"] for i in path_rank.ranked()]


def test_passing_the_test_raises_the_level_proves_the_item_and_closes_the_gap(home, monkeypatch):
    judge(monkeypatch)
    note = learned.work(learned.save(1, "lost", unclear="softmax")["id"], model=Model(ANSWER))
    shown = learned.public(note)
    assert not any("answer" in q or "reference" in q or "explain" in q for q in shown["questions"])   # no peeking
    out = finish(note)
    assert out["note"]["result"]["passed"] and status(1) == "proved"
    assert rows("SELECT COUNT(*), SUM(correct) FROM attempts") == [(3, 3)]
    assert rows("SELECT rating > 1000 FROM ratings") == [(1,)]
    assert rows("SELECT resolved IS NOT NULL FROM misconceptions") == [(1,)]
    assert rows("SELECT curriculum_concept FROM attempts WHERE curriculum_concept IS NOT NULL") == [("Self-attention",)]
    with pytest.raises(ValueError, match="already answered"):
        learned.answer(note["id"], 0, 0)
    assert rows("SELECT COUNT(*) FROM attempts") == [(3,)]


def test_a_failed_test_keeps_the_item_open_and_brings_help_up(home, monkeypatch):
    judge(monkeypatch, 0.0)
    note = learned.work(learned.save(1, "got", "x", test=True)["id"], model=Model(ANSWER))
    out = finish(note, right=False)
    assert out["note"]["result"] == {**out["note"]["result"], "right": 0, "total": 3, "passed": False}
    assert status(1) == "seen" and path_rank.ranked()[0]["id"] == 2
    again = learned.save(1, "got", "x", test=True)
    model = Model(ANSWER)
    learned.work(again["id"], model=model)
    assert "Explain attention." in model.prompts[0].split("ALREADY ASKED")[1]


def test_when_marking_fails_nothing_is_recorded_and_it_can_be_tried_again(home, monkeypatch):
    note = learned.work(learned.save(1, test=True)["id"], model=Model(ANSWER))
    judge(monkeypatch, ok=False)
    with pytest.raises(ValueError, match="nothing was recorded"):
        learned.answer(note["id"], 2, "my words")
    assert rows("SELECT COUNT(*) FROM attempts") == [(0,)]
    judge(monkeypatch)
    assert learned.answer(note["id"], 2, "my words")["correct"]


def test_a_blocked_video_waits_without_being_judged_and_is_finished_later(home, monkeypatch):
    def blocked(url):
        raise RuntimeError("YouTube is blocking requests")
    monkeypatch.setattr(path_texts.wsclient, "transcript", blocked)
    model = Model(ANSWER)
    note = learned.work(learned.save(1, "partly", "It sorts", "softmax")["id"], model=model)
    assert note["state"] == "waiting" and note["feedback"] is None and note["questions"] == [] and note["gap"]
    assert learned.retry_waiting(model=model) == 0 and len(model.prompts) == 1    # no second call while still blocked
    assert path_texts.wanted()[0] == ["transcript", "https://www.youtube.com/watch?v=vid00000001"]
    assert path_texts.take([{"args": path_texts.wanted()[0], "output": TEXT}]) == 1 and learned.retry_waiting(model=model) == 1
    note = learned.for_item(1)
    assert note["state"] == "ready" and len(note["questions"]) == 3 and note["url"] not in str(path_texts.wanted())
    assert rows("SELECT COUNT(*) FROM misconceptions") == [(1,)] and rows("SELECT lapses FROM cards") == [(1,)]


def test_something_unreadable_is_kept_but_never_judged(home):
    note = learned.save(learned.add("Designing Data-Intensive Applications"), "partly", "logs are nice", "quorums")
    note = learned.work(note["id"], model=Model(ANSWER))
    assert note["state"] == "unread" and note["feedback"] is None and note["questions"] == []
    assert "could not read" in note["reason"] and note["gap"]


def test_a_bad_model_answer_is_asked_for_again_then_waits(home):
    model = Model({**ANSWER, "questions": ANSWER["questions"][:2]})   # too few, none in their own words
    note = learned.work(learned.save(1, "got", "x")["id"], model=model)
    assert note["state"] == "waiting" and len(model.prompts) == 2 and note["questions"] == []


def test_a_change_while_it_is_being_read_wins(home):
    note = learned.save(1, "lost", "", "everything")

    class Slow(Model):
        def invoke(self, messages):
            if not self.prompts:
                learned.save(1, "partly", "", "only softmax")
            return super().invoke(messages)
    model = Slow(ANSWER)
    after = learned.work(note["id"], model=model)
    assert len(model.prompts) == 2 and "only softmax" in model.prompts[1] and after["understood"] == "partly"
    assert rows("SELECT COUNT(*) FROM misconceptions") == [(1,)]


def test_editing_rewords_the_gap_and_deleting_closes_it(home):
    learned.work(learned.save(1, "partly", "", "softmax")["id"], model=Model(ANSWER))
    changed = {**ANSWER, "gap": {**ANSWER["gap"], "name": "query and key"}}
    note = learned.work(learned.save(1, "partly", "", "queries")["id"], model=Model(changed))
    assert rows("SELECT concept, resolved FROM misconceptions") == [("query and key (from “Attention, visually”)", None)]
    assert rows("SELECT lapses FROM cards") == [(1,)]                 # rewording is not another lapse
    learned.remove(note["id"])
    assert learned.notes() == [] and status(1) == "new"
    assert rows("SELECT resolved IS NOT NULL FROM misconceptions") == [(1,)]


def test_links_find_the_item_already_there(home):
    for link in ("https://youtu.be/vid00000001?t=4", "https://www.youtube.com/watch?list=PL1&v=vid00000001"):
        assert learned.add(link) == 1
    new = learned.add("https://example.com/post")
    assert learned.add("https://example.com/post/") == new == learned.add("https://example.com/post")
    with pytest.raises(ValueError):
        learned.add("https://nope")
    with pytest.raises(ValueError):
        learned.add("  ")


def test_a_pasted_page_gets_its_name_text_and_topics(home, monkeypatch):
    from eklavya import path_feeds

    page = f"<html><head><title>On attention</title></head><body><nav>Menu Login</nav><article><p>{TEXT}</p></article></body></html>"
    monkeypatch.setattr(path_feeds, "fetch", lambda url: (page.encode(), url))
    item = learned.add("https://example.com/post")

    class Both(Model):
        def invoke(self, messages):
            if "ITEMS:" in messages[-1].content and "CONTENT:" not in messages[-1].content:
                assert "On attention" in messages[-1].content
                return SimpleNamespace(content=json.dumps({"items": [{"id": item, "learning": True, "pillars": ["Transformers"]}]}))
            return super().invoke(messages)
    model = Both(ANSWER)
    note = learned.work(learned.save(item, "got", "tokens")["id"], model=model)
    assert note["title"] == "On attention" and note["pillars"] == ["Transformers"] and "Menu Login" not in model.prompts[0]
    assert status(item) == "seen"


def test_the_tutor_can_note_it_read_the_result_and_mark_the_test(home, monkeypatch):
    judge(monkeypatch)
    for mode in ("chat", "practice"):
        assert {tools.log_learned, tools.answer_learned} <= set(tools.tools_for(mode))
    assert "Which one?" in tools.log_learned("attention")
    assert "Nothing on their Path matches" in tools.log_learned("Some book")
    said = tools.log_learned("Attention, visually", "partly", "It sorts", "softmax")
    assert said.startswith("saved: ")
    learned.work(1, model=Model(ANSWER))
    report = tools.log_learned("Attention, visually")
    assert "question 3: Explain attention." in report and "Each token weighs the others" not in report
    q = learned.for_item(1)["questions"][0]
    assert tools.answer_learned("Attention, visually", 1, str(q["answer"] + 1), 3).startswith("right (100%)")
    assert "missing" not in tools.answer_learned("Attention, visually", 3, "they weigh each other")
    assert tools.answer_learned("Attention, visually", 9, "x").startswith("not marked")


def test_the_tutor_sees_it_and_the_learner_never_sees_the_briefing(home):
    from eklavya.chatstore import _strip_ctx
    from eklavya.report import with_session_context

    learned.work(learned.save(1, "partly", "It sorts\ntokens", "softmax")["id"], model=Model(ANSWER))
    sent = with_session_context("hello", first_turn=True)
    assert "took from it: It sorts tokens" in sent and "misread: It sorts tokens (actually: It weighs them)" in sent
    assert _strip_ctx(sent).strip() == "hello"


def test_the_web_api(home, monkeypatch):
    from starlette.testclient import TestClient

    from eklavya.webapp import create_app

    c = TestClient(create_app())
    assert c.get("/learned").status_code == 200
    assert c.get("/api/learned/item/1").json() == {"note": None}
    note = c.post("/api/learned", json={"item_id": 1, "understood": "partly", "unclear": "softmax"}).json()
    assert note["state"] == "pending"
    learned.work(note["id"], model=Model(ANSWER))
    note = c.get(f"/api/learned/{note['id']}").json()
    assert "answer" not in json.dumps(note["questions"])
    wrong = c.post(f"/api/learned/{note['id']}/answer", json={"question": 0, "answer": "0"})
    assert wrong.status_code == 400 and wrong.json()["detail"] == "Choose one of the options."
    done = c.post(f"/api/learned/{note['id']}/answer", json={"question": 0, "answer": 0}).json()
    assert done["note"]["questions"][0]["done"]["explain"] == "It weighs them."
    assert c.post("/api/learned", json={"item_id": 1, "understood": "sort of"}).status_code == 400
    assert c.post("/api/learned", json={"item_id": 12345}).status_code == 400
    assert c.delete(f"/api/learned/{note['id']}").json() == {"ok": True}
    assert c.get("/api/learned").json() == {"notes": []} and c.get(f"/api/learned/{note['id']}").status_code == 404


def test_a_series_without_numbers_is_never_held_back(home):
    conn = path._conn()
    conn.execute("UPDATE path_items SET position = NULL")
    conn.commit()
    conn.close()
    learned.work(learned.save(1, "lost")["id"], model=Model(ANSWER))
    assert 3 in [i["id"] for i in path_rank.ranked()] and not learned.public(learned.for_item(1))["holds_series"]


def test_an_arxiv_link_is_read_in_full_and_named_from_its_page(home, monkeypatch):
    from eklavya import path_feeds

    pages = {"https://arxiv.org/abs/2309.06180": "<title>[2309.06180] Paged attention</title>",
             "https://arxiv.org/pdf/2309.06180": f"<main>{TEXT}</main>"}
    monkeypatch.setattr(path_feeds, "fetch", lambda url: (pages[url].encode(), url))
    title, text = path_texts._read_page("https://arxiv.org/pdf/2309.06180.pdf")
    assert title == "Paged attention" and "weigh it" in text


def test_asking_again_about_something_unreadable_says_so_instead_of_reading_it_again(home):
    tools.log_learned("A book with no link", "partly", unclear="quorums", new=True)
    note = learned.work(1, model=Model(ANSWER))
    assert "could not read" in tools.log_learned("A book with no link") and learned.get(1)["rev"] == note["rev"]


COURSE = """YouTube Modern Transformers: 3 items
- https://www.youtube.com/watch?v=vid00000004 · Start here · 16:53
- https://www.youtube.com/watch?v=vid00000005 · Rotary positions · 13:39
- https://www.youtube.com/watch?v=vid00000006 · Experts · 31:46
"""


def test_a_course_is_kept_in_order_read_ahead_and_offered_part_by_part(home, monkeypatch):
    from eklavya import path_collect

    src = path.follow("course", "https://www.youtube.com/playlist?list=PLdUcsPPD8lGzctkU")
    assert src["ref"] == "PLdUcsPPD8lGzctkU"
    with pytest.raises(ValueError, match="playlist"):
        path.follow("course", "https://example.com/course")
    asked = []
    path_collect.refresh_sources(run=lambda *a: asked.append(a) or COURSE)
    assert asked[0][1].endswith("list=PLdUcsPPD8lGzctkU") and path.list_sources()[0]["label"] == "Modern Transformers"
    assert rows("SELECT id, position FROM path_items WHERE series = 'Modern Transformers' ORDER BY position") == [(4, 1), (5, 2), (6, 3)]
    conn = path._conn()
    conn.execute("UPDATE path_items SET classified_at = 'x', pillars = '[\"Transformers\"]' WHERE id > 3")
    conn.commit()
    conn.close()
    top = path_rank.ranked()
    assert "next in Modern Transformers" in next(i for i in top if i["id"] == 4)["why"] and 5 not in [i["id"] for i in top]
    read = []
    monkeypatch.setattr(path_texts.wsclient, "transcript", lambda url: read.append(url[-1]) or TEXT)
    assert path_texts.read_ahead(limit=3, spacing=0) == 3 and read == ["4", "5", "6"]     # the course, in order, first
    assert "Modern Transformers, part 2: Rotary positions" in tools.read_source("Modern Transformers")


def test_the_tutor_reads_what_was_really_said_and_reads_it_only_once(home, monkeypatch):
    long = "\n".join(f"[{m}:00] " + ("Softmax makes the weights add up to one. " if m == 40 else "Filler about vectors. ") * 12 for m in range(60))
    calls = []
    monkeypatch.setattr(path_texts.wsclient, "transcript", lambda url: calls.append(url) or long)
    found = tools.read_source("Attention, visually", find="softmax weights")
    assert "[40:00] Softmax" in found and "[3:00]" not in found
    page = tools.read_source("Attention, visually")
    assert "more with start=12000" in page and "[59:00]" in tools.read_source("Attention, visually", start=12000)
    assert len(calls) == 1 and "never mentions" in tools.read_source("Attention, visually", find="quaternions")

    def blocked(url):
        raise RuntimeError("Too many requests")
    monkeypatch.setattr(path_texts.wsclient, "transcript", blocked)
    assert "Do not guess" in tools.read_source("Vectors for beginners")


def test_everything_a_page_or_video_says_is_asked_for_not_its_first_page(home, monkeypatch):
    from eklavya import wsclient

    monkeypatch.undo()
    asked = []
    monkeypatch.setattr(wsclient, "run", lambda *a: asked.append(a) or TEXT)
    wsclient.transcript("https://youtu.be/x")
    wsclient.page("https://example.com")
    assert [a[:2] for a in asked] == [("call", "transcript"), ("call", "fetch_page")]
    assert all(json.loads(a[2])["max_chars"] == wsclient.MAX_CHARS for a in asked)
