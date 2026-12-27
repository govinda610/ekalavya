"""Build the deepagents agent that does the teaching.

The agent is the brain (Socratic conversation, judgement); the tools are the
reliable hands (state, ratings, goals). We pass a GLM/MiniMax model instance and
a checkpointer so a conversation persists across turns on one thread_id.
"""

from __future__ import annotations

import logging
import re
import shlex
from pathlib import Path

from .fallback import build_fallback_chat_model

# A teaching turn can be long (explanations, code, whole artifacts), and thinking tokens count
# against the cap: at 4096 a scene spec often got only thinking and no answer. So the tutor uses
# each provider's documented maximum (providers.Provider.max_output) rather than a cap of our own.
from .providers import MAX_OUTPUT as _MAX_TOKENS

# A provider that reports an error is left at once (fallback.is_transient). This is only for one that
# goes silent: a slow first token is normal, so it is long.
STREAM_STALL_SECONDS = 150

# History: the tutor sees the WHOLE chat. Nothing is windowed or dropped. Only when a chat grows
# past ~255K tokens does deepagents' built-in SummarizationMiddleware compact it: it triggers at
# 85% of the model profile's `max_input_tokens` and keeps the most recent 10% verbatim. Every
# model in the chain has a 1M window except Kimi's k3-256k (256K), so 300K keeps compaction
# (~255K) inside all of them. Our failover model has no profile of its own, so we give it this.
_CONTEXT_BUDGET_TOKENS = 300_000

_log = logging.getLogger(__name__)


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

_CUT_OFF_HINT = (
    "\n\n(This usually means your reply hit the output limit and the tool call was cut off before "
    "its last arguments. If you were writing a long file, write it in parts: create it with the "
    "first part, then add the rest with edit_file.)"
)


def _with_cut_off_hint(text: str) -> str:
    """Add the output-limit explanation to a 'required argument missing' tool error."""
    if text.startswith("Error invoking tool") and "Field required" in text and _CUT_OFF_HINT not in text:
        return text + _CUT_OFF_HINT
    return text


def _build_tool_error_middleware():
    """A failed tool call goes back to the tutor as the tool's answer, so it can correct the call;
    otherwise one malformed argument would end the learner's turn. And when a required argument is
    missing, a provider cut the reply off mid-call (the endpoint still reports `tool_use`), and the bare
    schema error leads the model to retry the same oversized call: say what probably happened."""
    from langchain.agents.middleware import AgentMiddleware
    from langchain_core.messages import ToolMessage
    from langgraph.errors import GraphBubbleUp

    class _ToolErrorMiddleware(AgentMiddleware):
        def wrap_tool_call(self, request, handler):
            try:
                result = handler(request)
            except GraphBubbleUp:  # not an error: the tool is waiting for the learner's answer
                raise
            except Exception as exc:
                call = request.tool_call
                _log.warning("tool %s failed: %s: %s", call["name"], type(exc).__name__, exc)
                return ToolMessage(content=f"did not work: {type(exc).__name__}: {str(exc)[:600]}. Correct the call and try again.",
                                   name=call["name"], tool_call_id=call["id"], status="error")
            content = getattr(result, "content", None)
            if isinstance(content, str):
                hinted = _with_cut_off_hint(content)
                if hinted != content:
                    result = result.model_copy(update={"content": hinted})
            return result

    return _ToolErrorMiddleware()


# deepagents adds a builtin `execute` shell tool to every agent. We deliberately
# do NOT want the model to have it: all shell work goes through our own approval-
# gated `run_bash` tool. Excluding it at the source (rather than only asking the
# model not to call it in the prompt) is registered via a harness profile keyed on
# the model's resolved provider. Our FallbackChatModel always reports
# `ls_provider="fallbackchatmodel"`, so that key matches every session regardless
# of the underlying provider/model. Registration is additive and idempotent, so
# importing this module more than once is safe.
_EXECUTE_EXCLUDED = False

