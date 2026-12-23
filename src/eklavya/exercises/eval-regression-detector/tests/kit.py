def run(scores: dict, category=lambda q: "all") -> list[dict]:
    """{"q1": 1.0 or [1.0, 0.0]} as a run."""
    return [{"question": q, "category": category(q), "scores": s if isinstance(s, list) else [s]} for q, s in scores.items()]


def level(n: int, share: float, offset: int = 0) -> dict:
    """n questions of which this share pass."""
    return {f"q{i:03}": float((i + offset) % n < share * n) for i in range(n)}
