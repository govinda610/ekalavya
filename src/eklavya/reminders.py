"""Reminder emails: one short note that bundles whatever is due for a learner.

Opt-in per learner (Settings → "Reminder emails", or the one-time question after onboarding),
sent through the existing mailer (no-op without SMTP). A timer runs `eklavya reminders` every
hour; each learner is emailed at their chosen hour in their own timezone, at their chosen
frequency (daily, weekdays, every 2 or 3 days, weekly), and never twice in a day. Nothing goes
out if they practised in the last 12 hours. What one email can carry, each with its own switch:
  - reviews: spaced reviews that are due
  - quiet:   "you haven't practised in N days" — once per lapse, never repeated
  - next:    the next few things on their Path, and why each is there
  - digest:  once a week, the best new items from what they follow, and what they proved
Every email carries a one-click unsubscribe link that works without signing in.
"""

from __future__ import annotations

import contextvars
from datetime import datetime, timedelta, timezone

from . import config, emails
from .emails import base_url as _base_url

UNSUB_SALT = "eklavya-review-unsubscribe"
UNSUB_MAX_AGE = 60 * 24 * 3600   # links in old emails keep working for 60 days
MIN_GAP = timedelta(hours=20)    # at most one reminder per day, with slack for timer drift
RECENT_PRACTICE = timedelta(hours=12)
QUIET_AFTER = timedelta(days=4)  # this long without practice earns one "gone quiet" note
DIGEST_EVERY = timedelta(days=7)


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


def _item_line(it: dict) -> str:
    extra = ", ".join(x for x in (it.get("author"), f"{it['minutes']} min" if it.get("minutes") else "") if x)
    why = f" — {', '.join(it['why'])}" if it.get("why") else ""
    return f"  - {it['title']}" + (f" ({extra})" if extra else "") + why


def _next_section(items: list[dict]) -> list[str]:
    return (["Next on your Path:"] + [_item_line(i) for i in items] +
            ["", f"Watch, then prove it in a tap: {_base_url()}/feed"])


def _digest_section(digest: dict) -> list[str]:
    lines = ["Your week in the field:"]
    if digest["proved"]:
        lines.append(f"  You proved {digest['proved']} idea{'s' if digest['proved'] != 1 else ''} this week.")
    if digest["new"]:
        lines.append("  Best new from what you follow:")
        lines += ["  " + _item_line(i) for i in digest["new"]]
    return lines + ["", f"All of it, as cards: {_base_url()}/feed"]


def _path_next(n: int = 3) -> list[dict]:
    """The top of the learner's Path; [] when they have none (never breaks the email)."""
    try:
        from . import path_rank, settings
        return path_rank.ranked(limit=n, mode=settings.get_all()["learning_mode"])
    except Exception:  # noqa: BLE001
        return []


def _week_digest(now: datetime, shown: list[dict] = ()) -> dict:
    """What arrived in the last week (best first, without the items `shown` elsewhere in the
    email) and how many card checks were passed."""
    try:
        from . import path_rank, settings
        from .db import connect
        since = (now - DIGEST_EVERY).strftime("%Y-%m-%d %H:%M:%S")
        ranked = path_rank.ranked(limit=200, mode=settings.get_all()["learning_mode"])
        seen = {i["id"] for i in shown}
        new = [i for i in ranked if (i.get("created_at") or "") >= since and i["id"] not in seen][:5]
        conn = connect()
        try:
            proved = conn.execute("SELECT COUNT(*) FROM attempts WHERE answer_type = 'choice' AND correct = 1 "
                                  "AND created_at >= ?", (since,)).fetchone()[0]
        finally:
            conn.close()
        return {"new": new, "proved": proved}
    except Exception:  # noqa: BLE001
        return {"new": [], "proved": 0}


def compose(uid: str, queue: list[dict], quiet_days: int | None = None,
            next_items: list[dict] | None = None, digest: dict | None = None) -> tuple[str, str, str]:
    """(subject, plain-text body, HTML body) for one email bundling whatever is due."""
    from .scheduling import session_minutes

    n = len(queue)
    if n:
        subject = f"{n} review{'s' if n != 1 else ''} due on Ekalavya (about {session_minutes(n)} minutes)"
    elif quiet_days:
        subject = f"It's been {quiet_days} days: 10 minutes on Ekalavya?"
    elif next_items:
        subject = f"Next on your Path: {next_items[0]['title'][:70]}"
    else:
        subject = "Your week in the field, from Ekalavya"
    lines = ["Namaste,", ""]
    if quiet_days:
        lines += _quiet_section(quiet_days) + [""]
    if n:
        lines += _reviews_section(queue) + [""]
    if next_items:
        lines += _next_section(next_items) + [""]
    if digest and (digest["new"] or digest["proved"]):
        lines += _digest_section(digest) + [""]
    lines += [
        "You get this because you turned on reminder emails. Change how often in Settings.",
        f"Stop these emails: {_base_url()}/unsubscribe/reviews?t={unsubscribe_token(uid)}",
    ]
    return subject, "\n".join(lines), _designed(uid, subject, queue, quiet_days, next_items, digest)


