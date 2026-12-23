# Three tasks in 90 minutes

A freelance network's screen: three separate tasks, one clock that does not pause, and hidden cases that decide. Write your own edge cases; the visible tests are the easy ones.

## Task 1: anagram groups (`src/screen/anagrams.py`)

`group(words)` puts words together that use the same letters equally often. Upper and lower case count as the same, spaces and punctuation are ignored. Groups come in the order in which their first word appeared, words within a group in their original order and spelling. A word that appears twice (same spelling) is listed once. Words without any letter or digit are left out. `words` can hold 200 000 entries.

## Task 2: a query (`src/screen/report.py`)

Tables: `customers(id, name, country)` and `orders(id, customer_id, day, cents, status)`, with `day` as `'2026-03-14'`. Write `TOP_CUSTOMERS`, one SQLite query that returns, for every month and country, the customer with the highest total of `'paid'` orders in that month: `month, country, name, total`. Customers with the same highest total are all returned. Months and countries without paid orders do not appear. Order by month, country, name.

## Task 3: fix the function (`src/screen/billing.py`)

`invoice(lines, coupon, tax_percent)` was written in a hurry, and customers complain. Its docstring says what it should do. Fix it; do not change its parameters.
