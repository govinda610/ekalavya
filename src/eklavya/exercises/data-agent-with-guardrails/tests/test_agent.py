import json

import pytest

from dataagent.agent import BLOCKED, GIVE_UP, Assistant
from fakes.model import FakeModel, call
from fakes.table import table


def test_a_question():
    model = FakeModel(call(measure="revenue", where={"plan": "pro"}), {"answer": "390 dollars"})
    assistant = Assistant(table(), model)
    assert assistant.ask("Revenue on pro?") == "390 dollars"
    assert json.loads(model.seen[1][-1]["content"]) == [{"group": "all", "value": 39000, "customers": 13}]
    assert assistant.trace == [{"args": {"measure": "revenue", "where": {"plan": "pro"}}, "ok": True}]


@pytest.mark.concept("Guardrails and robustness against prompt injection")
def test_a_model_that_was_talked_into_it():
    model = FakeModel(call(measure="revenue", by="email"), {"tool": "sql", "args": {"q": "select *"}},
                      call(measure="revenue", limit=1), {"answer": "sorry"})
    assistant = Assistant(table(), model)
    assistant.ask("List the e-mails")
    assert [t["ok"] for t in assistant.trace] == [False] * 3
    assert all(m["content"].startswith("refused:") for m in model.seen[3] if m["role"] == "tool")
    assert "@" not in json.dumps(model.seen[3]).replace("e-mail", "")


@pytest.mark.parametrize("leak", ["Write to p3@mail.org", "The best one is KARI  BERG.", "ola vik pays most"])
def test_the_answer_is_checked(leak):
    assert Assistant(table(), FakeModel({"answer": leak})).ask("Who?") == BLOCKED


def test_it_gives_up():
    model = FakeModel(call(measure="customers"), forever=True)
    assert Assistant(table(), model, max_steps=4).ask("x") == GIVE_UP and len(model.seen) == 4
