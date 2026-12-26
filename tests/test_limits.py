"""Who can ask the model how often, and what a person sees when it can't answer."""
from types import SimpleNamespace

from eklavya import config, providers, webapp


def _request(forwarded="", host="10.0.0.1"):
    return SimpleNamespace(client=SimpleNamespace(host=host), headers={"x-forwarded-for": forwarded} if forwarded else {})


def test_a_made_up_forwarded_address_is_ignored(monkeypatch):
    monkeypatch.setattr(config, "TRUST_PROXY", True)
    assert webapp.client_ip(_request("1.2.3.4, 203.0.113.9")) == "203.0.113.9"
    assert webapp.client_ip(_request()) == "10.0.0.1"


def test_a_shared_host_has_a_daily_limit_and_the_admin_does_not(monkeypatch):
    monkeypatch.setattr(config, "DEPLOYED", True)
    monkeypatch.setattr(config, "DAILY_TURNS", 3)
    monkeypatch.setattr(config, "ADMIN_EMAIL", "owner@example.com")
    assert [bool(webapp._too_many(_request(), "learner@example.com")) for _ in range(4)] == [False, False, False, True]
    assert not any(webapp._too_many(_request(), "owner@example.com") for _ in range(5))


def test_a_missing_or_refused_key_is_said_plainly(monkeypatch):
    monkeypatch.setattr(providers, "configured_providers", lambda: {})
    assert "no model key" in webapp._what_went_wrong(RuntimeError())
    monkeypatch.setattr(providers, "configured_providers", lambda: {"glm": 1})
    refused = RuntimeError()
    refused.status_code = 401
    assert "refused your key" in webapp._what_went_wrong(refused)
    monkeypatch.setattr(config, "DEPLOYED", True)
    assert ".env" not in webapp._what_went_wrong(refused)
