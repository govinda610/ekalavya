from infection.grid import simulate


def test_healthy_again():
    assert [simulate(["#X"], d, sick_days=1, immune_days=2)[0] for d in range(4)] == ["#X", "~X", "~X", ".X"]


def test_it_can_come_back():
    assert [simulate(["#.."], d, sick_days=1, immune_days=1)[0] for d in range(5)] == ["#..", "~#.", ".~#", "..~", "..."]
