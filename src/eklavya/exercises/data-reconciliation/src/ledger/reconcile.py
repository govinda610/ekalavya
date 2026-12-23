from collections.abc import Iterable
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Entry:
    id: str
    day: int            # days since some fixed date
    cents: int
    ref: str = ""


@dataclass
class Outcome:
    matched: list[tuple[str, str]] = field(default_factory=list)      # (shop id, bank id)
    mismatched: list[tuple[str, str]] = field(default_factory=list)   # same reference, different amount
    missing: list[str] = field(default_factory=list)                  # in the shop's ledger only
    unexpected: list[str] = field(default_factory=list)               # on the bank's statement only
    duplicates: list[str] = field(default_factory=list)               # booked again by the bank


def reconcile(shop: Iterable[Entry], bank: Iterable[Entry], window: int = 3) -> Outcome:
    """Compare the two ledgers by the rules in the README."""
    raise NotImplementedError
