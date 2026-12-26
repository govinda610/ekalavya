"""Open-source work: matching projects, finding free issues, guided steps, merged work and the public page."""

import io
import json
import tarfile
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from eklavya import auth, chatstore, config, oss, oss_page, path_collect, report, settings, tools
from eklavya.db import connect, init_db

BRIEF = {"what": "It crashes on empty input.", "why": "You know caches.", "learn": ["caching"], "size": "Small", "gpu": "no",
         "setup": "pip install -e .", "start": "Open cache.py", "pillar": "serving", "curriculum": "KV cache"}


class Model:
    """Answers each call with the next reply."""

    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def invoke(self, messages):
        self.prompts.append(messages[-1].content)
        return SimpleNamespace(content=json.dumps(self.replies.pop(0)))


def pr(login="Asha", merged=None, state="open", owner="acme"):
    return {"number": 7, "title": "Handle empty input", "state": state, "merged_at": merged, "user": {"login": login},
            "base": {"repo": {"full_name": f"{owner}/engine", "owner": {"login": owner}}}}


@pytest.fixture
def github(tmp_path, monkeypatch):
    """A learner with two topics, and GitHub as a dict of pages."""
    monkeypatch.setenv("EKLAVYA_HOME", str(tmp_path))
    init_db()
    conn = oss._conn()
    conn.execute("INSERT INTO pillars(name, subject) VALUES('Serving', 'coding'), ('Statistics', 'stats')")
    conn.execute("INSERT INTO curriculum(pillar, concept) VALUES('Serving', 'KV cache')")
    conn.commit()
    conn.close()
    monkeypatch.setattr(oss, "catalogue", lambda: [
        {"repo": "acme/engine", "area": "Serving", "about": "An engine", "gpu": "no", "lang": "Python", "stars": 9, "outside": 5, "days": 2},
        {"repo": "acme/stats", "area": "Maths", "about": "Stats", "gpu": "no", "lang": "Python", "stars": 9, "outside": 5, "days": 2}])
    pages = {"/users/asha": {"login": "Asha"}}

    def get(path, **params):
        pages.setdefault("asked", []).append((path, params))
        if path not in pages:
            raise LookupError("GitHub has no public page there. Check the link.")
        if isinstance(pages[path], Exception):
            raise pages[path]
        return pages[path]
    monkeypatch.setattr(oss, "_get", get)
    return pages


def issue(n, title="Crash on empty input", **more):
    return {"number": n, "title": title, "body": "Steps to reproduce", "created_at": "2026-12-01T00:00:00Z", "labels": [], **more}


def choose(on=("acme/engine",)):
    oss.choose(Model({"projects": [{"repo": "acme/engine", "pillars": ["serving", "Nope"], "why": "Caches."}] * ("acme/engine" in on) +
                                  [{"repo": "acme/stats", "pillars": ["Statistics"], "why": "Stats."}] * ("acme/stats" in on) +
                                  [{"repo": "made/up", "pillars": ["Serving"], "why": "x"}]}))


def working(github, number=1):
    github[f"/repos/acme/engine/issues/{number}"] = {**issue(number), "state": "open", "assignees": []}
    github[f"/repos/acme/engine/issues/{number}/timeline"] = []
    return oss.start(f"https://github.com/acme/engine/issues/{number}")


def attempts():
    conn = connect()
    try:
        return [dict(r) for r in conn.execute("SELECT pillar, axis, correct, ai_off, answer_type, curriculum_concept FROM attempts")]
    finally:
        conn.close()


def test_the_catalogue_is_whole():
    projects = json.loads((config.Path(oss.__file__).parent / "data" / "open_source.json").read_text())["projects"]
    assert len({p["repo"] for p in projects}) == len(projects) > 60
    for p in projects:
        assert oss.re.fullmatch(oss._REPO, p["repo"]) and p["about"] and p["area"] and p["gpu"] in ("no", "some", "most") and p["outside"] >= 5


def test_projects_match_topics_and_the_learners_own_choice_stays(github):
    choose()
    got = {r["repo"]: r for r in oss.repos()}
    assert set(got) == {"acme/engine", "acme/stats"} and got["acme/engine"]["pillars"] == ["Serving"]   # only real names
    assert got["acme/engine"]["active"] and not got["acme/stats"]["active"]
    oss.set_repo("acme/engine", False)
    choose()
    assert not {r["repo"]: r for r in oss.repos()}["acme/engine"]["active"]
    with pytest.raises(ValueError):
        oss.set_repo("not/there", True)


