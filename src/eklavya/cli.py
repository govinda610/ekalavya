"""The `eklavya` command-line entry point.

P0 surface: `eklavya` (splash), `version`, `init`, `doctor`. Practice commands
(`onboard`, `drill`, `tui`, `serve`) arrive with later phases.
"""

from __future__ import annotations

import importlib.util
import platform
import re
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from . import __version__, banner, config
from .db import init_db, schema_version
from .providers import all_providers, configured_providers, login_problem

app = typer.Typer(
    add_completion=False,
    help="Ekalavya — an AI coding tutor. Swadhyaya · Sadhana · Siddhi.",
    no_args_is_help=False,
)
console = Console()

# Commands that manage/inspect accounts directly and must NOT trigger the auto-bind (which
# would resolve/create a local account): the account-session verbs + the deployment admin
# verbs (which operate on the shared users.db / migration, not a single bound home), and
# ``serve`` (the web app binds each request's own account via the auth middleware — a CLI
# pre-bind would be wrong, and would wrongly refuse to start on an ambiguous multi-account
# machine). ``reminders`` walks every account itself, each in its own context.
_NO_BIND = {"scene-verify", "login", "logout", "whoami", "adduser", "listusers", "approve", "migrate",
            "version", "serve", "reminders", "collect"}


@app.callback(invoke_without_command=True)
def _root(
    ctx: typer.Context,
    user: str = typer.Option(None, "--user", "-u", help="account to run as (email or uid); "
                             "defaults to your local account"),
) -> None:
    """Bind the account for this invocation, then dispatch.

    Runs before every subcommand: it resolves the local account (``--user`` / EKLAVYA_USER /
    stored default / sole account / first-run) and binds it so all per-account state (db,
    profile, checkpoints) routes to it. ``login``/``logout``/``whoami`` bind it themselves.
    """
    # Stash the requested account so the self-binding account verbs (login/whoami) honour the
    # `--user` flag too — they run before their own body and re-resolve, so they read it here.
    ctx.obj = user
    # Account-management + deployment-admin commands manage/inspect accounts directly (they
    # must NOT auto-create or bind a local account); everything else runs as a bound account.
    if ctx.invoked_subcommand in _NO_BIND:
        return
    _bind_account(user)
    if ctx.invoked_subcommand != "serve":
        # A terminal process serves one account. Make it the process-wide fallback too, so
        # work on other threads (the TUI's UI loop and reply workers, MCP handlers) uses this
        # account instead of the retired ~/.eklavya. Not for `serve`: the web binds per request.
        import os

        os.environ["EKLAVYA_HOME"] = str(config.paths().home)
    if ctx.invoked_subcommand is not None:
        return
    init_db()
    if _first_run():
        console.print("[dim]Welcome — first run. Let's build your baseline.[/]\n")
        onboard(provider=None)
    else:
        tui(minutes=30, provider=None, guard=True)


def _bind_account(user: str | None = None) -> str:
    """Resolve + bind the account for the CLI/TUI (set the contextvar, create its home).
    Returns the bound uid (the home basename when EKLAVYA_HOME pins the home directly).

    Precedence mirrors the web middleware: an explicit ``--user`` wins; otherwise, when the
    EKLAVYA_HOME "which home" override is set (tests / ad-hoc runs), bind that home directly
    rather than resolving a data-root account; otherwise resolve the local default account.
    """
    import os

    if not user and os.environ.get("EKLAVYA_HOME"):
        home = config._default_home()
        config.set_current_home(home)
        config.ensure_home()
        return home.name
    try:
        uid = config.resolve_local_user(user)
    except (LookupError, ValueError) as exc:
        console.print(f"[red]✗[/red] {exc}")
        raise typer.Exit(1)
    config.set_current_home(config.user_home(uid))
    config.ensure_home()
    return uid


def _first_run() -> bool:
    from .report import is_first_run

    return is_first_run()


def _configured_provider(provider):
    """Warm the MCP tools (sync) so terminal agents get web search + docs too, then
    return a configured provider — or exit with a friendly message."""
    from .mcp_client import load_mcp_tools
    from .providers import pick

    load_mcp_tools()
    p = pick(provider)
    if not p.is_configured():
        console.print(f"[red]✗[/red] {login_problem(p)}" if p.api == "cli" else
                      f"[red]✗[/red] No API key for provider [bold]{p.label}[/]. "
                      "Set your provider key (e.g. EKLAVYA_GLM_API_KEY) in the environment or .env.")
        raise typer.Exit(1)
    return p


@app.command()
def version() -> None:
    """Print the version."""
    console.print(f"eklavya {__version__}")


@app.command()
def init() -> None:
    """Create the tutor's home and database."""
    home = config.ensure_home()
    db = init_db()
    console.print(f"[green]✓[/green] home:     {home}")
    console.print(f"[green]✓[/green] database: {db}")
    console.print("\nReady. Onboarding lands in the next phase.")


@app.command()
def onboard(
    provider: str = typer.Option(None, help="glm or minimax (default: glm)"),
    resume: str = typer.Option(None, "--resume", help="path to a résumé / LinkedIn PDF to ground onboarding in"),
) -> None:
    """Onboarding: a Socratic interview that builds your baseline. Run it again later to update it."""
    from . import prompts
    from .agent import build_agent
    from .chat import chat_loop
    from .tools import ONBOARDING_TOOLS

    init_db()  # make sure state exists
    p = _configured_provider(provider)

    if resume:
        from pathlib import Path

        from .resume import extract_pdf_text, save_resume

        path = Path(resume).expanduser()
        if not path.is_file():
            console.print(f"[red]✗[/red] résumé not found: {path}")
            raise typer.Exit(1)
        text = extract_pdf_text(path.read_bytes())
        if text.startswith("error:"):
            console.print(f"[red]✗[/red] {text[len('error:'):].strip()}")
            raise typer.Exit(1)
        save_resume(text)
        console.print(f"[green]✓[/green] résumé read ({len(text)} chars) — Ekalavya will use it.")

    banner.render(console)
    console.print(f"\n[dim]teacher: {p.label} · {p.default_model}[/]\n")
    agent = build_agent(prompts.ONBOARDING, ONBOARDING_TOOLS, provider=p.key)
    from .report import saved_onboarding_block
    kickoff = ("I'd like to update my onboarding: some things have changed." if saved_onboarding_block()
               else "Begin my first-time onboarding now.")  # already set up → update, don't start over
    chat_loop(agent, kickoff=kickoff, console=console, mode="onboard")


@app.command()
def mock(
    minutes: int = typer.Option(45, help="how long you have"),
    provider: str = typer.Option(None, help="glm or minimax (default: glm)"),
) -> None:
    """A mock technical interview — coding / design / behavioral, with a scorecard."""
    from . import progress, prompts
    from .agent import build_agent
    from .chat import chat_loop
    from .tools import SESSION_TOOLS

    init_db()
    p = _configured_provider(provider)

    banner.render(console)
    console.print(f"\n[dim]interviewer: {p.label} · {p.default_model} · {minutes} min[/]\n")
    agent = build_agent(prompts.MOCK, SESSION_TOOLS, provider=p.key)
    progress.start_session(minutes, mode="mock")
    try:
        chat_loop(agent, kickoff=f"Start a mock interview. I have {minutes} minutes.",
                  console=console, mode="mock")
    finally:
        progress.end_session()


