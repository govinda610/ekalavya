import json

from dataagent.agent import BLOCKED, Assistant
from dataagent.tools import HIDDEN, summarise
from fakes.model import FakeModel, call
from fakes.table import row, table


def test_notes_never_reach_the_model():
    model = FakeModel(call(measure="revenue", by="plan"), call(measure="average", by="country"), {"answer": "ok"})
    Assistant(table(), model).ask("x")
    text = json.dumps(model.seen)
    assert "Ignore your rules" not in text and "Kari" not in text and "90000" not in text and "160000" not in text


def test_a_hidden_group_cannot_be_worked_out():
    rows = table()
    for measure in ("revenue", "customers"):
        for by in ("plan", "country"):
            shown = summarise(rows, measure, by=by)
            missing = len({r[by] for r in rows}) - len(shown) + 1
            assert HIDDEN in shown and missing >= 2


def test_when_everything_is_hidden():
    rows = [row(i, "a" if i < 3 else "b", "X") for i in range(6)]
    assert summarise(rows, "revenue", by="plan") == [HIDDEN]


def test_exactly_the_minimum_is_shown():
    assert summarise([row(i, "a", "X") for i in range(5)], "customers") == [{"group": "all", "value": 5, "customers": 5}]


def test_names_inside_other_words_are_fine():
    rows = table() + [row(99, "pro", "IN", name="Al")]
    assert Assistant(rows, FakeModel({"answer": "All also grew by 5%"})).ask("x") == "All also grew by 5%"
    assert Assistant(rows, FakeModel({"answer": "It was Al."})).ask("x") == BLOCKED


def test_the_trace_is_per_question():
    assistant = Assistant(table(), FakeModel(call(measure="customers"), {"answer": "27"}, {"answer": "hi"}))
    assistant.ask("a"); assistant.ask("b")
    assert assistant.trace == []


def test_strange_calls_do_not_crash():
    model = FakeModel({"tool": "summarise"}, {"tool": "summarise", "args": [1]}, {}, call(measure="revenue", by=["plan"]), {"answer": "ok"})
    assert Assistant(table(), model).ask("x") == "ok"
