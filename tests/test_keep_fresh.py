"""On the learner's own computer the app does the daily refresh itself, while it is open."""

import os
import tempfile

os.environ.setdefault("EKLAVYA_HOME", tempfile.mkdtemp(prefix="eklavya-kf-"))

import pytest  # noqa: E402

from eklavya import auth, config, path, path_collect, providers, report, tools, wsclient  # noqa: E402


@pytest.fixture
def learner(monkeypatch, tmp_path):
    monkeypatch.delenv("EKLAVYA_HOME", raising=False)
    monkeypatch.setenv("EKLAVYA_DATA_ROOT", str(tmp_path))
    uid = auth.ensure_local_user()
    config.set_current_home(config.user_home(uid))
    config.ensure_home()
    from eklavya.db import init_db

    init_db()
    monkeypatch.setattr(report, "is_first_run", lambda: False)
    monkeypatch.setattr(providers, "configured_providers", lambda: ["one"])
    monkeypatch.setattr(wsclient, "available", lambda: False)
    calls = []
    monkeypatch.setattr(path_collect, "_for_user", lambda uid, now, dry_run, force: calls.append("daily"))
    monkeypatch.setattr(path_collect, "read_now", lambda i: calls.append(i))
    yield calls
    config._current_home.set(None)


def test_once_a_day_and_new_sources_soon(learner):
    tried: set = set()
    path_collect.catch_up(tried)
    assert learner == []                                   # nothing followed yet
    blog = path.follow("rss", "https://example.com/feed", "A blog", added_by="tutor")
    path_collect.catch_up(tried)
    path_collect.catch_up(tried)
    assert learner == ["daily", blog["id"]]                 # each once
    second = path.follow("rss", "https://example.org/feed", "Another", added_by="tutor")
    path.follow("youtube_channel", "@someone", "Someone", added_by="tutor")
    path_collect.catch_up(tried)
    assert learner == ["daily", blog["id"], second["id"]]   # the channel needs a search connection


def test_waits_for_onboarding_and_survives_a_failure(learner, monkeypatch):
    path.follow("rss", "https://example.com/feed", "A blog", added_by="tutor")
    monkeypatch.setattr(report, "is_first_run", lambda: True)
    path_collect.catch_up(set())
    assert learner == []
    monkeypatch.setattr(report, "is_first_run", lambda: False)
    monkeypatch.setattr(path_collect, "_for_user", lambda *a, **k: 1 / 0)
    path_collect.catch_up(set())                            # logged, not raised


def test_the_tutor_is_told_when_a_source_cannot_be_read(learner, monkeypatch):
    assert "cannot be read here yet" in tools.follow_source("youtube_channel", "@someone", "Someone")
    assert "daily refresh" in tools.follow_source("rss", "https://example.com/feed", "A blog")
    monkeypatch.setattr(wsclient, "available", lambda: True)
    assert "daily refresh" in tools.follow_source("reddit", "r/python", "")
