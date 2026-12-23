import random

from ledger.reconcile import Entry, reconcile


def test_the_input_order_does_not_matter_and_nothing_is_lost():
    rng = random.Random(7)
    for _ in range(60):
        shop = [Entry(f"s{i}", rng.randrange(6), rng.choice([100, 200]), rng.choice(["", "", "A", "B"])) for i in range(7)]
        bank = [Entry(f"b{i}", rng.randrange(9), rng.choice([100, 200]), rng.choice(["", "", "A", "C"])) for i in range(7)]
        first = reconcile(shop, bank)
        for _ in range(3):
            rng.shuffle(shop); rng.shuffle(bank)
            assert reconcile(shop, bank) == first
        pairs = first.matched + first.mismatched
        assert sorted([p[0] for p in pairs] + first.missing) == sorted(e.id for e in shop)
        assert sorted([p[1] for p in pairs] + first.unexpected + first.duplicates) == sorted(e.id for e in bank)


def test_ties_go_to_the_earlier_entries():
    out = reconcile([Entry("s2", 1, 5), Entry("s1", 1, 5)], [Entry("b2", 1, 5)])
    assert out.matched == [("s1", "b2")] and out.missing == ["s2"]


def test_a_closer_pair_is_taken_before_an_earlier_one():
    out = reconcile([Entry("s1", 1, 5), Entry("s2", 2, 5)], [Entry("b1", 2, 5), Entry("b2", 4, 5)])
    assert out.matched == [("s1", "b2"), ("s2", "b1")]


def test_a_repeated_shop_reference_is_missing_and_not_matched_by_amount():
    out = reconcile([Entry("s1", 1, 5, "A"), Entry("s2", 2, 5, "A")], [Entry("b1", 1, 5, "A"), Entry("b2", 2, 5)])
    assert out.matched == [("s1", "b1")] and out.missing == ["s2"] and out.unexpected == ["b2"]


def test_generators_are_fine():
    assert reconcile((e for e in [Entry("s", 1, 5)]), (e for e in [Entry("b", 1, 5)])).matched == [("s", "b")]
