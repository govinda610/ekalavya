# The endpoint that got ten times slower

The orders page was fast until last week's release. Small customers notice nothing. Customers with many orders wait for seconds, and whenever the exchange-rate service is slow, every page is slow, even pages that need no exchange rate.

## Your job

Find and fix the causes so that every test in `tests/` passes. The answers must stay the same. Run the tests with **Run tests**.

## What is in here

- `src/orders/api.py`: `OrdersAPI.list_orders`, which builds the page.
- `src/orders/pricing.py`: `Rates`, which caches exchange rates and is shared by all requests.
- `fakes/backend.py`: a fake database and a fake rate service. Time is counted, never waited: each database call costs 5 ms.

## Rules

1. The number of database calls for a page does not depend on how many orders are on it.
2. A page of 50 orders takes at most 20 ms of database time.
3. A slow exchange-rate call for one currency does not hold up requests for a currency that is already cached.
4. A rate is fetched once per currency and then reused. Two requests that need the same missing rate at the same moment cause one call, not two.
5. If the rate service fails, the error reaches the caller, and the next request tries again.