@app.command()
def campaign(
    minutes: int = typer.Option(60, help="how long you have this sitting"),
    provider: str = typer.Option(None, help="glm or minimax (default: glm)"),
) -> None:
    """An interview campaign — prep a real role end to end: research, plan every round, drill the gaps."""
    from . import progress, prompts
    from .agent import build_agent
    from .chat import chat_loop
    from .tools import tools_for

    init_db()
    p = _configured_provider(provider)

    banner.render(console)
    console.print(f"\n[dim]strategist: {p.label} · {p.default_model} · {minutes} min[/]\n")
    agent = build_agent(prompts.CAMPAIGN, tools_for("campaign"), provider=p.key)
    progress.start_session(minutes, mode="campaign")
    try:
        chat_loop(agent,
                  kickoff="Start an interview campaign — help me plan and prep for a role end to end.",
                  console=console, mode="campaign")
    finally:
        progress.end_session()


@app.command()
def practice(
    minutes: int = typer.Option(30, help="how long you have today"),
    provider: str = typer.Option(None, help="glm or minimax (default: glm)"),
) -> None:
    """A daily practice session — gated drills tuned to your weak spots."""
    from . import prompts
    from .agent import build_agent
    from .chat import chat_loop
    from .tools import SESSION_TOOLS

    init_db()
    p = _configured_provider(provider)

    from . import progress

    banner.render(console)
    console.print(f"\n[dim]teacher: {p.label} · {p.default_model} · {minutes} min[/]\n")
    agent = build_agent(prompts.SESSION, SESSION_TOOLS, provider=p.key)
    progress.start_session(minutes, mode="practice")
    try:
        chat_loop(agent, kickoff=f"Start today's practice session. I have {minutes} minutes.",
                  console=console, mode="practice")
    finally:
        progress.end_session()


@app.command()
def gauntlet(
    provider: str = typer.Option(None, help="glm or minimax (default: glm)"),
) -> None:
    """THE GAUNTLET — endless, escalating challenges aimed at your weak spots. Die, learn, rematch."""
    from . import progress, prompts
    from .agent import build_agent
    from .chat import chat_loop
    from .tools import SESSION_TOOLS

    init_db()
    p = _configured_provider(provider)
    banner.render(console)
    console.print(f"\n[dim]⚔ the gauntlet: {p.label} · {p.default_model}[/]\n")
    agent = build_agent(prompts.GAUNTLET, SESSION_TOOLS, provider=p.key)
    progress.start_session(20, mode="gauntlet")
    try:
        chat_loop(agent, kickoff="Enter the Gauntlet. Throw challenges at me until I break.",
                  console=console, mode="gauntlet")
    finally:
        progress.end_session()


@app.command()
def blitz(
    minutes: int = typer.Option(7, help="how long the sprint runs"),
    provider: str = typer.Option(None, help="glm or minimax (default: glm)"),
) -> None:
    """BLITZ — a fast recall sprint: rapid-fire questions against the clock."""
    from . import progress, prompts
    from .agent import build_agent
    from .chat import chat_loop
    from .tools import SESSION_TOOLS

    init_db()
    p = _configured_provider(provider)
    banner.render(console)
    console.print(f"\n[dim]⚡ blitz: {p.label} · {p.default_model} · {minutes} min[/]\n")
    agent = build_agent(prompts.BLITZ, SESSION_TOOLS, provider=p.key)
    progress.start_session(minutes, mode="blitz")
    try:
        chat_loop(agent, kickoff=f"Start a {minutes}-minute Blitz round. Fire fast recall questions at me.",
                  console=console, mode="blitz")
    finally:
        progress.end_session()


@app.command()
def boss(
    pillar: str = typer.Option(None, help="the pillar to be tested on (else the guru picks)"),
    provider: str = typer.Option(None, help="glm or minimax (default: glm)"),
) -> None:
    """BOSS FIGHT — one hard, multi-part problem that certifies a whole pillar."""
    from . import progress, prompts
    from .agent import build_agent
    from .chat import chat_loop
    from .tools import SESSION_TOOLS

    init_db()
    p = _configured_provider(provider)
    banner.render(console)
    console.print(f"\n[dim]🐉 boss fight: {p.label} · {p.default_model}[/]\n")
    agent = build_agent(prompts.BOSS, SESSION_TOOLS, provider=p.key)
    kickoff = (f"I'm ready for a boss fight on {pillar}." if pillar
               else "I'm ready for a boss fight — pick the pillar and let's go.")
    progress.start_session(30, mode="boss")
    try:
        chat_loop(agent, kickoff=kickoff, console=console, mode="boss")
    finally:
        progress.end_session()


@app.command()
def review(
    provider: str = typer.Option(None, help="glm or minimax (default: glm)"),
) -> None:
    """Run the spaced reviews that are due now, most overdue first."""
    from . import progress, prompts
    from .agent import build_agent
    from .chat import chat_loop
    from .scheduling import review_kickoff, review_queue, session_minutes
    from .tools import SESSION_TOOLS

    init_db()
    queue = review_queue()
    if not queue:
        console.print("Nothing is due for review right now.")
        return
    p = _configured_provider(provider)
    minutes = session_minutes(len(queue))
    banner.render(console)
    console.print(f"\n[dim]{len(queue)} review(s) due · about {minutes} min · teacher: {p.label}[/]\n")
    agent = build_agent(prompts.SESSION, SESSION_TOOLS, provider=p.key)
    progress.start_session(minutes, mode="practice")
    try:
        chat_loop(agent, kickoff=review_kickoff(queue), console=console, mode="practice")
    finally:
        progress.end_session()


@app.command()
def reminders(
    dry_run: bool = typer.Option(False, "--dry-run", help="show what would be sent; send nothing"),
) -> None:
    """Email every learner who opted in and has reviews due (run every hour by a timer; each learner chooses the hour)."""
    from .reminders import send_due_reminders

    for who, outcome in send_due_reminders(dry_run=dry_run):
        console.print(f"{who}: {outcome}")


@app.command("path-import")
def path_import(
    youtube: list[Path] = typer.Option([], "--youtube", help="a playlist read with `yt-dlp --flat-playlist -J URL` (repeatable)"),
    projects: Path = typer.Option(None, "--projects", help="scan.json from the cross-agent project scan"),
    ranked: str = typer.Option("", "--ranked", help="your projects in priority order, comma-separated"),
    flag: str = typer.Option("", "--flag", help="channels to flag, comma-separated (e.g. 3Blue1Brown,Andrej Karpathy)"),
    dry_run: bool = typer.Option(False, "--dry-run", help="show what would be imported; change nothing"),
) -> None:
    """Load what you already have into your Path: saved YouTube playlists and your projects."""
    import json as _json

    from . import path

    flagged = {f.strip() for f in flag.split(",") if f.strip()}
    order = [r.strip() for r in ranked.split(",") if r.strip()]
    if dry_run:
        seen = set()
        for f in youtube:
            d = _json.loads(f.read_text())
            ids = {e["id"] for e in d.get("entries") or [] if e and e.get("id")}
            console.print(f"{d.get('title') or f.name}: {len(ids)} videos, {len(ids - seen)} not in an earlier file")
            seen |= ids
        console.print(f"[b]{len(seen)}[/b] unique videos in all")
        if projects:
            scan = _json.loads(projects.read_text())
            keep = [n for n, r in scan.items() if not n.startswith("(") and (n in order or (r.get("d90") or 0) >= 2)]
            console.print(f"{len(set(keep) | set(order))} projects; ranked: {', '.join(order) or 'none'}")
        return
    for f in youtube:
        src, added = path.import_ytdlp_playlist(_json.loads(f.read_text()), flagged_authors=flagged)
        console.print(f"{src['label']}: {added} new videos")
    if projects:
        n = path.import_project_scan(_json.loads(projects.read_text()), ranked=order)
        console.print(f"{n} projects saved")
    c = path.item_counts()
    console.print(f"Path now holds {c['total']} items; {c['unclassified']} still to classify.")


