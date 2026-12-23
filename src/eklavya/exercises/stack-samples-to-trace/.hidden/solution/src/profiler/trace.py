Sample = tuple[float, list[str]]
Event = tuple[str, float, str]


def to_events(samples: list[Sample], min_samples: int = 1) -> list[Event]:
    """The start and end events of every call the samples show."""
    calls = []                       # [start, end or None, name, samples seen, depth]
    running: list[list] = []
    for time, stack in samples:
        same = 0
        while same < min(len(stack), len(running)) and stack[same] == running[same][2]:
            same += 1
        for call in running[same:]:
            call[1] = time
        del running[same:]
        for depth in range(same, len(stack)):
            running.append([time, None, stack[depth], 0, depth])
            calls.append(running[-1])
        for call in running:
            call[3] += 1
    events = []
    for start, end, name, seen, depth in calls:
        # a call is never seen more often than the calls around it, so this also drops what is inside
        if seen >= min_samples:
            events.append((start, 1, depth, ("start", start, name)))
            if end is not None:
                events.append((end, 0, -depth, ("end", end, name)))
    events.sort(key=lambda e: e[:3])
    return [event for *_, event in events]
