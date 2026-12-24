"""The look of Ekalavya's emails: one HTML layout shared by every message it sends.

Mail apps are not browsers: layout is tables with inline styles, custom fonts are ignored (the
title lettering is in the header pictures, static/email/, drawn by scripts/build_email_art.py)
and pictures may be blocked, so everything that matters is live text. Each email also goes out as
plain text. The body is dark on light because mail apps in dark mode invert that cleanly.
"""

from __future__ import annotations

import re
from html import escape

from . import config

INK, MUTED, NIGHT, GOLD, TEAL, LINE = "#1a2140", "#5a6282", "#101528", "#e7b64b", "#17706d", "#dfe3ee"
SANS = "font-family:'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
SERIF = "font-family:Spectral,Georgia,'Times New Roman',serif"


def base_url() -> str:
    return (config.PUBLIC_URL or "http://localhost:4700").rstrip("/")


def _link(url: str | None, inner: str, style: str = "") -> str:
    """`inner` linked to a web address; left unlinked for anything else (a paper on one computer)."""
    if not re.match(r"https?://", url or ""):
        return inner
    return f'<a href="{escape(url)}" style="color:{INK};text-decoration:none;{style}">{inner}</a>'


def heading(text: str) -> str:
    return f'<h2 style="margin:34px 0 10px;{SERIF};font-size:21px;line-height:28px;font-weight:600;color:{INK}">{escape(text)}</h2>'


def paragraph(text: str) -> str:
    return f'<p style="margin:0 0 14px;{SANS};font-size:16px;line-height:25px;color:{INK}">{escape(text)}</p>'


def button(label: str, url: str, main: bool = True) -> str:
    fill, edge = (GOLD, GOLD) if main else ("#ffffff", "#b9c0d6")
    return (f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin:20px 0 6px"><tr>'
            f'<td bgcolor="{fill}" style="border:1px solid {edge};border-radius:8px">'
            f'<a href="{escape(url)}" style="display:inline-block;padding:13px 24px;{SANS};font-size:16px;'
            f'font-weight:600;color:{NIGHT};text-decoration:none">{escape(label)}</a></td></tr></table>')


def rows(items: list[tuple[str, str, str]]) -> str:
    """A list of (title, small line, tag on the right)."""
    out = ""
    for title, small, tag in items:
        under = f'<div style="{SANS};font-size:13px;line-height:19px;color:{MUTED}">{escape(small)}</div>' if small else ""
        chip = (f'<span style="display:inline-block;padding:3px 9px;border-radius:11px;background:#fbf0d3;{SANS};'
                f'font-size:12px;line-height:17px;color:#6f4a0c;white-space:nowrap">{escape(tag)}</span>') if tag else ""
        out += (f'<tr><td style="padding:12px 12px 12px 0;border-top:1px solid {LINE}"><div style="{SANS};font-size:16px;'
                f'line-height:23px;overflow-wrap:anywhere;color:{INK}">{escape(title)}</div>{under}</td>'
                f'<td align="right" valign="top" style="padding:13px 0;border-top:1px solid {LINE}">{chip}</td></tr>')
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{out}</table>'


def path_items(items: list[dict]) -> str:
    """Things to watch or read, each with its picture when it is a YouTube video."""
    out = ""
    for it in items:
        video = re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{11})", it.get("url") or "")
        picture = _link(it.get("url"), f'<img src="https://i.ytimg.com/vi/{video[1]}/mqdefault.jpg" width="150" alt="" '
                        'style="display:block;width:100%;max-width:150px;border-radius:8px;border:0">') if video else ""
        about = " · ".join(x for x in (it.get("author"), f"{it['minutes']} min" if it.get("minutes") else "") if x)
        why = (it.get("why") or [""])[0]
        cell = f'<td width="30%" valign="top" style="padding:14px 16px 14px 0;border-top:1px solid {LINE}">{picture}</td>' if video else ""
        title = _link(it.get("url"), escape(it["title"]))
        out += (f'<tr>{cell}<td valign="top" colspan="{1 if video else 2}" style="padding:13px 0;border-top:1px solid {LINE}">'
                f'<div style="{SANS};font-size:16px;line-height:22px;font-weight:600;color:{INK}">{title}</div>'
                f'<div style="padding-top:4px;{SANS};font-size:13px;line-height:19px;color:{MUTED}">{escape(about)}</div>'
                f'<div style="padding-top:2px;{SANS};font-size:13px;line-height:19px;color:{TEAL}">{escape(why)}</div></td></tr>')
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{out}</table>'


def page(picture: str, title: str, preview: str, body: str, footer: str) -> str:
    """The whole email. `picture` is a file in static/email, `preview` the line an inbox shows
    after the subject, `body` HTML from the helpers above, `footer` HTML."""
    root = base_url()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<meta name="color-scheme" content="light"><title>{escape(title)}</title></head>
<body style="margin:0;padding:0;background:#e9ecf4"><div style="display:none;max-height:0;overflow:hidden">{escape(preview)}{"&#8199;&#65279;" * 60}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="#e9ecf4"><tr><td align="center" style="padding:24px 10px">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" bgcolor="#ffffff" style="width:100%;max-width:600px;border-radius:14px;overflow:hidden">
<tr><td bgcolor="{NIGHT}"><a href="{root}/" style="{SERIF};font-size:26px;color:#fff3d2;text-decoration:none"><img src="{root}/static/email/{picture}.jpg" width="600" alt="Ekalavya" style="display:block;width:100%;height:auto;border:0"></a></td></tr>
<tr><td style="padding:30px 28px 32px"><h1 style="margin:0 0 10px;{SERIF};font-size:28px;line-height:35px;font-weight:600;color:{INK}">{escape(title)}</h1>
{body}</td></tr>
<tr><td bgcolor="{NIGHT}" style="padding:22px 28px;{SANS};font-size:13px;line-height:20px;color:#b9c0d6"><span style="{SERIF};font-size:16px;color:#f7d98a">Ekalavya</span><br>
{footer}</td></tr></table></td></tr></table></body></html>"""


def notice(picture: str, title: str, text: str, label: str, url: str) -> str:
    """A one-message email: a title, a sentence or two and a button."""
    return page(picture, title, text, paragraph(text) + (button(label, url) if url else ""),
                "Self-study, practice, mastery: an AI tutor for the self-taught.")
