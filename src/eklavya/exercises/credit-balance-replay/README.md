# Which credits were spent?

Customers get grants of API credits. Each grant can be used from its start time until it expires. Usage is charged as it happens, but events reach your service late and out of order, and support needs to know the balance at any past moment.

## Your job

Write `CreditLedger` in `src/credits/ledger.py` so that every test in `tests/` passes. Run the tests with **Run tests**.

## Rules

1. `grant(grant_id, amount, start, end)`: credits that can be used at times `start <= t < end`. `charge(amount, time)`: credits used at `time`. Calls may come in any order of time. Everything is a whole number.
2. A charge is paid from the grants usable at its time, the one that expires first pays first; if two expire together, the lower `grant_id`. One charge can use several grants.
3. If the usable grants cannot pay all of a charge, they pay what they can and the rest is owed. What is owed is never paid back by later grants.
4. Charges are worked through in order of time; at the same time, in the order they were recorded.
5. `balance(time)` is the sum left in the grants usable at `time`, after every charge with a time up to and including `time`. `remaining(time)` is the same per grant, `{grant_id: left}`, without empty ones.
6. `owed(time)` is everything unpaid up to and including `time`.
7. Asking must not change anything: the same question gives the same answer until something new is recorded.
