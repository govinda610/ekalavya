"""The review queue (web, terminal, MCP) and the opt-in review-reminder emails.

Offline: a throwaway data root, a test signing secret, and the SMTP send mounted over, so
nothing touches the real accounts or the network.
"""

import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from starlette.testclient import TestClient

NOW = datetime(2026, 12, 6, 4, 0, tzinfo=timezone.utc)


@pytest.fixture
def mu(monkeypatch):
    from eklavya import auth, config, mailer

    root = Path(tempfile.mkdtemp(prefix="eklavya-rev-"))
    monkeypatch.setenv("EKLAVYA_DATA_ROOT", str(root))
    monkeypatch.setenv("EKLAVYA_SECRET_KEY", "test-secret-please-ignore-0123456789abcdef")
    monkeypatch.setenv("EKLAVYA_INSECURE_COOKIES", "1")
    monkeypatch.setenv("SMTP_USER", "bot@example.com")
    monkeypatch.setenv("SMTP_PASS", "dummy-pw-for-tests")
    monkeypatch.setattr(config, "DEPLOYED", True)
    monkeypatch.setattr(config, "PUBLIC_URL", "https://tutor.example.com")
    sent = []
    monkeypatch.setattr(mailer, "_smtp_send", lambda cfg, msg: sent.append(msg))
    auth._fails.clear()
    yield sent
    auth._fails.clear()


def _text(msg):
    return msg.get_body(("plain",)).get_content()


def _in_home(uid, fn):
    from eklavya import config
    from eklavya.db import init_db

    token = config._current_home.set(config.user_home(uid))
    try:
        config.ensure_home()
        init_db()
        return fn()
    finally:
        config._current_home.reset(token)


def _card(concept, due, pillar=""):
    """A spaced-review card due at `due`, optionally with a graded attempt on `pillar`."""
    from eklavya.db import connect

    conn = connect()
    try:
        conn.execute("INSERT INTO cards(ref, due, lapses) VALUES(?, ?, 0)",
                     (concept, due.isoformat(timespec="seconds")))
        if pillar:
            conn.execute("INSERT INTO attempts(confidence, correct, detail, pillar, axis, created_at) "
                         "VALUES(2, 1, ?, ?, 'recall', '2026-11-01 10:00:00')", (concept, pillar))
        conn.commit()
    finally:
        conn.close()


def _user(email, *, opted_in=True, due=("dict ordering",)):
    from eklavya import auth, settings

    uid = auth.create_user(email, "passwordlong1")

    def seed():
        settings.update(review_emails=opted_in, timezone="Asia/Kolkata")
        for i, concept in enumerate(due):
            _card(concept, NOW - timedelta(days=3 - i), pillar="Python Fundamentals")
    _in_home(uid, seed)
    return uid


# --- the queue ------------------------------------------------------------------


def test_queue_is_most_overdue_first_with_track_and_kickoff(mu):
    from eklavya import auth
    from eklavya.scheduling import review_kickoff, review_queue

    uid = auth.create_user("q@example.com", "passwordlong1")

    def check():
        _card("later", datetime.now(timezone.utc) + timedelta(days=2))
        _card("older", datetime.now(timezone.utc) - timedelta(days=4), pillar="DSA")
        _card("newer", datetime.now(timezone.utc) - timedelta(hours=1))
        q = review_queue()
        assert [x["concept"] for x in q] == ["older", "newer"]      # not-yet-due one excluded
        assert q[0]["pillar"] == "DSA" and q[0]["days_overdue"] >= 3
        assert q[1]["pillar"] == ""                                  # gap logged without a drill
        assert "older, newer" in review_kickoff(q) and "exact concept name" in review_kickoff(q)
    _in_home(uid, check)


def test_reviews_slash_lists_and_starts(mu):
    from eklavya import auth
    from eklavya.commands import SEND, handle_slash

    uid = auth.create_user("s@example.com", "passwordlong1")

    def check():
        assert "Nothing is due" in handle_slash("/reviews")
        _card("list comprehensions", datetime.now(timezone.utc) - timedelta(days=1), pillar="Python")
        listing = handle_slash("/reviews")
        assert "list comprehensions (Python)" in listing and "/reviews start" in listing
        started = handle_slash("/reviews start")
        assert started.startswith(SEND) and "list comprehensions" in started
    _in_home(uid, check)