# Framework builtins the tutor never uses. They cost ~26k characters of tool definitions on every
# request (`task` alone is ~14k) and no saved chat ever called them: sub-agents and todo lists are
# out of scope, `ls`/`glob`/`grep` are read-only shell commands that run without approval through
# run_bash (see is_safe_bash), and `execute` is replaced by the approval-gated run_bash.
_HIDDEN_BUILTINS = frozenset({"execute", "task", "write_todos", "ls", "glob", "grep"})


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
        HarnessProfile(excluded_tools=_HIDDEN_BUILTINS),
    )
    _EXECUTE_EXCLUDED = True


# Read-only shell commands the tutor may run WITHOUT the human-approval prompt — the trace
# still shows they ran. Reading is safe because is_safe_bash also requires EVERY path argument to
# resolve inside the learner's own workspace (so `cat /etc/passwd` or `cat ~/.eklavya-data/users.db`
# still ask). No code execution (python), no state mutation, no env dump (could leak keys).
# Anything not on this list — running a script, editing or deleting a file, installing, the network —
# still requires approval, so the default is always "ask".
_SAFE_BASH_CMDS = frozenset({
    "pwd", "ls", "wc", "tree", "stat", "file", "du", "df", "date", "echo", "printf",
    "which", "basename", "dirname", "realpath", "sort", "uniq", "diff", "cmp",
    "cat", "head", "tail", "nl", "cut", "grep", "find", "test",
})
# Reject the whole command if it contains anything that could substitute or escape (so
# "cat $(…)" or a backtick is never auto-run), wherever it appears. Chaining and redirection
# (; & < >) are judged on the shell's own tokens instead, so a ";" or "|" INSIDE a quoted SQL
# query is fine; a pipe, `&&`, `||` or `;` between two safe commands is fine; the rest still asks.
# `{` because the shell turns `{/etc/passwd,x}` into two paths after we have looked at it.
_UNSAFE_BASH = re.compile(r"[`$\\{]|\n|--?exec|-ok|-delete|-fdelete|-fprint|-fls")

# A token looks like a path target (as opposed to a flag) if it isn't a bare `-x`/`--flag`.
# We treat every non-flag argument as a path that MUST resolve inside the tenant workspace.
_FLAG_RE = re.compile(r"^-")


_STARTS_WITH_CD = re.compile(r"cd\s+([\w./-]+)\s*&&\s*(.+)")


def _args_confined_to_workspace(args: list[str], start: Path | None = None) -> bool:
    """True only if every non-flag argument resolves to a path INSIDE the tenant workspace.

    Rejects absolute paths, `..` escapes, and `~` expansions that leave the workspace, so an
    auto-approved command can only ever touch the learner's own tree. `start` is the folder the command
    runs in when it begins with a `cd` (default: the workspace). A bare option (`-la`,
    `--color`) is ignored; anything that looks like a target is resolved (relative to the
    workspace, which is run_bash's cwd) and checked with is_relative_to — the same containment
    test workspace._is_forbidden uses.
    """
    from .workspace import workspace_dir

    ws = workspace_dir().resolve()
    for a in args:
        if _FLAG_RE.match(a):
            if "/" in a or ".." in a:
                return False  # a path inside an option (`grep -f/etc/passwd`)
            continue  # an option flag, not a path
        if "~" in a:
            return False  # never auto-expand a home reference
        if any(part.startswith(".") and re.search(r"[*?\[]", part) for part in a.split("/")):
            return False  # the shell can expand `.*` to `..`
        try:
            candidate = Path(a)
            resolved = (candidate if candidate.is_absolute() else (start or ws) / candidate).resolve()
        except Exception:
            return False
        if not resolved.is_relative_to(ws):
            return False
    return True


