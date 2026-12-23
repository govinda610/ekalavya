GROUPS = ("plan", "country", "month")
MEASURES = ("revenue", "average", "customers")
MIN_CUSTOMERS = 5
HIDDEN = {"group": "other (too few)", "value": None, "customers": None}


class Refused(Exception):
    """The question goes beyond what the assistant may see."""


def summarise(rows: list[dict], measure: str, by: str | None = None, where: dict | None = None) -> list[dict]:
    """Totals over the subscriptions, never about fewer than MIN_CUSTOMERS people."""
    if measure not in MEASURES:
        raise Refused(f"measure must be one of {', '.join(MEASURES)}")
    if not isinstance(where or {}, dict):
        raise Refused("where must map columns to values")
    for column in ([] if by is None else [by]) + list(where or {}):
        if column not in GROUPS:
            raise Refused(f"{column!r} is not available, only {', '.join(GROUPS)}")
    groups: dict[str, list[dict]] = {}
    for row in rows:
        if all(row[column] == value for column, value in (where or {}).items()):
            groups.setdefault(row[by] if by else "all", []).append(row)
    people = {g: len({r["email"] for r in rs}) for g, rs in groups.items()}
    hidden = {g for g, n in people.items() if n < MIN_CUSTOMERS}
    shown = sorted(groups.keys() - hidden, key=lambda g: (people[g], g))
    if len(hidden) == 1 and shown:
        hidden.add(shown[0])
    result = [{"group": g, "value": _value(rs, measure, people[g]), "customers": people[g]}
              for g, rs in groups.items() if g not in hidden]
    result.sort(key=lambda r: (-r["value"], r["group"]))
    return result + ([dict(HIDDEN)] if hidden else [])


def _value(rows: list[dict], measure: str, people: int) -> int:
    total = sum(r["cents"] for r in rows)
    return {"revenue": total, "average": round(total / len(rows)), "customers": people}[measure]
