from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from urllib.parse import urldefrag, urlsplit


class LoadError(Exception):
    """The page could not be loaded."""


def clean(url: str) -> str:
    """The address without its #fragment."""
    return urldefrag(url).url


def crawl(start: str, fetch_links, workers: int = 8, max_pages: int | None = None) -> set[str]:
    """Every page of the start page's host that can be reached from it."""
    start = clean(start)
    host = urlsplit(start).netloc
    # only this thread touches `seen`: workers just load pages and hand their links back
    seen = {start}
    if max_pages is not None and max_pages < 1:
        return set()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        loading = {pool.submit(fetch_links, start)}
        while loading:
            done, loading = wait(loading, return_when=FIRST_COMPLETED)
            for page in done:
                try:
                    links = page.result()
                except LoadError:
                    continue
                except BaseException:
                    for other in loading:
                        other.cancel()
                    raise
                for url in map(clean, links):
                    if url not in seen and urlsplit(url).netloc == host and (max_pages is None or len(seen) < max_pages):
                        seen.add(url)
                        loading.add(pool.submit(fetch_links, url))
    return seen
