# Two ledgers that do not agree

A shop's own ledger and the bank's statement should list the same payments. The bank drops references, books payments a day or two later, and sometimes books one twice. Someone compares them by hand every morning.

## Your job

Write `reconcile` in `src/ledger/reconcile.py` so that every test in `tests/` passes. Run the tests with **Run tests**.

## What is in here

- `src/ledger/reconcile.py`: the `Entry` and `Outcome` types, and the function to write.
- `demo.py`: a short run you can start with **Run file**.

## Rules

1. First match by reference: a shop entry and a bank entry with the same non-empty `ref` are a pair, whatever their dates. If the amounts differ, the pair goes to `mismatched`, otherwise to `matched`.
2. If one side has a reference more than once, only the earliest entry by (date, id) takes part in rule 1; the others are left over and are not matched by any other rule. Left-over bank entries whose reference was already used go to `duplicates`; left-over shop entries go to `missing`.
3. Then match what is left, where at least one of the two has no reference: same amount, and the bank's date is 0 to `window` days after the shop's. The closest dates win; ties go to the earlier shop entry by (date, id), then the earlier bank entry by (date, id).
4. An entry is used at most once.
5. Shop entries never matched go to `missing`; bank entries never matched go to `unexpected`.
6. The result does not depend on the order of the input. Every list is sorted by id (pairs by the shop entry's id).