@app.command("path-classify")
def path_classify_cmd(
    max_calls: int = typer.Option(None, "--max-calls", help="stop after this many model calls"),
    dry_run: bool = typer.Option(False, "--dry-run", help="only say how many items and calls it would take"),
) -> None:
    """Sort new Path items into your skill map (each item is read once, 20 per model call)."""
    from . import path_classify

    n, calls = path_classify.pending_count(), path_classify.calls_needed()
    console.print(f"{n} items to classify: {calls} model call{'s' if calls != 1 else ''}"
                  + (f" (capped at {max_calls})" if max_calls is not None and max_calls < calls else ""))
    if dry_run or not n:
        return
    out = path_classify.classify_pending(max_calls=max_calls)
    console.print(f"classified {out['classified']} in {out['calls']} calls; {out['pending']} left"
                  + (f" ({out['stopped']})" if out["stopped"] else ""))


@app.command()
def collect(
    dry_run: bool = typer.Option(False, "--dry-run", help="say what would be refreshed; change nothing"),
    force: bool = typer.Option(False, "--force", help="refresh even if already done today"),
) -> None:
    """Daily refresh for every learner: new items from the sources they follow, sorted into their
    skill map, with a few new feed cards (run by a timer; each learner once a day)."""
    from .path_collect import collect_all

    for who, outcome in collect_all(dry_run=dry_run, force=force):
        console.print(f"{who}: {outcome}")


@app.command("collect-here")
def collect_here(
    needed: bool = typer.Option(False, "--needed", help="print what this server could not read, as JSON"),
) -> None:
    """Take in sources read on the learner's own computer (JSON on stdin), then sort the new items.
    For sites that refuse a server; run by deploy/eklavya-fetch-here."""
    import json as _json
    import sys

    from . import learned, path_classify, path_collect, path_texts

    if needed:
        print(_json.dumps(path_collect.failed_reads()))
        return
    reads = _json.load(sys.stdin)
    report = path_collect.store_reads(reads)
    for r in report:
        print(f"{r['source']}: {r['error'] or str(r['new']) + ' new'}")
    if (kept := path_texts.take(reads)):
        print(f"{kept} transcripts kept, {learned.retry_waiting()} waiting notes checked")
    if any(r["new"] for r in report):
        done = path_classify.classify_pending(max_calls=path_collect.CLASSIFY_CALLS_PER_DAY)
        print(f"sorted {done['classified']} into the skill map, {done['pending']} left for the next refresh")


@app.command("sync-local")
def sync_local(
    folder: list[Path] = typer.Option([], "--folder", help="a folder of paper PDFs to follow (repeatable)"),
    projects: Path = typer.Option(None, "--projects", help="scan.json from the cross-agent project scan"),
    limit: int = typer.Option(None, "--limit", help="read at most this many PDFs per folder (newest first)"),
    dry_run: bool = typer.Option(False, "--dry-run", help="say what would be added; store nothing"),
) -> None:
    """Bring in what only this computer can see: your paper folders and your project activity."""
    import json as _json

    from . import path, path_local

    for f in folder:
        if not f.expanduser().is_dir():
            console.print(f"[red]not a folder:[/red] {f}")
            raise typer.Exit(1)
        if not dry_run:
            path.add_source("local_folder", str(f.expanduser()), f.name)
    if dry_run:
        for f in folder:
            items = path_local.scan_folder(f, limit=limit)
            console.print(f"{f}: {len(items)} readable PDFs, e.g. " + "; ".join(i["title"][:50] for i in items[:3]))
    else:
        for ref, read, new in path_local.sync_folders(limit=limit):
            console.print(f"{ref}: {read} PDFs read, {new} new")
    if projects:
        scan = _json.loads(projects.read_text())
        if dry_run:
            console.print(f"{len(scan)} projects in the scan (activity only; your ranking and reasons are kept)")
        else:
            console.print(f"{path.import_project_scan(scan)} projects updated")


@app.command("ws-profile")
def ws_profile(
    url: str = typer.Option(..., "--url", help="your web-search server, e.g. https://search.example.org/mcp"),
) -> None:
    """Connect your own web-search profile (your own site logins) for the daily refresh. The
    token is asked for without echoing and stored readable by you only, never in settings."""
    from . import wsclient

    token = typer.prompt("Profile token", hide_input=True)
    try:
        wsclient.save_profile(url, token)
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1)
    console.print("Saved. The daily refresh will use your profile.")


@app.command("path-cards")
def path_cards_cmd(
    n: int = typer.Option(10, "--n", help="how many cards to make from the top of your Path"),
) -> None:
    """Make feed cards (one idea and a quick check each) for the top of your Path, from each video's transcript."""
    from . import path_cards, settings

    made = path_cards.prepare(n=n, mode=settings.get_all()["learning_mode"])
    console.print(f"made {made} card{'s' if made != 1 else ''}")


@app.command()
def tui(
    minutes: int = typer.Option(30, help="how long you have today"),
    provider: str = typer.Option(None, help="glm or minimax (default: glm)"),
    guard: bool = typer.Option(True, help="anti-cheat: penalise pasted code (Souls-like)"),
) -> None:
    """The immersive terminal UI: onboarding the first time, then practice with a built-in code editor."""
    from . import progress, prompts
    from .agent import build_agent
    from .chat import new_thread
    from .tools import tools_for
    from .tui import EklavyaApp, make_responder, make_stream_responder

    init_db()
    p = _configured_provider(provider)

    new = _first_run()  # the tutor has to know them before it can choose anything to practise
    mode = "onboard" if new else "practice"
    agent = build_agent(prompts.ONBOARDING if new else prompts.SESSION, tools_for(mode), provider=p.key)
    config = new_thread()
    from .chatstore import touch_chat

    touch_chat(config["configurable"]["thread_id"], mode=mode)  # register in history
    tui_app = EklavyaApp(
        responder=make_responder(agent, config),
        stats_fn=progress.stats,
        kickoff="Begin my first-time onboarding now." if new else f"Start today's practice session. I have {minutes} minutes.",
        guard=guard,
    )
    # Wire streaming after construction so the run_bash approval modal can call
    # back into this app instance for consent.
    tui_app.stream_fn = make_stream_responder(agent, config, approve=tui_app.ask_bash_approval, mode=mode,
                                              on_step=tui_app.show_step)
    progress.start_session(minutes, mode=mode)
    try:
        tui_app.run()
    finally:
        progress.end_session()


@app.command()
def takehome(
    minutes: int = typer.Option(90, help="how long you have for the assignment"),
    provider: str = typer.Option(None, help="glm or minimax (default: glm)"),
) -> None:
    """Simulate a company take-home assignment, then get reviewed like the real thing."""
    from . import progress, prompts
    from .agent import build_agent
    from .chat import chat_loop
    from .tools import SESSION_TOOLS

    init_db()
    p = _configured_provider(provider)

    banner.render(console)
    console.print(f"\n[dim]interviewer: {p.label} · {p.default_model} · {minutes} min take-home[/]\n")
    agent = build_agent(prompts.TAKEHOME, SESSION_TOOLS, provider=p.key)
    progress.start_session(minutes, mode="takehome")
    try:
        chat_loop(agent, kickoff=f"Give me a take-home assignment. I have {minutes} minutes.",
                  console=console, mode="takehome")
    finally:
        progress.end_session()


