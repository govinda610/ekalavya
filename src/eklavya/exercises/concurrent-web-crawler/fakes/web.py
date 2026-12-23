import threading
from collections import Counter

from crawler.crawl import LoadError


class FakeWeb:
    """`pages` maps an address to the links on it. Unknown or `broken` pages raise LoadError.
    With `together=n`, every load waits until n loads are running (or a second has passed), so a
    test can see whether pages really load at the same time."""

    def __init__(self, pages: dict[str, list[str]], broken=(), together: int = 1):
        self.pages, self.broken = pages, set(broken)
        self.loads: Counter = Counter()
        self.most_at_once = 0
        self._now = 0
        self._together = together
        self._changed = threading.Condition()

    def fetch_links(self, url: str) -> list[str]:
        with self._changed:
            self.loads[url] += 1
            self._now += 1
            self.most_at_once = max(self.most_at_once, self._now)
            self._changed.notify_all()
            self._changed.wait_for(lambda: self.most_at_once >= self._together, timeout=1)
        try:
            if url in self.broken or url not in self.pages:
                raise LoadError(url)
            return list(self.pages[url])
        finally:
            with self._changed:
                self._now -= 1


def site(n: int) -> dict[str, list[str]]:
    """A start page linking to n pages that all link to each other's neighbours and back."""
    at = "http://a.org"
    pages = {f"{at}/{i}": [f"{at}/{(i + 1) % n}", f"{at}/{(i * 7) % n}#top", at] for i in range(n)}
    return {at: [f"{at}/{i}" for i in range(n)], **pages}
