"""User accounts for the multi-user (served) deployment.

A small **global** SQLite database — ``$EKLAVYA_DATA_ROOT/users.db`` — holds the account
table, one row per user. It lives at the data-root level, NOT inside any per-user home,
so a user's own workspace can never read or write the account table.

Sessions are signed cookies (no server-side session table — see §0.5 of the deployment
plan); this module only owns *accounts* and *password hashing*. The signing/verifying of
the session cookie lives in ``middleware.py``.

The account model is always on: locally there's a single frictionless default account
(``ensure_local_user``), while a deployed install has one row per real user. Passwords are
hashed with argon2id (``argon2-cffi``).
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
import time
import uuid

from . import config

# Practical email validation — also rejects HTML/JS metacharacters (', ", <, >, ;, spaces),
# so a hostile "email" can't be smuggled into any page that renders it.
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            TEXT PRIMARY KEY,       -- short slug/uuid; also the on-disk home dir name
    email         TEXT NOT NULL UNIQUE,   -- stored lowercased
    password_hash TEXT NOT NULL,          -- argon2id
    status        TEXT NOT NULL DEFAULT 'active',  -- active | pending (awaiting owner approval)
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


def _connect() -> sqlite3.Connection:
    """Open (and create on first use) the shared users.db at the data-root level."""
    root = config.data_root()
    root.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(root / "users.db")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000;")
    conn.executescript(_SCHEMA)
    # additive migration for accounts created before the approval gate existed
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
    if "status" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN status TEXT NOT NULL DEFAULT 'active'")
    # additive migration for the opt-in leaderboard (deployed multi-user). These columns are
    # NULL/0 on every existing row, so no account's data/handle/streak is touched. `lb_handle`
    # is unique when non-null, CASE-INSENSITIVELY (a partial expression index) — two users can
    # both be opted-out (handle NULL) but no two can claim the same handle regardless of case.
    if "lb_opted_in" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN lb_opted_in INTEGER NOT NULL DEFAULT 0")
    if "lb_handle" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN lb_handle TEXT")
    if "password_changed_at" not in cols:      # unix seconds; sessions signed before it are refused
        conn.execute("ALTER TABLE users ADD COLUMN password_changed_at INTEGER")
    if "lb_joined_at" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN lb_joined_at TEXT")
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_lb_handle "
        "ON users(lower(lb_handle)) WHERE lb_handle IS NOT NULL"
    )
    return conn


def _hasher():
    """The argon2 PasswordHasher (library defaults are sensible). Imported lazily so the
    dependency is only required in multi-user/served mode."""
    from argon2 import PasswordHasher

    return PasswordHasher()


def create_user(email: str, password: str, status: str = "active") -> str:
    """Create an account and return its uid. Raises ``ValueError`` if the email already
    exists or the password is too short (< 10 chars). The password is argon2-hashed; the
    plaintext is never stored or logged. ``status`` is 'active' normally, or 'pending' when
    the signup-approval gate is on (the owner approves before the account can log in)."""
    email = email.strip().lower()
    if not _EMAIL_RE.match(email) or len(email) > 254:
        raise ValueError("a valid email is required")
    if len(password) < 10:
        raise ValueError("password must be at least 10 characters")
    uid = uuid.uuid4().hex[:12]
    password_hash = _hasher().hash(password)
    conn = _connect()
    try:
        conn.execute(
            "INSERT INTO users(id, email, password_hash, status) VALUES(?, ?, ?, ?)",
            (uid, email, password_hash, status),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        raise ValueError(f"an account already exists for {email}: log in instead") from exc
    finally:
        conn.close()
    return uid


def approve_user(email: str) -> bool:
    """Mark a pending account active. Returns True if a matching account was updated."""
    email = email.strip().lower()
    conn = _connect()
    try:
        cur = conn.execute("UPDATE users SET status='active' WHERE email=?", (email,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def reject_user(email: str) -> bool:
    """Delete a PENDING account (a rejected signup). Returns True if a pending row was removed.

    Deliberately scoped to ``status != 'active'`` so an already-approved/active account can
    NEVER be deleted through this path — rejecting only ever removes an awaiting-approval
    signup. We delete (rather than mark 'rejected') to keep the model simple: the email frees
    up again for a fresh attempt."""
    email = email.strip().lower()
    conn = _connect()
    try:
        cur = conn.execute(
            "DELETE FROM users WHERE email=? AND status != 'active'", (email,)
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def list_pending() -> list[dict]:
    """Accounts awaiting approval (status != 'active'), oldest first."""
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT id, email, created_at FROM users WHERE status != 'active' ORDER BY created_at"
        ).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def verify_login(email: str, password: str) -> str | None:
    """Return the uid if the email+password match, else None. Constant-time verify is
    handled by argon2; a missing user still runs a dummy verify to avoid leaking (via
    timing) whether the email exists."""
    email = email.strip().lower()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT id, password_hash FROM users WHERE email = ?", (email,)
        ).fetchone()
    finally:
        conn.close()
    ph = _hasher()
    if row is None:
        # dummy verify so a nonexistent email costs about the same as a wrong password
        try:
            ph.verify("$argon2id$v=19$m=65536,t=3,p=4$AAAAAAAAAAAAAAAAAAAAAA$"
                      "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", password)
        except Exception:
            pass
        return None
    try:
        ph.verify(row["password_hash"], password)
    except Exception:
        return None
    return row["id"]


RESET_MAX_AGE = 3600  # seconds a password-reset link works


def _reset_signer():
    from itsdangerous import URLSafeTimedSerializer

    from .middleware import _secret

    return URLSafeTimedSerializer(_secret(), salt="password-reset")


def _password_hash(uid: str) -> str | None:
    conn = _connect()
    try:
        row = conn.execute("SELECT password_hash FROM users WHERE id = ? AND status = 'active'", (uid,)).fetchone()
    finally:
        conn.close()
    return row["password_hash"] if row else None


def _fingerprint(password_hash: str) -> str:
    return hashlib.sha256(password_hash.encode()).hexdigest()[:24]


def reset_token(uid: str) -> str:
    """A signed token that lets its holder set a new password for ``uid``. It carries a
    fingerprint of the current password, so it stops working once that password changes."""
    return _reset_signer().dumps([uid, _fingerprint(_password_hash(uid) or "")])


def uid_from_reset_token(token: str) -> str | None:
    """The account a valid reset token belongs to, or None (forged, expired or already used)."""
    from itsdangerous import BadData

    try:
        uid, fingerprint = _reset_signer().loads(token, max_age=RESET_MAX_AGE)
    except (BadData, ValueError, TypeError):
        return None
    current = _password_hash(uid)
    return uid if current and _fingerprint(current) == fingerprint else None


def set_password(uid: str, password: str) -> None:
    """Store a new password. Every session signed before now stops working."""
    if len(password) < 10:
        raise ValueError("password must be at least 10 characters")
    conn = _connect()
    try:
        conn.execute("UPDATE users SET password_hash = ?, password_changed_at = ? WHERE id = ?",
                     (_hasher().hash(password), int(time.time()), uid))
        conn.commit()
    finally:
        conn.close()


def get_user_by_email(email: str) -> dict | None:
    """Return {id, email, status, created_at} for an email (lowercased), or None."""
    email = email.strip().lower()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT id, email, status, created_at FROM users WHERE email = ?", (email,)
        ).fetchone()
    finally:
        conn.close()
    return dict(row) if row else None


def resolve_user_ref(ref: str) -> str | None:
    """Resolve a user reference (an email OR a uid) to a uid, or None if no such account.
    Used by ``EKLAVYA_USER`` / the CLI ``--user`` flag."""
    ref = ref.strip()
    if not ref:
        return None
    if "@" in ref:
        u = get_user_by_email(ref)
        return u["id"] if u else None
    return ref if get_user(ref) else None


def ensure_local_user() -> str:
    """Return a frictionless local account's uid, creating one on first run.

    For a solo local self-host we don't want to force email+password on every command. If an
    account already exists we return it (the sole one; or raise if it's ambiguous — the
    caller handles that upstream). Otherwise we mint a low-ceremony local account with a
    synthesised local email and a random password (never shown; login is via the stored
    default, not a form). Deployed installs never call this — they use full signup/login.
    """
    users = list_users()
    if len(users) == 1:
        return users[0]["id"]
    if len(users) > 1:
        raise ValueError("multiple accounts exist — designate one with `eklavya login`.")
    password = uuid.uuid4().hex + uuid.uuid4().hex  # 64 hex chars, never surfaced
    return create_user("local@eklavya.local", password, status="active")


def get_user(uid: str) -> dict | None:
    """Return {id, email, status, created_at, password_changed_at} for a uid, or None."""
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT id, email, status, created_at, password_changed_at FROM users WHERE id = ?", (uid,)
        ).fetchone()
    finally:
        conn.close()
    return dict(row) if row else None


def list_users() -> list[dict]:
    """All accounts (email + created_at), newest last — for the ``listusers`` CLI."""
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT id, email, status, created_at FROM users ORDER BY created_at"
        ).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


# --- opt-in leaderboard (deployed multi-user) -------------------------------
# The board is opt-in and privacy-safe: a user appears ONLY after choosing a public handle
# and opting in. Email/real-name/uid are never part of a board row — only the handle + the
# numeric stats aggregated (read-only) from each opted-in user's own per-user database.


def handle_taken(handle: str, except_uid: str | None = None) -> bool:
    """True if `handle` is already claimed (case-insensitively) by a DIFFERENT account.

    `except_uid` is excluded so a user editing their own handle to a new case-variant of the
    same handle isn't blocked by their own row."""
    handle = (handle or "").strip()
    if not handle:
        return False
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT id FROM users WHERE lb_handle IS NOT NULL "
            "AND lower(lb_handle) = lower(?) AND id != ?",
            (handle, except_uid or ""),
        ).fetchone()
    finally:
        conn.close()
    return row is not None


