"""The Path data layer: sources, items and projects, per learner, plus its web API.

Offline, on a throwaway data root.
"""

import tempfile
from pathlib import Path

import pytest
from starlette.testclient import TestClient


@pytest.fixture
def home(monkeypatch):
    from eklavya import config
    from eklavya.db import init_db

    root = Path(tempfile.mkdtemp(prefix="eklavya-path-"))
    token = config._current_home.set(root / "home")
    config.ensure_home()
    init_db()
    yield root
    config._current_home.reset(token)


def test_sources_are_unique_and_keep_their_flag(home):
    from eklavya import path

    a = path.add_source("youtube_channel", "@3blue1brown", "3Blue1Brown", flagged=True)
    b = path.add_source("youtube_channel", "@3blue1brown")          # re-adding never unflags or renames
    assert a["id"] == b["id"] and b["flagged"] == 1 and b["label"] == "3Blue1Brown"
    path.add_source("reddit", "r/LocalLLaMA")
    assert [s["ref"] for s in path.list_sources()] == ["@3blue1brown", "r/LocalLLaMA"]   # flagged first
    with pytest.raises(ValueError):
        path.add_source("myspace", "x")
    with pytest.raises(ValueError):
        path.add_source("reddit", "  ")


def test_a_refresh_never_resets_progress(home):
    from eklavya import path

    src = path.add_source("youtube_playlist", "PL123", "Coding")
    vids = [{"kind": "video", "external_id": "abc", "title": "Let's build GPT", "minutes": 116},
            {"kind": "video", "external_id": "def", "title": "Attention, visually"}]
    assert path.add_items(src["id"], vids) == 2
    path.set_item_status(1, "proved")
    assert path.add_items(src["id"], vids + [{"kind": "video", "external_id": "ghi", "title": "New"}]) == 1
    counts = path.item_counts()
    assert counts["total"] == 3 and counts["by_status"] == {"proved": 1, "new": 2} and counts["unclassified"] == 3
    assert path.list_sources()[0]["items"] == 3
    with pytest.raises(ValueError):
        path.add_items(src["id"], [{"kind": "video", "external_id": "", "title": "x"}])


def test_projects_merge_scan_activity_without_losing_the_learners_reasons(home):
    from eklavya import path

    path.save_projects([{"name": "full_control", "rank": 1, "horizon": "now", "why": "my main bet"},
                        {"name": "ai_shayar", "rank": 3, "horizon": "now"},
                        {"name": "kindle_mods", "horizon": "paused"}])
    path.save_projects([{"name": "full_control", "sessions_30d": 6, "last_active": "2026-12-21"}])  # a scan
    projects = path.list_projects()
    assert [p["name"] for p in projects] == ["full_control", "ai_shayar", "kindle_mods"]
    fc = projects[0]
    assert fc["why"] == "my main bet" and fc["sessions_30d"] == 6 and fc["rank"] == 1
    with pytest.raises(ValueError):
        path.save_projects([{"name": "x", "horizon": "someday"}])


def test_learning_mode_setting(home):
    from eklavya import settings

    assert settings.get_all()["learning_mode"] == "mixed"
    assert settings.update(learning_mode="need")["learning_mode"] == "need"
    assert settings.update(learning_mode="binge")["learning_mode"] == "need"     # invalid values ignored


def test_path_api(monkeypatch):
    from eklavya import auth, config
    from eklavya.webapp import create_app

    root = Path(tempfile.mkdtemp(prefix="eklavya-pathapi-"))
    monkeypatch.setenv("EKLAVYA_DATA_ROOT", str(root))
    monkeypatch.setenv("EKLAVYA_SECRET_KEY", "test-secret-please-ignore-0123456789abcdef")
    monkeypatch.setenv("EKLAVYA_INSECURE_COOKIES", "1")
    monkeypatch.setattr(config, "DEPLOYED", True)
    auth._fails.clear()
    client = TestClient(create_app())
    assert client.get("/api/path").status_code in (401, 303, 307)              # signed out: nothing
    client.post("/signup", data={"email": "p@example.com", "password": "passwordlong1"}, follow_redirects=False)
    auth.approve_user("p@example.com")
    client.post("/login", data={"email": "p@example.com", "password": "passwordlong1"})

    assert client.post("/api/path/sources", json={"kind": "x", "ref": "@karpathy", "flagged": True}).status_code == 200
    assert client.post("/api/path/sources", json={"kind": "nope", "ref": "a"}).status_code == 400
    assert client.post("/api/path/projects", json={"projects": [{"name": "Helldive", "horizon": "now"}]}).status_code == 200
    d = client.get("/api/path").json()
    assert d["mode"] == "mixed" and d["sources"][0]["ref"] == "@karpathy"
    assert d["projects"][0]["name"] == "Helldive" and d["items"]["total"] == 0
    auth._fails.clear()


