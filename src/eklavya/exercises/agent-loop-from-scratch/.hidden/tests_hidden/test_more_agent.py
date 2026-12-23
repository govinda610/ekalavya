from agentloop.agent import Agent, Tool
from fakes.model import FakeModel
from tests.kit import answers, make


def test_a_wrapper_put_together_from_pieces():
    r = make(FakeModel([("fetch", {"url": "nested"})], "ok"))[0].run("x")
    assert answers(r)[0].count("</tool_result>") == 1


def test_the_same_calls_with_something_between_are_not_stuck():
    a, b = [("add", {"a": 1, "b": 1})], [("add", {"b": 1, "a": 2})]
    assert make(FakeModel(a, a, b, a, a, "ok"))[0].run("x").stopped == "answer"


def test_argument_order_does_not_hide_a_loop():
    calls = [[("add", {"a": 1, "b": 2})], [("add", {"b": 2, "a": 1})], [("add", {"a": 1, "b": 2})]]
    assert make(FakeModel(*calls, "ok"))[0].run("x").stopped == "stuck"


def test_results_that_are_not_text():
    tool = Tool("t", "", {}, lambda: {"b": [1, None]})
    r = Agent(FakeModel([("t", {})], "ok"), [tool]).run("x")
    assert answers(r) == ['<tool_result name="t">{"b": [1, null]}</tool_result>']


def test_a_result_that_cannot_be_sent_is_an_error_not_a_crash():
    r = Agent(FakeModel([("t", {})], "ok"), [Tool("t", "", {}, lambda: {1, 2})]).run("x")
    assert answers(r)[0].startswith("error:")


def test_one_bad_call_does_not_stop_the_others():
    agent, log = make(FakeModel([("nope", {}), ("add", {"a": 1, "b": 2})], "ok"))
    r = agent.run("x")
    assert len(answers(r)) == 2 and log == [("add", 1, 2)]


def test_two_runs_do_not_share_messages():
    agent, _ = make(FakeModel("one", "two"))
    assert len(agent.run("a").messages) == len(agent.run("b").messages) == 2
