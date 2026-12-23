from loader.stream import Stream


def test_together_they_see_everything_once():
    data = list(range(23))
    parts = [list(Stream(data, 4, seed=3).split(r, 3)) for r in range(3)]
    whole = list(Stream(data, 4, seed=3))
    assert parts[0] == whole[0::3] and parts[1] == whole[1::3] and parts[2] == whole[2::3]
