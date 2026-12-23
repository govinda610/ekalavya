# A crawler that is quick and polite

The classic phone-screen task: crawl a site, then make it concurrent, then make it behave. `fetch_links(url)` blocks while a page loads, so threads help.

## Your job

Write `crawl` in `src/crawler/crawl.py` so that every test in `tests/` passes. Run the tests with **Run tests**.

## What is in here

- `src/crawler/crawl.py`: `crawl`, to write, and `clean`, which is done.
- `fakes/web.py`: a fake web that records every load, how many ran at once, and can make pages fail.

## Rules

1. `crawl(start, fetch_links, workers=8, max_pages=None)` returns the set of every address reachable from `start` on the same host, `start` included. Other hosts are never loaded.
2. Addresses that differ only in their `#fragment` are the same page. The set contains addresses without fragments.
3. No page is loaded twice, whatever the threads do.
4. Up to `workers` pages load at the same time, and all workers are used when there is enough to do.
5. A page whose load raises `LoadError` still counts as found; its links are unknown. The crawl goes on.
6. At most `max_pages` pages are loaded, if it is given; the set then holds exactly the loaded pages.
7. When `crawl` returns, all its threads have finished. Any other exception is raised to the caller, after the threads have stopped.
