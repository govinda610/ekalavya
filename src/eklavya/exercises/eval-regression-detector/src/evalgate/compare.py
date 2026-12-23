from dataclasses import dataclass, field


@dataclass
class Report:
    difference: float
    interval: tuple[float, float]
    p_value: float
    verdict: str                                    # "fine", "unclear" or "worse"
    flaky: list[str] = field(default_factory=list)
    unmatched: list[str] = field(default_factory=list)
    categories: dict[str, float] = field(default_factory=dict)
    hidden_drop: list[str] = field(default_factory=list)


def compare(old: list[dict], new: list[dict], tolerance: float = 0.02, category_tolerance: float = 0.1,
            min_category: int = 5, resamples: int = 2000, seed: int = 0) -> Report:
    """Compare two evaluation runs over the same questions."""
    raise NotImplementedError
