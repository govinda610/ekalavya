from infection.grid import simulate


def test_it_spreads_one_step_a_day():
    grid = ["....", ".#..", "...."]
    assert simulate(grid, 1) == [".#..", "###.", ".#.."]
    assert simulate(grid, 2) == ["###.", "####", "###."]
    assert grid == ["....", ".#..", "...."] and simulate(grid, 0) == grid


def test_immune_plants_block():
    assert simulate(["#X.", "..."], 2) == ["#X.", "##."]
    assert simulate(["#X.", "..."], 9) == ["#X#", "###"]
