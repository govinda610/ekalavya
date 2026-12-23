import random

from credits.ledger import CreditLedger


def slow(grants, charges, until):
    left, owed = {g[0]: g[1] for g in grants}, 0
    for time, _, amount in sorted((t, i, a) for i, (a, t) in enumerate(charges) if t <= until):
        for gid, _, start, end in sorted(grants, key=lambda g: (g[3], g[0])):
            if start <= time < end:
                paid = min(amount, left[gid]); left[gid] -= paid; amount -= paid
        owed += amount
    return {g[0]: left[g[0]] for g in grants if g[2] <= until < g[3] and left[g[0]]}, owed


def test_against_a_slow_and_simple_version():
    rng = random.Random(3)
    for _ in range(150):
        c, grants, charges = CreditLedger(), [], []
        for i in range(rng.randrange(1, 7)):
            start = rng.randrange(20)
            grants.append((f"g{i}", rng.randrange(1, 30), start, start + rng.randrange(1, 15)))
        for _ in range(rng.randrange(8)):
            charges.append((rng.randrange(1, 25), rng.randrange(30)))
        todo = [("g", g) for g in grants] + [("c", ch) for ch in charges]
        rng.shuffle(todo)
        charges = [x for kind, x in todo if kind == "c"]
        for kind, x in todo:
            c.grant(*x) if kind == "g" else c.charge(*x)
        for t in range(0, 36, 5):
            assert (c.remaining(t), c.owed(t)) == slow(grants, charges, t)


def test_same_expiry_the_lower_id_pays():
    c = CreditLedger()
    c.grant("b", 5, 0, 9); c.grant("a", 5, 1, 9); c.charge(5, 3)
    assert c.remaining(3) == {"b": 5}


def test_a_long_history_is_quick():
    c = CreditLedger()
    for i in range(20_000):
        c.grant(f"g{i}", 10, i, i + 50)
        c.charge(7, i)
    assert c.balance(19_999) > 0 and c.owed(19_999) == 0
