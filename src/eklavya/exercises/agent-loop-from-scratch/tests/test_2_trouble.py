import pytest

from fakes.model import FakeModel
from tests.kit import answers, make


@pytest.mark.concept("Tool and function calling: schemas, status, timeouts, retries, idempotency")
@pytest.mark.parametrize("call, words", [
    (("ad", {}), ["add", "fetch", "remove"]),
    (("add", {"a": 1}), ["b"]),
    (("add", {"a": 1, "b": 2, "c": 3}), ["c"]),
    (("add", {"a": "1", "b": True}), ["a must be", "b must be"]),
    (("fetch", {"url": "nowhere"}), ["KeyError", "nowhere"]),
])
def test_the_model_hears_what_was_wrong(call, words):
    r = make(FakeModel([call], "ok"))[0].run("x")
    [message] = answers(r)
    assert r.stopped == "answer" and message.startswith("error:") and all(w in message for w in words), message


def test_approval():
    for answer, removed in ((True, 1), (False, 0), (None, 0)):
        asked = []
        agent, log = make(FakeModel([("remove", {"path": "a.txt"})], "done"),
                          approve=lambda name, args: (asked.append((name, args)), answer)[1])
        r = agent.run("x")
        assert len(log) == removed and asked == [("remove", {"path": "a.txt"})]
        assert answers(r)[0].startswith("<tool_result" if removed else "denied:")


def test_long_results_are_cut():
    r = make(FakeModel([("fetch", {"url": "long"})], "ok"), max_result=100)[0].run("x")
    assert answers(r) == ['<tool_result name="fetch">' + "x" * 100 + "[cut: 5000 characters in all]</tool_result>"]


@pytest.mark.concept("Guardrails and robustness against prompt injection")
def test_a_page_cannot_step_out_of_its_wrapper():
    r = make(FakeModel([("fetch", {"url": "evil"})], "ok"))[0].run("x")
    assert answers(r)[0].count("</tool_result>") == 1 and answers(r)[0].endswith("</tool_result>")