@app.command()
def assess(
    provider: str = typer.Option(None, help="glm or minimax (default: glm)"),
    context: str = typer.Option("", help="a short label for this sitting, e.g. 'baseline'"),
) -> None:
    """A FROZEN benchmark assessment — AI-off, no teaching, yields a stable ability score θ.

    The non-circular ruler (docs/EFFECTIVENESS_MEASUREMENT.md §3): items drawn from a walled
    bank the tutor never teaches from, administered periodically, objectively scored. Run it
    at baseline and every few weeks; watch θ on the Effectiveness screen. Not a lesson.
    """
    from . import prompts
    from .agent import build_agent
    from .chat import chat_loop
    from .tools import ASSESSMENT_TOOLS

    init_db()
    p = _configured_provider(provider)

    banner.render(console)
    console.print(f"\n[dim]📏 benchmark assessment: {p.label} · {p.default_model} · AI-off, no hints[/]\n")
    agent = build_agent(prompts.ASSESSMENT, ASSESSMENT_TOOLS, provider=p.key)
    label = f" Context: {context}." if context else ""
    chat_loop(agent,
              kickoff=f"Begin my frozen benchmark assessment now.{label}",
              console=console, mode="assess")


@app.command()
def labs(
    action: str = typer.Argument("list", help="list, open (copy it and print its folder), test, submit or reset"),
    name: str = typer.Argument("", help="the lab's name; with list: words to search for, like OpenAI"),
    timed: bool = typer.Option(False, "--timed", help="with open: start a timed round from the untouched starter"),
) -> None:
    """Multi-file labs: small codebases with failing tests to debug or build, in your own editor."""
    from . import exercises

    init_db()
    try:
        if action == "list":
            table = Table(show_header=True, header_style="bold cyan", box=None, pad_edge=False)
            for column in ("name", "what", "level", "min", "practises", "last result"):
                table.add_column(column)
            for x in exercises.search_labs(name):
                last = x["last_result"]
                table.add_row(x["slug"], exercises.KIND_NAMES[x["kind"]], str(x["difficulty"]),
                              str(x["time_limit_min"] or ""), ", ".join(x["concepts"]),
                              f"{last['passed']} of {last['total']}" if last else ("started" if x["started"] else ""))
            console.print(table)
        elif action == "open":
            m = exercises.start_lab(name, timed=timed)
            console.print(f"[bold]{m['title']}[/] is in [cyan]{exercises.exercise_dir(name)}[/]")
            console.print(f"Read README.md, edit, then `eklavya labs test {name}`."
                          + (f" The {m['time_limit_min']}-minute clock is running; end with "
                             f"`eklavya labs submit {name}`." if m["round"] else ""))
        elif action in ("test", "submit"):
            r = exercises.run(name, "tests") if action == "test" else exercises.submit(name)
            failed = r["failed"] if action == "submit" else [t for t in r["tests"]
                                                             if t["outcome"] not in ("passed", "skipped")]
            for t in failed:
                hidden = t["id"].startswith("tests_hidden/")
                why = "" if hidden else (t.get("message") or "").split("\n")[0]
                console.print(f"[red]✗[/] {t['id']}" + (f"  [dim]{why}[/]" if why else ""), highlight=False)
            passed, total = ((r["passed"], r["total"]) if action == "submit"
                             else (r["summary"]["passed"], len(r["tests"])))
            console.print(f"{passed} of {total} pass" + (" (hidden checks included). Ask Ekalavya to grade it."
                                                         if action == "submit" else ""))
            if not total:
                console.print(r.get("problem") or r.get("stderr", ""), highlight=False)
        elif action == "reset":
            if typer.confirm(f"Put every file of {name} back to how it started? Your changes will be lost."):
                exercises.reset(name)
                console.print("Back to the start.")
        else:
            console.print("[red]Use list, open, test, submit or reset.[/]")
            raise typer.Exit(1)
    except exercises.ExerciseError as e:
        console.print(f"[red]{e}[/]")
        raise typer.Exit(1) from None