def test_ytdlp_import_dedupes_across_playlists_and_flags_channels(home):
    from eklavya import path

    coding = {"id": "PLcode", "title": "Coding", "entries": [
        {"id": "v1", "title": "Let's build GPT", "channel": "Andrej Karpathy", "duration": 6960},
        {"id": "v2", "title": "[Private video]"},
        {"id": "v3", "title": "But what is a GPT?", "channel": "3Blue1Brown", "duration": 1620}]}
    later = {"id": "WL", "title": "Watch later", "entries": [
        {"id": "v1", "title": "Let's build GPT", "channel": "Andrej Karpathy"},
        {"id": "v4", "title": "Some vlog", "channel": "Someone"}]}
    flag = {"3Blue1Brown", "Andrej Karpathy", "Welch Labs"}
    assert path.import_ytdlp_playlist(coding, flagged_authors=flag)[1] == 2      # private video skipped
    assert path.import_ytdlp_playlist(later, flagged_authors=flag)[1] == 1       # v1 already there
    assert path.import_ytdlp_playlist(coding, flagged_authors=flag)[1] == 0      # idempotent
    flagged = [s["ref"] for s in path.list_sources() if s["flagged"]]
    assert flagged == ["3Blue1Brown", "Andrej Karpathy"]                       # Welch Labs not in these lists
    assert path.item_counts()["total"] == 3
    with pytest.raises(ValueError):
        path.import_ytdlp_playlist({"entries": []})


def test_project_scan_import_applies_the_learners_order(home):
    from eklavya import path

    scan = {"web-search-mcp": {"d30": 426, "d90": 430, "last": "2026-12-21", "path": "/x/web-search-mcp"},
            "full_control": {"d30": 6, "d90": 64, "last": "2026-12-21"},
            "ai_shayar": {"d30": 1, "d90": 1},
            "old_thing": {"d30": 0, "d90": 1},
            "(general)": {"d30": 57, "d90": 80}}
    path.import_project_scan(scan, ranked=["full_control", "ai_shayar", "claudepi"])
    got = {p["name"]: p for p in path.list_projects()}
    assert set(got) == {"full_control", "ai_shayar", "claudepi", "web-search-mcp"}   # quiet + general left out
    assert got["full_control"]["rank"] == 1 and got["full_control"]["horizon"] == "now"
    assert got["claudepi"]["rank"] == 3 and got["web-search-mcp"]["rank"] is None
    assert got["web-search-mcp"]["horizon"] == "later"          # the scan found it; the learner didn't rank it
    assert [p["name"] for p in path.list_projects()][:3] == ["full_control", "ai_shayar", "claudepi"]


class _FakeModel:
    """Answers like the classifier model would; counts calls; never touches the network."""

    def __init__(self, answer):
        self.answer, self.calls = answer, 0

    def invoke(self, messages):
        import json
        import re

        from types import SimpleNamespace
        self.calls += 1
        ids = [int(m) for m in re.findall(r"^(\d+)\. ", messages[-1].content, re.M)]
        return SimpleNamespace(content=json.dumps({"items": [self.answer(i) for i in ids]}))


def _pillars(*names):
    from eklavya.db import connect

    conn = connect()
    for i, n in enumerate(names):
        conn.execute("INSERT INTO pillars(name, seq) VALUES(?, ?)", (n, i))
    conn.commit()
    conn.close()


def test_classifier_reads_each_item_once_and_keeps_only_known_names(home):
    from eklavya import path, path_classify

    _pillars("Transformers", "Linear Algebra")
    path.save_projects([{"name": "ai_shayar", "rank": 1, "horizon": "now"}])
    src = path.add_source("youtube_playlist", "PL1")
    path.add_items(src["id"], [{"kind": "video", "external_id": f"v{i}", "title": f"Video {i}"} for i in range(30)])
    assert path_classify.calls_needed() == 2       # 30 items, 20 per call

    def answer(i):
        return {"id": i, "learning": i % 10 != 0, "pillars": ["Transformers", "Made Up Pillar"],
                "projects": ["ai_shayar", "not_a_project"], "series": "Zero to Hero" if i % 2 else "zero  to hero",
                "position": i}
    model = _FakeModel(answer)
    out = path_classify.classify_pending(max_calls=1, model=model)
    assert out["calls"] == 1 and out["classified"] == 20 and out["pending"] == 10
    out = path_classify.classify_pending(model=model)
    assert out["calls"] == 1 and out["pending"] == 0 and model.calls == 2
    assert path_classify.classify_pending(model=model)["calls"] == 0          # nothing re-read

    from eklavya.db import connect
    conn = connect()
    row = conn.execute("SELECT pillars, projects, series, status FROM path_items WHERE external_id='v1'").fetchone()
    skipped = conn.execute("SELECT COUNT(*) FROM path_items WHERE status='skipped'").fetchone()[0]
    conn.close()
    assert row["pillars"] == '["Transformers"]' and row["projects"] == '["ai_shayar"]'
    assert row["series"] == "Zero to Hero" and row["status"] == "new" and skipped == 3   # v0, v10, v20
    conn = connect()
    spellings = conn.execute("SELECT COUNT(DISTINCT series) FROM path_items").fetchone()[0]
    conn.close()
    assert spellings == 1                                                     # one spelling per series


def test_classifier_stops_cleanly_on_a_bad_answer(home):
    from types import SimpleNamespace

    from eklavya import path, path_classify

    _pillars("Transformers")
    src = path.add_source("youtube_playlist", "PL1")
    path.add_items(src["id"], [{"kind": "video", "external_id": "a", "title": "A"}])

    class Broken:
        def invoke(self, messages):
            return SimpleNamespace(content="sorry, I can't")
    out = path_classify.classify_pending(model=Broken())
    assert out["classified"] == 0 and out["pending"] == 1 and "not JSON" in out["stopped"]


