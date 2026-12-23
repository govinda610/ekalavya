# A bank, in four levels

One class, four levels, 90 minutes: another common online-assessment shape. Candidates who ran out of time say the last two levels are where merged accounts and past balances meet, so keep a history from the start.

## Your job

Write `Bank` in `src/bank/bank.py`, one level at a time. Run the tests with **Run tests**, or one level with the command `pytest tests/test_level1.py`.

## The bank

Every call starts with `now`, a whole number that never goes down. Amounts are whole and positive.

**Level 1.** `create(now, account)` returns `False` if it exists already. `deposit(now, account, amount)` returns the new balance, or `None` if there is no such account. `transfer(now, source, target, amount)` returns the source's new balance, or `None` if an account is missing, they are the same, or there is not enough money.

**Level 2.** `top_spenders(now, n)` returns up to `n` texts `"account(total)"`: how much money has left each account (transfers out and payments), largest first, then by name. Accounts that spent nothing count as 0.

**Level 3.** `schedule(now, account, amount, delay)` plans a payment for time `now + delay` and returns its name, `"payment1"`, `"payment2"` ... counted over the whole bank, or `None` if there is no such account. Due payments are made before anything else that happens at that time, in the order they are due, then the order they were planned. A payment without enough money is skipped. `cancel(now, account, payment)` returns whether a payment of that account that was still waiting was cancelled.

**Level 4.** `merge(now, first, second)` moves everything of `second` into `first`: money, money spent, waiting payments, history. `second` no longer exists. It returns `False` if either is missing or they are the same. `balance_at(now, account, at)` is the balance after everything that happened up to and including time `at`, or `None` if the account did not exist then. For a merged account the past before the merge is only its own; the other account's old name no longer exists for any question.