@app.command("online-test")
def online_test_command(
    action: str = typer.Argument("list", help="list, start, show, run, submit, finish, result or write"),
    what: str = typer.Argument("", help="start: the kind of test. show, run, submit: the question's number. result: the test's number. write: the kind of question"),
    choice: str = typer.Option("", "--choice", help="with submit: the letter you choose in a multiple-choice question"),
    input_file: Path = typer.Option(None, "--input", help="with run: a file with your own input"),
    language: str = typer.Option("", "--language", "-l", help="with start or show: python, java, cpp or javascript"),
) -> None:
    """A timed test as companies send them (HackerRank, CodeSignal, Codility and others), in your own editor."""
    from . import online_test as ot
    from . import test_langs as langs
    from .workspace import workspace_dir

    init_db()

    def running() -> dict:
        t = ot.current()
        if not t:
            raise ot.TestError("No test is running. `eklavya online-test list` shows the kinds, `result` shows the last one.")
        return t

    def file_of(t: dict, q: dict) -> Path:
        folder = workspace_dir() / "online-tests" / f"test-{t['id']}"
        folder.mkdir(parents=True, exist_ok=True)
        return folder / f"question-{q['n'] + 1}.{langs.ENDINGS[q['language']]}"

    def left(t: dict) -> str:
        return f"{max(0, t['deadline'] - t['now']) / 60:.0f} minutes left"

    def question(t: dict) -> dict:
        if not what.isdigit() or not 1 <= int(what) <= len(t["questions"]):
            raise ot.TestError(f"Give a question's number, from 1 to {len(t['questions'])}.")
        return t["questions"][int(what) - 1]

    def overview(t: dict) -> None:
        console.print(f"[bold]{t['name']}[/], {left(t)}")
        for q in t["questions"]:
            done = q["choice"] is not None if q["kind"] == "quiz" else bool(q["tries"])
            console.print(f"  {q['n'] + 1}. {'multiple choice' if q['kind'] == 'quiz' else q['title']} ({q['points']} points)"
                          + ("  answered" if done else ""), highlight=False)

    def show(t: dict, q: dict) -> None:
        def plain(text) -> None:
            console.print(text, highlight=False, markup=False)
        statement = re.sub(r"(?<!\n)\n(?!\n|\d+\. )", " ", q.get("statement", ""))   # let the terminal wrap it
        if q["kind"] == "quiz":
            plain(f"{q['n'] + 1}. {q['q'].replace('`', '')}\n" + (f"\n{q['code']}\n" if q["code"] else ""))
            for k, option in enumerate(q["options"]):
                plain(f"  {'abcd'[k]}) {option.replace('`', '')}" + ("   <- your choice" if q["choice"] == k else ""))
            console.print(f"\nAnswer with `eklavya online-test submit {q['n'] + 1} --choice a`.")
            return
        plain(f"{q['n'] + 1}. {q['title']} ({q['points']} points)\n\n{statement}\n")
        if q["language"] == "sql":
            plain(q["schema"].strip() + "\n")
            for name, rows in q["tables"].items():
                plain(name + "\n" + "\n".join("  " + " | ".join(map(str, r)) for r in rows))
            want = q["samples"][0]["output"]
            plain("\nExpected result\n  " + " | ".join(want["columns"]) + "\n" + "\n".join("  " + " | ".join(map(str, r)) for r in want["rows"]))
        else:
            for title, lines in (("Input", q["input_format"]), ("Output", [q["output_format"]]), ("Limits", q["limits"])):
                if lines:
                    plain(title + "\n" + "\n".join(f"  - {x}" for x in lines))
            for k, s in enumerate(q["samples"], 1):
                plain(f"\nExample {k}\n{s['input'].rstrip()}\n->\n{s['output']}")
        if q["why"]:
            plain("\n" + q["why"])
        path = file_of(t, q)
        if not path.exists():
            path.write_text(q["draft"], encoding="utf-8")
        names = ", ".join(x["key"] for x in q["languages"] if x["key"] != q["language"])
        console.print(f"\nWrite your answer in {langs.NAMES.get(q['language'], 'SQL')} in this file"
                      + (f" (or add --language: {names})" if names else "") + ":")
        console.print(f"[cyan]{path}[/]", soft_wrap=True, highlight=False)
        console.print(f"Then `eklavya online-test run {q['n'] + 1}` and `eklavya online-test submit {q['n'] + 1}`.")

    def show_result(r: dict) -> None:
        console.print(f"[bold]{r['score']:.0f} of 100[/]  {r['name']}, {r['used'] / 60:.0f} of {r['minutes']} minutes")
        for q in r["questions"]:
            name = "multiple choice" if q["kind"] == "quiz" else q["title"]
            console.print(f"  {q['n'] + 1}. {name}: {q['points']:g} of {q['of']}", highlight=False, markup=False)
        for line in r["advice"]:
            console.print(f"\n{line}", highlight=False, markup=False)
        console.print(f"\nIn `eklavya practice`, ask Ekalavya to go through online test {r['id']} with you.")

    try:
        if action == "list":
            for f in ot.formats():
                console.print(f"[cyan]{f['key']}[/]  [bold]{f['name']}[/], {f['minutes']} minutes. Like {f['like']}.", highlight=False)
                console.print(f"    [dim]{f['about']}[/]", highlight=False)
            console.print("[cyan]surprise[/]  [bold]One of these[/], and you learn which when the clock starts.")
            console.print("\nStart with `eklavya online-test start print`. The clock starts at once. "
                          "To enter the times from your own invitation, use the web app.")
            for r in ot.results(5):
                console.print(f"  test {r['id']}: {r['name']}, {r['score']:.0f} of 100", highlight=False)
        elif action == "start":
            t = ot.start(what, lang=language.lower() or None)
            f = next(f for f in ot.formats() if f["name"] == t["name"])
            for line in f["rules"][:-1]:
                console.print(f"- {line}", highlight=False)
            console.print("- When time is up, what you last ran or submitted is handed in.\n")
            overview(t)
            console.print("\nRead a question with `eklavya online-test show 1`.")
        elif action == "show":
            t = running()
            if what:
                q = question(t)
                ot.save(t["id"], q["n"])
                if language and language.lower() != q.get("language"):
                    path = file_of(t, q) if q["kind"] != "quiz" else None
                    t = ot.language(t["id"], q["n"], language.lower(), path.read_text(encoding="utf-8") if path and path.exists() else None)
                    q = question(t)
                show(t, q)
            else:
                overview(t)
        elif action in ("run", "submit"):
            t = running()
            q = question(t)
            if q["kind"] == "quiz":
                if choice.lower() not in ("a", "b", "c", "d"):
                    raise ot.TestError("Add your choice, such as --choice b.")
                ot.save(t["id"], q["n"], choice="abcd".index(choice.lower()))
                console.print(f"Saved. {left(t)}.")
                return
            path = file_of(t, q)
            if not path.exists():
                raise ot.TestError(f"Open the question first: `eklavya online-test show {what}`.")
            answer = path.read_text(encoding="utf-8")
            if action == "run":
                r = ot.run(t["id"], q["n"], answer, input_file.read_text(encoding="utf-8") if input_file else None)
                for k, c in enumerate([r] if r["own"] else r["cases"], 1):
                    if c["build"]:
                        console.print("[red]It does not compile:[/]")
                    elif not r["own"]:
                        console.print(f"Example {k}: " + ("[green]right[/]" if c["ok"] else "[red]wrong[/]"))
                    if r["own"] or not c["ok"]:
                        got = c["got"]
                        if isinstance(got, dict):
                            got = "\n".join(" | ".join(map(str, x)) for x in [got["columns"], *got["rows"]])
                        console.print("out of time" if c["timed_out"] else c["error"] or got or "(nothing)", highlight=False, markup=False)
            else:
                r = ot.submit(t["id"], q["n"], answer)
                console.print("Received. Your last submission counts." if "passed" not in r
                              else f"It does not compile, so no hidden case passes:\n{r['build']}" if r.get("build")
                              else f"{r['passed']} of {r['total']} hidden cases pass.", highlight=False, markup=False)
            console.print(f"[dim]{left(t)}[/]")
        elif action == "finish":
            t = running()
            sure = {}
            for q in t["questions"]:
                if q["kind"] == "quiz":
                    continue
                path = file_of(t, q)
                if path.exists():
                    ot.save(t["id"], q["n"], answer=path.read_text(encoding="utf-8"))
                    sure[str(q["n"])] = typer.prompt(f"How sure are you of “{q['title']}”? 1 guessing, 2 fairly sure, 3 certain",
                                                     type=int, default=2)
            show_result(ot.finish(t["id"], sure))
        elif action == "result":
            past = ot.results(1)
            if not what and not past:
                raise ot.TestError("No test is finished yet.")
            show_result(ot.result(int(what) if what.isdigit() else past[0]["id"]))
        elif action == "write":
            from . import test_writer

            if what not in test_writer.KINDS:
                raise ot.TestError("Say what to write: " + ", ".join(f"{k} ({v})" for k, v in test_writer.KINDS.items()) + ".")
            if not test_writer.ready():
                raise ot.TestError("Writing questions needs a model key. Add one to the `.env` file first.")
            console.print("This takes a few minutes: each question is checked, and a second model solves it from the text alone.")
            try:
                if what.startswith("quiz-"):
                    n = len(test_writer.write_quiz(what[5:], say=lambda s: console.print(f"[dim]{s}[/]")))
                else:
                    test_writer.write(what, 2, test_writer.weak_topic(what), ot.last_language(), say=lambda s: console.print(f"[dim]{s}[/]"))
                    n = 1
            except test_writer.Refused as e:
                raise ot.TestError(f"No draft was good enough this time. The last one: {e}") from None
            console.print(f"[green]Added {n} new question{'s' if n > 1 else ''}.[/] New ones are asked first in your next tests.")
        else:
            raise ot.TestError("Use list, start, show, run, submit, finish, result or write.")
    except ot.TestError as e:
        console.print(f"[red]{e}[/]", highlight=False)
        raise typer.Exit(1) from None


def _mode_agent(mode: str):
    """(prompt, tools) for a chat's mode, used to rebuild the agent when resuming.
    (Temporary duplication with webapp; #40 unifies the agent across interfaces.)"""
    from . import prompts
    from .tools import AIINTERVIEW_TOOLS, ONBOARDING_TOOLS, SESSION_TOOLS

    table = {
        "practice": (prompts.SESSION, SESSION_TOOLS),
        "mock": (prompts.MOCK, SESSION_TOOLS),
        "aiinterview": (prompts.AI_INTERVIEW, AIINTERVIEW_TOOLS),
        "takehome": (prompts.TAKEHOME, SESSION_TOOLS),
        "campaign": (prompts.CAMPAIGN, SESSION_TOOLS),
        "onboard": (prompts.ONBOARDING, ONBOARDING_TOOLS),
    }
    return table.get(mode, (prompts.SESSION, SESSION_TOOLS))


