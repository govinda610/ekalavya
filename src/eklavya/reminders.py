"""Reminder emails: one short note that bundles whatever is due for a learner.

Opt-in per learner (Settings → "Reminder emails", or the one-time question after onboarding),
sent through the existing mailer (no-op without SMTP). A timer runs `eklavya reminders` every
hour; each learner is emailed at their chosen hour in their own timezone, at their chosen
frequency (daily, weekdays, every 2 or 3 days, weekly), and never twice in a day. Nothing goes
out if they practised in the last 12 hours. What one email can carry, each with its own switch:
  - reviews: spaced reviews that are due
  - quiet:   "you haven't practised in N days" — once per lapse, never repeated
Every email carries a one-click unsubscribe link that works without signing in.
"""

from __future__ import annotations

import contextvars
from datetime import datetime, timedelta, timezone

from . import config

UNSUB_SALT = "eklavya-review-unsubscribe"
UNSUB_MAX_AGE = 60 * 24 * 3600   # links in old emails keep working for 60 days
MIN_GAP = timedelta(hours=20)    # at most one reminder per day, with slack for timer drift
RECENT_PRACTICE = timedelta(hours=12)
QUIET_AFTER = timedelta(days=4)  # this long without practice earns one "gone quiet" note


def _signer():
    from itsdangerous import TimestampSigner

    from .middleware import _secret

    return TimestampSigner(_secret(), salt=UNSUB_SALT)


def unsubscribe_token(uid: str) -> str:
    return _signer().sign(uid).decode()


def uid_from_token(token: str) -> str | None:
    """The account a valid unsubscribe token belongs to, or None (bad, forged or expired)."""
    from itsdangerous import BadSignature

    try:
        return _signer().unsign(token, max_age=UNSUB_MAX_AGE).decode()
    except (BadSignature, ValueError):
        return None


def _base_url() -> str:
    return (config.PUBLIC_URL or "http://localhost:4700").rstrip("/")


def _reviews_section(queue: list[dict]) -> list[str]:
    from .scheduling import MINUTES_PER_REVIEW, SESSION_SIZE

    n = len(queue)
    lines = ["These are ready for review, most overdue first:"]
    for q in queue[:6]:
        where = f" ({q['pillar']})" if q["pillar"] else ""
        late = f", {q['days_overdue']} day{'s' if q['days_overdue'] != 1 else ''} overdue" if q["days_overdue"] else ""
        lines.append(f"  - {q['concept']}{where}{late}")
    if n > 6:
        lines.append(f"  - and {n - 6} more")
    lines += [
        "",
        f"Each one is a quick question you answer from memory, about {MINUTES_PER_REVIEW} minutes each. "
        "Answering just before you would forget is what makes it stick."
        + (f" A session takes the {SESSION_SIZE} most overdue; the rest wait for next time." if n > SESSION_SIZE else ""),
        "",
        f"Start your reviews: {_base_url()}/?reviews=1",
    ]
    return lines


def _quiet_section(days: int) -> list[str]:
    return [f"You haven't practised in {days} days. Ten minutes today keeps what you learned from fading.",
            f"Pick up where you left off: {_base_url()}/"]


def compose(uid: str, queue: list[dict], quiet_days: int | None = None) -> tuple[str, str]:
    """(subject, plain-text body) for one email: the due reviews and/or a gone-quiet note."""
    from .scheduling import session_minutes

    n = len(queue)
    if n:
        subject = f"{n} review{'s' if n != 1 else ''} due on Ekalavya (about {session_minutes(n)} minutes)"
    else:
        subject = f"It's been {quiet_days} days: 10 minutes on Ekalavya?"
    lines = ["Namaste,", ""]
    if quiet_days:
        lines += _quiet_section(quiet_days) + [""]
    if n:
        lines += _reviews_section(queue) + [""]
    lines += [
        "You get this because you turned on reminder emails. Change how often in Settings.",
        f"Stop these emails: {_base_url()}/unsubscribe/reviews?t={unsubscribe_token(uid)}",
    ]
    return subject, "\n".join(lines)


