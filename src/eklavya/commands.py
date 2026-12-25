"""In-session slash commands — handled locally, no model call (the Claude Code pattern).

`handle_slash(text)` returns:
  - None              → not a slash command; let the agent handle the message
  - EXIT              → the user asked to leave
  - SEND + text       → send `text` to the agent as if the user typed it (e.g. `/reviews start`)
  - any other string  → output to display (help, stats, goals, …)

Prefix matching means `/st` resolves to `/stats`, like the agents people know.
"""

from __future__ import annotations

import re

EXIT = "__exit__"
SEND = "__send__:"

# Same request the web app's "End session" button sends.
END_SESSION_TEXT = ("I'm done for today. Please wrap up the session: summarize what we covered and "
                    "what I learned, note where I struggled, save my progress and a hook for next "
                    "time, then sign off warmly.")

# name -> one-line description (shown by /help)
_COMMANDS = {
    "help": "list commands",
    "stats": "your streak, level, XP and mastery map",
    "goals": "your active goals",
    "priorities": "what you're working on now, next and later, with the reason for each",
    "chats": "your past chats (resume with `eklavya resume <#>`)",
    "penalty": "turn the cheat penalty on or off (`/penalty off`); shared with the web",
    "reviews": "spaced reviews due now; `/reviews start` runs them",
    "end": "end the session: the tutor sums up what you covered and saves it for next time",
    "exit": "leave the session (progress is saved)",
}


def _help() -> str:
    lines = ["Commands — type `/` then the name (prefixes work, e.g. `/st`):"]
    lines += [f"  /{name:<11} {desc}" for name, desc in _COMMANDS.items()]
    return "\n".join(lines)


def resolve(name: str) -> str | None:
    """Resolve a possibly-abbreviated command name via exact-or-prefix match."""
    name = name.lower()
    if name in _COMMANDS:
        return name
    matches = [c for c in _COMMANDS if c.startswith(name)]
    return matches[0] if matches else None


def handle_slash(text: str) -> str | None:
    text = text.strip()
    if not text.startswith("/"):
        return None
    raw = text[1:].split()[0].lower() if text[1:].split() else "help"
    if raw in ("exit", "quit", "q"):
        return EXIT
    name = resolve(raw)
    if name is None:
        return f"Unknown command `/{raw}`.\n{_help()}"
    if name == "help":
        return _help()
    if name == "stats":
        from .tools import progress_report

        return progress_report()
    if name == "goals":
        from .tools import list_goals

        return "Your goals:\n" + list_goals()
    if name == "priorities":
        from .priorities import _LABELS, HORIZONS, list_priorities

        chosen = [p for p in list_priorities() if p["horizon"]]
        if not chosen:
            return "No priorities set yet. Set them on the Priorities page, or ask the tutor."
        lines = ["Your priorities:"]
        for h in HORIZONS:
            group = sorted((p for p in chosen if p["horizon"] == h), key=lambda p: p["rank"] or 0)
            if group:
                lines.append(f"\n{_LABELS[h]}")
                for p in group:
                    lines.append(f"  • {p['name']}" + (f" — {p['note']}" if p["note"] else ""))
                    lines += [f"    ⚠ {w}" for w in p["warnings"]]
        return "\n".join(lines)
    if name == "end":
        return SEND + END_SESSION_TEXT
    if name == "penalty":
        from . import settings

        arg = (text.split()[1].lower() if len(text.split()) > 1 else "")
        if arg in ("on", "off"):
            settings.set_death_on_cheat(arg == "on")
        on = settings.get_death_on_cheat()
        return (f"Cheat penalty is {'on' if on else 'off'}. "
                + ("A pasted full solution costs XP and breaks the streak."
                   if on else "Nothing is checked or penalised.")
                + ("" if arg in ("on", "off") else " Use `/penalty on` or `/penalty off`."))
    if name == "reviews":
        from .scheduling import SESSION_SIZE, review_kickoff, review_queue, session_minutes

        queue = review_queue()
        if not queue:
            return "Nothing is due for review right now."
        if len(text.split()) > 1 and text.split()[1].lower() == "start":
            return SEND + review_kickoff(queue)
        lines = [f"{len(queue)} review{'' if len(queue) == 1 else 's'} due, most overdue first (a session takes the first {SESSION_SIZE}, about {session_minutes(len(queue))} min):"]
        for q in queue[:12]:
            where = f" ({q['pillar']})" if q["pillar"] else ""
            late = f", {q['days_overdue']}d overdue" if q["days_overdue"] else ""
            lines.append(f"  • {q['concept']}{where}{late}")
        lines.append("Type `/reviews start` to run them now.")
        return "\n".join(lines)
    if name == "chats":
        from .chatstore import list_chats

        rows = list_chats()
        if not rows:
            return "No past chats yet."
        lines = ["Your chats (resume with `eklavya resume <#>`):"]
        lines += [f"  {i}. {c['title'] or '(untitled)'}  [{c['mode'] or ''}]"
                  for i, c in enumerate(rows, 1)]
        return "\n".join(lines)
    return _help()


_SHOW_ME_RE = re.compile(r"\s?\[\[show:[a-z]+\]\]")


def strip_show_me(text: str) -> str:
    """Drop the web app's [[show:…]] pointer markers, which mean nothing in the terminal."""
    return _SHOW_ME_RE.sub("", text)