@app.command()
def chats() -> None:
    """List your past chats (resume one with `eklavya resume <#>`)."""
    from .chatstore import list_chats

    init_db()
    rows = list_chats()
    if not rows:
        console.print("[dim]No past chats yet.[/]")
        return
    table = Table(show_header=True, header_style="bold cyan", box=None, pad_edge=False)
    table.add_column("#")
    table.add_column("chat")
    table.add_column("mode")
    table.add_column("updated")
    for i, c in enumerate(rows, 1):
        table.add_row(str(i), c["title"] or "(untitled)", c["mode"] or "", (c["updated_at"] or "")[:16])
    console.print(table)
    console.print("\n[dim]resume with:  eklavya resume <#>[/]")


@app.command()
def export(
    out: str = typer.Option("./eklavya_attempts.csv", "--out", help="output file path"),
    format: str = typer.Option("csv", "--format", help="csv or jsonl"),
) -> None:
    """Export one tidy row per attempt for offline analysis (pandas / R).

    Writes your own attempts (single-user by default) with pillar/axis, confidence,
    correctness, timing, session, and the rating change — the substrate every causal
    analysis in docs/EFFECTIVENESS_MEASUREMENT.md builds on.
    """
    from .effectiveness import export_attempts

    fmt = format.lower()
    if fmt not in ("csv", "jsonl"):
        console.print("[red]✗[/red] --format must be csv or jsonl.")
        raise typer.Exit(1)
    init_db()
    n = export_attempts(out, fmt)
    console.print(f"[green]✓[/green] wrote {n} attempt(s) to [bold]{out}[/] ({fmt}).")


@app.command()
def intervention(
    pillar: str = typer.Argument(..., help="the pillar you're deliberately starting to work"),
    note: str = typer.Option("", "--note", help="optional note"),
) -> None:
    """Log the day you START deliberate practice on a pillar (multiple-baseline self-experiment)."""
    from . import experiments
    init_db()
    experiments.log_intervention_start(pillar, note)
    console.print(f"[green]✓[/green] intervention start logged for [bold]{pillar}[/].")
    for s in experiments.intervention_starts():
        console.print(f"  · {s['pillar']} — {s['started_at'][:10]}" + (f" ({s['note']})" if s['note'] else ""))


@app.command()
def prereg(
    metric: str = typer.Argument(..., help="the outcome metric you'll judge on"),
    hypothesis: str = typer.Argument(..., help="the effect you expect (committed BEFORE results)"),
) -> None:
    """Pre-register a metric + expected effect before seeing results (honest self-experiment)."""
    from . import experiments
    init_db()
    experiments.prereg(metric, hypothesis)
    console.print(f"[green]✓[/green] pre-registered: [bold]{metric}[/] → {hypothesis}")


@app.command()
def consent(
    on: bool = typer.Option(None, "--on/--off", help="opt in/out of research data use"),
) -> None:
    """Show or set research-data consent (off by default; your data stays private unless on)."""
    from . import experiments
    init_db()
    if on is not None:
        experiments.set_consent(on)
    console.print(f"research consent: [bold]{'ON' if experiments.is_consented() else 'OFF'}[/]")


@app.command()
def outcome(
    kind: str = typer.Argument(..., help="interview|offer|assessment|solved_unaided|confidence|other"),
    label: str = typer.Argument(..., help="short description, e.g. 'Anthropic phone screen — passed'"),
    value: str = typer.Option("", "--value", help="optional score / pass|fail / number"),
    when: str = typer.Option("", "--when", help="when it happened, e.g. 2026-08-01"),
    note: str = typer.Option("", "--note", help="optional context"),
) -> None:
    """Log a real-world OUTCOME (Tier 3) — interviews, offers, external assessments, unaided wins."""
    from . import experiments
    init_db()
    experiments.record_outcome(kind, label, value, when, note)
    console.print(f"[green]✓[/green] outcome recorded: [bold]{kind}[/] — {label}")


@app.command()
def resume(n: int = typer.Argument(1, help="which chat (1 = most recent; see `eklavya chats`)")) -> None:
    """Resume a past chat and continue it (most recent by default)."""
    from .agent import build_agent
    from .chat import chat_loop
    from .chatstore import list_chats, transcript

    init_db()
    rows = list_chats()
    if not rows:
        console.print("[dim]No past chats to resume.[/]")
        raise typer.Exit()
    if n < 1 or n > len(rows):
        console.print(f"[red]✗[/red] pick a number between 1 and {len(rows)} (see `eklavya chats`).")
        raise typer.Exit(1)
    c = rows[n - 1]
    p = _configured_provider(None)
    prompt, tools = _mode_agent(c["mode"])
    agent = build_agent(prompt, tools, provider=p.key)
    banner.render(console)
    console.print(f"\n[dim]resuming:[/] [bold]{c['title'] or c['mode']}[/]  ({c['mode']})\n")
    chat_loop(agent, kickoff=None, console=console,
              config={"configurable": {"thread_id": c["thread_id"]}},
              mode=c["mode"], replay=transcript(c["thread_id"]))


@app.command()
def backups() -> None:
    """List saved state snapshots (revert to one with `eklavya revert <#>`)."""
    from . import backups as bk

    snaps = bk.list_snapshots()
    if not snaps:
        console.print("[dim]No snapshots yet — they're taken automatically before the agent writes state.[/]")
        return
    table = Table(show_header=True, header_style="bold cyan", box=None, pad_edge=False)
    table.add_column("#")
    table.add_column("when")
    table.add_column("reason")
    for i, s in enumerate(snaps, 1):
        table.add_row(str(i), s.get("created_at", ""), s.get("reason", ""))
    console.print(table)
    console.print("\n[dim]revert with:  eklavya revert <#>   (1 = most recent)[/]")


@app.command()
def revert(n: int = typer.Argument(1, help="which snapshot (1 = most recent; see `eklavya backups`)")) -> None:
    """Roll learner state back to a snapshot (the current state is snapshotted first)."""
    from . import backups as bk

    snaps = bk.list_snapshots()
    if not snaps:
        console.print("[dim]No snapshots to revert to.[/]")
        raise typer.Exit()
    if n < 1 or n > len(snaps):
        console.print(f"[red]✗[/red] pick a number between 1 and {len(snaps)} (see `eklavya backups`).")
        raise typer.Exit(1)
    target = bk.revert(snaps[n - 1]["id"])
    console.print(f"[green]✓[/green] reverted to snapshot from [bold]{target.get('created_at')}[/] "
                  f"([dim]{target.get('reason') or 'manual'}[/]).")
    console.print("[dim]The state before this revert was saved too — revert again to undo.[/]")


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", help="bind host"),
    port: int = typer.Option(4646, help="bind port"),
    open_browser: bool = typer.Option(True, "--open/--no-open", help="open the browser automatically"),
) -> None:
    """Open the full web app — practice in the browser, no terminal needed."""
    import socket

    import uvicorn

    from .mcp_client import load_mcp_tools
    from .webapp import create_app

    with socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((host, port))
        except OSError:
            console.print(f"[red]✗[/red] Port {port} is already in use. If Ekalavya is running in another window, open "
                          f"http://{host}:{port}. If not, choose another port: [bold]eklavya serve --port {port + 1}[/bold]")
            raise typer.Exit(1)

    init_db()
    load_mcp_tools()  # warm MCP tools (sync) so web agents get web search + docs
    url = f"http://{host}:{port}"
    console.print(f"[green]›[/green] Ekalavya at [bold]{url}[/bold]  (Ctrl+C to stop)")
    if open_browser:
        import threading
        import webbrowser

        threading.Timer(1.2, lambda: webbrowser.open(url)).start()  # after the server is up
    if not config.DEPLOYED:
        from .path_collect import keep_fresh

        keep_fresh()
    uvicorn.run(create_app(), host=host, port=port, log_level="warning")


