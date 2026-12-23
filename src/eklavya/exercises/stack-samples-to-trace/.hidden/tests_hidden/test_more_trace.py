import random

from profiler.trace import to_events


def test_events_always_nest_and_rebuild_the_samples():
    rng = random.Random(11)
    for _ in range(100):
        samples = [(t, [rng.choice("abc") for _ in range(rng.randrange(5))]) for t in range(12)]
        stack, at = [], {}
        events = to_events(samples)
        for i, (kind, time, name) in enumerate(events):
            if kind == "start":
                stack.append(name)
            else:
                assert stack.pop() == name
            if i + 1 == len(events) or events[i + 1][1] != time:
                at[time] = list(stack)
        now = []
        for time, expected in samples:
            now = at.get(time, now)
            assert now == expected


def test_a_middle_function_changes():
    samples = [(1, ["a", "b", "c"]), (2, ["a", "x", "c"])]
    assert to_events(samples)[3:] == [("end", 2, "c"), ("end", 2, "b"), ("start", 2, "x"), ("start", 2, "c")]


def test_min_samples_counts_in_a_row_only():
    samples = [(1, ["f"]), (2, []), (3, ["f"]), (4, ["f"]), (5, [])]
    assert to_events(samples, min_samples=2) == [("start", 3, "f"), ("end", 5, "f")]


def test_min_samples_keeps_calls_nested():
    samples = [(1, ["a", "b"]), (2, ["a", "b"]), (3, ["a", "b", "c"]), (4, ["a"]), (5, ["z", "b"]), (6, ["y", "b"])]
    assert to_events(samples, min_samples=2) == [("start", 1, "a"), ("start", 1, "b"), ("end", 4, "b"), ("end", 5, "a")]


def test_the_input_is_left_alone():
    samples = [(1, ["a", "b"]), (2, ["a"])]
    to_events(samples)
    assert samples == [(1, ["a", "b"]), (2, ["a"])]
