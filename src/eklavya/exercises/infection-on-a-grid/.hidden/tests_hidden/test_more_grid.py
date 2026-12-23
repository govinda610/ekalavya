from infection.grid import days_until_quiet, simulate


def test_a_starting_recovered_plant_counts_from_day_zero():
    assert [simulate(["~X"], d, immune_days=2)[0] for d in range(3)] == ["~X", "~X", ".X"]
    assert days_until_quiet(["~X"], immune_days=5) == 5 and days_until_quiet(["~X"]) == 0


def test_long_immunity_is_not_mistaken_for_quiet():
    assert days_until_quiet(["#X"], sick_days=10) == 10
    assert days_until_quiet(["#X"], sick_days=10, immune_days=10) == 20


def test_threshold_and_recovery_together():
    assert simulate(["#.#", ".X.", "#.#"], 1, threshold=2, sick_days=1) == ["~#~", "#X#", "~#~"]
    assert days_until_quiet(["#.#", ".X.", "#.#"], threshold=2, sick_days=1) == 2


def test_one_plant_and_empty_rows():
    assert simulate(["#"], 3, sick_days=3) == ["~"] and simulate([], 3) == []


def test_a_bigger_grid():
    grid = ["#" + "." * 29] + ["." * 30] * 29
    assert days_until_quiet(grid) == 58