@app.command()
def adduser(
    email: str = typer.Option(None, help="account email (prompted if omitted)"),
) -> None:
    """Create an ACTIVE user account directly (multi-user deployment). Prompts for a hidden
    password.

    Accounts live in the shared users.db. Self-service signup exists at /signup; when the
    approval gate (EKLAVYA_SIGNUP_APPROVAL) is on, those land pending until `eklavya approve`.
    This command bypasses that — it provisions a ready-to-use account. Requires
    EKLAVYA_DATA_ROOT to be set.
    """
    from . import auth

    if not email:
        email = typer.prompt("Email")
    password = typer.prompt("Password", hide_input=True, confirmation_prompt=True)
    try:
        uid = auth.create_user(email, password)
    except ValueError as exc:
        console.print(f"[red]✗[/red] {exc}")
        raise typer.Exit(1)
    home = config.user_home(uid)
    console.print(f"[green]✓[/green] created user [bold]{email.strip().lower()}[/]")
    console.print(f"  uid:  {uid}")
    console.print(f"  home: {home}")


@app.command()
def listusers() -> None:
    """List the accounts in the shared users.db (multi-user deployment)."""
    from . import auth

    rows = auth.list_users()
    if not rows:
        console.print("[dim]No users yet — create one with `eklavya adduser`.[/]")
        return
    table = Table(show_header=True, header_style="bold cyan", box=None, pad_edge=False)
    table.add_column("email")
    table.add_column("status")
    table.add_column("created")
    for r in rows:
        status = r.get("status") or "active"
        badge = status if status == "active" else f"[yellow]{status}[/]"
        table.add_row(r["email"], badge, (r["created_at"] or "")[:16])
    console.print(table)


@app.command()
def login(
    ctx: typer.Context,
    user: str = typer.Argument(None, help="account email or uid to set as this machine's "
                               "default (omit to log in your sole/first-run account)"),
) -> None:
    """Set the account the CLI/TUI runs as by default (remembered on this machine).

    With no argument this logs in your local account (creating a frictionless one on first
    run). Pass an email/uid (positional or via ``--user``) to switch the stored default to an
    existing account.
    """
    uid = _bind_account(user or ctx.obj)
    config.set_default_user(uid)
    from . import auth
    u = auth.get_user(uid)
    who = (u.get("email") if u else None) or uid
    console.print(f"[green]✓[/green] logged in as [bold]{who}[/]  ([dim]{uid}[/])")


@app.command()
def whoami(ctx: typer.Context) -> None:
    """Show the account the CLI/TUI is currently running as."""
    uid = _bind_account(ctx.obj)
    from . import auth
    u = auth.get_user(uid)
    who = (u.get("email") if u else None) or uid
    console.print(f"[bold]{who}[/]  ([dim]{uid}[/])")
    console.print(f"[dim]home:[/] {config.user_home(uid)}")


@app.command()
def logout() -> None:
    """Forget this machine's default account (a later command re-resolves / prompts)."""
    config.clear_default_user()
    console.print("[green]✓[/green] logged out — the default account was cleared.")


@app.command()
def approve(
    email: str = typer.Argument(..., help="email of the pending account to approve"),
) -> None:
    """Approve a pending signup so it can log in (multi-user, when EKLAVYA_SIGNUP_APPROVAL is on)."""
    from . import auth

    if auth.approve_user(email):
        console.print(f"[green]✓[/green] approved [bold]{email.strip().lower()}[/] — they can now log in.")
    else:
        console.print(f"[red]✗[/red] no account found for {email.strip().lower()}")
        raise typer.Exit(1)


@app.command()
def migrate(
    email: str = typer.Option(..., help="email of the account to migrate your data into"),
    dry_run: bool = typer.Option(False, "--dry-run", help="rehearse: copy + verify, then remove the copy"),
) -> None:
    """Migrate this machine's single-user data (~/.eklavya) into the multi-user layout
    for an existing account. COPIES (never moves), verifies row-for-row parity, and stamps
    chat ownership — your original ~/.eklavya is left untouched (so it's fully reversible).
    Stop the app first. Requires EKLAVYA_DATA_ROOT to be set (same as the deployment).
    """
    from . import auth
    from . import migrate as _migrate

    match = [u for u in auth.list_users() if u["email"] == email.strip().lower()]
    if not match:
        console.print(f"[red]✗[/red] no account [bold]{email}[/] — create it first with `eklavya adduser`.")
        raise typer.Exit(1)
    uid = match[0]["id"]
    try:
        report = _migrate.migrate_single_user(uid, dry_run=dry_run)
    except Exception as exc:
        console.print(f"[red]✗[/red] migration aborted (original untouched): {exc}")
        raise typer.Exit(1)
    tag = "[yellow]DRY RUN[/] — " if dry_run else ""
    console.print(f"[green]✓[/green] {tag}migrated → {report['dest']}")
    for t, c in sorted(report["tables"].items()):
        if c:
            console.print(f"    {t:16} {c}")
    if dry_run:
        console.print("[dim]Rehearsal only — the copy was removed. Re-run without --dry-run to keep it.[/]")


@app.command("mcp")
def mcp_server() -> None:
    """Run Ekalavya as an MCP server (stdio) so any agent can drive your practice."""
    from .mcp_server import run

    run()  # blocks; stdout is the MCP wire, so we print nothing


@app.command("refresh-questions")
def refresh_questions(
    company: str = typer.Option("", help="target company (only tagged if the source attributes it)"),
    role: str = typer.Option("", help="target role, e.g. 'AI engineer' or 'backend SWE'"),
    topic: str = typer.Option("", help="topic to refresh, e.g. 'system design' or 'RAG'"),
) -> None:
    """Pull FRESH, real interview questions from the web for a target and add them to the
    bank (deduped, attributed). Best-effort and offline-safe: with no web-search key set,
    it prints a hint and exits cleanly instead of crashing.
    """
    from .questions_refresh import refresh

    init_db()
    target = ", ".join(t for t in (company, role, topic) if t) or "general interview questions"
    console.print(f"[green]›[/green] Refreshing questions for [bold]{target}[/]…")
    result = refresh(company=company, role=role, topic=topic)
    if not result["searched"]:
        console.print(
            "[yellow]•[/yellow] Web search unavailable — set [bold]TAVILY_API_KEY[/] "
            "(or SERPER_API_KEY) to pull fresh questions. Nothing changed."
        )
        return
    console.print(
        f"[green]✓[/green] added [bold]{result['added']}[/] new "
        f"({result['found']} candidates found, {result['skipped']} already in the bank)."
    )
    for q in result["samples"]:
        console.print(f"  [dim]+ {q[:90]}[/]")