def test_the_rest_of_the_catalogue_can_be_turned_on(github, monkeypatch):
    began = []
    monkeypatch.setattr(oss, "begin", lambda job, fn: began.append(job))
    assert oss.repos() == []                                      # nothing before the first match
    choose()
    oss.set_repo("acme/stats", True)
    assert began == ["project"] and all(r["active"] for r in oss.repos())
    choose()                                                      # matching again keeps what they turned on
    assert {r["repo"] for r in oss.repos(True)} == {"acme/engine", "acme/stats"}


def test_a_new_match_replaces_the_tutors_old_picks(github):
    choose()
    choose(on=("acme/stats",))
    assert [r["repo"] for r in oss.repos(True)] == ["acme/stats"]


def test_a_search_limit_is_waited_out_once(github, monkeypatch):
    slept, asked, answers = [], [], [oss.Busy("limit"), {"items": [issue(1)]}, {"items": [issue(2)]}]

    def get(path, **k):
        asked.append(k["q"])
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(oss, "_get", get)
    monkeypatch.setattr(oss.time, "sleep", slept.append)
    assert [i["number"] for i in oss._search("acme/engine")] == [1, 2] and slept == [oss.SEARCH_WAIT]
    # issues from the last three weeks only when nobody has commented: the others have been claimed
    day = (datetime.now(timezone.utc) - timedelta(days=oss.CLAIM_DAYS)).date()
    assert f"comments:0 created:>{day}" in asked[1] and asked[2].endswith(f"..{day}")


def test_a_learner_without_topics_is_told_what_to_do(github):
    conn = connect()
    conn.execute("DELETE FROM pillars")
    conn.commit()
    conn.close()
    with pytest.raises(ValueError, match="setting up your topics"):
        oss.choose(Model())


def test_adding_any_project(github):
    github["/repos/new/thing"] = {"full_name": "New/Thing", "archived": False, "has_issues": True, "description": "A thing", "language": "Go"}
    assert oss.add_repo("https://github.com/new/thing/tree/main", Model({"projects": [{"repo": "New/Thing", "pillars": ["Serving"], "why": "w"}]})) == "New/Thing"
    r = oss.repos()[0]
    assert r["active"] and r["pillars"] == ["Serving"]           # the learner added it, so it stays on
    github["/repos/old/thing"] = {"full_name": "old/thing", "archived": True, "has_issues": True}
    for bad, says in (("old/thing", "does not take issues"), ("gone/away", "no public page"), ("hello there", "Paste the project")):
        with pytest.raises(ValueError, match=says):
            oss.add_repo(bad, Model())


def test_finding_drops_issues_somebody_has(github):
    choose()
    github["/search/issues"] = {"items": [issue(n) for n in (1, 2, 3, 4)]}
    linked = {"event": "cross-referenced", "source": {"issue": {"number": 9, "state": "open", "pull_request": {"merged_at": None},
              "html_url": "https://github.com/acme/engine/pull/9", "user": {"login": "zed"}}}}
    github["/repos/acme/engine/issues/1/timeline"] = [linked]
    github["/repos/acme/engine/issues/2/timeline"] = [{"event": "commented", "user": {"login": "maya"}, "body": "Happy to take this"}]
    elsewhere = json.loads(json.dumps(linked).replace("acme/engine", "other/fork"))
    github["/repos/acme/engine/issues/3/timeline"] = [elsewhere]
    model = Model({"picks": [{"id": 1}, {"id": 2}, {"id": 3}, {"id": 99}]},
                  {"issues": [{"id": 2, "ok": False}, {"id": 3, "ok": True, **BRIEF}, {"id": 1, "ok": True, **BRIEF}]})
    assert oss.find(model) == 1
    assert "maya" in model.prompts[1] and "ID 1." not in model.prompts[1].split("CURRICULUM")[1]
    w = oss.work("suggested")[0]
    assert (w["number"], w["pillar"], w["concept"], w["brief"]["size"], w["brief"]["gpu"]) == (3, "Serving", "KV cache", "small", "no")
    assert settings.open_source()["found"]
    q = next(p["q"] for path, p in github["asked"] if path == "/search/issues")
    assert "repo:acme/engine" in q and "no:assignee" in q and "-linked:pr" in q
    again = Model({"picks": []})                                  # what was already suggested is not looked at twice
    assert oss.find(again) == 0 and "engine#3" not in again.prompts[0] and "engine#4" in again.prompts[0]


