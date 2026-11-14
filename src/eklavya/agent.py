"""Build the deepagents agent that does the teaching.

The agent is the brain (Socratic conversation, judgement); the tools are the
reliable hands (state, ratings, goals). We pass a GLM/MiniMax model instance and
a checkpointer so a conversation persists across turns on one thread_id.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

from .fallback import build_fallback_chat_model

# A teaching turn can be long (explanations, code); give it room. This also covers the model's
# thinking tokens, which count against the cap: at 4096 a scene spec often got only thinking and
# no answer (stop_reason=max_tokens), so the reply was empty or cut off mid-JSON.
_MAX_TOKENS = 16000

# History budget: the checkpointer replays the WHOLE growing thread every turn, so a long
# session otherwise re-sends an ever-larger transcript (cost + latency + context-window risk).
# We window the messages the MODEL sees to the most recent N (the system prompt + our injected
# per-turn context/preferences are always kept), so old turns fall out of the sent history while
# still living in the checkpoint. The count is generous — recent continuity matters for teaching.
_HISTORY_MAX_MESSAGES = 40


def _build_history_window_middleware():
    """A middleware that trims the model's message history to the last _HISTORY_MAX_MESSAGES.

    Uses langchain's `trim_messages` (strategy="last"), keeping the system message and starting
    the kept window on a human turn so tool-call/tool-result pairs stay valid (an orphaned tool
    message breaks the provider API). token_counter=len budgets by MESSAGE COUNT — simple and
    tokenizer-free; the real token cap is the provider's, this just bounds unbounded replay.
    """
    from langchain.agents.middleware import AgentMiddleware
    from langchain_core.messages import trim_messages

    class _HistoryWindowMiddleware(AgentMiddleware):
        def wrap_model_call(self, request, handler):
            msgs = request.messages
            if len(msgs) > _HISTORY_MAX_MESSAGES:
                trimmed = trim_messages(
                    msgs,
                    max_tokens=_HISTORY_MAX_MESSAGES,
                    token_counter=len,  # budget by message count, not tokens
                    strategy="last",
                    start_on="human",       # keep tool-call/result pairs intact
                    include_system=True,    # never drop the system prompt
                    allow_partial=False,
                )
                if trimmed:  # never send an empty history; fall back to the full list if so
                    request = request.override(messages=trimmed)
            return handler(request)

    return _HistoryWindowMiddleware()


def _build_tool_log_middleware():
    """A middleware that logs each tool call into tutor_turns in REAL TIME — the queryable
    "what teaching move did the tutor just make" trace. turn_kind is `tool:<name>`; the
    concept/pillar/axis/subject are lifted from the tool args when present, so grade_* and
    suggest_focus land on the right curriculum cell. record_attempt later stamps the attempt
    outcome onto these rows, turning them into (move → result) pairs. Entirely fail-safe:
    logging never alters the tool result and any error is swallowed, so a logging hiccup can
    never break a lesson."""
    from langchain.agents.middleware import AgentMiddleware

    class _ToolLogMiddleware(AgentMiddleware):
        def wrap_tool_call(self, request, handler):
            try:
                from . import tools

                tc = getattr(request, "tool_call", None) or {}
                name = tc.get("name") if isinstance(tc, dict) else None
                args = (tc.get("args") if isinstance(tc, dict) else None) or {}
                if name:
                    tools.log_tutor_turn(
                        f"tool:{name}",
                        labeled_by="middleware",
                        subject=args.get("subject"),
                        pillar=args.get("pillar"),
                        axis=args.get("axis"),
                        concept=args.get("concept"),
                    )
            except Exception:
                pass  # logging must never break a tool call
            return handler(request)

    return _ToolLogMiddleware()

# deepagents adds a builtin `execute` shell tool to every agent. We deliberately
# do NOT want the model to have it: all shell work goes through our own approval-
# gated `run_bash` tool. Excluding it at the source (rather than only asking the
# model not to call it in the prompt) is registered via a harness profile keyed on
# the model's resolved provider. Our FallbackChatModel always reports
# `ls_provider="fallbackchatmodel"`, so that key matches every session regardless
# of the underlying provider/model. Registration is additive and idempotent, so
# importing this module more than once is safe.
_EXECUTE_EXCLUDED = False


def _exclude_execute_tool() -> None:
    """Register a harness profile that drops the builtin `execute` tool.

    deepagents' documented way to remove a builtin tool is a HarnessProfile with
    `excluded_tools`; a `_ToolExclusionMiddleware` then filters it from the tool
    set the model sees (`wrap_model_call`), so the model can never call it.
    """
    global _EXECUTE_EXCLUDED
    if _EXECUTE_EXCLUDED:
        return
    from deepagents import HarnessProfile, register_harness_profile

    register_harness_profile(
        "fallbackchatmodel",
        HarnessProfile(excluded_tools=frozenset({"execute"})),
    )
    _EXECUTE_EXCLUDED = True


# Read-only shell commands the tutor may run WITHOUT the human-approval prompt — the trace
# still shows they ran. Kept deliberately tight: navigation/inspection only, no code execution
# (python), no state mutation (sqlite3 can write), no env dump (could leak keys). File-READ
# commands (cat/head/tail/grep/nl/cut/less …) are deliberately NOT here: reading a file's
# CONTENTS is exactly the exfil vector (cat /etc/passwd, cat ~/.eklavya-data/users.db), so any
# file read now requires the learner's explicit approval instead of silently auto-running.
# Anything not on this list still requires approval, so the default is always "ask".
_SAFE_BASH_CMDS = frozenset({
    "pwd", "ls", "wc", "tree", "stat", "file", "du", "df", "date", "echo", "printf",
    "which", "basename", "dirname", "realpath", "sort", "uniq", "diff", "cmp",
})
# Reject the whole command if it contains any shell metacharacter that could chain, redirect,
# substitute, or escape into something unsafe (so "ls; rm -rf" or "cat $(…)" is never auto-run).
_UNSAFE_BASH = re.compile(r"[;&|<>`$\\]|\n|--?exec|-delete|-fdelete")

# A token looks like a path target (as opposed to a flag) if it isn't a bare `-x`/`--flag`.
# We treat every non-flag argument as a path that MUST resolve inside the tenant workspace.
_FLAG_RE = re.compile(r"^-")


def _args_confined_to_workspace(args: list[str]) -> bool:
    """True only if every non-flag argument resolves to a path INSIDE the tenant workspace.

    Rejects absolute paths, `..` escapes, and `~` expansions that leave the workspace, so an
    auto-approved command can only ever touch the learner's own tree. A bare option (`-la`,
    `--color`) is ignored; anything that looks like a target is resolved (relative to the
    workspace, which is run_bash's cwd) and checked with is_relative_to — the same containment
    test workspace._is_forbidden uses.
    """
    from .workspace import workspace_dir

    ws = workspace_dir().resolve()
    for a in args:
        if _FLAG_RE.match(a):
            continue  # an option flag, not a path
        if "~" in a:
            return False  # never auto-expand a home reference
        try:
            candidate = Path(a)
            resolved = (candidate if candidate.is_absolute() else ws / candidate).resolve()
        except Exception:
            return False
        if not resolved.is_relative_to(ws):
            return False
    return True


def is_safe_bash(command: str) -> bool:
    """True only for a single, simple, read-only command that (a) has a whitelisted verb,
    (b) has no chaining/redirection/substitution, and (c) whose every path argument resolves
    INSIDE the tenant workspace — safe to run without asking the learner.

    Target-aware: even a whitelisted verb is refused auto-approval if any argument points
    outside the workspace (absolute path, `..` escape, or `~`), so `ls /`, `stat ../../x`,
    or `du ~/.eklavya-data` all fall back to explicit approval rather than silently running.
    """
    cmd = (command or "").strip()
    if not cmd or _UNSAFE_BASH.search(cmd):
        return False
    try:
        parts = shlex.split(cmd)
    except ValueError:
        return False
    if not parts or parts[0] not in _SAFE_BASH_CMDS:
        return False
    return _args_confined_to_workspace(parts[1:])


def pending_bash_approval(agent, config) -> dict | None:
    """If the agent paused for run_bash approval, return {tool, command, explanation}; else None."""
    try:
        interrupts = getattr(agent.get_state(config), "interrupts", None) or ()
    except Exception:
        return None
    if not interrupts:
        return None
    reqs = (interrupts[0].value or {}).get("action_requests") or []
    if not reqs:
        return None
    args = reqs[0].get("args") or {}
    return {"tool": reqs[0].get("name", "run_bash"),
            "command": args.get("command", ""), "explanation": args.get("explanation", "")}


def build_agent(system_prompt: str, tools: list, provider: str | None = None,
                model: str | None = None, checkpointer=None, balance: bool | None = None):
    """Create a deep agent with our tools and prompt, wired to a provider.

    Defaults to the persistent SQLite checkpointer so conversations survive restarts
    and can be listed/resumed from the chats window. Pass `checkpointer` to override
    (e.g. an in-memory one for a throwaway agent).
    """
    from deepagents import create_deep_agent

    _exclude_execute_tool()

    if checkpointer is None:
        from .chatstore import get_checkpointer

        checkpointer = get_checkpointer()

    from .mcp_client import cached_mcp_tools
    from .workspace import build_backend

    # A resilient model: leads with the requested/default provider, then transparently
    # hops to the next configured provider on a transient/provider error, so one
    # provider being down or rate-limited doesn't kill the session. Single-provider
    # setups get a chain of length 1 — identical to before.
    chat = build_fallback_chat_model(provider, model=model, balance=balance, max_tokens=_MAX_TOKENS)
    return create_deep_agent(
        model=chat,
        tools=list(tools) + cached_mcp_tools(),  # + web search / docs, when warmed
        system_prompt=system_prompt,
        middleware=[_build_history_window_middleware(),  # window the replayed history
                    _build_tool_log_middleware()],        # real-time teaching-move trace
        backend=build_backend(),  # read-broad host + write-confined /workspace
        checkpointer=checkpointer,
        interrupt_on={"run_bash": {"allowed_decisions": ["approve", "reject"]}},  # human approval
    )