def test_classifier_waits_for_a_skill_map(home):
    from eklavya import path_classify

    assert "onboarding" in path_classify.classify_pending(model=object())["stopped"]


def _classified(source_id, rows):
    """Add items already classified: rows of (external_id, title, pillars, projects, extra)."""
    import json

    from eklavya import path
    from eklavya.db import connect

    path.add_items(source_id, [{"kind": "video", "external_id": e, "title": t, **x} for e, t, _, _, x in rows])
    conn = connect()
    for e, _, pil, proj, x in rows:
        conn.execute("UPDATE path_items SET pillars = ?, projects = ?, classified_at = '2026-12-22 00:00:00' "
                     "WHERE external_id = ?", (json.dumps(pil), json.dumps(proj), e))
    conn.commit()
    conn.close()


def test_ranking_puts_your_projects_and_weak_spots_first_and_says_why(home):
    from eklavya import path, path_rank
    from eklavya.db import connect

    _pillars("Transformers", "Web Dev")
    conn = connect()
    conn.execute("INSERT INTO ratings(pillar_id, axis, rating) SELECT id, 'recall', 1400 FROM pillars WHERE name='Web Dev'")
    conn.commit()
    conn.close()
    path.save_projects([{"name": "full_control", "rank": 1, "horizon": "now"},
                        {"name": "kindle_mods", "horizon": "later"}])
    src = path.add_source("youtube_playlist", "PL1")
    path.add_source("youtube_channel", "Andrej Karpathy", "Andrej Karpathy", flagged=True)
    _classified(src["id"], [
        ("a", "CSS tricks", ["Web Dev"], [], {}),
        ("b", "Looped transformers", ["Transformers"], ["full_control"], {}),
        ("c", "Kindle hacking", ["Web Dev"], ["kindle_mods"], {}),
        ("d", "Let's build GPT", ["Transformers"], [], {"author": "Andrej Karpathy"}),
        ("e", "Unrelated but learning", [], [], {}),
    ])
    top = path_rank.ranked(mode="need")
    titles = [t["title"] for t in top]
    assert titles[0] == "Looped transformers" and "for full_control" in top[0]["why"]
    assert titles.index("Let's build GPT") < titles.index("CSS tricks")        # weak spot + flagged beat strong pillar
    assert any(w.startswith("from Andrej") for w in top[titles.index("Let's build GPT")]["why"])
    assert "Unrelated but learning" not in titles                               # serves nothing of yours


def test_ranking_follows_now_priorities_and_rotates_topics(home):
    from eklavya import path, path_rank, priorities

    _pillars("Transformers", "Python Basics", "Web Dev")
    path.save_projects([{"name": "full_control", "rank": 1, "horizon": "now"}])
    priorities.save_priorities([{"pillar": "Python Basics", "horizon": "now"},
                                {"pillar": "Transformers", "horizon": "now"}])
    src = path.add_source("youtube_playlist", "PL1")
    _classified(src["id"], [(f"t{i}", f"Transformer talk {i}", ["Transformers"], ["full_control"], {})
                            for i in range(6)]
                + [("p1", "Python closures", ["Python Basics"], [], {}),
                   ("w1", "CSS tricks", ["Web Dev"], [], {})])
    top = path_rank.ranked(limit=4, mode="need")
    titles = [t["title"] for t in top]
    assert "Python closures" in titles                       # a Now topic is not crowded out by a project
    assert "Python Basics is on your Now list" in top[titles.index("Python closures")]["why"]
    assert titles.index("Python closures") < len(titles) and "CSS tricks" not in titles[:2]


def test_course_mode_follows_a_started_series(home):
    from eklavya import path, path_rank

    _pillars("Transformers")
    src = path.add_source("youtube_playlist", "PL1")
    _classified(src["id"], [(f"z{i}", f"Zero to Hero {i}", ["Transformers"], [],
                             {"series": "Zero to Hero", "position": i}) for i in (1, 2, 3)]
                + [("x", "Other transformer talk", ["Transformers"], [], {})])
    from eklavya.db import connect
    conn = connect()
    item = conn.execute("SELECT id FROM path_items WHERE external_id = 'z1'").fetchone()["id"]
    conn.close()
    path.set_item_status(item, "proved")
    top = path_rank.ranked(mode="course")
    assert top[0]["title"] == "Zero to Hero 2" and "next in Zero to Hero" in top[0]["why"]
    assert "Zero to Hero 1" not in [t["title"] for t in top]                   # proved: done


_TRANSCRIPT = "[0:00] Attention lets every token look at every other token. " * 20


def _card_model(card):
    import json
    from types import SimpleNamespace

    class M:
        calls = 0

        def invoke(self, messages):
            M.calls += 1
            assert "TRANSCRIPT" in messages[-1].content or "CONTENT" in messages[-1].content  # never the title alone
            return SimpleNamespace(content=json.dumps(card))
    return M()