def set_leaderboard(uid: str, opted_in: bool, handle: str | None = None) -> None:
    """Set a user's leaderboard opt-in state (and handle when opting in).

    Opting in requires a handle and records `lb_joined_at` on the FIRST join only (re-opting
    in keeps the original join time). Opting out flips the flag off but PRESERVES the handle,
    so re-joining reuses it and no other user can grab it in the meantime. Raises ValueError
    if the handle is already taken by another account (caller validates format first)."""
    conn = _connect()
    try:
        if opted_in:
            handle = (handle or "").strip()
            if not handle:
                raise ValueError("a handle is required to join the leaderboard")
            if handle_taken(handle, except_uid=uid):
                raise ValueError("that handle is already taken")
            row = conn.execute("SELECT lb_joined_at FROM users WHERE id = ?", (uid,)).fetchone()
            joined = (row["lb_joined_at"] if row else None) or _now_iso()
            conn.execute(
                "UPDATE users SET lb_opted_in = 1, lb_handle = ?, lb_joined_at = ? WHERE id = ?",
                (handle, joined, uid),
            )
        else:
            conn.execute("UPDATE users SET lb_opted_in = 0 WHERE id = ?", (uid,))
        conn.commit()
    finally:
        conn.close()


def leaderboard_profile(uid: str) -> dict:
    """This user's leaderboard state: {opted_in: bool, handle: str|None, joined_at: str|None}."""
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT lb_opted_in, lb_handle, lb_joined_at FROM users WHERE id = ?", (uid,)
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return {"opted_in": False, "handle": None, "joined_at": None}
    return {
        "opted_in": bool(row["lb_opted_in"]),
        "handle": row["lb_handle"],
        "joined_at": row["lb_joined_at"],
    }


