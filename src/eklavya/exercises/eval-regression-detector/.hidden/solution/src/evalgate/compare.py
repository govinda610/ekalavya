import random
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
    before, after = _by_question(old), _by_question(new)
    common = sorted(before.keys() & after.keys())
    if not common:
        raise ValueError("the two runs have no question in common")
    differences = [_mean(after[q]["scores"]) - _mean(before[q]["scores"]) for q in common]
    observed, n = _mean(differences), len(common)

    rng = random.Random(seed)
    means = sorted(_mean(rng.choices(differences, k=n)) for _ in range(resamples))
    interval = (means[int(0.025 * (resamples - 1))], means[round(0.975 * (resamples - 1))])
    extreme = sum(abs(_mean([d if rng.random() < 0.5 else -d for d in differences])) >= abs(observed) - 1e-12
                  for _ in range(resamples))

    verdict = "worse" if interval[1] < -tolerance else "unclear" if interval[0] < -tolerance else "fine"
    groups: dict[str, list[float]] = {}
    for q, d in zip(common, differences):
        groups.setdefault(after[q]["category"], []).append(d)
    categories = {c: _mean(ds) for c, ds in sorted(groups.items()) if len(ds) >= min_category}
    return Report(
        observed, interval, (extreme + 1) / (resamples + 1), verdict,
        flaky=[q for q in common if any(max(r[q]["scores"]) - min(r[q]["scores"]) >= 0.5 for r in (before, after))],
        unmatched=sorted(before.keys() ^ after.keys()), categories=categories,
        hidden_drop=[c for c, d in categories.items() if d < -category_tolerance] if verdict != "worse" else [])


def _by_question(run: list[dict]) -> dict[str, dict]:
    found: dict[str, dict] = {}
    for row in run:
        if row["question"] in found:
            raise ValueError(f"{row['question']!r} is in one run twice")
        if not row["scores"] or not all(0 <= s <= 1 for s in row["scores"]):
            raise ValueError(f"{row['question']!r} needs scores from 0 to 1")
        found[row["question"]] = row
    return found


def _mean(values: list[float]) -> float:
    return sum(values) / len(values)
