"""User settings that persist across web and TUI — a tiny JSON store.

Kept outside the workspace (the agent never touches it). Holds the small preferences
the Settings screen exposes: the anti-cheat toggle, reduced-motion, guru-voice, and the
chosen model provider. Per-user (contextvar-aware) in multi-user mode.
"""

from __future__ import annotations

import json

from . import config

# provider defaults to None → "use the env default / auto-pick" (providers.pick).
_DEFAULTS = {
    "death_on_cheat": False,     # the cheat penalty is opt-in
    "reduced_motion": False,
    "guru_voice": True,
    "provider": None,
    "model": None,               # model id for the chosen provider; None → the provider's default
    "research_consent": False,   # opt-in: use my data for effectiveness research (Tier 2)
    "review_emails": False,      # opt-in: a short email on days spaced reviews are due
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
            elif key in ("death_on_cheat", "reduced_motion", "guru_voice", "review_emails"):
                data[key] = bool(changes[key])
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


def learner_day(stamp: str | None) -> str | None:
    """The learner's calendar day (YYYY-MM-DD) of a stored UTC timestamp."""
    from datetime import datetime, timezone

    if not stamp:
        return None
    try:
        dt = datetime.fromisoformat(stamp)
    except ValueError:
        return stamp[:10]
    dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
    return dt.astimezone(learner_tz()).date().isoformat()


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


def last_review_email() -> str | None:
    """When the last review reminder went out (ISO, UTC), or None."""
    return _load().get("last_review_email")


def mark_review_email_sent(when: str) -> None:
    data = _load()
    data["last_review_email"] = when
    _save(data)
