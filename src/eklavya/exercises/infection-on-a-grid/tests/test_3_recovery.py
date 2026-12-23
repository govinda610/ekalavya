import pytest

from infection.grid import simulate


@pytest.mark.concept("DS&A: recursion, backtracking, intro to graphs & BFS/DFS")
def test_recovery_after_the_sick_days():
    grid = ["#...."]
    assert [simulate(grid, d, sick_days=2)[0] for d in range(5)] == ["#....", "##...", "~##..", "~~##.", "~~~##"]


def test_a_plant_still_infects_on_the_day_it_recovers():
    assert simulate(["#.."], 1, sick_days=1) == ["~#."]
