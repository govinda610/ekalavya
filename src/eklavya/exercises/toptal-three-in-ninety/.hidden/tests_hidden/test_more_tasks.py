import time

from screen.anagrams import group
from screen.billing import invoice
from tests.test_2_report import ask


def test_anagrams_edge_cases_and_speed():
    assert group([]) == [] and group(["", "aab", "abb", "a1", "1a"]) == [["aab"], ["abb"], ["a1", "1a"]]
    start = time.perf_counter()
    assert len(group([f"word{i}" for i in range(200_000)])) < 200_000
    assert time.perf_counter() - start < 3


def test_two_customers_with_the_same_name():
    people = [(1, "Ada", "UK"), (2, "Ada", "UK"), (3, "Bo", "UK")]
    assert ask(people, [(1, "2026-01-01", 3, "paid"), (2, "2026-01-01", 3, "paid"), (3, "2026-01-01", 5, "paid")]) == [
        ("2026-01", "UK", "Bo", 5)]


def test_nothing_paid():
    assert ask([(1, "Ada", "UK")], [(1, "2026-01-01", 3, "open")]) == []


def test_a_coupon_never_goes_below_zero():
    assert invoice([{"cents": 300, "qty": 1}], {"cents": 500, "minimum": 0}, 10) == {"sum": 300, "discount": 300, "tax": 0, "total": 0}


def test_half_cents_are_rounded_up_everywhere():
    assert invoice([{"cents": 25, "qty": 1}], tax_percent=10)["tax"] == 3
    assert invoice([{"cents": 45, "qty": 1}], {"percent": 10})["discount"] == 5
    assert invoice([{"cents": 1, "qty": 1}, {"cents": 1, "qty": 1, "tax_free": True}], {"cents": 1, "minimum": 0}, 100)["tax"] == 0


def test_nothing_bought_and_a_minimum_not_reached():
    assert invoice([], {"percent": 50}, 20) == {"sum": 0, "discount": 0, "tax": 0, "total": 0}
    assert invoice([{"cents": 100, "qty": 1}], {"cents": 50, "minimum": 101})["discount"] == 0
