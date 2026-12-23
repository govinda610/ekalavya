from bank.bank import Bank


def test_top_spenders():
    b = Bank()
    for name in ("cy", "al", "bo"):
        b.create(1, name); b.deposit(1, name, 100)
    b.transfer(2, "bo", "al", 40)
    assert b.top_spenders(3, 2) == ["bo(40)", "al(0)"]
    b.transfer(4, "al", "cy", 40)
    assert b.top_spenders(5, 5) == ["al(40)", "bo(40)", "cy(0)"]
