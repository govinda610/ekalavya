from ledger.reconcile import Entry, reconcile


def test_same_reference_is_a_pair():
    out = reconcile([Entry("s1", 1, 500, "A")], [Entry("b1", 30, 500, "A")])
    assert out.matched == [("s1", "b1")] and not out.missing and not out.unexpected


def test_same_reference_with_another_amount():
    out = reconcile([Entry("s1", 1, 500, "A")], [Entry("b1", 1, 450, "A")])
    assert out.mismatched == [("s1", "b1")] and not out.matched


def test_booked_twice_by_the_bank():
    out = reconcile([Entry("s1", 1, 500, "A")], [Entry("b2", 3, 500, "A"), Entry("b1", 2, 500, "A")])
    assert out.matched == [("s1", "b1")] and out.duplicates == ["b2"] and not out.unexpected


def test_without_a_reference_the_closest_date_wins():
    out = reconcile([Entry("s1", 1, 500), Entry("s2", 3, 500)], [Entry("b1", 3, 500)])
    assert out.matched == [("s2", "b1")] and out.missing == ["s1"]


def test_the_bank_never_books_before_the_shop_or_after_the_window():
    out = reconcile([Entry("s1", 10, 500)], [Entry("b1", 9, 500), Entry("b2", 14, 500)], window=3)
    assert out.missing == ["s1"] and out.unexpected == ["b1", "b2"]


def test_two_different_references_never_match():
    out = reconcile([Entry("s1", 1, 500, "A")], [Entry("b1", 1, 500, "B")])
    assert out.missing == ["s1"] and out.unexpected == ["b1"]


def test_one_side_without_a_reference_can_match():
    out = reconcile([Entry("s1", 1, 500, "A")], [Entry("b1", 2, 500)])
    assert out.matched == [("s1", "b1")]
