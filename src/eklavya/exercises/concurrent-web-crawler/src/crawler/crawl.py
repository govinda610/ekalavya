from urllib.parse import urldefrag


class LoadError(Exception):
    """The page could not be loaded."""


def clean(url: str) -> str:
    """The address without its #fragment."""
    return urldefrag(url).url


def crawl(start: str, fetch_links, workers: int = 8, max_pages: int | None = None) -> set[str]:
    """Every page of the start page's host that can be reached from it."""
    raise NotImplementedError
