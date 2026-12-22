"""Learners can always change their own goals: edit text, date or horizon, mark one done, set one
aside, or add one, from the profile page; and a brand-new account starts with the tutor told what
onboarding still has to collect (a vision and priorities)."""

import os
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="eklavya-goals-")
os.environ["EKLAVYA_HOME"] = _TMP
os.environ["EKLAVYA_PROFILE"] = str(Path(_TMP) / "profile.md")

import pytest  # noqa: E402

from eklavya.db import init_db  # noqa: E402


@pytest.fixture
def client():
    from starlette.testclient import TestClient

    from eklavya import config
    from eklavya.webapp import create_app

    if config.DB_PATH.exists():
        config.DB_PATH.unlink()
    init_db()
    return TestClient(create_app())


def test_add_edit_finish_and_set_aside_goals(client):
    r = client.post("/api/goals", json={"horizon": "short", "text": "Solve 50 LeetCode mediums", "deadline": "2099-03-31"})
    assert r.json()["ok"]
    client.post("/api/goals", json={"horizon": "vision", "text": "Build my own company"})
    goals = client.get("/api/goals").json()["goals"]
    assert [g["horizon"] for g in goals] == ["vision", "short"]
    short = goals[1]
    assert short["deadline"] == "2099-03-31" and short["passed"] is False

    r = client.put(f"/api/goals/{short['id']}", json={"text": "Solve 80 LeetCode mediums", "deadline": "2099-06"})
    assert r.json() == {"ok": True, "message": "Saved."}
    g = [x for x in client.get("/api/goals").json()["goals"] if x["id"] == short["id"]][0]
    assert g["text"] == "Solve 80 LeetCode mediums" and g["deadline"] == "2099-06"

    r = client.put(f"/api/goals/{short['id']}", json={"deadline": "2001-01-01"})   # a past date is refused
    assert "date" in r.json()["message"]
    assert [x for x in client.get("/api/goals").json()["goals"] if x["id"] == short["id"]][0]["deadline"] == "2099-06"

    assert client.post(f"/api/goals/{short['id']}/status", json={"status": "met"}).json()["ok"]
    assert [g["horizon"] for g in client.get("/api/goals").json()["goals"]] == ["vision"]
    vision = client.get("/api/goals").json()["goals"][0]
    assert client.post(f"/api/goals/{vision['id']}/status", json={"status": "dropped"}).json()["ok"]
    assert client.get("/api/goals").json()["goals"] == []

    from eklavya.db import connect
    conn = connect()
    kept = {r["status"] for r in conn.execute("SELECT status FROM goals")}
    conn.close()
    assert kept == {"met", "dropped"}                       # nothing deleted


def test_bad_goal_edits_are_refused_plainly(client):
    assert client.post("/api/goals", json={"text": "   "}).json()["ok"] is False
    assert client.put("/api/goals/999", json={"text": "x"}).json()["ok"] is False
    client.post("/api/goals", json={"horizon": "short", "text": "Learn Python"})
    gid = client.get("/api/goals").json()["goals"][0]["id"]
    assert client.post(f"/api/goals/{gid}/status", json={"status": "deleted"}).json()["ok"] is False
    assert client.put(f"/api/goals/{gid}", json={"horizon": "someday"}).json()["ok"] is False


def test_profile_page_has_the_goal_editor(client):
    html = client.get("/profile").text
    assert "+ Add a goal" in html and "loadGoals()" in html and "Set aside" in html


def test_a_new_account_that_skipped_vision_and_priorities_is_asked_for_them(monkeypatch):
    from starlette.testclient import TestClient

    from eklavya import auth, config, report
    from eklavya.webapp import create_app

    monkeypatch.setattr(config, "DEPLOYED", True)
    monkeypatch.setenv("EKLAVYA_SECRET_KEY", "test-secret-please-ignore-0123456789abcdef")
    monkeypatch.setenv("EKLAVYA_INSECURE_COOKIES", "1")
    monkeypatch.setenv("EKLAVYA_DATA_ROOT", tempfile.mkdtemp(prefix="eklavya-newacct-"))
    c = TestClient(create_app())
    c.post("/signup", data={"email": "wife@eklavya.dev", "password": "correcthorse10"})
    uid = auth.verify_login("wife@eklavya.dev", "correcthorse10")
    assert uid
    assert c.get("/api/goals").json() == {"goals": []}       # her own, empty, store
    config.set_current_home(config.user_home(uid))
    assert report.saved_onboarding_block() == ""             # before onboarding: onboarding asks for it all
    # onboarding saved a goal but missed the vision and the priorities: the next chat is told so
    c.post("/api/goals", json={"horizon": "short", "text": "Get comfortable with Python"})
    block = report.saved_onboarding_block()
    assert "vision: none saved yet" in block and "priorities: none set yet" in block


def test_feed_does_not_claim_to_prepare_cards_when_nothing_is_followed(client, monkeypatch):
    from eklavya import wsclient

    monkeypatch.setattr(wsclient, "available", lambda: True)
    d = client.get("/api/feed").json()
    assert d["cards"] == [] and d["preparing"] is False