async def test_mcp_review_queue_tool(mu):
    from eklavya import auth

    uid = auth.create_user("m@example.com", "passwordlong1")
    _in_home(uid, lambda: _card("recursion", datetime.now(timezone.utc) - timedelta(days=1)))

    from eklavya import config
    from eklavya.mcp_server import build_server

    token = config._current_home.set(config.user_home(uid))
    try:
        server = build_server()
        out = await server.call_tool("review_queue", {})
        text = str(out)
        assert "recursion" in text and "kickoff" in text
    finally:
        config._current_home.reset(token)


def test_api_reviews_and_reminder_setting(mu):
    from eklavya.webapp import create_app

    client = TestClient(create_app())
    r = client.post("/signup", data={"email": "w@example.com", "password": "passwordlong1"},
                    follow_redirects=False)
    assert r.status_code in (303, 200)
    from eklavya import auth
    auth.approve_user("w@example.com")
    client.post("/login", data={"email": "w@example.com", "password": "passwordlong1"})
    d = client.get("/api/reviews").json()
    assert d["count"] == 0 and d["kickoff"] == ""
    s = client.get("/api/settings").json()
    assert s["email_available"] is True and s["review_emails"] is False
    assert client.put("/api/settings", json={"review_emails": True}).json()["review_emails"] is True


# --- the reminder emails ----------------------------------------------------------


def test_reminders_go_only_to_opted_in_learners_with_reviews_due(mu):
    from eklavya.reminders import send_due_reminders

    _user("alpha@example.com")
    _user("bravo@example.com", opted_in=False)
    _user("charlie@example.com", due=())
    outcomes = dict(send_due_reminders(now=NOW))
    assert outcomes["a***@example.com"].startswith("sent")
    assert outcomes["b***@example.com"] == "skipped: reminders off"
    assert outcomes["c***@example.com"] == "skipped: nothing due"
    assert len(mu) == 1
    msg = mu[0]
    assert msg["To"] == "alpha@example.com" and "1 review due" in msg["Subject"]
    body = _text(msg)
    assert "dict ordering (Python Fundamentals)" in body
    assert "https://tutor.example.com/?reviews=1" in body
    assert "https://tutor.example.com/unsubscribe/reviews?t=" in body


def test_the_reminder_is_designed_and_safe(mu):
    """HTML beside the plain text: same content, escaped, pictures and links on our own address."""
    from eklavya.reminders import send_due_reminders

    uid = _user("look@example.com")
    _in_home(uid, lambda: _card("<b>list</b> & tuple", NOW - timedelta(days=2)))
    send_due_reminders(now=NOW)
    html = mu[0].get_body(("html",)).get_content()
    assert "2 reviews are ready" in html and "dict ordering" in html
    assert "&lt;b&gt;list&lt;/b&gt; &amp; tuple" in html and "<b>list" not in html
    assert "https://tutor.example.com/static/email/reviews.jpg" in html
    assert "https://tutor.example.com/unsubscribe/reviews?t=" in html
    assert mu[0]["List-Unsubscribe"].startswith("<https://tutor.example.com/unsubscribe/reviews?t=")
    assert mu[0]["From"].startswith("Ekalavya <")


def test_email_pictures_exist_and_open_signed_out(mu):
    from eklavya.webapp import create_app

    client = TestClient(create_app())
    for name in ("reviews", "quiet", "path", "digest", "welcome"):
        assert client.get(f"/static/email/{name}.jpg").status_code == 200


def test_a_paper_kept_on_one_computer_is_not_linked():
    from eklavya import emails

    html = emails.path_items([{"title": "Local", "url": "file:///Users/me/a.pdf"},
                              {"title": "Web", "url": "https://www.youtube.com/watch?v=VMj-3S1tku0"}])
    assert "file://" not in html and 'href="https://www.youtube.com/watch?v=VMj-3S1tku0"' in html
    assert "i.ytimg.com/vi/VMj-3S1tku0/" in html