def _designed(uid: str, subject: str, queue: list[dict], quiet_days: int | None,
              next_items: list[dict] | None, digest: dict | None) -> str:
    """The same email as HTML. What leads it gets the header picture and the title; the rest
    follow as sections."""
    from .scheduling import session_minutes

    root, n, parts = _base_url(), len(queue), []           # parts: (picture, title, html)
    if n:
        late = [(q["concept"], q["pillar"],
                 f"{q['days_overdue']} day{'s' if q['days_overdue'] != 1 else ''} overdue" if q["days_overdue"] else "due today")
                for q in queue[:6]]
        parts.append(("reviews", f"{n} review{'s are' if n != 1 else ' is'} ready", emails.paragraph(
            f"About {session_minutes(n)} minutes, answered from memory. Answering just before you would forget "
            "is what makes it stick.") + emails.button("Start your reviews", f"{root}/?reviews=1")
            + '<div style="height:18px"></div>' + emails.rows(late)
            + (emails.paragraph(f"And {n - 6} more.") if n > 6 else "")))
    if quiet_days:
        parts.append(("quiet", f"It's been {quiet_days} days", emails.paragraph(
            "Ten minutes today keeps what you learned from fading. Everything is where you left it.")
            + emails.button("Pick up where you left off", f"{root}/", main=not n)))
    if next_items:
        parts.append(("path", "Next on your Path", emails.path_items(next_items)
                      + emails.button("Open your feed", f"{root}/feed", main=not parts)))
    if digest and (digest["new"] or digest["proved"]):
        proved = digest["proved"]
        parts.append(("digest", "New this week from what you follow" if digest["new"] else "Your week",
                      (emails.paragraph(f"You proved {proved} idea{'s' if proved != 1 else ''} this week.") if proved else "")
                      + emails.path_items(digest["new"]) + emails.button("See all of it as cards", f"{root}/feed", main=not parts)))
    if not parts:
        return ""
    picture, title, body = parts[0]
    body += "".join(emails.heading(t) + html for _, t, html in parts[1:])
    link = 'style="color:#f7d98a"'
    footer = (f'You get this because you turned on reminder emails. <a {link} href="{root}/settings">Change how often</a> in Settings, '
              f'or <a {link} href="{root}/unsubscribe/reviews?t={unsubscribe_token(uid)}">stop these emails</a>.')
    return emails.page(picture, title, subject, body, footer)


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
    next_items = _path_next() if plan["kinds"]["next"] else []
    digest = None
    if plan["kinds"]["digest"]:
        last = plan["last_digest"]
        last_dt = datetime.fromisoformat(last) if last else None
        if last_dt is not None and last_dt.tzinfo is None:
            last_dt = last_dt.replace(tzinfo=timezone.utc)
        if last_dt is None or now - last_dt >= DIGEST_EVERY - timedelta(hours=2):
            digest = _week_digest(now, next_items)
            if not (digest["new"] or digest["proved"]):
                digest = None
    if not queue and not quiet_days and not next_items and not digest:
        return "skipped: nothing due"
    why_not = _not_due_yet(now, plan)
    if why_not:
        return why_not
    if last_practice and now - last_practice < RECENT_PRACTICE:
        return "skipped: practised in the last 12 hours"
    subject, body, html = compose(uid, queue, quiet_days, next_items, digest)
    if dry_run:
        return f"would send: {subject}"
    if not mailer.send_email(email, subject, body, html,
                             unsubscribe=f"{_base_url()}/unsubscribe/reviews?t={unsubscribe_token(uid)}"):
        return "not sent: email is not configured or the send failed"
    settings.mark_review_email_sent(now.isoformat(timespec="seconds"))
    if quiet_days:
        settings.mark_quiet_email_sent(last_practice.isoformat())
    if digest:
        settings.mark_digest_sent(now.isoformat(timespec="seconds"))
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
