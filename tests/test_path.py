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
    assert path_classify.calls_needed() == 2

    def answer(i):
        return {"id": i, "learning": i % 10 != 0, "pillars": ["Transformers", "Made Up Pillar"],
                "projects": ["ai_shayar", "not_a_project"], "series": "Zero to Hero", "position": i}
    model = _FakeModel(answer)
    out = path_classify.classify_pending(max_calls=1, model=model)
    assert out["calls"] == 1 and out["classified"] == 25 and out["pending"] == 5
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