def test_at_most_one_a_day_and_not_after_recent_practice(mu):
    from eklavya.db import connect
    from eklavya.reminders import send_due_reminders

    uid = _user("daily@example.com")
    send_due_reminders(now=NOW)
    again = dict(send_due_reminders(now=NOW + timedelta(hours=5)))
    assert "already reminded today" in again["d***@example.com"]
    assert len(mu) == 1

    def practise():
        conn = connect()
        conn.execute("INSERT INTO attempts(confidence, correct, detail, created_at) VALUES(2, 1, 'x', ?)",
                     ((NOW + timedelta(hours=23)).strftime("%Y-%m-%d %H:%M:%S"),))
        conn.commit()
        conn.close()
    _in_home(uid, practise)
    next_day = dict(send_due_reminders(now=NOW + timedelta(hours=26)))
    assert "practised in the last 12 hours" in next_day["d***@example.com"]
    assert len(mu) == 1


def test_dry_run_sends_nothing(mu):
    from eklavya.reminders import send_due_reminders

    _user("dry@example.com")
    out = dict(send_due_reminders(dry_run=True, now=NOW))
    assert out["d***@example.com"].startswith("would send")
    assert mu == []
    assert dict(send_due_reminders(now=NOW))["d***@example.com"].startswith("sent")  # not marked


def test_unsubscribe_link_works_signed_out_and_rejects_forgeries(mu):
    from eklavya import reminders, settings
    from eklavya.webapp import create_app

    uid = _user("bye@example.com")
    token = reminders.unsubscribe_token(uid)
    assert reminders.uid_from_token(token) == uid
    assert reminders.uid_from_token(token[:-2] + "xx") is None
    assert reminders.uid_from_token(uid) is None

    client = TestClient(create_app())                      # not signed in
    assert client.get("/unsubscribe/reviews?t=forged").status_code == 400
    r = client.get(f"/unsubscribe/reviews?t={token}")
    assert r.status_code == 200 and "reminders are off" in r.text
    assert _in_home(uid, settings.get_review_emails) is False


def test_reminders_cli_runs_with_several_accounts(mu, monkeypatch):
    # The timer runs `eklavya reminders` with no account chosen; it must walk all of them,
    # not stop at "multiple accounts exist and none is designated".
    from typer.testing import CliRunner

    from eklavya.cli import app

    monkeypatch.delenv("EKLAVYA_USER", raising=False)
    from eklavya import settings

    one = _user("one@example.com")
    _in_home(one, lambda: settings.update(email_hour=0))   # the real clock: any hour of day is fine
    _user("two@example.com", opted_in=False)
    out = CliRunner().invoke(app, ["reminders", "--dry-run"])
    assert out.exit_code == 0, out.output
    assert "o***@example.com" in out.output and "would send" in out.output
    assert "t***@example.com" in out.output and "reminders off" in out.output
    assert mu == []


# --- frequency, hour and the gone-quiet note -------------------------------------------


def _practised(uid, when):
    from eklavya.db import connect

    def go():
        conn = connect()
        conn.execute("INSERT INTO attempts(confidence, correct, detail, created_at) VALUES(2, 1, 'x', ?)",
                     (when.strftime("%Y-%m-%d %H:%M:%S"),))
        conn.commit()
        conn.close()
    _in_home(uid, go)


def test_email_waits_for_the_learners_own_hour(mu):
    from eklavya import settings
    from eklavya.reminders import send_due_reminders

    uid = _user("hour@example.com")
    _in_home(uid, lambda: settings.update(email_hour=18))        # 18:00 in India = 12:30 UTC
    assert "before 18:00" in dict(send_due_reminders(now=NOW))["h***@example.com"]
    assert dict(send_due_reminders(now=NOW + timedelta(hours=9)))["h***@example.com"].startswith("sent")


