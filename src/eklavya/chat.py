"""The interactive conversation loop between the learner and the agent.

`run_turn` is a single request/response (easy to unit-test). `chat_loop` is the
human-facing REPL built on top of it.
"""

from __future__ import annotations

import uuid

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

from .commands import EXIT, SEND, handle_slash, strip_show_me


def new_thread() -> dict:
    """A fresh conversation id, so history persists across turns via the checkpointer."""
    return {"configurable": {"thread_id": str(uuid.uuid4())}}


def _approve_bash(console: Console | None, appr: dict, status=None) -> str:
    """Approve a run_bash command: safe read-only ones (reading the learner's own state) run
    without asking, as on the web; anything else asks in the terminal (safe default: reject).
    The "thinking…" spinner is paused while asking so the question and the typed answer show."""
    from .agent import approval_is_safe

    if approval_is_safe(appr):
        return "approve"
    if console is None:
        return "reject"
    if status is not None:
        status.stop()
    console.print(Panel(f"[bold]{appr['command']}[/]\n\n[dim]{appr['explanation']}[/]",
                        title="[yellow]⏻ download this for the lab?[/]" if appr.get("tool") == "open_exercise"
                        else "[yellow]⏻ run this command?[/]", border_style="yellow", padding=(0, 2)))
    ans = console.input("[yellow]approve? [y/N] ›[/] ").strip().lower()
    if status is not None:
        status.start()
    return "approve" if ans in ("y", "yes") else "reject"


def run_turn(agent, config: dict, user_text: str, console: Console | None = None,
             status=None, mode: str | None = None) -> str:
    """Send one user message, return the agent's final reply text (with a self-check
    correction appended). Pauses for terminal approval when the agent calls run_bash."""
    from .agent import pending_bash_approval, resume_with
    from .report import with_session_context
    from .verify import selfcheck

    # Same fresh temporal-context line the web injects, so CLI turns are time-aware too.
    try:  # no saved messages yet → the chat's opening turn (gets what onboarding saved)
        first_turn = not agent.get_state(config).values.get("messages")
    except Exception:
        first_turn = False
    inputs = {"messages": [{"role": "user",
                            "content": with_session_context(user_text, mode, first_turn=first_turn,
                                                surface="terminal chat: no code editor, code goes in the chat, /end ends the session")}]}
    while True:
        result = agent.invoke(inputs, config=config)
        appr = pending_bash_approval(agent, config)
        if not appr:
            break
        decision = _approve_bash(console, appr, status)
        inputs = resume_with(decision, appr.get("count", 1))
    reply = result["messages"][-1].text
    note = selfcheck(reply, context=user_text)  # what the learner asked → context-aware judge
    return reply + note if note else reply


def _turn(agent, config: dict, text: str, console: Console, mode: str | None) -> bool:
    """One turn on screen; False when the model key is the problem, which more typing won't fix."""
    from .providers import key_problem

    try:
        with console.status("[dim]thinking…[/]") as status:
            reply = run_turn(agent, config, text, console, status, mode)
    except Exception as exc:
        if why := key_problem(exc):
            console.print(f"[red]✗[/red] {why}")
            return False
        console.print(f"[red]✗[/red] That reply failed ({type(exc).__name__}: {str(exc)[:200]}). Send your message again.")
        return True
    _show(console, reply)
    return True


def _show(console: Console, text: str) -> None:
    console.print(Panel(Markdown(strip_show_me(text)), border_style="cyan", title="[bold cyan]Ekalavya[/]",
                        padding=(1, 2)))


def _autoname(thread_id: str, kickoff: str | None) -> None:
    """Name a chat from the learner's first real message (skipping the kickoff)."""
    try:
        from .chatstore import auto_title, get_title, rename_chat

        if get_title(thread_id) is None:
            title = auto_title(thread_id, skip={kickoff} if kickoff else None)
            if title:
                rename_chat(thread_id, title)
    except Exception:
        pass


def _rest_of_paste() -> list[str]:
    """Lines already waiting on stdin the instant one line was read: the rest of a multi-line
    paste. (A typed line never has more queued behind it.)"""
    import select
    import sys

    lines: list[str] = []
    try:
        while select.select([sys.stdin], [], [], 0.03)[0]:
            line = sys.stdin.readline()
            if not line:
                break
            lines.append(line.rstrip("\n"))
    except (OSError, ValueError):  # not a real terminal (tests, pipes on some platforms)
        pass
    return lines


def pasted_solution(text: str, burst_chars: int, mode: str | None) -> bool:
    """Should this chat message trip the cheat penalty? Only when the penalty is on, in a drill
    mode, and a single pasted burst dominates a message that defines a function or class."""
    from . import progress, settings

    return (settings.get_death_on_cheat() and (mode or "practice") in progress.CHAT_GUARDED_MODES
            and progress.looks_pasted_into_chat(text, burst_chars))


def chat_loop(agent, kickoff: str | None, console: Console | None = None,
              config: dict | None = None, mode: str | None = None,
              replay: list | None = None) -> None:
    """Run the REPL. `kickoff` starts a NEW chat; pass `config` + `replay` to resume an
    existing one. `mode` registers the chat in the shared history (listable/resumable
    from both the terminal and the web)."""
    console = console or Console()
    config = config or new_thread()
    thread_id = config["configurable"]["thread_id"]
    if mode:
        from .chatstore import touch_chat

        touch_chat(thread_id, mode=mode)
        from . import progress

        progress.note_thread(thread_id)  # bind this thread to the open sitting (for extraction)

    if replay:  # resuming — show the prior turns, don't re-run the kickoff
        for m in replay:
            if m["role"] == "you":
                console.print(f"[bold green]you ›[/] {m['text']}")
            else:
                _show(console, m["text"])
    elif kickoff:
        if not _turn(agent, config, kickoff, console, mode):
            return

    console.print("[dim](type your answer · /help for commands · /exit to leave)[/]\n")
    while True:
        try:
            first = console.input("[bold green]you ›[/] ")
        except (EOFError, KeyboardInterrupt):
            console.print("\n[dim]session paused. your progress is saved.[/]")
            break
        rest = _rest_of_paste()  # a multi-line paste arrives as ONE message, not one per line
        user = "\n".join([first, *rest]).strip()
        if not user:
            continue
        burst = len(user) if (rest or "\n" in first) else 0  # chars that arrived as one paste
        if pasted_solution(user, burst, mode):
            from . import progress

            lost = progress.penalise("a full solution was pasted into the chat")["lost"]
            console.print(Panel(f"[bold red]YOU DIED[/]\n\nA full solution was pasted into the chat.\n"
                                f"Souls dropped: [red]-{lost} XP[/]. Streak broken.\n"
                                "[dim]Type your answer yourself to reclaim them. "
                                "`/penalty off` turns this check off.[/]",
                                border_style="red", title="⚰  caught", title_align="left"))
            continue
        slash = handle_slash(user)
        if slash is not None and slash.startswith(SEND):
            user, slash = slash[len(SEND):], None
        if slash is not None:
            if slash == EXIT:
                console.print("[dim]session paused. your progress is saved.[/]")
                break
            console.print(Panel(slash, border_style="magenta", title="[magenta]/[/]", padding=(0, 2)))
            continue
        if not _turn(agent, config, user, console, mode):
            return
        if mode:
            _autoname(thread_id, kickoff)
