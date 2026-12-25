"""User settings that persist across web and TUI — a tiny JSON store.

Kept outside the workspace (the agent never touches it). Holds the small preferences
the Settings screen exposes: the anti-cheat toggle, reduced-motion, guru-voice, and the
chosen model provider. Per-user (contextvar-aware) in multi-user mode.
"""

from __future__ import annotations

import json

from . import config

# How often the reminder email may go out: the fewest days between two emails, and
# whether weekends are skipped.
EMAIL_FREQUENCIES = {"daily": 1, "weekdays": 1, "every2": 2, "every3": 3, "weekly": 7}
EMAIL_KINDS = ("reviews", "quiet", "next", "digest")
# need: what my projects need and where I'm weak, first; course: work through series in order.
LEARNING_MODES = ("need", "course", "mixed")
# what the tutor sees during a timed round: what a real interviewer would, everything, or nothing.
ROUND_VIEWS = ("real", "all", "none")

# provider defaults to None → "use the env default / auto-pick" (providers.pick).
_DEFAULTS = {
    "death_on_cheat": False,     # the cheat penalty is opt-in
    "reduced_motion": False,
    "guru_voice": True,
    "provider": None,
    "model": None,               # model id for the chosen provider; None → the provider's default
    "research_consent": False,   # opt-in: use my data for effectiveness research (Tier 2)
    "review_emails": False,      # opt-in: the reminder email (master switch for every kind below)
    "email_frequency": "daily",  # one of EMAIL_FREQUENCIES
    "email_hour": 9,             # the hour (0-23, the learner's own time) the email goes out
    "email_kinds": {"reviews": True, "quiet": True, "next": True, "digest": True},  # what the one email may carry
    "email_asked": False,        # the one-time "want a nudge?" question has been answered
    "learning_mode": "mixed",    # how the Path orders things: one of LEARNING_MODES
    "daily_topics": 2,           # how many Now topics lead each day, rotating daily (0 = mix them all)
    "round_view": "real",        # one of ROUND_VIEWS
    "timezone": None,            # the learner's IANA zone (the web app sends the browser's)
}


def _path():
    """The current user's settings file (contextvar-aware, so per-user in multi-user)."""
    return config.paths().home / "settings.json"


def _load() -> dict:
    try:
        return {**_DEFAULTS, **json.loads(_path().read_text())}
    except (FileNotFoundError, ValueError):
        return dict(_DEFAULTS)


def _save(data: dict) -> None:
    home = config.paths().home
    home.mkdir(parents=True, exist_ok=True)
    (home / "settings.json").write_text(json.dumps(data, indent=2))


def get_all() -> dict:
    """Every setting, defaults merged. Safe to expose to the client."""
    return _load()


def update(**changes) -> dict:
    """Patch the given settings and return the full merged set. Unknown keys are ignored."""
    data = _load()
    for key in _DEFAULTS:
        if key in changes and changes[key] is not None:
            if key == "provider":
                new = str(changes[key]) or None
                if new != data.get("provider") and changes.get("model") is None:
                    data["model"] = None  # a model id belongs to its provider; reset on switch
                data[key] = new
            elif key == "model":
                data[key] = str(changes[key]).strip()[:200] or None
            elif key in ("death_on_cheat", "reduced_motion", "guru_voice", "review_emails", "email_asked"):
                data[key] = bool(changes[key])
            elif key == "learning_mode" and changes[key] in LEARNING_MODES:
                data[key] = changes[key]
            elif key == "round_view" and changes[key] in ROUND_VIEWS:
                data[key] = changes[key]
            elif key == "daily_topics" and str(changes[key]).isdigit() and 0 <= int(changes[key]) <= 4:
                data[key] = int(changes[key])
            elif key == "email_frequency" and changes[key] in EMAIL_FREQUENCIES:
                data[key] = changes[key]
            elif key == "email_hour" and str(changes[key]).isdigit() and 0 <= int(changes[key]) <= 23:
                data[key] = int(changes[key])
            elif key == "email_kinds" and isinstance(changes[key], dict):
                kinds = dict(data.get("email_kinds") or _DEFAULTS["email_kinds"])
                kinds.update({k: bool(v) for k, v in changes[key].items() if k in EMAIL_KINDS})
                data[key] = kinds
            elif key == "timezone" and _zone(str(changes[key])) is not None:
                data[key] = str(changes[key])
    _save(data)
    return data


