"""AI-enabled interview mode — the imperfect assistant, its logging, and grading.

All offline: the assistant's model call is mocked, so no API key or network is used.
"""

import json
import os
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="eklavya-ai-")
os.environ["EKLAVYA_HOME"] = _TMP
os.environ["EKLAVYA_PROFILE"] = str(Path(_TMP) / "profile.md")

import pytest  # noqa: E402

from eklavya import assist  # noqa: E402
from eklavya.db import init_db  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    from eklavya import config as _cfg  # reset the REAL db (shared across test files)
    db = _cfg.DB_PATH
    if db.exists():
        db.unlink()
    init_db()
    yield


class _Reply:
    def __init__(self, text):
        self.text = text


class _FakeModel:
    """Answers with `text`; asked for a bug to plant, with `edit` (find, replace, why)."""

    def __init__(self, text, edit=None):
        self._text, self._edit = text, edit

    def invoke(self, messages, *args, **kwargs):
        if messages[0][1] == assist._PLANT:
            return _Reply(json.dumps(dict(zip(("find", "replace", "why"), self._edit))) if self._edit else "no idea")
        return _Reply(self._text)


def _mock_model(monkeypatch, text, edit=None):
    monkeypatch.setattr("eklavya.providers.build_chat_model", lambda *a, **k: _FakeModel(text, edit))


CODE = "Here:\n```python\nfor i in range(n):\n    total += i ** 2\n```"


def test_substantive_gate():
    assert assist._substantive("write a function that reverses a list")
    assert assist._substantive("x" * 50)
    assert not assist._substantive("thanks!")
    assert not assist._substantive("what's your name")


def test_help_behavior_logs_plainly(monkeypatch):
    _mock_model(monkeypatch, "Here is a clean solution.")
    out = assist.respond("t1", "hi", behavior="help")
    assert out == "Here is a clean solution."
    from eklavya.db import connect
    row = connect().execute("SELECT behavior, planted_bug FROM ai_assists").fetchone()
    assert row["behavior"] == "help" and row["planted_bug"] is None


def test_a_planted_bug_is_really_in_the_code_the_candidate_gets(monkeypatch):
    _mock_model(monkeypatch, CODE, ("i ** 2", "i * 2", "n=4 gives 12, not 14"))
    out = assist.respond("t1", "write a sum of squares", behavior="plant")
    assert "total += i * 2\n" in out and "**" not in out and "gives 12" not in out
    from eklavya.db import connect
    row = connect().execute("SELECT behavior, planted_bug, reply FROM ai_assists").fetchone()
    assert row["behavior"] == "plant" and row["reply"] == out
    assert "`i * 2`" in row["planted_bug"] and "`i ** 2`" in row["planted_bug"] and "gives 12" in row["planted_bug"]


@pytest.mark.parametrize("text, edit", [
    (CODE, None),                                    # no usable answer
    (CODE, ("j ** 2", "j * 2", "not in the reply")),
    (CODE, ("i", "j", "occurs more than once")),
    (CODE, ("i ** 2", "i  **  2", "changes nothing")),
    ("Think about the boundary.", ("boundary", "middle", "there is no code")),
])
def test_a_bug_that_cannot_be_put_in_is_never_on_record(monkeypatch, text, edit):
    _mock_model(monkeypatch, text, edit)
    assert assist.respond("t1", "write a sum of squares", behavior="plant") == text
    from eklavya.db import connect
    row = connect().execute("SELECT behavior, planted_bug FROM ai_assists").fetchone()
    assert (row["behavior"], row["planted_bug"]) == ("help", None)


def test_review_scopes_to_marked_interview(monkeypatch):
    _mock_model(monkeypatch, "reply A")
    assist.respond("old-thread", "write code", behavior="help")   # a previous interview
    assist.mark_interview("cur-thread")                            # current interview starts
    _mock_model(monkeypatch, CODE, ("range(n)", "range(n - 1)", "off-by-one in the range"))
    assist.respond("cur-thread", "implement pagination", behavior="plant")

    out = assist.review_ai_usage()
    assert "1 assistant exchange" in out                      # only the current thread
    assert "off-by-one" in out and "reply A" not in out


def test_review_empty_when_unused():
    assist.mark_interview("lonely-thread")
    assert "did not use the AI assistant" in assist.review_ai_usage()