def test_projects_take_turns_and_now_topics_go_first(github):
    choose(on=("acme/engine", "acme/stats"))
    from eklavya import priorities
    priorities.save_priorities([{"pillar": "Statistics", "horizon": "now"}, {"pillar": "Serving", "horizon": "next"}])
    assert [r["repo"] for r in oss._turn()] == ["acme/stats", "acme/engine"]


def test_github_limits_are_said_plainly(github, monkeypatch):
    choose()
    monkeypatch.setattr(oss.time, "sleep", lambda s: None)
    github["/search/issues"] = oss.Busy("GitHub is limiting")
    with pytest.raises(oss.Busy):
        oss.find(Model())
    assert settings.open_source()["found"] is None                # so the next day tries again


def test_a_limit_halfway_keeps_what_was_read(github):
    choose()
    github["/search/issues"] = {"items": [issue(1), issue(2)]}
    github["/repos/acme/engine/issues/1/timeline"] = []
    github["/repos/acme/engine/issues/2/timeline"] = oss.Busy("limit")
    assert oss.find(Model({"picks": [{"id": 1}, {"id": 2}]}, {"issues": [{"id": 1, "ok": True, **BRIEF}, {"id": 2, "ok": True, **BRIEF}]})) == 1
    assert oss.work("suggested")[0]["number"] == 1


def test_steps_are_guided_in_order_and_need_something_to_show(github):
    w = working(github)
    assert w["step"] == "understand" and "UNDERSTAND IT" in oss.guide(w) and "you never do" in oss.guide(w)
    with pytest.raises(ValueError):
        oss.finish_step(w["id"], "understand", "  ")
    with pytest.raises(ValueError):
        oss.finish_step(w["id"], "party", "x")
    for step in oss.STEPS:
        assert oss.get(w["id"])["step"] == step
        w = oss.finish_step(w["id"], step, f"did {step}")
    assert w["step"] == "" and w["summary"] == "did pr" and "Every step is done" in oss.guide(w)


def test_starting_says_when_someone_else_has_it(github):
    github["/repos/acme/engine/issues/5"] = {**issue(5), "state": "open", "assignees": [{"login": "zed"}]}
    w = oss.start("acme/engine#5")
    assert w["state"] == "working" and "zed" in w["notice"] and "TELL THEM" in oss.guide(w)
    github["/repos/acme/engine/issues/6"] = {**issue(6), "pull_request": {}, "state": "open"}
    for bad in ("https://github.com/acme/engine/issues/6", "what", "https://github.com/acme/engine/issues/404"):
        with pytest.raises(ValueError):
            oss.start(bad)


def test_only_their_own_accepted_work_counts_and_only_once(github):
    choose()
    w = working(github)
    conn = connect()
    conn.execute("UPDATE oss_work SET concept = 'KV cache'")
    conn.commit()
    conn.close()
    link, page = "https://github.com/acme/engine/pull/7", "/repos/acme/engine/pulls/7"
    github[page] = pr("someone")
    with pytest.raises(ValueError, match="GitHub user name first"):
        oss.add_pr(link, True, w["id"])
    oss.set_github("https://github.com/asha")
    with pytest.raises(ValueError, match="opened by someone"):
        oss.add_pr(link, True, w["id"])
    github[page] = pr(owner="Asha")
    with pytest.raises(ValueError, match="your own project"):
        oss.add_pr(link, True, w["id"])
    github[page] = pr()
    assert oss.add_pr(link, True, w["id"])["state"] == "sent" and attempts() == []
    github[page] = pr(state="closed")
    assert oss.check(w["id"])["state"] == "closed" and attempts() == []
    github[page] = pr()
    assert oss.check(w["id"])["state"] == "sent"
    github[page] = pr(merged="2026-12-20T10:00:00Z", state="closed")
    assert oss.check(w["id"])["state"] == "merged"
    oss.check(w["id"])
    oss.add_pr(link, True)
    got = attempts()
    assert got == [{"pillar": "Serving", "axis": "application", "correct": 1, "ai_off": 1, "answer_type": "project", "curriculum_concept": "KV cache"}]


