from infection.grid import simulate


def test_it_takes_two():
    assert simulate(["#.#", "...", "..."], 1, threshold=2) == ["###", "...", "..."]
    assert simulate(["#..", ".#.", "..#"], 1, threshold=2) == ["##.", "###", ".##"]
