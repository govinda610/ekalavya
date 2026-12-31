"""A paper's web page, cut down to what is safe to show inside the app: text, tables, pictures and maths.

Only listed tags and attributes survive, so nothing from the page can run or restyle the app.
"""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from urllib.parse import urljoin

_TEXT = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "dl", "dt", "dd", "blockquote", "pre", "code", "em",
         "strong", "b", "i", "sub", "sup", "br", "hr", "table", "thead", "tbody", "tfoot", "tr", "td", "th", "figure",
         "figcaption", "img", "a", "section", "div", "span", "cite"}
_MATH = {"math", "semantics", "mrow", "mi", "mo", "mn", "ms", "mtext", "mspace", "mfrac", "msqrt", "mroot", "msub", "msup",
         "msubsup", "munder", "mover", "munderover", "mtable", "mtr", "mtd", "mstyle", "mpadded", "mphantom", "menclose",
         "mmultiscripts", "mprescripts", "none"}
_DROP = {"script", "style", "noscript", "nav", "header", "footer", "aside", "form", "button", "svg", "iframe", "object",
         "video", "audio", "annotation", "annotation-xml", "template", "select", "textarea", "title"}
_VOID = {"img", "br", "hr", "mspace", "mprescripts", "none"}
_ATTRS = {"td": {"colspan", "rowspan"}, "th": {"colspan", "rowspan"}, "math": {"display"}, "mo": {"stretchy", "fence", "separator",
          "lspace", "rspace", "minsize", "maxsize", "movablelimits", "form", "largeop", "symmetric"}, "mspace": {"width"},
          "mi": {"mathvariant"}, "mn": {"mathvariant"}, "mtext": {"mathvariant"}, "mfrac": {"linethickness"},
          "mstyle": {"displaystyle", "scriptlevel"}, "mover": {"accent"}, "munder": {"accentunder"},
          "mtable": {"columnalign", "displaystyle", "rowspacing", "columnspacing"}, "mtd": {"columnalign"}}
# parts of arXiv's own page around the paper, and author lines and footnote marks that clutter reading
_NOISE = re.compile(r"\b(ltx_page_navbar|ltx_page_footer|ltx_TOC|ltx_role_(?:footnotemark|affiliationtext|thanks)|ltx_authors|"
                    r"ltx_dates|ltx_tag_item|ltx_ERROR|ltx_rdf|package-alerts|ltx_pagination|ltx_title_document)\b")


class _Cleaner(HTMLParser):
    def __init__(self, base: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base, self.out, self.open, self.dropping = base, [], [], []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if self.dropping:
            if tag == self.dropping[-1] and tag not in _VOID:
                self.dropping.append(tag)          # the same tag nested inside what is being dropped
            return
        if tag in _DROP or _NOISE.search(attrs.get("class") or ""):
            if tag not in _VOID:
                self.dropping.append(tag)
            return
        if tag not in _TEXT and tag not in _MATH:
            return
        kept = {k: v or "" for k, v in attrs.items() if k in _ATTRS.get(tag, ())}
        if attrs.get("id") and tag not in _MATH:
            kept["id"] = "pp-" + attrs["id"]
        if tag == "a":
            link = attrs.get("href") or ""
            page, _, frag = link.partition("#")
            if frag and (not page or urljoin(self.base, page).rstrip("/") == self.base.rstrip("/")):
                kept["href"] = "#pp-" + frag
            elif re.match(r"https?://", full := urljoin(self.base, link)):
                kept |= {"href": full, "target": "_blank", "rel": "noopener noreferrer"}
        if tag == "img":
            src = urljoin(self.base, attrs.get("src") or "")
            if not src.startswith("https://"):
                return
            kept = {"src": src, "alt": attrs.get("alt") or "", "loading": "lazy", "referrerpolicy": "no-referrer"}
        self.out.append(f"<{tag}" + "".join(f' {k}="{html.escape(v)}"' for k, v in kept.items()) + ">")
        if tag not in _VOID:
            self.open.append(tag)

    def handle_endtag(self, tag):
        if self.dropping:
            if tag == self.dropping[-1]:
                self.dropping.pop()
            return
        if tag in self.open and tag not in _VOID:
            while (last := self.open.pop()) != tag:   # close what the page left open
                self.out.append(f"</{last}>")
            self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if not self.dropping:
            self.out.append(html.escape(data, quote=False))


def clean(page: str, base: str) -> str:
    """The page's own article as safe HTML. `base` is its address, for its pictures and links."""
    body = page
    for tag in ("article", "main", "body"):
        if m := re.search(rf"(?is)<{tag}\b[^>]*>(.*)</{tag}>", page):
            body = m[1]
            break
    c = _Cleaner(base)
    c.feed(body)
    c.close()
    c.out += [f"</{t}>" for t in reversed(c.open)]
    out = "".join(c.out)
    for _ in range(3):
        out = re.sub(r"<(p|span|div|section|figure|em|strong|b|i)>\s*</\1>", "", out)
    return out


def from_text(text: str) -> str:
    """Plain text (from a PDF) as paragraphs."""
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    parts = [" ".join(p.split()) for p in re.split(r"\n\s*\n|(?<=[.:?])\n(?=[A-Z0-9])", text)]
    return "".join(f"<p>{html.escape(p, quote=False)}</p>" for p in parts if p)