def opted_in_users() -> list[dict]:
    """Every opted-in account as {id, handle}, oldest join first. The ONLY email/name-free
    projection the leaderboard aggregator reads — it never selects email or real name."""
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT id, lb_handle AS handle FROM users "
            "WHERE lb_opted_in = 1 AND lb_handle IS NOT NULL "
            "ORDER BY lb_joined_at, id"
        ).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def _now_iso() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --- login throttle (in-memory, no dependency) -----------------------------
# A deliberately tiny lockout keyed by (email, client-ip): after MAX_FAILS failed logins
# inside WINDOW seconds, further attempts are refused for the rest of the window. It is a
# plain dict of timestamps — it RESETS ON RESTART and is per-process, which is acceptable
# for the small private (2-user) deployment this ships for. The one approved deviation
# from "no rate-limiting" (§0.5), scoped to the public-facing login form only.

MAX_FAILS = 5
WINDOW = 15 * 60  # seconds

_fails: dict[tuple[str, str], list[float]] = {}


def _recent(key: tuple[str, str], now: float) -> list[float]:
    return [t for t in _fails.get(key, []) if now - t < WINDOW]


def is_locked(email: str, ip: str) -> bool:
    """True if this (email, ip) has hit the failed-attempt ceiling within the window."""
    key = (email.strip().lower(), ip or "")
    return len(_recent(key, time.time())) >= MAX_FAILS


def record_failure(email: str, ip: str) -> None:
    """Note a failed login for throttling."""
    now = time.time()
    key = (email.strip().lower(), ip or "")
    _fails[key] = _recent(key, now) + [now]
    # Opportunistic sweep so the dict can't grow unbounded on a long-lived process: once it
    # gets large, drop every key whose failures have all aged out of the window.
    if len(_fails) > 512:
        for k in [k for k, v in list(_fails.items()) if not _recent(k, now)]:
            _fails.pop(k, None)


def reset_failures(email: str, ip: str) -> None:
    """Clear the failed-attempt counter after a successful login."""
    _fails.pop((email.strip().lower(), ip or ""), None)
