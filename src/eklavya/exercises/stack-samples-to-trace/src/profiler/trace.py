Sample = tuple[float, list[str]]
Event = tuple[str, float, str]


def to_events(samples: list[Sample], min_samples: int = 1) -> list[Event]:
    """The start and end events of every call the samples show."""
    raise NotImplementedError
