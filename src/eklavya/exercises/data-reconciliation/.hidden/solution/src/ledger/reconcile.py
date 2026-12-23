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
    out = Outcome()
    shop, bank = sorted(shop, key=_age), sorted(bank, key=_age)
    shop_refs, shop_left = _first_by_ref(shop)
    bank_refs, bank_left = _first_by_ref(bank)
    for ref, s in shop_refs.items():
        b = bank_refs.pop(ref, None)
        if b is None:
            continue
        (out.matched if s.cents == b.cents else out.mismatched).append((s.id, b.id))
    used_shop = {pair[0] for pair in out.matched + out.mismatched}
    out.duplicates = [e.id for e in bank_left]
    out.missing = [e.id for e in shop_left]
    open_shop = [e for e in shop if e.id not in used_shop and e not in shop_left]
    open_bank = list(bank_refs.values()) + [e for e in bank if not e.ref]

    by_amount: dict[int, list[Entry]] = {}
    for b in open_bank:
        by_amount.setdefault(b.cents, []).append(b)
    pairs = [(b.day - s.day, _age(s), _age(b), s, b) for s in open_shop for b in by_amount.get(s.cents, [])
             if 0 <= b.day - s.day <= window and not (s.ref and b.ref)]
    done_shop, done_bank = set(), set()
    for _, _, _, s, b in sorted(pairs, key=lambda p: p[:3]):
        if s.id not in done_shop and b.id not in done_bank:
            done_shop.add(s.id)
            done_bank.add(b.id)
            out.matched.append((s.id, b.id))
    out.missing += [s.id for s in open_shop if s.id not in done_shop]
    out.unexpected = [b.id for b in open_bank if b.id not in done_bank]
    for each in (out.matched, out.mismatched, out.missing, out.unexpected, out.duplicates):
        each.sort()
    return out


def _age(e: Entry) -> tuple[int, str]:
    return (e.day, e.id)


def _first_by_ref(entries: list[Entry]) -> tuple[dict[str, Entry], list[Entry]]:
    """The earliest entry of every reference, and the later ones that repeat it."""
    first, later = {}, []
    for e in entries:
        if e.ref:
            if e.ref in first:
                later.append(e)
            else:
                first[e.ref] = e
    return first, later