def test_cards_come_from_the_transcript_and_a_right_answer_grows_the_forest(home):
    from eklavya import path, path_cards
    from eklavya.db import connect

    _pillars("Transformers")
    src = path.add_source("youtube_playlist", "PL1")
    _classified(src["id"], [("a", "Attention, visually", ["Transformers"], [], {"url": "https://youtu.be/a"})])
    good = {"hook": "Why attention works", "idea": "Every token looks at every other.",
            "check": {"q": "What does attention let a token do?", "options": ["Look at others", "Sleep", "Sort", "Hash"],
                      "answer": 0, "explain": "It weighs every other token."},
            "clip": {"start": "1:05", "end": "2:10"}}
    model = _card_model(good)
    assert path_cards.prepare(n=5, model=model, fetch=lambda url: _TRANSCRIPT) == 1
    assert path_cards.prepare(n=5, model=model, fetch=lambda url: _TRANSCRIPT) == 0   # made once
    item = path_rank_top()
    chk = item["card"]["check"]
    assert item["card"]["clip"] == {"start": 65, "end": 130} and chk["options"][chk["answer"]] == "Look at others"

    out = path_cards.answer(item["id"], chk["answer"], confidence=3)
    assert out["correct"] is True and "weighs" in out["explain"]
    conn = connect()
    status = conn.execute("SELECT status FROM path_items WHERE id = ?", (item["id"],)).fetchone()[0]
    att = conn.execute("SELECT pillar, axis, correct, answer_type FROM attempts").fetchone()
    rating = conn.execute("SELECT rating FROM ratings").fetchone()[0]
    conn.close()
    assert status == "proved" and tuple(att) == ("Transformers", "recall", 1, "choice") and rating > 1000


def path_rank_top():
    import json

    from eklavya.path import _conn
    conn = _conn()
    row = dict(conn.execute("SELECT * FROM path_items ORDER BY id LIMIT 1").fetchone())
    conn.close()
    row["card"] = json.loads(row["card"] or "{}")
    return row


def test_no_content_means_no_check_and_bad_cards_are_rejected(home):
    from eklavya import path, path_cards

    _pillars("Transformers")
    src = path.add_source("youtube_playlist", "PL1")
    _classified(src["id"], [("a", "Mystery video", ["Transformers"], [], {"url": "https://youtu.be/a"})])
    item_id = path_rank_top()["id"]

    def no_transcript(url):
        raise RuntimeError("no captions")
    card = path_cards.make_card(item_id, model=object(), fetch=no_transcript)
    assert card["from"] == "title" and card["check"] is None
    with pytest.raises(ValueError):
        path_cards.answer(item_id, 0)                                       # nothing to prove against
    bad = {"hook": "x", "check": {"q": "?", "options": ["only one"], "answer": 3}}
    assert path_cards._valid(bad)["check"] is None                          # unusable check dropped


def test_one_project_or_channel_does_not_fill_the_feed(home):
    from eklavya import path, path_rank

    _pillars("Transformers")
    path.save_projects([{"name": "full_control", "rank": 1, "horizon": "now"},
                        {"name": "ai_shayar", "rank": 3, "horizon": "now"}])
    src = path.add_source("youtube_playlist", "PL1")
    _classified(src["id"], [(f"f{i}", f"FC {i}", ["Transformers"], ["full_control"], {"author": "Zachary Huang"})
                            for i in range(6)] + [("s1", "Shayar 1", ["Transformers"], ["ai_shayar"], {"author": "Other"})])
    top = [t["title"] for t in path_rank.ranked(limit=4, mode="need")]
    assert top[0].startswith("FC") and "Shayar 1" in top[:3]                  # the second project gets a turn


def test_the_right_answer_moves_around(home):
    from eklavya import path_cards

    seats = {path_cards._shuffle({"check": {"options": ["right", "b", "c", "d"], "answer": 0}}, seed)["check"]["answer"]
             for seed in range(12)}
    assert len(seats) > 1
    card = path_cards._shuffle({"check": {"options": ["right", "b", "c", "d"], "answer": 0}}, 7)["check"]
    assert card["options"][card["answer"]] == "right"


def test_a_blocked_transcript_source_leaves_items_for_later(home):
    from eklavya import path, path_cards

    _pillars("Transformers")
    src = path.add_source("youtube_playlist", "PL1")
    _classified(src["id"], [(c, f"Video {c}", ["Transformers"], [], {"url": f"https://youtu.be/{c}"}) for c in "abc"])
    calls = []

    def blocked(url):
        calls.append(url)
        raise RuntimeError("YouTube is blocking requests from your IP")
    assert path_cards.prepare(n=3, model=object(), fetch=blocked) == 0
    assert len(calls) == 1                                                # stopped at the first refusal
    assert all(not path_rank_top()["card"] for _ in range(1))             # nothing stored: retried later


# --- the daily refresh (real `ws` output shapes, no network) -------------------------------

_YT_OUT = """YouTube Coding: 3 items (the first 3; ask for a larger num_results for more)
- https://www.youtube.com/watch?v=Q8T9lvtGFNw · Building a Video RAG with EmbeddingGemma2 · Sam Witteveen Experiments · 15:49
- https://www.youtube.com/watch?v=Kk25mhGvTsU · JEPA Is this the End of LLMs? · Kai · 22:36
- https://www.youtube.com/watch?v=7xTGNNLPyMI · Deep Dive into LLMs like ChatGPT · Andrej Karpathy · 3:31:24"""

