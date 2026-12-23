import copy
import json

import pytest

from fakes.model import FakeModel
from invoices.check import problems
from invoices.extract import ExtractionFailed, extract

TEXT = "Invoice A-1 total 10.00 EUR for 1 x Pen"
GOOD = {"number": "A-1", "currency": "EUR", "total_cents": 1000, "lines": [{"item": "Pen", "qty": 1, "unit_cents": 1000}]}


@pytest.mark.parametrize("change, where", [
    (lambda d: d["lines"][0].update(note="x"), "lines[0].note"),
    (lambda d: d["lines"].append("Pen"), "lines[1]"),
    (lambda d: d.update(lines={"item": "Pen"}), "lines"),
    (lambda d: d["lines"][0].update(unit_cents=-1), "lines[0].unit_cents"),
    (lambda d: d["lines"][0].update(unit_cents=10.0), "lines[0].unit_cents"),
    (lambda d: d["lines"][0].update(item="  "), "lines[0].item"),
    (lambda d: d.update(currency=["EUR"]), "currency"),
    (lambda d: d.update(number=7), "number"),
])
def test_more_shapes(change, where):
    data = copy.deepcopy(GOOD)
    change(data)
    assert [p.split(":")[0] for p in problems(data, TEXT)] == [where]


def test_truth_is_checked_only_when_the_shape_is_right():
    assert [p.split(":")[0] for p in problems({**GOOD, "total_cents": 5, "currency": "X"}, TEXT)] == ["currency"]


def test_no_repairs_allowed():
    model = FakeModel("{}")
    with pytest.raises(ExtractionFailed):
        extract(TEXT, model, repairs=0)
    assert len(model.prompts) == 1


def test_a_list_is_not_an_answer():
    with pytest.raises(ExtractionFailed) as e:
        extract(TEXT, FakeModel("[1, 2]"), repairs=0)
    assert e.value.problems[0].startswith("answer")


def test_free_items_are_allowed():
    data = {"number": "A-1", "currency": "EUR", "total_cents": 0, "lines": [{"item": "Pen", "qty": 1, "unit_cents": 0}]}
    assert json.loads(json.dumps(problems(data, TEXT))) == []
