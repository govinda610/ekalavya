"""Blogs and newsletters on the Path: reading RSS/Atom feeds, and never reading private addresses."""

import gzip
import hashlib
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from eklavya import path_feeds

RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:dc="http://purl.org/dc/elements/1.1/"
     xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>
  <title>Ahead of AI</title><link>https://example.com</link>
  <atom:link href="https://example.com/feed" rel="self"/>
  <item><title>Older &amp; wiser</title><link>https://example.com/p/older</link>
    <pubDate>Sat, 12 Dec 2026 11:00:00 GMT</pubDate><description>Only a summary.</description></item>
  <item><title><![CDATA[Newest post]]></title><link>https://example.com/p/newest</link>
    <dc:creator><![CDATA[Sebastian Raschka, PhD]]></dc:creator><pubDate>Wed, 23 Dec 2026 06:00:00 -0600</pubDate>
    <description>Short.</description>
    <content:encoded><![CDATA[<style>p{color:red}</style><p>The <b>full</b> text&nbsp;here.</p>]]></content:encoded></item>
  <item><title>A script link</title><link>javascript:alert(1)</link></item>
  <item><title>No link</title></item>
</channel></rss>"""

ATOM = b"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>Notes</title><link href="https://example.org/"/>
  <entry><title type="html">On &lt;em&gt;agents&lt;/em&gt;</title><link rel="replies" href="https://example.org/c/1"/>
    <link href="/2026/agents/"/><published>2026-12-20T10:00:00+00:00</published><updated>2026-12-22T10:00:00Z</updated>
    <author><name>Simon</name></author><summary type="html">&lt;p&gt;A note.&lt;/p&gt;</summary></entry>
</feed>"""

PAGE = b'<!doctype html><html><head><link rel="alternate" type="application/rss+xml" href="/feed" title="x"/></head></html>'


def _serve(pages, monkeypatch):
    monkeypatch.setattr(path_feeds, "fetch", lambda url: (pages[url], url))


def test_rss_articles_newest_first_with_their_full_text(monkeypatch):
    _serve({"https://example.com/feed": RSS}, monkeypatch)
    new, old = path_feeds.read("https://example.com/feed", 20)          # the script link and the linkless item are dropped
    assert (new["title"], new["published"], new["author"]) == ("Newest post", "2026-12-23", "Sebastian Raschka, PhD")
    assert new["body"] == "The full text here." and new["kind"] == "article"
    assert (old["title"], old["author"], old["body"]) == ("Older & wiser", "Ahead of AI", "Only a summary.")
    assert [i["title"] for i in path_feeds.read("https://example.com/feed", 1)] == ["Newest post"]


def test_atom_entries(monkeypatch):
    _serve({"https://example.org/atom": ATOM}, monkeypatch)
    (note,) = path_feeds.read("https://example.org/atom", 20)
    assert note["title"] == "On agents" and note["url"] == "https://example.org/2026/agents/"
    assert (note["published"], note["author"], note["body"]) == ("2026-12-20", "Simon", "A note.")


def test_a_blogs_own_address_leads_to_its_feed(monkeypatch):
    _serve({"https://example.com": PAGE, "https://example.com/feed": RSS, "https://plain.example": b"<html></html>"}, monkeypatch)
    assert len(path_feeds.read("https://example.com", 20)) == 2
    with pytest.raises(RuntimeError, match="no RSS or Atom feed"):
        path_feeds.read("https://plain.example", 20)


def test_the_refresh_adds_new_articles_once_and_never_repeats_a_single_link(tmp_path, monkeypatch):
    from eklavya import path, path_collect

    monkeypatch.setenv("EKLAVYA_HOME", str(tmp_path))
    _serve({"https://example.com": PAGE, "https://example.com/feed": RSS}, monkeypatch)
    url = "https://example.com/p/older"
    single = path.add_source("link", url, "Older & wiser")
    path.add_items(single["id"], [{"kind": "article", "title": "Older & wiser", "url": url,
                                   "external_id": "link:" + hashlib.sha1(url.encode()).hexdigest()[:16]}])
    path.add_source("substack", "https://example.com", "Ahead of AI")
    path.add_source("rss", "https://gone.example/feed", "Gone")

    def refresh():
        return {r["source"]: r for r in path_collect.refresh_sources(run=lambda *a: pytest.fail("feeds don't use ws"))}
    first = refresh()
    assert first["Ahead of AI"]["new"] == 1 and first["Ahead of AI"]["error"] is None
    assert first["Gone"]["error"]                                       # a failing feed doesn't stop the rest
    assert refresh()["Ahead of AI"]["new"] == 0


@pytest.fixture
def local_server():
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            if self.path == "/moved":
                self.send_response(302)
                self.send_header("Location", "/feed")
                self.end_headers()
                return
            self.send_response(200 if self.path == "/feed" else 404)
            self.send_header("Content-Encoding", "gzip")               # as real sites send it
            self.end_headers()
            self.wfile.write(gzip.compress(RSS))

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port, seen
    server.shutdown()


@pytest.mark.parametrize("address", ["http://127.0.0.1", "http://localhost", "https://127.0.0.1"])
def test_a_private_address_is_refused_before_anything_is_sent(local_server, address):
    port, seen = local_server
    with pytest.raises(ValueError, match="public internet"):
        path_feeds.fetch(f"{address}:{port}/feed")
    assert seen == []


def test_a_redirect_to_a_private_address_is_refused(local_server, monkeypatch):
    port, seen = local_server
    allowed = iter([True, False])                                       # the first address is public, the second is not
    monkeypatch.setattr(path_feeds, "_is_public", lambda ip: next(allowed))
    monkeypatch.setattr(path_feeds._HTTPPool, "_put_conn", lambda self, conn: conn and conn.close())   # a new connection each time
    with pytest.raises(ValueError, match="public internet"):
        path_feeds.fetch(f"http://127.0.0.1:{port}/moved")
    assert seen == ["/moved"]


def test_fetch_follows_redirects_and_limits_size(local_server, monkeypatch):
    port, _ = local_server
    monkeypatch.setattr(path_feeds, "_is_public", lambda ip: True)
    assert path_feeds.fetch(f"http://127.0.0.1:{port}/moved") == (RSS, f"http://127.0.0.1:{port}/feed")
    with pytest.raises(RuntimeError, match="HTTP 404"):
        path_feeds.fetch(f"http://127.0.0.1:{port}/nothing")
    monkeypatch.setattr(path_feeds, "MAX_BYTES", 100)
    with pytest.raises(RuntimeError, match="larger than"):
        path_feeds.fetch(f"http://127.0.0.1:{port}/feed")


@pytest.mark.parametrize("ip,public", [
    ("8.8.8.8", True), ("2606:4700:4700::1111", True), ("127.0.0.1", False), ("10.0.0.5", False), ("172.17.0.1", False),
    ("169.254.169.254", False), ("::1", False), ("::ffff:127.0.0.1", False), ("fe80::1%en0", False), ("0.0.0.0", False)])
def test_which_addresses_count_as_public(ip, public):
    assert path_feeds._is_public(ip) is public