def _last_practice() -> datetime | None:
    from .db import connect

    conn = connect()
    try:
        row = conn.execute("SELECT MAX(created_at) AS t FROM attempts").fetchone()
    finally:
        conn.close()
    if not row or not row["t"]:
        return None
    last = datetime.fromisoformat(row["t"].replace(" ", "T"))
    return last.replace(tzinfo=timezone.utc) if last.tzinfo is None else last


def _not_due_yet(now: datetime, plan: dict) -> str | None:
    """Why it is not this learner's moment for an email, or None if it is."""
    from . import settings

    local = now.astimezone(settings.learner_tz())
    if local.hour < plan["hour"]:
        return f"skipped: before {plan['hour']}:00 their time"
    if plan["frequency"] == "weekdays" and local.weekday() >= 5:
        return "skipped: weekend (weekdays only)"
    last = settings.last_review_email()
    if not last:
        return None
    last_dt = datetime.fromisoformat(last)
    if last_dt.tzinfo is None:
        last_dt = last_dt.replace(tzinfo=timezone.utc)
    gap = (local.date() - last_dt.astimezone(local.tzinfo).date()).days
    if gap < 1 or now - last_dt < MIN_GAP:
        return "skipped: already reminded today"
    if gap < settings.EMAIL_FREQUENCIES[plan["frequency"]]:
        return f"skipped: not due yet ({plan['frequency']})"
    return None


def _for_user(uid: str, email: str, now: datetime, dry_run: bool) -> str:
    """Decide and (unless dry_run) send one learner's email. Returns what happened."""
    from . import mailer, settings
    from .scheduling import review_queue

    home = config.user_home(uid)
    if not (home / "workspace").exists() and not (home / "settings.json").exists():
        return "skipped: no data yet"
    config.set_current_home(home)
    if not settings.get_review_emails():
        return "skipped: reminders off"
    plan = settings.email_plan()
    last_practice = _last_practice()
    queue = review_queue() if plan["kinds"]["reviews"] else []
    quiet_days = None
    if plan["kinds"]["quiet"] and last_practice and now - last_practice >= QUIET_AFTER \
            and plan["last_quiet_for"] != last_practice.isoformat():
        quiet_days = (now - last_practice).days
    if not queue and not quiet_days:
        return "skipped: nothing due"
    why_not = _not_due_yet(now, plan)
    if why_not:
        return why_not
    if last_practice and now - last_practice < RECENT_PRACTICE:
        return "skipped: practised in the last 12 hours"
    subject, body = compose(uid, queue, quiet_days)
    if dry_run:
        return f"would send: {subject}"
    if not mailer.send_email(email, subject, body):
        return "not sent: email is not configured or the send failed"
    settings.mark_review_email_sent(now.isoformat(timespec="seconds"))
    if quiet_days:
        settings.mark_quiet_email_sent(last_practice.isoformat())
    return f"sent: {subject}"


def _mask(email: str) -> str:
    name, _, domain = email.partition("@")
    return (name[:1] + "***@" + domain) if domain else "***"


def send_due_reminders(dry_run: bool = False, now: datetime | None = None) -> list[tuple[str, str]]:
    """Check every active account once. Returns (masked email, outcome) per account."""
    from . import auth

    now = now or datetime.now(timezone.utc)
    results = []
    for user in auth.list_users():
        if user.get("status", "active") != "active" or not user.get("email"):
            continue
        try:
            # each account in its own context so one user's home never leaks into the next
            outcome = contextvars.copy_context().run(_for_user, user["id"], user["email"], now, dry_run)
        except Exception as exc:  # noqa: BLE001 — one broken account must not stop the rest
            outcome = f"error: {type(exc).__name__}"
        results.append((_mask(user["email"]), outcome))
    return results


def unsubscribe(uid: str) -> None:
    """Turn the reminders off for `uid` (used by the email's unsubscribe link)."""
    from . import settings

    def _off():
        config.set_current_home(config.user_home(uid))
        settings.update(review_emails=False)

    contextvars.copy_context().run(_off)