_REDDIT_OUT = """(via agent Chrome)
- Open Source is Actively Under Attack - Do Not Fall for It
  https://www.reddit.com/r/LocalLLaMA/comments/1yqcz5a/open_source_is_actively_under_attack_do_not_fall/
  (u/Immediate_Theory_467, score 1318, 102 comments, 2026-12-21 17:44 UTC)
- Even more reasons for open weights models to succeed
  https://www.reddit.com/r/LocalLLaMA/comments/1yqg92t/even_more_reasons_for_open_weights_models_to/
  (u/dieSpaghettiCarbona, score 314, 34 comments, 2026-12-21 19:56 UTC)"""

_PAPERS_OUT = """sources: huggingface_papers: 2

== huggingface_papers ==
Paper Espresso: From Paper Overload to Research Insight
  https://huggingface.co/papers/2604.04562
  2026-04-06 | arXiv 2604.04562 · 7 upvotes
  The accelerating pace of scientific publishing makes it increasingly difficult for researchers to stay current.
D3: A Massive Dataset of Scholarly Metadata
  https://huggingface.co/papers/2204.13384
  2022-04-28 | arXiv 2204.13384 · 8 upvotes · code https://github.com/gipplab/d3-dataset
  DBLP is the largest open-access repository of scientific articles on computer science."""


_X_OUT = """@karpathy (Andrej Karpathy) · 4,566,436 followers · joined Tue Apr 21 06:49:15 +0000 2009


--- Fri Dec 11 13:16:00 +0000 2026 https://x.com/DKThomp/status/2131377461447274550
Today's post: THERE IS SOMETHING VERY STRANGE

- 31 real data sources
--- Thu Nov 26 02:31:52 +0000 2026 https://x.com/karpathy/status/2125779541952246039
I asked Claude to populate a map"""


def test_x_posts_are_read():
    from eklavya import path_collect

    posts = path_collect._parse("x", _X_OUT)
    assert [p["published"] for p in posts] == ["2026-12-11", "2026-11-26"]
    assert posts[0]["title"].startswith("Today's post") and "31 real data sources" in posts[0]["body"]
    assert posts[1]["url"] == "https://x.com/karpathy/status/2125779541952246039" and posts[1]["author"] == "@karpathy"


def test_parsers_read_real_ws_output():
    from eklavya import path_collect

    vids = path_collect.parse_youtube(_YT_OUT)
    assert [v["external_id"] for v in vids] == ["Q8T9lvtGFNw", "Kk25mhGvTsU", "7xTGNNLPyMI"]
    assert vids[0]["minutes"] == 16 and vids[2]["minutes"] == 211 and vids[2]["author"] == "Andrej Karpathy"
    posts = path_collect.parse_posts(_REDDIT_OUT)
    assert len(posts) == 2 and posts[0]["author"] == "u/Immediate_Theory_467" and posts[0]["published"] == "2026-12-21"
    assert posts[0]["external_id"].endswith("open_source_is_actively_under_attack_do_not_fall")
    papers = path_collect.parse_papers(_PAPERS_OUT)
    assert [p["external_id"] for p in papers] == ["2604.04562", "2204.13384"]
    assert papers[0]["published"] == "2026-04-06" and "scientific publishing" in papers[0]["body"]


def test_refresh_reads_each_source_and_a_failing_one_does_not_stop_the_rest(home):
    from eklavya import path, path_collect

    path.add_source("youtube_playlist", "PLcode", "Coding")
    path.add_source("reddit", "r/LocalLLaMA")
    path.add_source("x", "@karpathy")
    path.add_source("arxiv_query", "looped transformers")
    path.add_source("youtube_channel", "3Blue1Brown", "3Blue1Brown", flagged=True)     # a flag, no handle
    path.add_source("instagram", "@someone")
    calls = []

    def fake_ws(*args):
        calls.append(args)
        if args[1].startswith("@"):
            raise RuntimeError("fxtwitter: HTTP 429")
        return {"social": _REDDIT_OUT if args[1].startswith("r/") else _YT_OUT, "knowledge": _PAPERS_OUT}[args[0]]
    report = {r["source"]: r for r in path_collect.refresh_sources(run=fake_ws)}
    assert report["Coding"]["new"] == 3 and report["r/LocalLLaMA"]["new"] == 2
    assert report["looped transformers"]["new"] == 2 and "429" in report["@karpathy"]["error"]
    assert "handle" in report["3Blue1Brown"]["skipped"] and "not read yet" in report["@someone"]["skipped"]
    assert len(calls) == 4
    again = {r["source"]: r for r in path_collect.refresh_sources(run=fake_ws)}
    assert again["Coding"]["new"] == 0                                       # known items never re-added
    errs = {s["ref"]: s["last_error"] for s in path.list_sources()}
    assert errs["@karpathy"] and errs["PLcode"] is None


def test_following_a_channel_by_handle_retires_its_name_only_flag(home):
    from eklavya import path

    path.add_source("youtube_channel", "Neural Breakdown", "Neural Breakdown", flagged=True, added_by="import")
    path.add_source("youtube_channel", "Zachary Huang", "Zachary Huang", flagged=True, added_by="import")
    path.add_source("youtube_channel", "@avb_fj", "Neural Breakdown with AVB")
    refs = {s["ref"]: s["flagged"] for s in path.list_sources()}
    assert refs == {"@avb_fj": 1, "Zachary Huang": 1}                     # flag carried over; Zachary untouched


