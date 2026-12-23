from infection.grid import days_until_quiet


def test_quiet_when_everyone_has_it():
    assert days_until_quiet(["#..."]) == 3 and days_until_quiet(["...."]) == 0


def test_quiet_after_the_last_recovery():
    assert days_until_quiet(["#.."], sick_days=2) == 4


def test_going_round_for_ever():
    ring = ["#..", "~X.", "..."]
    assert days_until_quiet(ring, sick_days=1, immune_days=1) is None
