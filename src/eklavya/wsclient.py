"""The learner's web-search MCP, reached through its `ws` command-line tool.

Each learner uses their own profile on the server (their own site logins): the server URL and
that profile's token live in `ws.env` in the learner's home, readable by the owner only. The
browser never sees it (it is not in settings.json). On a personal machine with no ws.env, `ws`
falls back to its own config (~/.config/ws/env); a deployed server never does, so one
learner can never end up using another's logins.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess

from . import config

MAX_CHARS = 200_000          # ws saves longer output to a file; ask for it inline instead


def _env_file():
    return config.paths().home / "ws.env"


def save_profile(url: str, token: str) -> None:
    """Store this learner's web-search server URL and profile token (owner-only file)."""
    url, token = url.strip(), token.strip()
    if not url.startswith("https://") and not url.startswith("http://127.0.0.1"):
        raise ValueError("the web-search server URL must start with https://")
    if not re.fullmatch(r"[A-Za-z0-9._~+/=-]{16,}", token):
        raise ValueError("that doesn't look like a web-search token")
    path = _env_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(f"MCP_URL={url}\nMCP_AUTH_TOKEN={token}\n")


def _profile() -> dict:
    try:
        lines = _env_file().read_text().splitlines()
    except FileNotFoundError:
        return {}
    return dict(line.split("=", 1) for line in lines if "=" in line)


def available() -> bool:
    """Whether this learner can reach a web-search server right now."""
    if not shutil.which(os.environ.get("EKLAVYA_WS_BIN", "ws")):
        return False
    return bool(_profile()) or not config.DEPLOYED


def run(*args: str, timeout: int = 240) -> str:
    """Run `ws ARGS...` as this learner and return its text output. Raises RuntimeError on failure."""
    if not available():
        raise RuntimeError("no web-search profile set up for this learner")
    env = {k: v for k, v in os.environ.items() if k not in ("MCP_URL", "MCP_AUTH_TOKEN")}
    env.update(_profile())
    env["WS_MAX_CHARS"] = str(MAX_CHARS)
    env["WS_OUT_DIR"] = str(config.paths().home / "ws-out")
    try:
        done = subprocess.run([os.environ.get("EKLAVYA_WS_BIN", "ws"), *args], capture_output=True,
                              text=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"ws {args[0]} timed out") from exc
    if done.returncode != 0:
        raise RuntimeError(f"ws {args[0]} failed: {(done.stderr or done.stdout).strip()[:300]}")
    return done.stdout


def transcript(url: str) -> str:
    """A video's or podcast episode's words, with [m:ss] time marks."""
    return _whole("transcript", url)


def page(url: str) -> str:
    """A web page's text, for pages a plain read can't get."""
    return _whole("fetch_page", url)


def _whole(tool: str, url: str) -> str:
    """Everything a reading tool has: the short commands stop at the first page of 6,000-8,000 characters."""
    return run("call", tool, json.dumps({"url": url, "max_chars": MAX_CHARS}))