def test_local_paper_folders_become_paper_items(home, tmp_path):
    from pypdf import PdfWriter

    from eklavya import path, path_local

    folder = tmp_path / "papers"
    folder.mkdir()
    for name, title in (("2402.17764v1.pdf", "The Era of 1-bit LLMs"), ("A Survey On In Context Learning.pdf", "")):
        w = PdfWriter()
        w.add_blank_page(width=200, height=200)
        if title:
            w.add_metadata({"/Title": title})
        with open(folder / name, "wb") as f:
            w.write(f)
    (folder / "broken.pdf").write_bytes(b"not a pdf")
    path.add_source("local_folder", str(folder), "papers")
    report = path_local.sync_folders()
    assert report == [(str(folder), 2, 2)]                                   # the broken one is skipped
    titles = sorted(i["title"] for i in path_local.scan_folder(folder))
    assert titles == ["A Survey On In Context Learning", "The Era of 1-bit LLMs"]
    assert path_local.sync_folders() == [(str(folder), 2, 0)]                # no duplicates on re-run


def test_tutor_and_mcp_can_read_the_path_and_follow_sources(home, monkeypatch):
    from eklavya import tools, wsclient

    assert "empty" in tools.path_next()
    monkeypatch.setattr(wsclient, "available", lambda: True)
    assert "following r/LocalLLaMA" in tools.follow_source("reddit", "r/LocalLLaMA")
    monkeypatch.setattr(wsclient, "available", lambda: False)                # most new installs: say what is missing
    assert "needs the `ws` command" in tools.follow_source("reddit", "r/Python")
    assert tools.follow_source("myspace", "x").startswith("not followed")
    assert tools.path_next in tools.tools_for("chat") and tools.follow_source in tools.tools_for("onboard")
    assert tools.path_next not in tools.tools_for("practice")                # other modes stay lean


def test_tutor_records_projects_with_their_reasons(home):
    from eklavya import path, prompts, tools

    assert tools.save_project("full_control", rank=1, horizon="now", why="LLM training; a paper") == "saved project full_control"
    tools.save_project("full_control", goal="applied scientist")               # later: only the goal changes
    p = path.list_projects()[0]
    assert (p["rank"], p["horizon"], p["why"], p["goal"]) == (1, "now", "LLM training; a paper", "applied scientist")
    assert tools.save_project("x", horizon="someday").startswith("not saved")
    assert "save_project(name, rank, horizon, why, goal)" in prompts.ONBOARDING and "path_next(n)" in prompts.CHAT


def test_web_search_profile_is_private_to_the_learner(home):
    import os
    import stat

    from eklavya import config, wsclient

    with pytest.raises(ValueError):
        wsclient.save_profile("http://evil.example/mcp", "x" * 20)               # https only
    with pytest.raises(ValueError):
        wsclient.save_profile("https://search.example.org/mcp", "short")
    wsclient.save_profile("https://search.example.org/mcp", "tok_" + "a" * 30)
    f = config.paths().home / "ws.env"
    assert stat.S_IMODE(os.stat(f).st_mode) == 0o600
    from eklavya import settings
    assert "tok_" not in str(settings.get_all())                              # never reaches the browser


def test_a_cut_off_answer_keeps_the_items_it_finished(home):
    from types import SimpleNamespace

    from eklavya import path, path_classify

    _pillars("Transformers")
    src = path.add_source("youtube_playlist", "PL1")
    path.add_items(src["id"], [{"kind": "video", "external_id": f"v{i}", "title": f"Video {i}"} for i in range(3)])
    cut = ('{"items": [\\n {"id": 1, "learning": true, "pillars": ["Transformers"], "projects": []},\\n'
           ' {"id": 2, "learning": false, "pillars": [], "projects": []},\\n {"id": 3, "learning": tr')

    class Truncated:
        def invoke(self, messages):
            return SimpleNamespace(content=cut)
    out = path_classify.classify_pending(max_calls=1, model=Truncated())
    assert out["classified"] == 2 and out["pending"] == 1


def test_a_youtube_block_still_lets_papers_get_cards(home):
    from eklavya import path, path_cards
    from eklavya.db import connect

    _pillars("Transformers")
    src = path.add_source("youtube_playlist", "PL1")
    _classified(src["id"], [("v", "A video", ["Transformers"], [], {"url": "https://youtu.be/v", "minutes": 5})])
    psrc = path.add_source("arxiv_query", "looped transformers")
    path.add_items(psrc["id"], [{"kind": "paper", "external_id": "2604.1", "title": "Looped depth",
                                 "body": "Looping a transformer's layers lets it think longer. " * 10}])
    conn = connect()
    conn.execute("UPDATE path_items SET pillars = ?, classified_at = '2026-12-22' WHERE kind = 'paper'", ('["Transformers"]',))
    conn.commit()
    conn.close()

    def blocked(url):
        raise RuntimeError("YouTube is blocking requests from your IP")
    card = {"hook": "Think longer by looping", "idea": "Reuse layers.", "clip": None,
            "check": {"q": "What does looping add?", "options": ["Depth", "Width", "Data", "Heads"], "answer": 0}}
    assert path_cards.prepare(n=2, model=_card_model(card), fetch=blocked) == 1


