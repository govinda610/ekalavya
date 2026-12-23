import pytest

from fakes.model import FakeModel
from tests.kit import answers, make


@pytest.mark.concept("Agent fundamentals and the ReAct reason-act loop")
def test_tools_then_an_answer():
    model = FakeModel([("add", {"a": 2, "b": 3}), ("add", {"a": 1, "b": 1})], "5 and 2")
    agent, log = make(model)
    r = agent.run("add things")
    assert (r.answer, r.stopped, r.steps) == ("5 and 2", "answer", 2) and log == [("add", 2, 3), ("add", 1, 1)]
    assert [m["role"] for m in model.seen[1]] == ["user", "assistant", "tool", "tool"]
    assert model.seen[1][2] == {"role": "tool", "id": "call1", "content": '<tool_result name="add">5</tool_result>'}
    assert model.tools[0]["name"] == "add" and "run" not in model.tools[0]


def test_an_answer_at_once():
    r = make(FakeModel("hello"))[0].run("hi")
    assert r.answer == "hello" and r.steps == 1 and len(r.messages) == 2


def test_limit():
    model = FakeModel([("add", {"a": 1, "b": 1})], [("add", {"a": 2, "b": 1})], [("add", {"a": 3, "b": 1})], "never")
    r = make(model, max_steps=3)[0].run("x")
    assert (r.stopped, r.steps, r.answer) == ("limit", 3, "thinking") and len(answers(r)) == 3


def test_stuck():
    agent, log = make(FakeModel([("add", {"a": 1, "b": 1})], forever=True))
    r = agent.run("x")
    assert (r.stopped, r.steps) == ("stuck", 3) and len(log) == 2 and len(answers(r)) == 3
