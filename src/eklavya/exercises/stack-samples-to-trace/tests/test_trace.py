from profiler.trace import to_events


def test_one_function():
    assert to_events([(1, ["main"]), (2, ["main"]), (3, [])]) == [("start", 1, "main"), ("end", 3, "main")]


def test_inner_calls_come_and_go():
    samples = [(1, ["main"]), (2, ["main", "f", "g"]), (3, ["main", "h"])]
    assert to_events(samples) == [
        ("start", 1, "main"), ("start", 2, "f"), ("start", 2, "g"),
        ("end", 3, "g"), ("end", 3, "f"), ("start", 3, "h")]


def test_the_same_name_deeper_down_is_another_call():
    samples = [(1, ["main", "f"]), (2, ["main", "g", "f"])]
    assert to_events(samples)[2:] == [("end", 2, "f"), ("start", 2, "g"), ("start", 2, "f")]


def test_recursion():
    samples = [(1, ["f"]), (2, ["f", "f"]), (3, ["f"])]
    assert to_events(samples) == [("start", 1, "f"), ("start", 2, "f"), ("end", 3, "f")]


def test_short_blips_can_be_left_out():
    samples = [(1, ["main"]), (2, ["main", "blip"]), (3, ["main", "work"]), (4, ["main", "work"]), (5, ["main"])]
    assert to_events(samples, min_samples=2) == [("start", 1, "main"), ("start", 3, "work"), ("end", 5, "work")]


def test_nothing():
    assert to_events([]) == [] and to_events([(1, [])]) == []
