"""Sources a server can't read, read on the learner's own computer (deploy/eklavya-fetch-here)."""

import importlib.machinery
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from eklavya import path, path_collect

SCRIPT = Path(__file__).parent.parent / "deploy" / "eklavya-fetch-here"
POSTS = """(via agent Chrome)
- Best strategy to avoid small mistakes?
  https://www.reddit.com/r/leetcode/comments/1ysxvj2/best_strategy/
  (u/tangertale, score 4, 2 comments, 2026-12-24 23:20 UTC)
"""


@pytest.fixture
def home(tmp_path, monkeypatch):
    from eklavya.db import init_db

    monkeypatch.setenv("EKLAVYA_HOME", str(tmp_path))
    init_db()
    return tmp_path


def _script():
    loader = importlib.machinery.SourceFileLoader("fetch_here", str(SCRIPT))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("fetch_here", loader))
    loader.exec_module(module)
    return module


def _follow_with_reddit_blocked():
    path.add_source("reddit", "r/leetcode")
    path.add_source("x", "@karpathy")

    def blocked(*args):
        if args[1] == "r/leetcode":
            raise RuntimeError("Reddit unreadable")
        return ""
    path_collect.refresh_sources(run=blocked)


def test_only_failed_sources_are_asked_for_and_storing_one_clears_its_error(home):
    _follow_with_reddit_blocked()
    (args,) = path_collect.failed_reads()
    assert args == ["social", "r/leetcode", "-n", "15"]
    checked = {s["ref"]: s["last_checked"] for s in path.list_sources()}
    report = path_collect.store_reads([{"args": args, "output": POSTS}, {"args": ["social", "r/unknown", "-n", "15"], "output": POSTS}])
    assert report == [{"source": "r/leetcode", "new": 1, "error": None}]      # a source not followed is ignored
    assert path_collect.failed_reads() == []
    assert {s["ref"]: s["last_checked"] for s in path.list_sources()}["@karpathy"] == checked["@karpathy"]


def test_the_command_lists_and_takes_in_reads(home, monkeypatch):
    from eklavya import cli, path_classify

    monkeypatch.setattr(cli, "_bind_account", lambda user: None)
    monkeypatch.setattr(path_classify, "classify_pending", lambda max_calls: {"classified": 1, "pending": 0})
    _follow_with_reddit_blocked()
    run = CliRunner().invoke
    needed = json.loads(run(cli.app, ["collect-here", "--needed"]).stdout.splitlines()[-1])
    out = run(cli.app, ["collect-here"], input=json.dumps([{"args": needed[0], "output": POSTS}]))
    assert out.exit_code == 0 and "r/leetcode: 1 new" in out.stdout and "sorted 1" in out.stdout


@pytest.mark.parametrize("args,ok", [
    (["social", "r/LocalLLaMA", "-n", "15"], True), (["social", "@karpathy", "-n", "15"], True),
    (["browse", "open", "-n", "15"], False), (["social", "https://mail.google.com", "-n", "15"], False),
    (["social", "r/x; rm -rf ~", "-n", "15"], False), (["social", "@me\n", "-n", "15"], False),
    (["social", "r/x", "--out", "15"], False), (["social", "r/x", "-n", "15", "--extra"], False), ("social", False)])
def test_the_computer_only_reads_subreddits_and_x_accounts(args, ok):
    assert _script().allowed(args) is ok


def test_the_computer_runs_ws_only_for_allowed_reads_and_sends_the_text(monkeypatch, tmp_path):
    fetch, calls = _script(), []
    monkeypatch.setattr(fetch.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)

    def fake_run(cmd, input=None, **kw):
        calls.append((cmd, input))
        out = json.dumps([["social", "r/leetcode", "-n", "15"], ["browse", "open", "https://x.y"]]) if "--needed" in cmd else POSTS
        return fetch.subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")
    monkeypatch.setattr(fetch.subprocess, "run", fake_run)
    assert fetch.main("me@example.com", ["ssh", "server"]) == 0
    assert [c[0] for c in calls[1:]] == [["ws", "social", "r/leetcode", "-n", "15"],
                                         ["ssh", "server", "eklavya-mcp", "me@example.com", "collect-here"]]
    assert json.loads(calls[-1][1]) == [{"args": ["social", "r/leetcode", "-n", "15"], "output": POSTS}]


def test_only_a_youtube_videos_words_may_be_read_besides_posts():
    allowed = _script().allowed
    assert allowed(["transcript", "https://www.youtube.com/watch?v=aircAruvnKk"])
    for bad in (["transcript", "https://evil.example/watch?v=aircAruvnKk"], ["fetch", "https://www.youtube.com/watch?v=aircAruvnKk"],
                ["transcript", "https://www.youtube.com/watch?v=aircAruvnKk --episode x"], ["transcript"]):
        assert not allowed(bad)


def test_captions_become_timed_lines(monkeypatch, tmp_path):
    script = _script()
    events = [{"tStartMs": 65_000, "segs": [{"utf8": "Hello "}, {"utf8": "there"}]}, {"tStartMs": 66_000, "segs": [{"utf8": "\n"}]},
              {"tStartMs": 70_000, "segs": [{"utf8": "again"}]}, {"tStartMs": 99_000, "segs": [{"utf8": "later"}]}, {"tStartMs": 1}]

    def run(cmd, **k):
        Path(cmd[cmd.index("-o") + 1] + ".en-orig.json3").write_text(json.dumps({"events": events}))
        return SimpleNamespace(stderr=said)
    said = ""
    monkeypatch.setattr(script.shutil, "which", lambda name: "/bin/yt-dlp")
    monkeypatch.setattr(script.subprocess, "run", run)
    assert script.captions("https://www.youtube.com/watch?v=aircAruvnKk") == "[1:05] Hello there again\n[1:39] later"
    said = "HTTP Error 429: Too Many Requests"
    with pytest.raises(script.Refused):
        script.captions("https://www.youtube.com/watch?v=aircAruvnKk")