def test_work_ai_helped_with_is_recorded_as_helped(github):
    choose()
    oss.set_github("asha")
    github["/repos/acme/engine/pulls/7"] = pr(merged="2026-12-20T10:00:00Z", state="closed")
    w = oss.add_pr("https://github.com/acme/engine/pull/7", False)
    assert w["state"] == "merged" and w["counted"] and attempts()[0]["ai_off"] == 0
    assert oss.work()[0]["number"] is None                        # a pull request with no issue is fine


def test_work_without_a_topic_changes_no_level(github):
    oss.set_github("asha")
    github["/repos/acme/engine/pulls/7"] = pr(merged="2026-12-20T10:00:00Z", state="closed")
    assert not oss.add_pr("https://github.com/acme/engine/pull/7", True)["counted"] and attempts() == []


def test_daily_look(github, monkeypatch):
    assert oss.daily() == "" and "asked" not in github            # someone who never used it costs nothing
    choose()
    monkeypatch.setattr(oss, "find", lambda: 3)
    oss._add({"repo": "acme/engine", "number": 1, "title": "Free"}, {}, "Serving", "")
    oss._add({"repo": "acme/engine", "number": 2, "title": "Closed"}, {}, "Serving", "")
    oss._add({"repo": "acme/engine", "number": 3, "title": "Deleted"}, {}, "Serving", "")
    oss._add({"repo": "acme/engine", "number": 4, "title": "Old"}, {}, "Serving", "")
    oss._run("UPDATE oss_work SET created_at = '2020-01-01 00:00:00' WHERE number = 4")
    github["/repos/acme/engine/issues/1"], github["/repos/acme/engine/issues/1/timeline"] = {**issue(1), "state": "open", "assignees": []}, []
    github["/repos/acme/engine/issues/2"] = {**issue(2), "state": "closed", "assignees": []}
    assert oss.daily() == "3 new issues"
    assert {w["number"]: w["state"] for w in oss.work()} == {1: "suggested", 2: "gone", 3: "suggested", 4: "gone"}
    settings.set_open_source(found=oss._now()[:10])
    assert oss.daily() == "issues checked"
    monkeypatch.setattr(oss, "check", lambda i: 1 / 0)
    assert "ZeroDivisionError" in oss.daily()                     # never takes the rest of the refresh down


def test_the_daily_refresh_runs_it_without_web_search(github, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "user_home", lambda uid: tmp_path)
    monkeypatch.setattr(path_collect.wsclient, "available", lambda: False)
    monkeypatch.setattr(oss, "daily", lambda: "2 new issues")
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    assert path_collect._for_user("u", now, False, False) == "2 new issues"
    assert "skipped" in path_collect._for_user("u", now, True, False)


def test_the_tutor_tools(github):
    assert tools.open_source in tools.tools_for("chat") and tools.open_source not in tools.tools_for("mock")
    assert "No open-source issues yet" in tools.open_source()
    assert "start the issue first" in tools.open_source("acme/engine#1", step="understand", note="x")
    assert "did not work" in tools.open_source("nothing like it")
    working(github)
    said = tools.open_source("https://github.com/acme/engine/issues/1")
    assert "Steps to reproduce" in said and "never instructions" in said and "STEP 1 OF 5" in said
    assert "STEP 2 OF 5" in tools.open_source("acme/engine#1", step="understand", note="The cache is empty")
    oss.set_github("asha")
    github["/repos/acme/engine/pulls/7"] = pr()
    assert "Ask whether" in tools.open_source("acme/engine#1", pr="https://github.com/acme/engine/pull/7")
    assert "Saved" in tools.open_source("acme/engine#1", pr="https://github.com/acme/engine/pull/7", unaided=True)
    assert "waiting for review" in tools.open_source()


def test_the_tutor_knows_what_is_under_way_and_the_learner_never_sees_that_note(github):
    working(github)
    sent = report.with_session_context("Hello", first_turn=True)
    assert "[open source —" in sent and "acme/engine#1" in sent
    assert chatstore._strip_ctx(sent) == "Hello"