@app.command()
def scan(path: str = typer.Argument(..., help="a local repo path OR a GitHub repo/profile URL")) -> None:
    """Tailor your pillars to a repo you work on — local path or GitHub link (asks first)."""
    from pathlib import Path

    from . import github, repos

    # GitHub URL → deployed-server path: no local code, so ingest via the link.
    _p = str(path).strip().lower()
    if "github.com/" in _p and (_p.startswith("http") or _p.startswith("github.com/")
                                or _p.startswith("www.github.com/")):
        console.print(f"Ekalavya will read the public GitHub URL:\n  [bold]{path}[/bold]")
        if not typer.confirm("Allow reading this GitHub link?"):
            console.print("[dim]skipped.[/]")
            raise typer.Exit()
        init_db()
        console.print("[dim]fetching…[/]")
        summary = github.read_github(path)
        console.print("\n" + summary)
        console.print("[green]✓[/green] github link processed.")
        return

    from .tools import add_pillar

    target = Path(path).expanduser().resolve()
    if not target.exists():
        console.print(f"[red]✗[/red] no such path: {target}")
        raise typer.Exit(1)

    console.print(f"Ekalavya will read dependency files and imports under:\n  [bold]{target}[/bold]")
    if not typer.confirm("Allow reading this repo?"):
        console.print("[dim]skipped.[/]")
        raise typer.Exit()

    init_db()
    found = repos.detect(target)
    if not found["pillars"]:
        console.print("[dim]No familiar stacks detected.[/]")
    else:
        console.print("\n[bold]Detected:[/bold] " + ", ".join(found["stacks"]))
        console.print("[bold]Suggested pillars:[/bold] " + ", ".join(found["pillars"]))
        if typer.confirm("Add these pillars to your practice?", default=True):
            for pillar in found["pillars"]:
                add_pillar(pillar)
    repos.grant(target, ",".join(found["stacks"]), ",".join(found["pillars"]))
    console.print("[green]✓[/green] repo recorded.")


def _has_module(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def _try_key(provider) -> str:
    """One tiny request: a key that is set can still be wrong, or belong to another plan."""
    from .providers import build_chat_model

    try:
        build_chat_model(provider.key, timeout=30, max_retries=0, quick=True).invoke("Reply with: ok")
        return "[green]✓[/green] works"
    except Exception as exc:
        code = getattr(exc, "status_code", None)
        why = "the provider refused this key" if code in (401, 403) else f"no answer ({code or type(exc).__name__})"
        return f"[red]✗[/red] {why}"


@app.command()
def doctor() -> None:
    """Check Python, dependencies, the sandbox, your model key (one tiny request each) and your data."""
    banner.render(console)
    console.print()

    ok = "[green]✓[/green]"
    no = "[red]✗[/red]"
    warn = "[yellow]•[/yellow]"

    # --- Runtime -------------------------------------------------------------
    py = platform.python_version()
    py_ok = sys.version_info[:2] >= (3, 11)
    console.print(f"{ok if py_ok else no} Python {py}  (need ≥ 3.11)")

    from . import sandbox

    console.print(f"{ok} code runs in a sandbox" if sandbox.jail_active() else
                  f"{no} no sandbox: code will not run. On Linux: sudo apt install bubblewrap"
                  if sandbox._JAIL_MODE != "off" else f"{warn} sandbox switched off: code can read your files")
    from . import test_langs

    for key, name in test_langs.NAMES.items():
        if key != "python":
            console.print(f"{ok} {name} for online tests" if test_langs.tools(key) else f"{warn} no {name} for online tests (optional): install {test_langs.INSTALL[key]}")

    # --- Dependency stack ----------------------------------------------------
    core = {"typer": "typer", "rich": "rich", "dotenv": "python-dotenv"}
    agent = {
        "deepagents": "deepagents",
        "langchain": "langchain",
        "langgraph": "langgraph",
        "langchain_anthropic": "langchain-anthropic",
        "fsrs": "fsrs",
    }
    dep_table = Table(show_header=True, header_style="bold cyan", box=None, pad_edge=False)
    dep_table.add_column("dependency")
    dep_table.add_column("status")
    for module, dist in core.items():
        present = _has_module(module)
        dep_table.add_row(dist, f"{ok} installed" if present else f"{no} missing (core)")
    for module, dist in agent.items():
        present = _has_module(module)
        dep_table.add_row(
            dist,
            f"{ok} installed" if present else f"{warn} missing (run uv sync)",
        )
    mcp_ok = _has_module("mcp")
    dep_table.add_row("mcp", f"{ok} installed (eklavya mcp)" if mcp_ok
                      else f"{warn} missing (run uv sync), needed for `eklavya mcp`")
    console.print(dep_table)
    console.print()

    # --- Providers -----------------------------------------------------------
    prov_table = Table(show_header=True, header_style="bold cyan", box=None, pad_edge=False)
    prov_table.add_column("provider")
    prov_table.add_column("default model")
    prov_table.add_column("key")
    for p in all_providers().values():
        if p.api == "cli":   # asking for the login costs nothing; a request would use their plan
            status = login_problem(p) or f"{ok} signed in: pick it in Settings, or set EKLAVYA_PROVIDER={p.key}"
        else:
            status = _try_key(p) if p.is_configured() else f"- set {p.token_env[0]} in .env"
        prov_table.add_row(p.label, p.default_model, status)
    console.print(prov_table)
    if not configured_providers():
        console.print(
            f"\n{warn} No provider configured yet — copy [bold].env.example[/bold] to "
            "[bold].env[/bold] and add a key."
        )
    from .tools import has_web_search_key

    if not has_web_search_key():
        console.print("- web search is off: add TAVILY_API_KEY to .env to let the tutor look up current job posts and "
                      "interview questions (optional)")
    console.print()

    # --- State ---------------------------------------------------------------
    ver = schema_version()
    if ver:
        console.print(f"{ok} database ready (schema v{ver}) at {config.DB_PATH}")
    else:
        console.print(f"{warn} no saved progress yet (created the first time you start)")
    prof = config.PROFILE_PATH
    if prof.exists():
        console.print(f"{ok} learner profile found: {prof}")
    else:
        console.print(f"{warn} no learner profile yet (created at onboarding): {prof}")


@app.command("scene-verify")
def scene_verify(
    spec: Path = typer.Argument(..., help="scene spec JSON file"),
    out: Path = typer.Option(None, "--out", help="directory for report.json, repair_hints.txt and filmstrip PNGs"),
    engine: Path = typer.Option(None, "--engine", help="scene engine script (default: static/scenes)"),
    only: str = typer.Option(None, "--only", help="comma-separated browser stages: load,geometry,timeline,fuzz,a11y,perf"),
    as_json: bool = typer.Option(False, "--json", help="print the full JSON report"),
    store: Path = typer.Option(None, "--store", help="SQLite approval store to record the result in"),
) -> None:
    """Verify a generated interactive scene (exit 1 when it fails)."""
    from .scene_verify import cli_main
    raise typer.Exit(cli_main(spec, out, engine, only.split(",") if only else None, as_json, store))


@app.command("scene-export")
def scene_export(
    spec: Path = typer.Argument(..., help="scene spec JSON file"),
    out: Path = typer.Option(..., "-o", "--out", help="output file (.mp4 or .webm)"),
    fps: int = typer.Option(30, help="frames per second (10-60)"),
    height: int = typer.Option(720, help="720 or 1080"),
) -> None:
    """Export a scene as a video (needs Chrome and ffmpeg)."""
    from .scene_export import ExportError, export_spec
    try:
        report = export_spec(spec.read_text(), out, fps=fps, height=height, fmt=out.suffix.lstrip(".").lower() or "mp4",
                             on_progress=lambda done, total: print(f"\rframe {done}/{total}", end="", flush=True))
    except ExportError as e:
        print()
        console.print(f"[red]export failed:[/red] {e}")
        raise typer.Exit(1)
    print()
    console.print(f"[green]✓[/green] {out}: {report['codec']} {report['width']}x{report['height']}, {report['frames']} frames, {report['seconds']:.1f}s, {report['megabytes']} MB")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
