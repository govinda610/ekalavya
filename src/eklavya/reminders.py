"""Review reminders by email: one short note on days a learner has spaced reviews due.

Opt-in per learner (Settings → "Email me when reviews are due"), sent through the existing
mailer (no-op without SMTP). Run once a day by a timer (`eklavya reminders`); each learner
gets at most one email per ~day, and none if they already practised in the last 12 hours.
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


def compose(uid: str, queue: list[dict]) -> tuple[str, str]:
    """(subject, plain-text body) for a reminder over `queue`."""
    from .scheduling import MINUTES_PER_REVIEW, SESSION_SIZE, session_minutes

    n = len(queue)
    subject = f"{n} review{'s' if n != 1 else ''} due on Ekalavya (about {session_minutes(n)} minutes)"
    lines = ["Namaste,", "", "These are ready for review, most overdue first:"]
    for q in queue[:6]:
        where = f" ({q['pillar']})" if q["pillar"] else ""
        late = f", {q['days_overdue']} day{'s' if q['days_overdue'] != 1 else ''} overdue" if q["days_overdue"] else ""
        lines.append(f"  - {q['concept']}{where}{late}")
    if n > 6:
        lines.append(f"  - and {n - 6} more")
    base = _base_url()
    lines += [
        "",
        f"Each one is a quick question you answer from memory, about {MINUTES_PER_REVIEW} minutes each. "
        "Answering just before you would forget is what makes it stick."
        + (f" A session takes the {SESSION_SIZE} most overdue; the rest wait for next time." if n > SESSION_SIZE else ""),
        "",
        f"Start your reviews: {base}/?reviews=1",
        "",
        "You get this because you turned on review reminders in Settings.",
        f"Stop these emails: {base}/unsubscribe/reviews?t={unsubscribe_token(uid)}",
    ]
    return subject, "\n".join(lines)


def _practised_recently(now: datetime) -> bool:
    from .db import connect

    conn = connect()
    try:
        row = conn.execute("SELECT MAX(created_at) AS t FROM attempts").fetchone()
    finally:
        conn.close()
    if not row or not row["t"]:
        return False
    last = datetime.fromisoformat(row["t"].replace(" ", "T"))
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    return now - last < RECENT_PRACTICE


def _sent_recently(now: datetime) -> bool:
    from . import settings

    last = settings.last_review_email()
    if not last:
        return False
    return now - datetime.fromisoformat(last) < MIN_GAP


def _for_user(uid: str, email: str, now: datetime, dry_run: bool) -> str:
    """Decide and (unless dry_run) send one learner's reminder. Returns what happened."""
    from . import mailer, settings
    from .scheduling import review_queue

    home = config.user_home(uid)
    if not (home / "workspace").exists() and not (home / "settings.json").exists():
        return "skipped: no data yet"
    config.set_current_home(home)
    if not settings.get_review_emails():
        return "skipped: reminders off"
    queue = review_queue()
    if not queue:
        return "skipped: nothing due"
    if _sent_recently(now):
        return "skipped: already reminded today"
    if _practised_recently(now):
        return "skipped: practised in the last 12 hours"
    subject, body = compose(uid, queue)
    if dry_run:
        return f"would send: {subject}"
    if not mailer.send_email(email, subject, body):
        return "not sent: email is not configured or the send failed"
    settings.mark_review_email_sent(now.isoformat(timespec="seconds"))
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
