import threading

import pytest

from crawler.crawl import crawl
from fakes.web import FakeWeb, site

A = "http://a.org"


def test_a_long_chain_with_many_idle_workers():
    pages = {f"{A}/{i}": [f"{A}/{i + 1}"] for i in range(200)}
    pages[f"{A}/200"] = []
    assert len(crawl(f"{A}/0", FakeWeb(pages).fetch_links, workers=16)) == 201


def test_a_bug_reaches_the_caller_and_leaves_no_threads():
    before = threading.active_count()

    def fetch(url):
        if url.endswith("/3"):
            raise KeyError("bug")
        return [f"{A}/{i}" for i in range(6)]

    with pytest.raises(KeyError):
        crawl(A, fetch, workers=3)
    assert threading.active_count() == before


def test_a_host_that_only_looks_the_same():
    web = FakeWeb({A: ["http://a.org.evil.com/x", "http://sub.a.org/", A + "/ok"], A + "/ok": []})
    assert crawl(A, web.fetch_links) == {A, A + "/ok"}


def test_one_worker_and_a_broken_start():
    assert len(crawl(A, FakeWeb(site(5)).fetch_links, workers=1)) == 6
    assert crawl(A, FakeWeb({}).fetch_links) == {A}


def test_limit_with_broken_pages_still_counts_loaded_ones():
    web = FakeWeb(site(12), broken=[A + "/0", A + "/1"])
    assert len(crawl(A, web.fetch_links, max_pages=5)) == 5 == sum(web.loads.values())