def test_weekly_and_weekday_frequencies(mu):
    from eklavya import settings
    from eklavya.reminders import send_due_reminders

    uid = _user("week@example.com")
    _in_home(uid, lambda: settings.update(email_frequency="weekly"))
    send_due_reminders(now=NOW)
    assert "not due yet" in dict(send_due_reminders(now=NOW + timedelta(days=3)))["w***@example.com"]
    assert dict(send_due_reminders(now=NOW + timedelta(days=7)))["w***@example.com"].startswith("sent")

    _in_home(uid, lambda: settings.update(email_frequency="weekdays"))
    saturday = datetime(2026, 12, 19, 5, 0, tzinfo=timezone.utc)
    assert "weekend" in dict(send_due_reminders(now=saturday))["w***@example.com"]


def test_gone_quiet_note_goes_once_per_lapse(mu):
    from eklavya.reminders import send_due_reminders

    uid = _user("quiet@example.com", due=())
    _practised(uid, NOW - timedelta(days=5))
    first = dict(send_due_reminders(now=NOW))["q***@example.com"]
    assert first.startswith("sent") and "5 days" in first
    assert "haven't practised in 5 days" in _text(mu[-1])
    later = dict(send_due_reminders(now=NOW + timedelta(days=2)))["q***@example.com"]
    assert later == "skipped: nothing due"                       # same lapse: never repeated
    assert len(mu) == 1


def test_one_email_carries_reviews_and_quiet_and_kinds_switch_off(mu):
    from eklavya import settings
    from eklavya.reminders import send_due_reminders

    uid = _user("both@example.com")
    _practised(uid, NOW - timedelta(days=6))
    send_due_reminders(now=NOW)
    body = _text(mu[-1])
    assert "haven't practised in 6 days" in body and "ready for review" in body and len(mu) == 1

    uid2 = _user("off@example.com")
    _in_home(uid2, lambda: settings.update(email_kinds={"reviews": False, "quiet": False}))
    assert dict(send_due_reminders(now=NOW))["o***@example.com"] == "skipped: nothing due"


def test_settings_reject_bad_email_values(mu):
    from eklavya import settings

    uid = _user("bad@example.com")
    out = _in_home(uid, lambda: settings.update(email_frequency="hourly", email_hour=40,
                                                email_kinds={"spam": True, "quiet": False}))
    assert out["email_frequency"] == "daily" and out["email_hour"] == 9
    assert out["email_kinds"] == {"reviews": True, "quiet": False, "next": True, "digest": True}



def test_the_email_carries_the_path_and_a_weekly_digest(mu):
    import json

    from eklavya import path, settings
    from eklavya.db import connect
    from eklavya.reminders import send_due_reminders

    uid = _user("pathy@example.com", due=())

    def seed():
        conn = connect()
        conn.execute("INSERT OR IGNORE INTO pillars(name, seq) VALUES('Transformers', 0)")
        conn.commit()
        conn.close()
        path.save_projects([{"name": "full_control", "rank": 1, "horizon": "now"}])
        src = path.add_source("youtube_playlist", "PL1")
        path.add_items(src["id"], [{"kind": "video", "external_id": "v1", "title": "Looped transformers", "minutes": 20}]
                       + [{"kind": "video", "external_id": f"w{i}", "title": f"Later video {i}"} for i in range(3)])
        conn = connect()
        conn.execute("UPDATE path_items SET pillars = ?, projects = ?, classified_at = '2026-12-05 00:00:00', "
                     "created_at = '2026-12-05 00:00:00'", (json.dumps(["Transformers"]), json.dumps(["full_control"])))
        conn.commit()
        conn.close()
        settings.update(email_kinds={"quiet": False})
    _in_home(uid, seed)
    out = dict(send_due_reminders(now=NOW))["p***@example.com"]
    assert out.startswith("sent: Next on your Path: Looped transformers")
    body = _text(mu[-1])
    assert "Next on your Path:" in body and "for full_control" in body and "/feed" in body
    assert body.count("Looped transformers") == 1                             # the digest doesn't repeat it
    assert "Your week in the field" in body                                   # first digest goes out
    later = dict(send_due_reminders(now=NOW + timedelta(days=1)))["p***@example.com"]
    assert later.startswith("sent") and "week in the field" not in _text(mu[-1])   # weekly, not daily