def test_a_forest_grove_lists_what_teaches_it(home):
    from eklavya import path, path_rank

    _pillars("Transformers", "Web Dev")
    src = path.add_source("youtube_playlist", "PL1")
    _classified(src["id"], [("a", "Attention, visually", ["Transformers"], [], {}),
                            ("b", "CSS tricks", ["Web Dev"], [], {}),
                            ("c", "MoE explained", ["Transformers", "Web Dev"], [], {})])
    only = [t["title"] for t in path_rank.ranked(limit=10, pillar="Transformers")]
    assert sorted(only) == ["Attention, visually", "MoE explained"]
    from eklavya.db import connect
    conn = connect()
    conn.execute("UPDATE path_items SET status = 'proved' WHERE external_id = 'a'")
    conn.commit()
    conn.close()
    assert path_rank.pillar_counts("Transformers") == {"total": 2, "proved": 1}


def test_grove_and_feed_api_open_a_chosen_card_first(monkeypatch):
    import json

    from eklavya import auth, config
    from eklavya.webapp import create_app

    root = Path(tempfile.mkdtemp(prefix="eklavya-grove-"))
    monkeypatch.setenv("EKLAVYA_DATA_ROOT", str(root))
    monkeypatch.setenv("EKLAVYA_SECRET_KEY", "test-secret-please-ignore-0123456789abcdef")
    monkeypatch.setenv("EKLAVYA_INSECURE_COOKIES", "1")
    monkeypatch.setattr(config, "DEPLOYED", True)
    auth._fails.clear()
    client = TestClient(create_app())
    client.post("/signup", data={"email": "g@example.com", "password": "passwordlong1"}, follow_redirects=False)
    auth.approve_user("g@example.com")
    uid = auth.get_user_by_email("g@example.com")["id"]
    client.post("/login", data={"email": "g@example.com", "password": "passwordlong1"})
    token = config._current_home.set(config.user_home(uid))
    try:
        from eklavya.db import init_db
        config.ensure_home()
        init_db()
        _pillars("Transformers")
        from eklavya import path
        src = path.add_source("youtube_playlist", "PL1")
        card = json.dumps({"hook": "h", "idea": "i", "clip": None,
                           "check": {"q": "q", "options": ["a", "b"], "answer": 0, "explain": ""}})
        _classified(src["id"], [(f"v{i}", f"Video {i}", ["Transformers"], [], {}) for i in range(5)])
        from eklavya.db import connect
        conn = connect()
        conn.execute("UPDATE path_items SET card = ?", (card,))
        last = conn.execute("SELECT MAX(id) FROM path_items").fetchone()[0]
        conn.commit()
        conn.close()
    finally:
        config._current_home.reset(token)
    g = client.get("/api/path/pillar?name=Transformers").json()
    assert g["total"] == 5 and len(g["items"]) == 4 and g["items"][0]["has_card"]
    feed = client.get(f"/api/feed?n=3&first={last}").json()
    assert feed["cards"][0]["id"] == last and "from your Forest" in feed["cards"][0]["why"]
    auth._fails.clear()


def test_todays_leading_topic_comes_first(home):
    from eklavya import path, path_rank, priorities, settings

    names = ["Python Basics", "DSA", "Stats", "Transformers"]
    _pillars(*names)
    priorities.save_priorities([{"pillar": n, "horizon": "now", "rank": i} for i, n in enumerate(names)])
    settings.update(daily_topics=1)
    lead = priorities.todays_focus()[0]
    src = path.add_source("youtube_playlist", "PL1")
    _classified(src["id"], [(f"i{i}", f"About {n}", [n], [], {}) for i, n in enumerate(names)])
    top = path_rank.ranked(limit=4, mode="need")
    assert top[0]["title"] == f"About {lead}"
    assert any(r.startswith(f"{lead} leads today") for r in top[0]["why"])
    assert sum(lead in r for r in top[0]["why"]) == 1        # each topic is named once on a card
    settings.update(daily_topics=2)


_YT_CHANNEL_OUT = """YouTube StatQuest with Josh Starmer - Videos: 2 items (the first 2; ask for a larger num_results for more)
- https://www.youtube.com/watch?v=4XqexiQSx_Y · Reinforcement Learning with GRPO, Clearly Explained!!! · 26:31
- https://www.youtube.com/watch?v=2FaI2Fen1mQ · The GELU, SiLU and SwiGLU activation functions, clearly explained!!! · 24:18
"""


def test_parse_youtube_reads_channel_pages_without_a_channel_column():
    from eklavya import path_collect

    vids = path_collect.parse_youtube(_YT_CHANNEL_OUT)
    assert [v["external_id"] for v in vids] == ["4XqexiQSx_Y", "2FaI2Fen1mQ"]
    assert vids[0]["title"] == "Reinforcement Learning with GRPO, Clearly Explained!!!"
    assert vids[0]["author"] == "StatQuest with Josh Starmer" and vids[0]["minutes"] == 27


