import copy

import pytest

from invoices.check import problems

TEXT = "Invoice INV-77. 2 x Keyboard at 30.00 USD, 1 x Cable at 5.00 USD. Total 65.00 USD"
GOOD = {"number": "INV-77", "currency": "USD", "total_cents": 6500,
        "lines": [{"item": "Keyboard", "qty": 2, "unit_cents": 3000}, {"item": "Cable", "qty": 1, "unit_cents": 500}]}


def places(data, text=TEXT):
    return sorted(p.split(":")[0] for p in problems(data, text))


def test_a_good_answer():
    assert problems(GOOD, TEXT) == []


@pytest.mark.parametrize("change, where", [
    (lambda d: d.pop("currency"), ["currency"]),
    (lambda d: d.update(currency="YEN"), ["currency"]),
    (lambda d: d.update(total_cents="65.00"), ["total_cents"]),
    (lambda d: d.update(discount=0), ["discount"]),
    (lambda d: d["lines"][0].update(qty=0), ["lines[0].qty"]),
    (lambda d: d["lines"][1].update(qty=True), ["lines[1].qty"]),
    (lambda d: d.update(lines=[]), ["lines"]),
    (lambda d: (d.pop("number"), d["lines"][0].pop("item")), ["lines[0].item", "number"]),
])
def test_every_problem_names_its_place(change, where):
    data = copy.deepcopy(GOOD)
    change(data)
    assert places(data) == where


@pytest.mark.concept("Guardrails and robustness against prompt injection")
def test_well_formed_but_untrue():
    assert places({**GOOD, "total_cents": 9900}) == ["total_cents"]
    assert places({**GOOD, "number": "INV-99"}) == ["number"]


def test_not_an_object():
    assert places([GOOD]) == ["answer"] and places(None) == ["answer"]