def is_safe_bash(command: str) -> bool:
    """True only for read-only commands that are safe to run without asking the learner:
    (a) every stage of the pipeline has a whitelisted verb, (b) no substitution and no shell
    operator that writes or hides anything (see `_pipeline_stages`), and (c) every path
    argument resolves INSIDE the tenant workspace.

    Target-aware: even a whitelisted verb is refused auto-approval if any argument points
    outside the workspace (absolute path, `..` escape, or `~`), so `ls /`, `stat ../../x`,
    or `du ~/.eklavya-data` all fall back to explicit approval rather than silently running.
    """
    from .workspace import real_paths, workspace_dir

    cmd, start = real_paths((command or "").strip()), None
    if not cmd or _UNSAFE_BASH.search(cmd):
        return False
    # `cd FOLDER && ...`: the rest runs in that folder, so its paths are judged from there. Any other `cd` asks.
    if (moved := _STARTS_WITH_CD.fullmatch(cmd)):
        ws = workspace_dir().resolve()
        start, cmd = (ws / moved[1]).resolve(), moved[2]
        if not start.is_dir() or not start.is_relative_to(ws):
            return False
    stages = _pipeline_stages(cmd)
    return bool(stages) and all(_is_safe_stage(stage, start) for stage in stages)


def _pipeline_stages(cmd: str) -> list[list[str]] | None:
    """The command split into pipeline stages by the shell's own rules (quotes respected), with a
    `2>/dev/null` or `2>&1` dropped; None when it uses any other operator (& < > >> or a subshell).
    `a && b`, `a || b` and `a; b` count as two stages: every stage has to be safe on its own."""
    try:
        lex = shlex.shlex(cmd, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        lex.commenters = ""  # shlex drops everything after any `#`; the shell runs what follows `a#`
        tokens = list(lex)
    except ValueError:
        return None
    stages, cur, i = [], [], 0
    while i < len(tokens):
        t = tokens[i]
        if t in ("|", "&&", "||", ";"):
            if not cur:
                return None
            stages.append(cur)
            cur = []
        elif t == "2" and tokens[i + 1:i + 3] == [">", "/dev/null"]:
            i += 2                                   # throwing away error output is harmless
        elif t == "2" and tokens[i + 1:i + 3] == [">&", "1"]:
            i += 2                                   # so is reading it with the rest
        elif t and all(c in "();<>|&" for c in t):
            return None                              # the background, a file or a subshell: ask
        else:
            cur.append(t)
        i += 1
    if not cur:
        return None
    stages.append(cur)
    return stages


def _is_safe_stage(parts: list[str], start: Path | None = None) -> bool:
    verb, args = parts[0], parts[1:]
    if verb == "sqlite3":
        return _is_readonly_sqlite(args, start)
    if verb not in _SAFE_BASH_CMDS:
        return False
    # These can WRITE: `sort -o FILE` (also as `-uo`), `tree -o FILE`, `uniq IN OUT`; and sort's
    # long options can run a program (`--compress-program`).
    if verb == "sort" and not all(re.fullmatch(r"-[bdfghiMnrsuVkt0-9.,:|]+", a)
                                  for a in args if _FLAG_RE.match(a)):
        return False
    if verb == "tree" and any(re.match(r"-[^-]*o|--output", a) for a in args):
        return False
    if verb == "uniq" and sum(1 for a in args if not _FLAG_RE.match(a)) > 1:
        return False
    return _args_confined_to_workspace(args, start)


_SQL_READ_ONLY = re.compile(r"^\s*(select|with)\b", re.IGNORECASE)
_SQL_WRITES = re.compile(r"\b(insert|update|delete|drop|alter|create|attach|replace|vacuum|pragma)\b"
                         # the sqlite3 program's own functions that reach files or run programs
                         r"|\b(readfile|writefile|edit|load_extension|fsdir|zipfile)\b\W*\(",
                         re.IGNORECASE)


def _is_readonly_sqlite(args: list[str], start: Path | None = None) -> bool:
    """`sqlite3 -readonly <db in the workspace> "SELECT …"` — reading state is routine for the tutor
    (the prompts tell it to query eklavya.db), so a read-only SELECT runs without asking. Needs the
    `-readonly` flag (SQLite itself then refuses writes), a database path inside the workspace, and
    SQL that begins with SELECT/WITH and names no write keyword."""
    if "-readonly" not in args:
        return False
    rest = [a for a in args if a != "-readonly"]
    if len(rest) != 2:
        return False
    db, sql = rest
    return (_args_confined_to_workspace([db], start) and bool(_SQL_READ_ONLY.match(sql))
            and not _SQL_WRITES.search(sql))


def pending_bash_approval(agent, config) -> dict | None:
    """If the agent paused for the learner's approval (a run_bash command, or a lab's download in
    open_exercise), return what it wants to do; else None.

    The model can ask for several commands in one turn, and the agent then waits for one
    decision per command. `commands` lists them all and `count` says how many decisions the
    resume must carry (see `resume_with`); `command`/`explanation` join them for display."""
    try:
        interrupts = getattr(agent.get_state(config), "interrupts", None) or ()
    except Exception:
        return None
    if not interrupts:
        return None
    reqs = (interrupts[0].value or {}).get("action_requests") or []
    if not reqs:
        return None
    commands = [{"command": (r.get("args") or {}).get("command", ""),
                 "explanation": (r.get("args") or {}).get("explanation", "")} for r in reqs]
    return {"tool": reqs[0].get("name", "run_bash"), "count": len(commands), "commands": commands,
            "command": "\n".join(c["command"] for c in commands),
            "explanation": " · ".join(c["explanation"] for c in commands if c["explanation"])}


def approval_is_safe(approval: dict) -> bool:
    """Every waiting command is a safe read-only one, or an install that run_bash refuses by itself, so
    there is nothing to ask the learner."""
    from .tools import is_install
    if approval.get("tool", "run_bash") != "run_bash":
        return False  # a lab's download is always the learner's choice
    commands = approval.get("commands") or [{"command": approval.get("command", "")}]
    return all(is_safe_bash(c.get("command", "")) or is_install(c.get("command", "")) for c in commands)


def resume_with(decision: str, count: int = 1):
    """The resume command for a paused run: the same decision for each waiting command."""
    from langgraph.types import Command

    return Command(resume={"decisions": [{"type": decision}] * max(1, count)})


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
    from .workspace import SKILLS_ROUTE, build_backend

    # A resilient model: leads with the requested/default provider, then transparently
    # hops to the next configured provider on a transient/provider error, so one
    # provider being down or rate-limited doesn't kill the session. Single-provider
    # setups get a chain of length 1 — identical to before.
    # A stalled provider must not leave the learner on "thinking": the reply streams, so this is
    # the longest wait for the NEXT piece of it; then the next provider takes over (the SDK's own
    # retries are off because the failover is the retry). Without it the SDK waits 10 min x 3.
    chat = build_fallback_chat_model(provider, model=model, balance=balance, max_tokens=_MAX_TOKENS,
                                     timeout=STREAM_STALL_SECONDS, max_retries=0)
    chat.profile = {**(chat.profile or {}), "max_input_tokens": _CONTEXT_BUDGET_TOKENS}
    return create_deep_agent(
        model=chat,
        tools=list(tools) + cached_mcp_tools(),  # + web search / docs, when warmed
        system_prompt=system_prompt,
        middleware=[_build_tool_log_middleware(),         # real-time teaching-move trace
                    _build_tool_error_middleware()],      # a failed call goes back to the tutor to correct
        backend=build_backend(),  # read-broad host + write-confined /workspace
        skills=[SKILLS_ROUTE],  # visual-design, practice-decks, explainer-visuals (read when needed)
        checkpointer=checkpointer,
        interrupt_on={"run_bash": {"allowed_decisions": ["approve", "reject"]}},  # human approval
    )


def nested_model_output(chunk, meta) -> bool:
    """True for a streamed AI chunk that came from a model called INSIDE a tool (the rubric
    judge, the hint helper, ...) rather than from the tutor itself. LangGraph's "messages"
    stream yields every chat-model call in the run, tagged with the graph node it ran in;
    tutor text comes from the "model" node, tool internals from "tools". Tool results
    themselves (type "tool") are not affected."""
    return getattr(chunk, "type", "") != "tool" and (meta or {}).get("langgraph_node") == "tools"

