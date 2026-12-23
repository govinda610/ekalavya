import threading

import pytest

from crawler.crawl import crawl
from fakes.web import FakeWeb, site

A = "http://a.org"


def test_follows_links_on_the_same_host_only():
    web = FakeWeb({A: [A + "/x", "http://b.org/y"], A + "/x": [A, A + "/z"], A + "/z": [], "http://b.org/y": []})
    assert crawl(A, web.fetch_links) == {A, A + "/x", A + "/z"}
    assert "http://b.org/y" not in web.loads


def test_fragments_are_the_same_page():
    web = FakeWeb({A: [A + "/x#one", A + "/x#two", A + "#top"], A + "/x": []})
    assert crawl(A + "#start", web.fetch_links) == {A, A + "/x"}
    assert web.loads[A + "/x"] == 1 and web.loads[A] == 1


@pytest.mark.concept("Python concurrency: GIL mechanics, threading, multiprocessing, asyncio event loop, concurrent.futures")
def test_pages_load_at_the_same_time_but_never_too_many():
    web = FakeWeb(site(20), together=5)
    assert len(crawl(A, web.fetch_links, workers=5)) == 21
    assert web.most_at_once == 5, f"at most {web.most_at_once} pages were loading at once, 5 workers were allowed"


def test_no_page_is_loaded_twice():
    web = FakeWeb(site(60))
    crawl(A, web.fetch_links, workers=16)
    assert max(web.loads.values()) == 1


def test_a_broken_page_does_not_stop_the_crawl():
    web = FakeWeb({A: [A + "/bad", A + "/ok"], A + "/ok": [A + "/end"], A + "/end": []}, broken=[A + "/bad"])
    assert crawl(A, web.fetch_links) == {A, A + "/bad", A + "/ok", A + "/end"}


def test_max_pages():
    web = FakeWeb(site(30))
    found = crawl(A, web.fetch_links, workers=4, max_pages=10)
    assert len(found) == 10 and set(web.loads) == found


def test_threads_are_gone_afterwards():
    before = threading.active_count()
    crawl(A, FakeWeb(site(10)).fetch_links)
    assert threading.active_count() == before