def test_a_series_is_offered_from_its_first_open_part(home):
    from eklavya import path, path_rank

    _pillars("Transformers")
    src = path.add_source("youtube_playlist", "PL1")
    _classified(src["id"], [(f"z{i}", f"Zero to Hero {i}", ["Transformers"], [], {"series": "Zero to Hero", "position": i})
                            for i in (1, 2, 5)] + [("x", "Other transformer talk", ["Transformers"], [], {})])
    titles = [t["title"] for t in path_rank.ranked(mode="need")]
    assert "Zero to Hero 1" in titles and "Zero to Hero 2" not in titles and "Zero to Hero 5" not in titles
    from eklavya.db import connect
    conn = connect()
    later = conn.execute("SELECT id FROM path_items WHERE external_id = 'z5'").fetchone()["id"]
    conn.close()
    path.set_item_status(later, "queued")                    # saved on purpose: shown even out of order
    assert "Zero to Hero 5" in [t["title"] for t in path_rank.ranked(mode="need")]


# --- following something from the page -------------------------------------------------


@pytest.mark.parametrize("kind,typed,ref", [
    ("youtube_playlist", "https://www.youtube.com/playlist?list=PLabc-1_2&si=x", "PLabc-1_2"),
    ("youtube_channel", "https://www.youtube.com/@3blue1brown/videos", "@3blue1brown"),
    ("youtube_channel", "https://youtube.com/channel/UCYO_jab_esuFRV4b17AJtAw", "UCYO_jab_esuFRV4b17AJtAw"),
    ("reddit", "https://www.reddit.com/r/LocalLLaMA/top", "r/LocalLLaMA"), ("reddit", "leetcode", "r/leetcode"),
    ("reddit", "/r/leetcode/", "r/leetcode"), ("x", "https://x.com/karpathy?s=20", "@karpathy"), ("x", "karpathy", "@karpathy"),
    ("rss", "simonwillison.net", "https://simonwillison.net"), ("arxiv_query", "speculative decoding", "speculative decoding")])
def test_a_pasted_link_becomes_what_the_reader_needs(home, kind, typed, ref):
    from eklavya import path
    assert path.follow(kind, typed)["ref"] == ref


@pytest.mark.parametrize("kind,typed", [("youtube_playlist", "my favourite songs"), ("youtube_channel", "Some Channel"),
                                        ("reddit", "two words"), ("x", "not a handle"), ("rss", "asdf"), ("link", "asdf")])
def test_something_unreadable_is_refused_with_what_to_type(home, kind, typed):
    from eklavya import path
    with pytest.raises(ValueError, match="link|address|handle"):
        path.follow(kind, typed)
    assert path.list_sources() == []


def test_without_web_search_blogs_are_still_read_daily(home, monkeypatch):
    import contextvars

    from eklavya import config, path_cards, path_classify, path_feeds, path_texts, wsclient
    (home / "workspace").mkdir(exist_ok=True)
    monkeypatch.setattr(config, "user_home", lambda uid: home)
    monkeypatch.setattr(wsclient, "available", lambda: False)
    monkeypatch.setattr(path_classify, "classify_pending", lambda max_calls: {"classified": 1})
    monkeypatch.setattr(path_cards, "prepare", lambda **kw: 1)
    monkeypatch.setattr(path_texts, "read_ahead", lambda **kw: 0)
    monkeypatch.setattr(path_feeds, "read", lambda url, n: [{"kind": "article", "external_id": "link:1", "title": "T"}])
    # in a context of its own, as collect_all does, so the bound account does not leak into later tests
    contextvars.copy_context().run(_read_blogs_without_web_search, home)


def _read_blogs_without_web_search(home):
    from datetime import datetime, timezone

    from eklavya import config, path, path_collect
    config.set_current_home(home)
    path.add_source("x", "@karpathy")
    now = datetime(2026, 12, 25, tzinfo=timezone.utc)
    assert "nothing to read" in path_collect._for_user("u", now, False, False)
    path.add_source("rss", "https://example.com")
    assert path_collect._for_user("u", now, False, False).startswith("1 new items from 1 sources")
    assert path_collect.readable_kinds() == ["rss", "link"]                       # only what works is offered
    assert [s["last_error"] for s in path.list_sources()] == [None, None]         # and X is not marked as failed


def test_a_proved_item_stays_proved_and_a_missed_one_comes_back(home):
    from eklavya import path
    src = path.add_source("youtube_playlist", "PL1")
    path.add_items(src["id"], [{"kind": "video", "external_id": "a", "title": "A"}])
    path.set_item_status(1, "proved")
    for status in ("seen", "queued", "new"):
        path.set_item_status(1, status)
        assert path.item_counts()["by_status"] == {"proved": 1}


def test_searching_everything_you_follow(home):
    from eklavya import path
    src = path.add_source("youtube_playlist", "PL1")
    path.add_items(src["id"], [{"kind": "video", "external_id": "a", "title": "Speculative decoding explained", "author": "Ana"},
                               {"kind": "video", "external_id": "b", "title": "100% attention", "author": "Bo"}])
    assert [x["title"] for x in path.search_items("ana DECOD")] == ["Speculative decoding explained"]
    assert [x["title"] for x in path.search_items("100%")] == ["100% attention"]      # % and _ are plain characters
    assert path.search_items("_") == path.search_items("  ") == path.search_items("ana attention") == []
