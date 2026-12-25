"""Forgotten passwords: ask by email, follow a one-hour single-use link, choose a new password."""

import re
import tempfile
import time

import pytest

from eklavya import auth, config, mailer, ratelimit

OLD, NEW = "correcthorse10", "batterystaple11"


@pytest.fixture
def sent(monkeypatch):
    monkeypatch.setattr(config, "DEPLOYED", True)
    monkeypatch.setattr(config, "PUBLIC_URL", "https://tutor.example")
    monkeypatch.setenv("EKLAVYA_SECRET_KEY", "test-secret-please-ignore-0123456789abcdef")
    monkeypatch.setenv("EKLAVYA_INSECURE_COOKIES", "1")
    monkeypatch.setenv("EKLAVYA_DATA_ROOT", tempfile.mkdtemp(prefix="eklavya-reset-root-"))
    monkeypatch.setenv("SMTP_USER", "a@b.example")
    monkeypatch.setenv("SMTP_PASS", "x")
    monkeypatch.setattr(ratelimit, "_buckets", {})
    out = []
    monkeypatch.setattr(mailer, "_smtp_send", lambda cfg, msg: out.append(msg))
    return out


def _client():
    from starlette.testclient import TestClient

    from eklavya.webapp import create_app
    return TestClient(create_app(), follow_redirects=False)


def _link(msg):
    return re.search(r"https://tutor\.example(/reset\?token=\S+)", msg.get_body(("plain",)).get_content())[1]


def _token(link):
    return link.split("token=")[1]


def test_the_whole_way_from_forgotten_to_logged_in(sent):
    c = _client()
    uid = auth.create_user("a@x.dev", OLD)
    r = c.post("/forgot", data={"email": " A@X.dev "})
    assert r.status_code == 303 and "/forgot?notice=" in r.headers["location"]
    assert [m["To"] for m in sent] == ["a@x.dev"]
    link = _link(sent[0])
    assert c.get(link).status_code == c.get(link).status_code == 200      # a mail scanner opening it uses nothing up
    assert "error=" in c.post("/reset", data={"token": _token(link), "password": "short"}).headers["location"]
    assert auth.verify_login("a@x.dev", OLD) == uid
    assert "/login?notice=" in c.post("/reset", data={"token": _token(link), "password": NEW}).headers["location"]
    assert auth.verify_login("a@x.dev", OLD) is None and auth.verify_login("a@x.dev", NEW) == uid
    # used once: neither opening it nor posting to it works again
    assert "/forgot?error=" in c.get(link).headers["location"]
    assert "/forgot?error=" in c.post("/reset", data={"token": _token(link), "password": "somethingelse1"}).headers["location"]
    assert auth.verify_login("a@x.dev", NEW) == uid


def test_the_answer_never_says_whether_an_account_exists(sent):
    c = _client()
    auth.create_user("a@x.dev", OLD)
    auth.create_user("waiting@x.dev", OLD, status="pending")
    answers = {c.post("/forgot", data={"email": e}).headers["location"] for e in ("a@x.dev", "nobody@x.dev", "waiting@x.dev")}
    assert len(answers) == 1 and [m["To"] for m in sent] == ["a@x.dev"]


def test_the_link_ignores_the_host_a_visitor_claims(sent):
    c = _client()
    auth.create_user("a@x.dev", OLD)
    c.post("/forgot", data={"email": "a@x.dev"}, headers={"host": "evil.example"})
    assert "evil.example" not in sent[0].as_string() and _link(sent[0])


def test_forged_expired_and_borrowed_tokens_are_refused(sent, monkeypatch):
    from eklavya.middleware import _signer
    _client()
    uid = auth.create_user("a@x.dev", OLD)
    token = auth.reset_token(uid)
    assert auth.uid_from_reset_token(token) == uid
    for bad in ("", "x", token[:-2] + "zz", _signer().sign(uid.encode()).decode()):   # a session cookie is not a reset link
        assert auth.uid_from_reset_token(bad) is None
    later = time.time() + auth.RESET_MAX_AGE + 5
    monkeypatch.setattr(time, "time", lambda: later)
    assert auth.uid_from_reset_token(token) is None


def test_changing_the_password_signs_out_other_devices(sent, monkeypatch):
    phone, laptop, other = _client(), _client(), _client()
    uid = auth.create_user("a@x.dev", OLD)
    auth.create_user("b@x.dev", OLD)
    phone.post("/login", data={"email": "a@x.dev", "password": OLD})
    other.post("/login", data={"email": "b@x.dev", "password": OLD})
    assert phone.get("/api/config").status_code == other.get("/api/config").status_code == 200
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 2)
    auth.set_password(uid, NEW)
    assert phone.get("/api/config").status_code == 401
    assert other.get("/api/config").status_code == 200
    laptop.post("/login", data={"email": "a@x.dev", "password": NEW})
    assert laptop.get("/api/config").status_code == 200


def test_a_learner_is_not_flooded_and_a_locked_out_one_gets_back_in(sent):
    c = _client()
    auth.create_user("a@x.dev", OLD)
    for _ in range(auth.MAX_FAILS):
        c.post("/login", data={"email": "a@x.dev", "password": "wrong"})
    for _ in range(5):
        c.post("/forgot", data={"email": "a@x.dev"})
    assert len(sent) == 3
    assert "error=" in c.post("/forgot", data={"email": "a@x.dev"}).headers["location"]
    c.post("/reset", data={"token": _token(_link(sent[0])), "password": NEW})
    assert c.post("/login", data={"email": "a@x.dev", "password": NEW}).headers["location"] == "/"


def test_without_email_set_up_it_says_so(sent, monkeypatch):
    monkeypatch.delenv("SMTP_PASS")
    auth.create_user("a@x.dev", OLD)
    r = _client().post("/forgot", data={"email": "a@x.dev"})
    assert "/forgot?error=" in r.headers["location"] and not sent