def _zone(name: str | None):
    from zoneinfo import ZoneInfo

    try:
        return ZoneInfo(name) if name else None
    except Exception:
        return None


def learner_tz():
    """The learner's timezone: the one their browser reported, else this machine's own zone
    (right for the terminal apps, which run on the learner's computer)."""
    from datetime import datetime

    return _zone(_load().get("timezone")) or datetime.now().astimezone().tzinfo


def learner_now():
    from datetime import datetime

    return datetime.now(learner_tz())


def learner_today():
    """Today's date where the learner is: what "today", deadlines and streaks go by."""
    return learner_now().date()


def learner_time(stamp: str | None):
    """A stored UTC timestamp as a datetime in the learner's timezone; None when it can't be read."""
    from datetime import datetime, timezone

    try:
        dt = datetime.fromisoformat(stamp or "")
    except ValueError:
        return None
    return (dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt).astimezone(learner_tz())


def learner_day(stamp: str | None) -> str | None:
    """The learner's calendar day (YYYY-MM-DD) of a stored UTC timestamp."""
    if not stamp:
        return None
    at = learner_time(stamp)
    return at.date().isoformat() if at else stamp[:10]


def get_death_on_cheat() -> bool:
    return bool(_load()["death_on_cheat"])


def set_death_on_cheat(on: bool) -> None:
    data = _load()
    data["death_on_cheat"] = bool(on)
    _save(data)


def get_research_consent() -> bool:
    return bool(_load().get("research_consent", False))


def set_research_consent(on: bool) -> None:
    data = _load()
    data["research_consent"] = bool(on)
    _save(data)


def get_provider() -> str | None:
    return _load().get("provider")


def get_model() -> str | None:
    return _load().get("model")


def get_review_emails() -> bool:
    return bool(_load().get("review_emails", False))


def email_plan() -> dict:
    """How this learner wants the reminder email: frequency, hour, and which kinds it carries."""
    data = _load()
    kinds = {**_DEFAULTS["email_kinds"], **(data.get("email_kinds") or {})}
    return {"frequency": data.get("email_frequency") or "daily", "hour": int(data.get("email_hour", 9)),
            "kinds": kinds, "last_quiet_for": data.get("last_quiet_for"), "last_digest": data.get("last_digest")}


def mark_digest_sent(when: str) -> None:
    data = _load()
    data["last_digest"] = when
    _save(data)


def mark_quiet_email_sent(last_practice: str) -> None:
    """The gone-quiet note went out for the lapse that started at `last_practice`: never again for it."""
    data = _load()
    data["last_quiet_for"] = last_practice
    _save(data)


def last_collect() -> str | None:
    """The learner's local date (YYYY-MM-DD) of the last daily source refresh, or None."""
    return _load().get("last_collect")


def mark_collected(day: str) -> None:
    data = _load()
    data["last_collect"] = day
    _save(data)


def last_review_email() -> str | None:
    """When the last review reminder went out (ISO, UTC), or None."""
    return _load().get("last_review_email")


def mark_review_email_sent(when: str) -> None:
    data = _load()
    data["last_review_email"] = when
    _save(data)


_OPEN_SOURCE = {"github": "", "found": None, "page": False, "name": "", "slug": ""}


def open_source() -> dict:
    """Open-source work (oss.py): GitHub user name, when issues were last looked for, and the public page."""
    return {**_OPEN_SOURCE, **(_load().get("open_source") or {})}


def set_open_source(**changes) -> dict:
    data = _load()
    data["open_source"] = {**open_source(), **changes}
    _save(data)
    return data["open_source"]