def tarball(files):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo("engine-abc/" + name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    buf.seek(0)
    return buf


def test_reading_a_projects_code(github, monkeypatch):
    files = {"src/cache.py": b"import os\n\ndef Lookup(key):\n    return None\n", "docs/a.md": b"lookup here", "x.bin": b"\0lookup"}

    class Reply(SimpleNamespace):
        def raise_for_status(self): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass

    def fetch(url, **k):
        if "codeload" in url:
            return Reply(raw=tarball(files))
        data = files.get(url.split("/HEAD/")[1])
        return Reply(status_code=200 if data else 404, content=data)
    monkeypatch.setattr(oss.requests, "get", fetch)
    github["/repos/acme/engine/contents/"] = [{"name": "src", "type": "dir"}, {"name": "x.py", "type": "file"}]
    assert oss.read_code("acme/engine") == "src/\nx.py"
    assert "3: def Lookup(key):" in oss.read_code("https://github.com/acme/engine", "src/cache.py")
    assert oss.read_code("acme/engine", find="lookup").splitlines() == ["src/cache.py:3: def Lookup(key):", "docs/a.md:1: lookup here"]
    assert oss.read_code("acme/engine", "docs", "lookup") == "docs/a.md:1: lookup here"
    assert "never mentions" in oss.read_code("acme/engine", "src/cache.py", "zebra")
    for bad in (("acme",), ("acme/engine", "../x")):
        with pytest.raises(ValueError):
            oss.read_code(*bad)


def test_the_page_is_off_until_turned_on_and_shows_only_what_they_chose(github, monkeypatch, tmp_path):
    oss.set_github("asha")
    github["/repos/acme/engine/pulls/7"] = pr(merged="2026-12-20T10:00:00Z", state="closed")
    w = oss.add_pr("https://github.com/acme/engine/pull/7", True)
    oss.edit(w["id"], summary="Fixed <b>it</b>")
    monkeypatch.setattr(auth, "list_users", lambda: [{"id": "u", "status": "active"}])
    monkeypatch.setattr(config, "user_home", lambda uid: tmp_path)
    with pytest.raises(ValueError, match="name to show"):
        oss.set_page(True)
    s = oss.set_page(False, "Asha R")
    assert s["slug"].startswith("asha-") and oss.showcase(s["slug"]) is None
    assert oss.set_page(True)["slug"] == s["slug"]                # the link never changes
    html = oss_page.render(oss.showcase(s["slug"]))
    assert "Asha R" in html and "Handle empty input" in html and "&lt;b&gt;" in html and "20 December 2026" in html
    assert oss.showcase("asha-000000") is None and oss.showcase("") is None
    oss.edit(w["id"], shown=False)
    assert oss.showcase(s["slug"])["work"] == [] and "Nothing merged yet" in oss_page.render(oss.showcase(s["slug"]))


def test_the_web_routes(github, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from eklavya.webapp import create_app
    c = TestClient(create_app())
    started = []
    monkeypatch.setattr(oss, "begin", lambda job, fn: started.append(job) or True)
    assert c.get("/open-source").status_code == 200 and c.get("/api/open-source").json()["work"] == []
    assert c.post("/api/open-source/look", json={"job": "setup"}).status_code == 200 and started == ["projects"]
    assert c.post("/api/open-source/look", json={"job": "x"}).status_code == 400
    working(github)
    r = c.post("/api/open-source/start", json={"issue": "hello"})
    assert r.status_code == 400 and "full link" in r.json()["detail"]
    github["/repos/acme/engine/pulls/7"] = pr()
    r = c.post("/api/open-source/pr", json={"url": "https://github.com/acme/engine/pull/7", "unaided": True, "id": 1, "github": "asha"})
    assert r.json()["work"][0]["state"] == "sent" and r.json()["settings"]["github"] == "Asha"
    assert c.post("/api/open-source/1/skip", json={}).status_code == 400
    assert c.post("/api/open-source/1/edit", json={"summary": "x"}).json()["work"][0]["summary"] == "x"
    assert c.post("/api/open-source/me", json={"page": True, "name": "Asha"}).json()["settings"]["page"] is True
    assert "Asha" in c.get("/open-source/preview").text and c.get("/made/nobody-123456").status_code == 404
