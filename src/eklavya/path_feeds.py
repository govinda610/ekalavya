"""Read a blog's or newsletter's RSS/Atom feed for the Path.

Feeds are public files, so they are fetched directly rather than through the learner's
web-search profile. The address is whatever the learner typed, so every connection (redirects
included) must reach a public address: a feed can never be used to read the server's own network.
"""

from __future__ import annotations

import hashlib
import html
import ipaddress
import re
import time
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin
from xml.etree import ElementTree

import certifi
import urllib3
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool

MAX_BYTES = 15_000_000       # newsletters put every full post in the feed: 5 MB is normal
MAX_SECONDS = 60
MAX_BODY = 8_000             # characters of an article kept for its quick-check card
_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; Ekalavya feed reader)", "Accept-Encoding": "gzip"}


# --- fetching --------------------------------------------------------------------------


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_global and not ip.is_multicast


def _checked(sock):
    """The socket, if it reached a public address. Checked after connecting and before anything is
    sent, so a name that resolves differently the second time can't get past it."""
    if not _is_public(sock.getpeername()[0]):
        sock.close()
        raise ValueError("this address is not on the public internet")
    return sock


class _PublicHTTP(HTTPConnection):
    def _new_conn(self):
        return _checked(super()._new_conn())


class _PublicHTTPS(HTTPSConnection):
    def _new_conn(self):
        return _checked(super()._new_conn())


class _HTTPPool(HTTPConnectionPool):
    ConnectionCls = _PublicHTTP


class _HTTPSPool(HTTPSConnectionPool):
    ConnectionCls = _PublicHTTPS


def fetch(url: str) -> tuple[bytes, str]:
    """The content at a public URL, and the address it ended up at after redirects."""
    pools = urllib3.PoolManager(ca_certs=certifi.where())
    pools.pool_classes_by_scheme = {"http": _HTTPPool, "https": _HTTPSPool}
    deadline = time.monotonic() + MAX_SECONDS
    with pools.request("GET", url, headers=_HEADERS, timeout=20, preload_content=False,
                       retries=urllib3.Retry(total=6, connect=1, read=1, redirect=5)) as r:
        if r.status != 200:
            raise RuntimeError(f"HTTP {r.status}")
        content = bytearray()
        for chunk in r.stream(65536, decode_content=True):
            content += chunk
            if len(content) > MAX_BYTES:
                raise RuntimeError(f"larger than {MAX_BYTES // 1_000_000} MB")
            if time.monotonic() > deadline:
                raise RuntimeError(f"took longer than {MAX_SECONDS} seconds")
        return bytes(content), urljoin(url, r.geturl() or "")


# --- parsing ---------------------------------------------------------------------------


def _name(el) -> str:
    """An element's tag without its XML namespace."""
    return el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""


def _text(el, *names: str) -> str:
    """The text of the first of these child elements that has any."""
    for name in names:
        for child in el:
            if _name(child) == name and (text := "".join(child.itertext()).strip()):
                return text
    return ""


def _plain(fragment: str) -> str:
    fragment = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", fragment)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def _day(text: str) -> str | None:
    """An RSS date ("Wed, 23 Dec 2026 06:00:00 -0600") or an Atom one as YYYY-MM-DD."""
    for parse in (datetime.fromisoformat, parsedate_to_datetime):
        try:
            return parse(text).date().isoformat()
        except ValueError:
            continue
    return None


def _link(entry, base: str) -> str:
    links = [c for c in entry if _name(c) == "link" and c.get("rel", "alternate") == "alternate"]
    return next((urljoin(base, ref) for c in links if (ref := (c.get("href") or c.text or "").strip())), "")


def _feed(content: bytes):
    """The feed's root element, or None when the content is not a feed (a web page, say)."""
    try:
        root = ElementTree.fromstring(content.strip())
    except ElementTree.ParseError:
        return None
    return root if _name(root) in ("rss", "feed", "RDF") else None


def _feed_address(page: bytes, base: str) -> str:
    """The feed a web page names in its <link rel="alternate"> tags, or ''."""
    for tag in re.findall(r"<link\b[^>]*>", page.decode("utf-8", "replace"), re.I):
        href = re.search(r"""\bhref=["']?([^"'\s>]+)""", tag, re.I)
        if href and re.search(r"application/(rss|atom)\+xml", tag, re.I):
            return urljoin(base, html.unescape(href.group(1)))
    return ""


def _items(root, base: str) -> list[dict]:
    site = next((_plain(_text(el, "title")) for el in root.iter() if _name(el) in ("channel", "feed")), "")
    out = []
    for entry in root.iter():
        if _name(entry) not in ("item", "entry"):
            continue
        url, title = _link(entry, base), _plain(_text(entry, "title"))
        if not title or not url.startswith(("http://", "https://")):
            continue
        writer = next((_text(c, "name") for c in entry if _name(c) == "author"), "")
        out.append({"kind": "article", "title": title, "url": url,
                    # the same id a single link gets, so an article already on the Path isn't added again
                    "external_id": "link:" + hashlib.sha1(url.encode()).hexdigest()[:16],
                    "author": _plain(_text(entry, "creator")) or writer or site,
                    "published": _day(_text(entry, "pubDate", "published", "date", "updated")),
                    "body": _plain(_text(entry, "encoded", "content", "description", "summary"))[:MAX_BODY]})
    return out


def read(url: str, n: int) -> list[dict]:
    """The newest `n` articles from a feed. `url` is the feed, or a page that links to its feed."""
    content, address = fetch(url)
    root = _feed(content)
    if root is None and (link := _feed_address(content, address)):
        content, address = fetch(link)
        root = _feed(content)
    if root is None:
        raise RuntimeError("no RSS or Atom feed found at this address")
    return sorted(_items(root, address), key=lambda i: i["published"] or "", reverse=True)[:n]