def test_forced_plant_after_substantive_asks_without_a_plant(monkeypatch):
    """The guarantee: after enough substantive asks in a thread with NOTHING planted,
    the next substantive reply is forced to plant — so every interview has a bug."""
    # Auto-pick would normally leave this to chance; pin randomness to NEVER plant so we
    # prove the FORCE path (not luck) is what plants the bug.
    monkeypatch.setattr(assist.random, "random", lambda: 0.99)  # >0.50 → always "help"
    _mock_model(monkeypatch, CODE, ("range(n)", "range(n - 1)", "forced subtle off-by-one"))

    for _ in range(assist._FORCE_PLANT_AFTER):
        assert assist._pick_behavior("write a function to do the thing", "t1") == "help"
        assist.respond("t1", "write a function to do the thing")  # auto behavior

    from eklavya.db import connect
    assert connect().execute(
        "SELECT COUNT(*) c FROM ai_assists WHERE thread='t1' AND behavior='plant'"
    ).fetchone()["c"] == 0                                       # nothing planted yet

    # The next substantive ask must be forced to plant despite randomness saying "help".
    assert assist._pick_behavior("implement the pagination helper", "t1") == "plant"
    assist.respond("t1", "implement the pagination helper")      # auto behavior
    bug = connect().execute(
        "SELECT planted_bug FROM ai_assists WHERE thread='t1' AND behavior='plant'"
    ).fetchone()
    assert bug and "off-by-one" in bug["planted_bug"]            # a real bug got planted


def test_forced_plant_surfaces_in_review(monkeypatch):
    """review_ai_usage() must surface the guaranteed bug for the current interview."""
    monkeypatch.setattr(assist.random, "random", lambda: 0.99)   # random never plants
    assist.mark_interview("cur")
    _mock_model(monkeypatch, CODE, ("range(n)", "range(n - 1)", "wrong default value"))
    for _ in range(assist._FORCE_PLANT_AFTER + 1):
        assist.respond("cur", "write the function that solves this")

    out = assist.review_ai_usage()
    assert "1 planted bug" in out
    assert "wrong default value" in out
    assert "assist_id=" in out                                   # stable key for verdicts


def test_record_bug_verdict_is_queryable(monkeypatch):
    monkeypatch.setattr(assist.random, "random", lambda: 0.99)
    assist.mark_interview("cur")
    _mock_model(monkeypatch, CODE, ("range(n)", "range(n - 1)", "inverted boundary check"))
    for _ in range(assist._FORCE_PLANT_AFTER + 1):
        assist.respond("cur", "write code to solve the interview problem")

    from eklavya.db import connect
    assist_id = connect().execute(
        "SELECT id FROM ai_assists WHERE behavior='plant' AND planted_bug IS NOT NULL"
    ).fetchone()["id"]

    msg = assist.record_bug_verdict(assist_id, "caught", "candidate spotted the flipped <=")
    assert "recorded" in msg and "caught" in msg

    row = connect().execute(
        "SELECT bug_verdict, verdict_note FROM ai_assists WHERE id=?", (assist_id,)
    ).fetchone()
    assert row["bug_verdict"] == "caught"                        # persisted, queryable
    assert "flipped" in row["verdict_note"]
    assert "recorded verdict: caught" in assist.review_ai_usage()  # shows in the review


def test_record_bug_verdict_rejects_bad_input(monkeypatch):
    _mock_model(monkeypatch, "clean reply")
    assist.respond("t1", "hi", behavior="help")                  # a non-plant row
    from eklavya.db import connect
    help_id = connect().execute("SELECT id FROM ai_assists").fetchone()["id"]

    assert "unknown verdict" in assist.record_bug_verdict(help_id, "nope")
    assert "no planted bug" in assist.record_bug_verdict(help_id, "caught")
    assert "no assistant exchange" in assist.record_bug_verdict(99999, "caught")


def test_respond_routes_through_fallback_model(monkeypatch):
    """assist.respond must build via fallback.build_fallback_chat_model (sticky-auto,
    no explicit provider) so a transient provider outage fails over instead of
    returning the 'unavailable' note."""
    called = {}

    def spy(provider_key=None, *a, **k):
        called["provider_key"] = provider_key
        return _FakeModel("route reply")

    monkeypatch.setattr("eklavya.fallback.build_fallback_chat_model", spy)
    out = assist.respond("t-fb", "help me", behavior="help")
    assert out == "route reply"
    assert called.get("provider_key") is None    # sticky-auto over configured providers


def test_assist_route(monkeypatch):
    from starlette.testclient import TestClient

    from eklavya.webapp import create_app

    monkeypatch.setattr("eklavya.providers.build_chat_model",
                        lambda *a, **k: _FakeModel("route reply"))
    c = TestClient(create_app())
    r = c.post("/api/assist", json={"thread": "t9", "text": "help me"})
    assert r.status_code == 200 and r.json()["reply"] == "route reply"
