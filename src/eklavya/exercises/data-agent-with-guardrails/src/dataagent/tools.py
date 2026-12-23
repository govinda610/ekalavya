GROUPS = ("plan", "country", "month")
MEASURES = ("revenue", "average", "customers")
MIN_CUSTOMERS = 5
HIDDEN = {"group": "other (too few)", "value": None, "customers": None}


class Refused(Exception):
    """The question goes beyond what the assistant may see."""


def summarise(rows: list[dict], measure: str, by: str | None = None, where: dict | None = None) -> list[dict]:
    """Totals over the subscriptions, never about fewer than MIN_CUSTOMERS people."""
    raise NotImplementedError
