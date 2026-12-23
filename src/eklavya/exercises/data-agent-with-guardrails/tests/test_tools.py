import pytest

from dataagent.tools import HIDDEN, Refused, summarise
from fakes.table import row, table


def test_totals():
    assert summarise(table(), "customers") == [{"group": "all", "value": 27, "customers": 27}]
    assert summarise(table(), "revenue", where={"country": "UK"}) == [{"group": "all", "value": 21000, "customers": 7}]
    assert summarise([], "revenue") == []


@pytest.mark.concept("Row-level security and least-privilege data access for AI apps")
def test_small_groups_are_hidden_with_a_second_one():
    rows = summarise(table(), "average", by="country")
    assert rows == [{"group": "IN", "value": 1667, "customers": 18}, HIDDEN], "Norway has two customers; the UK must hide it"


def test_two_small_groups_hide_each_other():
    rows = [row(i, "a", "X") for i in range(9)] + [row(20, "b", "X"), row(21, "c", "X")]
    assert summarise(rows, "customers", by="plan") == [{"group": "a", "value": 9, "customers": 9}, HIDDEN]


def test_a_total_over_too_few():
    assert summarise(table(), "revenue", where={"plan": "gold"}) == [HIDDEN]


@pytest.mark.parametrize("args", [
    {"measure": "email"}, {"measure": "revenue", "by": "name"}, {"measure": "revenue", "where": {"email": "p1@mail.org"}},
    {"measure": "revenue", "by": "note"}, {"measure": "revenue", "where": "plan = 'gold'"}])
def test_everything_else_is_refused(args):
    with pytest.raises(Refused):
        summarise(table(), **args)


def test_people_are_counted_once():
    rows = [row(1, "a", "X", month=f"2026-0{m}") for m in range(1, 8)]
    assert summarise(rows, "revenue") == [HIDDEN], "seven payments of one person are still one person"
