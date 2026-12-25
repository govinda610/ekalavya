"""The public page of a learner's merged open-source work (/made/...). Only what they chose to show."""

from __future__ import annotations

from datetime import date
from html import escape

_CSS = """
body{padding:0;min-height:100vh}
.made{max-width:760px;margin:0 auto;padding:clamp(36px,7vw,84px) 20px 60px}
.made h1{margin:0 0 10px;font:700 clamp(32px,6vw,52px)/1.1 var(--f-title);color:var(--parch);overflow-wrap:anywhere}
.made .lead{margin:0 0 40px;font:18px/1.6 var(--f-body);color:var(--parch-dim)}
.made a{color:var(--gold-bright);text-underline-offset:3px}
.made ol{list-style:none;margin:0;padding:0}
.made li{padding:24px 0;border-top:1px solid var(--line-gold)}
.made .where{display:flex;flex-wrap:wrap;gap:4px 14px;margin:0 0 6px;font:14px/1.5 var(--f-body);color:var(--parch-dim)}
.made .where b{color:var(--parch);font-weight:600}
.made h2{margin:0 0 8px;font:600 21px/1.35 var(--f-title);overflow-wrap:anywhere}
.made .did{margin:0;font:16px/1.65 var(--f-body);color:var(--parch-dim);white-space:pre-line;overflow-wrap:anywhere}
.made footer{display:block;text-align:left;margin-top:44px;padding:18px 0 0;border-top:1px solid var(--line-soft);font:14px/1.6 var(--f-body);color:var(--parch-mute)}
"""


def _day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%B %Y}"


def render(page: dict, preview: bool = False) -> str:
    name, github, work = escape(page["name"] or page["github"] or "Your name"), escape(page["github"]), page["work"]
    projects = len({w["repo"] for w in work})
    lead = (f"{len(work)} change{'s' if len(work) != 1 else ''} accepted into {projects} open-source project{'s' if projects != 1 else ''}."
            if work else "Nothing merged yet.")
    items = "".join(
        f'<li><p class="where"><b>{escape(w["repo"])}</b><span>merged {_day(w["merged_at"])}</span></p>'
        f'<h2><a href="{escape(w["pr_url"])}">{escape(w["pr_title"])}</a></h2>'
        + (f'<p class="did">{escape(w["summary"])}</p>' if w["summary"] else "") + "</li>" for w in work)
    profile = f' <a href="https://github.com/{github}">github.com/{github}</a>' if github else ""
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{name}: open-source work</title>
<meta name="description" content="{lead}"><meta property="og:title" content="{name}: open-source work">
<meta property="og:description" content="{lead}">{'<meta name="robots" content="noindex">' if preview else ''}
<link rel="stylesheet" href="/static/fonts.css"><link rel="stylesheet" href="/static/eklavya.css"><style>{_CSS}</style></head>
<body><main class="made"><h1>{name}</h1><p class="lead">{lead}{profile}</p><ol>{items}</ol>
<footer>Each one was merged on GitHub; follow a link to read the change and its review. Kept with <a href="/welcome">Ekalavya</a>.</footer>
</main></body></html>"""
