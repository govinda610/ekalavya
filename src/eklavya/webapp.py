"""The full browser UI — for people who don't live in a terminal.

Folds the dashboard in and adds the whole practice experience: a streaming chat, a
real in-browser code editor (Monaco), and rendered visuals (Mermaid diagrams,
highlighted code). It reuses the exact same agent + tools + verified grading as
the TUI, so state stays in one place.

Backend is a thin FastAPI layer; the agent streams tokens over a POST stream.
"""

import contextlib
import contextvars
import html
import json
import logging
import threading
import uuid

from . import prompts, report

_log = logging.getLogger("eklavya")

_PROMPTS = {"practice": prompts.SESSION, "mock": prompts.MOCK,
            "aiinterview": prompts.AI_INTERVIEW, "gauntlet": prompts.GAUNTLET,
            "blitz": prompts.BLITZ, "boss": prompts.BOSS,
            "takehome": prompts.TAKEHOME, "campaign": prompts.CAMPAIGN,
            "onboard": prompts.ONBOARDING, "chat": prompts.CHAT, "assess": prompts.ASSESSMENT}
_KICKOFF = {
    "practice": "Start today's practice session. I have 30 minutes.",
    "chat": "Hi! I'm not sure yet what I want to do today.",
    "mock": "Start a mock interview. I have 45 minutes.",
    "aiinterview": "Start an AI-assisted mock interview. I have 45 minutes.",
    "gauntlet": "Enter the Gauntlet. Throw challenges at me until I break.",
    "blitz": "Start a Blitz round. Fire fast recall questions at me.",
    "boss": "I'm ready for a boss fight — pick the pillar and let's go.",
    "takehome": "Give me a take-home assignment. I have 90 minutes.",
    "campaign": "Start an interview campaign — help me plan and prep for a role end to end.",
    "onboard": "Begin my first-time onboarding — I'm brand new here.",
    "assess": "Begin my ability test now.",
}
_SESSION_MIN = {"chat": 60, "practice": 30, "mock": 45, "aiinterview": 45, "takehome": 90,
                "gauntlet": 20, "blitz": 7, "boss": 30, "campaign": 60}
_SESSION_MODES = ("chat", "practice", "mock", "aiinterview", "takehome", "gauntlet", "blitz",
                  "boss", "campaign")
_GRADED_MODES = ("mock", "takehome", "aiinterview", "gauntlet", "blitz", "boss")  # the tutor assesses, not teaches
_MODE_LABEL = {"chat": "Free chat", "practice": "Practice session", "mock": "Mock interview",
               "aiinterview": "AI-enabled interview", "gauntlet": "The Gauntlet",
               "blitz": "Rapid recall", "boss": "Trial of mastery",
               "takehome": "Take-home", "campaign": "Interview campaign",
               "onboard": "Onboarding", "assess": "Ability test"}


def _pending_approval(agent, config) -> dict | None:
    """If the agent paused for run_bash approval, return the commands waiting (see agent.py)."""
    from .agent import pending_bash_approval

    return pending_bash_approval(agent, config)


def client_ip(request) -> str:
    """The client IP to key login throttling on.

    Behind a trusted reverse proxy (EKLAVYA_TRUST_PROXY set), ``request.client.host`` is
    the proxy's own address, so every user would share one throttle bucket. In that case we
    read the last entry of ``X-Forwarded-For``: the one our proxy added. Entries before it come
    from the client, who can write anything there. We only trust the header when the flag is set —
    otherwise a direct client could spoof it — and fall back to ``request.client.host``
    whenever the header is absent or empty.
    """
    from . import config

    direct = request.client.host if request.client else ""
    if config.TRUST_PROXY:
        xff = request.headers.get("x-forwarded-for", "")
        last = xff.split(",")[-1].strip()
        if last:
            return last
    return direct


def _too_many(request, email: str) -> str:
    """Why this person can't ask the model again right now ('' = they can). On a shared host the
    owner pays for every answer, so each account also has a daily limit."""
    from . import config, ratelimit

    who = email or client_ip(request)
    if not ratelimit.allow("stream:" + who, rate=30, per=60, burst=12):
        return "Too many requests in a short time — please wait a few seconds."
    if (config.DEPLOYED and email != config.ADMIN_EMAIL
            and not ratelimit.allow("day:" + who, rate=config.DAILY_TURNS, per=86400)):
        return "You've reached today's limit for this account. It frees up again over the day."
    return ""


def _what_went_wrong(exc: Exception) -> str:
    """One plain line for the learner; the full error is in the log."""
    from . import config
    from .providers import key_problem

    if config.DEPLOYED:
        return "something went wrong — please try again."
    return key_problem(exc) or "something went wrong — please try again. The details are in the terminal."


def create_app():
    from pathlib import Path

    from fastapi import FastAPI, File, Request, UploadFile
    from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
    from fastapi.staticfiles import StaticFiles

    from . import progress
    from .agent import build_agent
    from .dashboard import render as render_dashboard
    from . import providers as providers_mod
    from .providers import pick
    from .tools import EDIT_MARK, EXERCISE_MARK, tools_for
    from .tui import _chunk_text

    from . import config

    # The web app is always account-backed: there is no single home at construction time —
    # each user's db is initialised when their session first binds a home (login / local
    # auto-login), so we must NOT touch any default home here.
    provider = pick(None)
    # Agents cached per (user_id, mode) — each user gets their own, built against their own
    # checkpointer/workspace via the contextvar at build time.
    agents: dict = {}

    def _current_user_id() -> str:
        return config.paths().home.name  # the bound account's home is …/users/<uid>

    def _current_email() -> str | None:
        """The logged-in user's email — for the account menu."""
        from . import auth
        u = auth.get_user(_current_user_id())
        return u.get("email") if u else None

    def _is_admin() -> bool:
        """True only when the logged-in user's email is the configured owner (EKLAVYA_ADMIN_EMAIL)."""
        return config.is_admin(_current_email())

    def _require_admin() -> None:
        """404 for anyone who isn't the admin (404, not 403, so the admin surface's very
        existence isn't disclosed to non-admins). The auth middleware already guarantees a
        logged-in user before any route runs."""
        from fastapi import HTTPException

        if not _is_admin():
            raise HTTPException(status_code=404)

    def _active_provider():
        """The provider to use for this user: their saved Settings choice if it's
        configured, else the constructed default (auto-picked)."""
        from . import settings

        chosen = settings.get_provider()
        if chosen:
            try:
                p = pick(chosen)
                if p.is_configured():
                    return p
            except KeyError:
                pass
        return provider

    def _active_model(prov) -> str | None:
        """The user's saved model for the provider they've pinned, or None for its default."""
        from . import settings

        return settings.get_model() if settings.get_provider() == prov.key else None

    def agent_for(mode: str, user_id: str | None = None):
        from . import settings

        mode = mode if mode in _PROMPTS else "practice"
        uid = user_id or _current_user_id()
        tools = tools_for(mode)
        if settings.get_provider() == "auto":
            # Sticky-auto: no pinned lead — the balancer keeps every session on ONE provider
            # (highest-priority configured+eligible, per config.PROVIDER_ORDER) so its prompt
            # cache stays warm, advancing only when that provider exhausts (still falls back on
            # any single request's error). The chain recomputes live, so one cached agent is fine.
            key = (uid, mode, "auto")
            if key not in agents:
                agents[key] = build_agent(_PROMPTS[mode], tools, provider=None)
            return agents[key]
        prov = _active_provider()
        model = _active_model(prov)
        key = (uid, mode, prov.key, model)   # provider + model in the key → switching rebuilds the agent
        if key not in agents:
            agents[key] = build_agent(_PROMPTS[mode], tools, provider=prov.key, model=model)
        return agents[key]

    @contextlib.asynccontextmanager
    async def lifespan(_app):
        yield
        from . import agent_cli

        agent_cli.close_all()  # when stopped by a signal, Python itself runs no exit code

    app = FastAPI(title="Ekalavya", docs_url=None, redoc_url=None, lifespan=lifespan)

    @app.middleware("http")
    async def _no_store_dynamic(request: Request, call_next):
        """The SPA shell (HTML) and the JSON APIs are dynamic — never let the browser
        serve a stale copy after a deploy/seed (that hid the chooser + new map topics).
        Static hashed assets under /static keep their own caching; only text/html and
        application/json get no-store here."""
        response = await call_next(request)
        ct = response.headers.get("content-type", "")
        if ct.startswith("text/html") or ct.startswith("application/json"):
            response.headers["Cache-Control"] = "no-store, must-revalidate"
            response.headers["Pragma"] = "no-cache"
        return response

    @app.exception_handler(404)
    async def _not_found(request: Request, exc):
        """A mistyped address gets a page with a way back; the app's own calls keep their JSON."""
        if request.url.path.startswith(("/api/", "/static/")) or "text/html" not in request.headers.get("accept", ""):
            return JSONResponse({"detail": getattr(exc, "detail", "Not Found")}, status_code=404)
        return HTMLResponse("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
                            "<title>Ekalavya</title><body style='background:#0a0d1c;color:#e9e4d6;font:18px Georgia,serif;"
                            "display:grid;place-items:center;min-height:90vh'><p style='max-width:30em;text-align:center'>"
                            "There is no page at this address.<br><a href='/' style='color:#f7d98a'>Open Ekalavya</a></p>", status_code=404)

    @app.exception_handler(json.JSONDecodeError)
    async def _bad_json(request: Request, exc: json.JSONDecodeError):
        """A malformed/empty JSON body on any POST/PUT should be a clean 400, not a
        500-with-traceback. Covers every ``await request.json()`` call site at once."""
        return JSONResponse({"error": "invalid JSON body"}, status_code=400)

    # Shared design-system stylesheet (Option E cinematic-forest) — one served file that
    # every screen (SPA, dashboard, journey, profile in their iframes, login) links to.
    _STATIC_DIR = Path(__file__).parent / "static"

    class _CorsStatic(StaticFiles):
        """Serve /static with `Access-Control-Allow-Origin: *`. These are public assets, and the
        sandboxed viz iframe (an opaque 'null' origin) must be able to load them — fonts in
        particular are CORS-checked, so KaTeX's webfonts fail there without this header."""

        async def get_response(self, path, scope):
            response = await super().get_response(path, scope)
            response.headers.setdefault("Access-Control-Allow-Origin", "*")
            # The forest map iterates often; force revalidation so a stale cached copy never
            # makes a fixed bug look unfixed (browsers otherwise heuristically cache /static JS).
            if str(path).endswith(("forest_atlas.js", "papers.css", "papers.js")):
                response.headers["Cache-Control"] = "no-cache"
            return response

    app.mount("/static", _CorsStatic(directory=str(_STATIC_DIR)), name="static")

    def _require_owner(thread_id: str) -> None:
        """404 if the current user doesn't own this thread (no-op in single-user mode).
        404, not 403, so we never confirm another user's thread exists."""
        from fastapi import HTTPException

        from .chatstore import owns_thread

        if thread_id and not owns_thread(thread_id):
            raise HTTPException(status_code=404)

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return _INDEX

    # Client-only SPA views (Forest / Library / Settings have no server render) used to 404 on a
    # direct URL or refresh. Serve the SPA for them too; a small on-load hook reads the path and
    # opens the matching view. (Dashboard/Journey/Effectiveness/Profile already have real routes.)
    @app.get("/forest", response_class=HTMLResponse)
    @app.get("/library", response_class=HTMLResponse)
    @app.get("/settings", response_class=HTMLResponse)
    @app.get("/overview", response_class=HTMLResponse)
    @app.get("/leaderboard", response_class=HTMLResponse)
    @app.get("/admin", response_class=HTMLResponse)
    @app.get("/feed", response_class=HTMLResponse)
    @app.get("/path", response_class=HTMLResponse)
    @app.get("/learned", response_class=HTMLResponse)
    @app.get("/papers", response_class=HTMLResponse)
    @app.get("/open-source", response_class=HTMLResponse)
    @app.get("/priorities", response_class=HTMLResponse)
    @app.get("/arena", response_class=HTMLResponse)
    @app.get("/me", response_class=HTMLResponse)
    def spa_view() -> str:
        return _INDEX

    @app.get("/favicon.ico")
    def favicon():
        from starlette.responses import Response
        return Response(status_code=204)  # no icon yet; silence the browser's auto-404

    @app.get("/welcome", response_class=HTMLResponse)
    def welcome() -> str:
        # Public marketing landing (brand mode). The primary CTA points at the app root;
        # in multi-user mode the auth middleware then bounces the unauthenticated visitor
        # to /login, so a single "Enter the forest" button works for both deployments.
        return _LANDING

    @app.get("/about", response_class=HTMLResponse)
    def about() -> str:
        # Public "About Ekalavya" page (brand mode): what it is, what it stands for (the
        # Ekalavya story), and how to use it (the loop). Reachable from the landing nav.
        return _ABOUT

    @app.get("/made/{slug}", response_class=HTMLResponse)
    def made(slug: str):
        # Public: a learner's merged open-source work, only while they have turned the page on.
        from . import oss, oss_page
        found = oss.showcase(slug)
        if found is None:
            return HTMLResponse("This page does not exist or is turned off.", status_code=404)
        return oss_page.render(found)

    @app.get("/open-source/preview", response_class=HTMLResponse)
    def made_preview() -> str:
        from . import oss, oss_page
        return oss_page.render(oss.showcase(), preview=True)

    @app.get("/test", response_class=HTMLResponse)
    def online_test_view() -> str:
        from .test_page import PAGE
        return PAGE

    @app.get("/story", response_class=HTMLResponse)
    def story() -> str:
        # Public: the Ekalavya story as a short cutscene (the app plays it in a frame on first entry).
        from .story_page import render

        return render(_hero_scene("xMidYMid meet"), _HERO_JS)

    @app.get("/progress", response_class=HTMLResponse)
    def progress_overview() -> str:
        # The unified Overview (#83): a complete superset of Dashboard + Journey +
        # Effectiveness in one page. The three legacy routes below stay for back-compat.
        from .overview_view import render as render_overview

        return render_overview()

    @app.get("/dashboard", response_class=HTMLResponse)
    def dashboard() -> str:
        return render_dashboard(report.overview())

    @app.get("/journey", response_class=HTMLResponse)
    def journey() -> str:
        from .journey import render as render_journey

        return render_journey()

    @app.get("/effectiveness", response_class=HTMLResponse)
    def effectiveness() -> str:
        from .effectiveness import render as render_effectiveness

        return render_effectiveness()

    @app.get("/api/effectiveness")
    def effectiveness_api() -> dict:
        from .effectiveness import summary

        return summary()

    @app.get("/profile", response_class=HTMLResponse)
    def profile_page() -> str:
        from .profileview import render as render_profile

        return render_profile()

    @app.get("/api/profile")
    def profile_get() -> dict:
        from .profileview import read_profile

        return {"text": read_profile()}

    @app.put("/api/profile")
    async def profile_put(request: Request):
        from .profileview import write_profile

        body = await request.json()
        write_profile(body.get("text", ""))
        return {"ok": True}

    # --- goals, edited by the learner on their profile page (the tutor uses the same functions) ---
    def _goal_reply(msg: str) -> dict:
        ok = msg.startswith(("goal (", "goal updated", "goal marked"))
        bad_date = "deadline" in msg and "not saved" in msg
        return {"ok": ok, "message": ("Saved, but the date was not: use a real date like 2027-03-31 "
                                      "that is not in the past." if ok and bad_date else
                                      "Saved." if ok else msg[:1].upper() + msg[1:] + ".")}

    @app.get("/api/goals")
    def goals_get() -> dict:
        from .settings import learner_today
        today = learner_today().isoformat()
        out = []
        for g in report.goals():
            d = g.get("deadline") or ""
            out.append({**g, "passed": bool(d) and report._deadline_passed(d, today)})
        return {"goals": out}

    @app.post("/api/goals")
    async def goals_add(request: Request) -> dict:
        from . import tools
        body = await request.json()
        if not str(body.get("text") or "").strip():
            return {"ok": False, "message": "Write the goal first."}
        return _goal_reply(tools.add_goal(str(body.get("horizon") or "short"), str(body["text"]),
                                          str(body.get("deadline") or "")))

    @app.put("/api/goals/{goal_id}")
    async def goals_edit(goal_id: int, request: Request) -> dict:
        from . import tools
        body = await request.json()
        return _goal_reply(tools.edit_goal(goal_id, text=body.get("text"), deadline=body.get("deadline"),
                                           horizon=body.get("horizon")))

    @app.post("/api/goals/{goal_id}/status")
    async def goals_status(goal_id: int, request: Request) -> dict:
        from . import tools
        body = await request.json()
        return _goal_reply(tools.set_goal_status(goal_id, str(body.get("status") or "")))

    @app.get("/api/overview")
    def overview() -> dict:
        return report.overview()

    @app.get("/api/forest")
    def forest(pillar: str = "") -> dict:
        return report.forest_map(pillar or None)

    @app.get("/api/config")
    def cfg() -> dict:
        from . import providers, settings

        from .fallback import served_provider

        served = served_provider()  # who actually answered the latest reply (after any failover)
        serving = providers.PROVIDERS[served].label if served in providers.PROVIDERS else None
        if settings.get_provider() == "auto":
            configured = providers.configured_providers()
            return {"provider": "Auto (sticky)", "serving": serving,
                    "model": "stays on one of " + str(len(configured)) +
                             " provider(s), fails over on exhaustion",
                    "kickoff": _KICKOFF, "configured": bool(configured),
                    "first_run": report.is_first_run(), "email": _current_email(),
                    "death_on_cheat": settings.get_death_on_cheat(),
                    "deployed": config.DEPLOYED, "is_admin": _is_admin()}
        prov = _active_provider()
        return {"provider": prov.label, "serving": serving,
                "model": _active_model(prov) or prov.default_model,
                "kickoff": _KICKOFF, "configured": prov.is_configured(),
                "first_run": report.is_first_run(), "email": _current_email(),
                "death_on_cheat": settings.get_death_on_cheat(),
                "deployed": config.DEPLOYED, "is_admin": _is_admin()}

    @app.get("/api/settings")
    def settings_get() -> dict:
        from . import providers, settings

        s = settings.get_all()
        # the full provider catalogue (key + label + whether a key is set), so the
        # selector can list glm/minimax/qwen/kimi and mark the configured ones.
        provs = [{"key": p.key, "label": p.label, "configured": p.is_configured(),
                  "why_not": "not installed" if p.api == "cli" else "no key"}
                 for p in providers.all_providers().values()]
        active = "auto" if settings.get_provider() == "auto" else _active_provider().key
        from . import mailer
        return {**s, "providers": provs, "active_provider": active, **_model_choices(active),
                "email_available": mailer.email_enabled()}

    def _model_choices(active: str) -> dict:
        """The model dropdown for the active provider (none under Auto). Never carries a key."""
        if active == "auto":
            return {"models": [], "active_model": None, "provider_problem": ""}
        prov = _active_provider()
        return {"models": providers_mod.list_models(prov), "provider_problem": providers_mod.login_problem(prov),
                "active_model": _active_model(prov) or prov.default_model}

    @app.get("/api/reviews")
    def reviews_due() -> dict:
        """The spaced-review queue: what is due now, most overdue first, plus the opener that
        starts a review session over it."""
        from .scheduling import SESSION_SIZE, review_kickoff, review_queue, session_minutes

        queue = review_queue()
        return {"count": len(queue), "session": min(len(queue), SESSION_SIZE), "minutes": session_minutes(len(queue)), "items": queue,
                "kickoff": review_kickoff(queue) if queue else ""}

    @app.get("/unsubscribe/reviews", response_class=HTMLResponse)
    def unsubscribe_reviews(t: str = "") -> HTMLResponse:
        """The one-click link in a review email: works without signing in."""
        from . import reminders

        uid = reminders.uid_from_token(t)
        if uid:
            reminders.unsubscribe(uid)
            msg = ("Review reminders are off. You can turn them back on any time in Settings.")
        else:
            msg = "This link has expired or is not valid. You can turn reminders off in Settings."
        page = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
                "<title>Ekalavya</title><body style='background:#0a0d1c;color:#e9e4d6;font:17px Georgia,serif;"
                "display:grid;place-items:center;min-height:90vh'><p style='max-width:30em;text-align:center'>"
                f"{html.escape(msg)}</p></body>")
        return HTMLResponse(page, status_code=200 if uid else 400)

    @app.get("/api/models")
    def models_get(provider: str = "") -> dict:
        """Models offered for one provider (discovered, else the built-in list)."""
        from fastapi import HTTPException

        try:
            prov = providers_mod.get_provider(provider)
        except KeyError:
            raise HTTPException(status_code=404)
        return {"provider": prov.key, "default": prov.default_model,
                "models": providers_mod.list_models(prov)}

    @app.put("/api/settings")
    async def settings_put(request: Request):
        from starlette.concurrency import run_in_threadpool

        from . import settings

        body = await request.json()
        # legacy shape ({"death_on_cheat": bool}) still works; new keys are optional.
        if body.get("provider"):
            from .fallback import forget_served

            forget_served()
        pinned = body.get("provider")
        if body.get("model") and not pinned and settings.get_provider() != "auto":
            pinned = _active_provider().key   # the list it was picked from; a model alone would be ignored
        updated = settings.update(
            death_on_cheat=body.get("death_on_cheat"),
            reduced_motion=body.get("reduced_motion"),
            guru_voice=body.get("guru_voice"),
            provider=pinned,
            model=body.get("model"),
            review_emails=body.get("review_emails"),
            email_frequency=body.get("email_frequency"),
            email_hour=body.get("email_hour"),
            email_kinds=body.get("email_kinds"),
            email_asked=body.get("email_asked"),
            learning_mode=body.get("learning_mode"),
            daily_topics=body.get("daily_topics"),
            round_view=body.get("round_view"),
            timezone=body.get("timezone"),
        )
        active = "auto" if settings.get_provider() == "auto" else _active_provider().key
        choices = await run_in_threadpool(_model_choices, active)  # asking a provider or an app takes seconds
        return {**updated, "active_provider": active, **choices}

    # thread -> (reply, judge_context): a finished turn's reply awaiting its OUT-OF-BAND
    # self-check. Filled at the end of a turn, popped by POST /api/selfcheck. Keeps the
    # second judge model off the turn's critical path so the composer frees immediately.
    _selfcheck_pending: dict = {}
    # Chats where the learner chose "Allow all in this chat": the tutor's commands there run without
    # asking (run_bash still refuses its blocked patterns and, when deployed, anything outside the
    # learner's workspace). Kept in memory: a restart asks again, which errs on the safe side.
    _trusted_threads: set = set()

    def _events(agent, config, thread, inputs):
        """One agent run (a new turn OR a resume): route tool activity to the trace,
        stream the reply, and pause for run_bash approval (auto-approving safe read-only ones)."""
        from . import agent_cli
        from .agent import approval_is_safe, nested_model_output, resume_with
        from .tools import is_install
        from .config import set_current_thread  # (the `config` param shadows the module here)
        from .verify import enabled as _verify_on, worth_checking

        config = agent_cli.for_one_reply(config)
        set_current_thread(thread)  # so an artifact file written this turn links to this chat

        try:  # the learner's message (a fresh turn) → context for the judge; "" on resume
            user_context = inputs["messages"][0]["content"] if isinstance(inputs, dict) else ""
        except (KeyError, IndexError, TypeError):
            user_context = ""
        buf = []
        run_outputs = []  # actual sandbox/run tool results this turn → context for the judge
        judged_this_turn = False  # did grade_rubric (a DIFFERENT-model judge) already review this turn?
        _RUN_TOOLS = {"run_bash", "grade", "grade_and_record"}  # output is real execution/grading
        # Loop the run so a run_bash that pauses for approval can be AUTO-APPROVED when it's a
        # safe, read-only command (whitelist) — resume in place and keep streaming — while any
        # other command still stops for the learner's explicit yes/no.
        current = inputs
        speaking = None  # the message whose text is being streamed
        while True:
            try:
                # kept in a variable so that a stopped reply ends the model (below) before this is closed:
                # closing waits for the model to finish
                chunks = agent.stream(current, config=config, stream_mode="messages")
                for chunk, _meta in chunks:
                    if nested_model_output(chunk, _meta):
                        continue  # a model called INSIDE a tool (e.g. the rubric judge): never the guru's words
                    # deepagents' documented routing: tool result / tool call → trace;
                    # the assistant's own text (an AI chunk with no tool call) → the bubble.
                    if getattr(chunk, "type", None) == "tool":
                        speaking = None
                        name = getattr(chunk, "name", "") or ""
                        content = str(chunk.content)
                        if name == "grade_rubric" or (name == "grade" and "rubric judge" in content[:80]):
                            # a separate judge model already reviewed this turn
                            judged_this_turn = True
                        if name in _RUN_TOOLS:  # capture what the code actually printed/returned
                            run_outputs.append(f"[{name}] {content[:1000]}")
                        if name == "propose_edit" and content.startswith(EDIT_MARK):
                            try:
                                yield json.dumps({"edit": json.loads(content[len(EDIT_MARK):].split("\n", 1)[0])}) + "\n"
                            except ValueError:
                                _log.warning("unreadable edit proposal")
                        if name == "open_exercise" and content.startswith(EXERCISE_MARK):
                            try:
                                yield json.dumps({"exercise": json.loads(
                                    content[len(EXERCISE_MARK):].split("\n", 1)[0])}) + "\n"
                            except ValueError:
                                _log.warning("unreadable exercise marker")
                        yield json.dumps({"result": {"name": name,
                                                     "content": content[:400]}}) + "\n"
                    elif getattr(chunk, "tool_call_chunks", None):
                        for tc in chunk.tool_call_chunks:
                            if tc.get("name"):
                                yield json.dumps({"tool": tc["name"]}) + "\n"
                    else:
                        tok = _chunk_text(chunk)
                        if tok:
                            message = getattr(chunk, "id", None)
                            if speaking and message != speaking:  # cut off; another provider starts over
                                tok = "\n\n" + tok
                            speaking = message
                            buf.append(tok)
                            yield json.dumps({"t": tok}) + "\n"
            except GeneratorExit:  # the learner stopped the reply
                agent_cli.stop(config)
                raise
            except Exception as exc:  # a plain line in the UI; the detail goes to the log
                _log.exception("stream error")
                yield json.dumps({"t": f"\n\n_({_what_went_wrong(exc)})_"}) + "\n"

            approval = _pending_approval(agent, config)  # paused for run_bash?
            if not approval:
                break
            trusted = thread in _trusted_threads and approval["tool"] == "run_bash"  # never a download
            if approval_is_safe(approval) or trusted:  # safe reads, or a chat they trust
                refused = any(is_install(c["command"]) for c in approval["commands"])
                yield json.dumps({"autorun": {**approval, "refused": refused}}) + "\n"  # in the trace, no prompt
                current = resume_with("approve", approval["count"])
                continue
            # A file the tutor wrote before pausing (e.g. a visualiser) shows up now, not only
            # after the learner answers the approval.
            try:
                from . import artifact_import

                artifact_import.import_new()
            except Exception:
                _log.exception("artifact import failed")
            yield json.dumps({"approval": approval}) + "\n"
            yield json.dumps({"done": True, "paused": True}) + "\n"
            return

        # Enrich the judge's context with what the code ACTUALLY did this turn, so it can
        # catch a reply that contradicts the real run output (e.g. "this prints 5" when the
        # sandbox printed 6). The run output leads, so it survives selfcheck's own context
        # truncation; each tool result is already capped above.
        judge_context = user_context
        if run_outputs:
            judge_context = ("ACTUAL CODE EXECUTION OUTPUT THIS TURN (from the sandbox — "
                             "trust this over the tutor's claims):\n"
                             + "\n".join(run_outputs)
                             + f"\n\nLEARNER MESSAGE / SITUATION:\n{user_context}")
        # Self-check runs OUT OF BAND (see POST /api/selfcheck) so it never blocks the turn:
        # stash the reply + judge context keyed by thread and finish immediately; the client
        # fetches the note a moment later and appends it. Skipped when grade_rubric already ran
        # (that turn was already reviewed by a separate judge model) or when the reply isn't
        # substantive enough to be worth a judge call.
        reply_text = "".join(buf)
        if not judged_this_turn and _verify_on() and worth_checking(reply_text):
            _selfcheck_pending[thread] = (reply_text, judge_context)
            if len(_selfcheck_pending) > 256:  # bound memory if a client never fetches the note
                _selfcheck_pending.pop(next(iter(_selfcheck_pending)), None)
        # Auto-import any artifact FILE the tutor wrote this turn (workspace/artifacts/…) into
        # the Scriptorium — no save tool, the file itself is the save. `pingCanvas` on the
        # client then surfaces the newest one on the Canvas (reusing the existing hook).
        try:
            from . import artifact_import

            artifact_import.import_new()
            artifact_import.save_scenes(reply_text, thread)  # scenes drawn in the reply
        except Exception:
            _log.exception("artifact import failed")
        try:  # auto-name the chat from the learner's first real message
            from .chatstore import auto_title, get_title, rename_chat

            if get_title(thread) is None:
                title = auto_title(thread, skip=set(_KICKOFF.values()))
                if title:
                    rename_chat(thread, title)
        except Exception:
            pass
        yield json.dumps({"done": True}) + "\n"

    async def _off_the_loop(events):
        """The same lines, but a stopped reply is closed on a thread of its own: closing waits for the
        model to finish, and on the server's own loop that would freeze every page for everyone."""
        from starlette.concurrency import iterate_in_threadpool

        context = contextvars.copy_context()  # whose data it is; not known any more when the loop cleans up
        try:
            async for line in iterate_in_threadpool(events):
                yield line
        finally:
            threading.Thread(target=context.run, args=(events.close,), daemon=True).start()

    @app.post("/api/stream")
    async def stream(request: Request):
        if why := _too_many(request, _current_email()):
            return JSONResponse({"error": why}, status_code=429)
        body = await request.json()
        mode = body.get("mode", "practice")
        thread = body.get("thread") or str(uuid.uuid4())
        _require_owner(thread)  # a thread you don't own → 404 (no-op single-user)
        text = body.get("text", "")
        code = (body.get("code") or "").strip()  # editor contents, when changed
        if code:  # let the agent see what's in the editor, as labeled context
            text = (f"{text}\n\n(For context — my code editor currently contains:)\n"
                    f"```python\n{code}\n```")
        lab = body.get("lab")
        if isinstance(lab, dict) and lab.get("slug"):  # a lab is open instead of the scratch editor
            from starlette.concurrency import run_in_threadpool

            from . import exercise_context

            shown = await run_in_threadpool(exercise_context.block, thread, lab, mode in _GRADED_MODES)
            text = f"{text}\n\n{shown}" if shown else text
        if mode in _SESSION_MODES:
            # A practice session is beginning: kick off a throttled, background,
            # offline-safe refresh of this user's question bank toward their targets.
            # Non-blocking and never-raising — it can't delay the stream or the first token.
            from .questions_refresh import maybe_autorefresh

            try:
                maybe_autorefresh()
            except Exception:
                pass
            progress.ensure_session(_SESSION_MIN.get(mode, 30), mode)  # open/reuse this sitting
            progress.note_thread(thread)  # bind this chat thread to the sitting (for extraction)
        # Temporal awareness: prepend a fresh, private clock/recap line each turn (elapsed,
        # gap since last visit, last-time topics, due reviews, today's date). Also gives the
        # otherwise-dateless onboarding agent today's date. Shared with CLI/TUI for parity.
        config = {"configurable": {"thread_id": thread}}
        agent = agent_for(mode)
        try:  # a thread with no saved messages yet → this is the chat's opening turn
            first_turn = not agent.get_state(config).values.get("messages")
        except Exception:
            first_turn = False
        text = report.with_session_context(text, mode, first_turn=first_turn)
        if mode == "aiinterview":
            from .assist import mark_interview

            mark_interview(thread)  # scope AI-usage grading to this interview
        from .chatstore import touch_chat

        touch_chat(thread, mode=mode)  # persist/refresh this chat in the history
        inputs = {"messages": [{"role": "user", "content": text}]}
        return StreamingResponse(_off_the_loop(_events(agent, config, thread, inputs)),
                                 media_type="application/x-ndjson")

    @app.post("/api/session/close")
    async def session_close(request: Request):
        """Close the study session on purpose and return the wrap-up for the card (see
        session_close). The note for next time is written in the background: poll
        /api/session/{id}/next."""
        from . import session_close as sc

        body = await request.json()
        thread_id = str(body.get("thread") or "") or None
        if thread_id:
            _require_owner(thread_id)
        return sc.close_session(thread_id)

    @app.get("/api/session/{session_id}/next")
    def session_next(session_id: int):
        from . import session_close as sc

        note = sc.next_time_note(session_id)
        return {"ready": note is not None, "note": note or ""}

    @app.post("/api/deck/result")
    async def deck_result(request: Request):
        """A flashcard or quiz answer from inside a tutor-made deck (the artifact kit posts it to
        the page, the page posts it here). "Missed it" schedules a review of that concept."""
        from . import scheduling

        body = await request.json()
        concept = str(body.get("concept") or "").strip()[:300]
        if not concept:
            return {"ok": False, "note": ""}
        return scheduling.deck_result(concept, bool(body.get("correct")))

    @app.post("/api/selfcheck")
    async def selfcheck_note(request: Request):
        """Out-of-band self-check: run the second-model review for the turn just finished on
        this thread and return its note (or null). Lets the turn complete without waiting on a
        second judge model — the client calls this after the reply and appends any note."""
        from starlette.concurrency import run_in_threadpool

        from .verify import selfcheck

        body = await request.json()
        thread = body.get("thread") or ""
        _require_owner(thread)  # a thread you don't own → 404 (no-op single-user)
        pending = _selfcheck_pending.pop(thread, None)
        if not pending:
            return {"note": None}
        reply, ctx = pending
        note = await run_in_threadpool(selfcheck, reply, ctx)
        return {"note": note}

    @app.post("/api/run")
    async def run_code(request: Request):
        """Run the editor's code in the isolated sandbox and return its output.
        No agent, no grading — a plain run→output loop the learner can lean on."""
        from starlette.concurrency import run_in_threadpool

        from . import ratelimit
        from .sandbox import run_python

        who = _current_email() or client_ip(request)
        if not ratelimit.allow("run:" + who, rate=30, per=60, burst=10):
            return JSONResponse(
                {"ok": False, "stdout": "", "stderr": "Too many runs in a short time — wait a moment.",
                 "exit_code": -1, "seconds": 0.0}, status_code=429)
        body = await request.json()
        r = await run_in_threadpool(run_python, body.get("code", ""))
        return {"ok": r.ok, "stdout": r.stdout, "stderr": r.stderr,
                "exit_code": r.exit_code, "seconds": r.seconds}

    @app.post("/api/resume")
    async def resume(request: Request):
        from .agent import resume_with

        if why := _too_many(request, _current_email()):
            return JSONResponse({"error": why}, status_code=429)
        body = await request.json()
        mode = body.get("mode", "practice")
        thread = body.get("thread") or ""
        _require_owner(thread)
        if body.get("decision") == "approve_all":   # approve this one and stop asking in this chat
            _trusted_threads.add(thread)
        decision = "approve" if body.get("decision") in ("approve", "approve_all") else "reject"
        config = {"configurable": {"thread_id": thread}}
        agent = agent_for(mode)
        # One decision for every command the tutor is waiting on (it may ask for several at once).
        waiting = _pending_approval(agent, config)
        cmd = resume_with(decision, waiting["count"] if waiting else 1)
        return StreamingResponse(_off_the_loop(_events(agent, config, thread, cmd)),
                                 media_type="application/x-ndjson")

    @app.post("/api/truncate")
    async def truncate(request: Request):
        """Rewind a thread's conversation to keep only the first N user turns.

        Backs the arena's rewind + edit controls: to drop the last exchange the client
        asks to keep (user_turns-1); to edit turn k it asks to keep k-1, then re-streams
        the edited message. We remove every message from the (keep+1)-th human message
        onward via the add_messages reducer's RemoveMessage, so the durable checkpointer
        state matches what the learner now sees. Idempotent; a no-op if nothing to drop.
        """
        from starlette.concurrency import run_in_threadpool

        from langchain_core.messages import RemoveMessage

        body = await request.json()
        mode = body.get("mode", "practice")
        thread = body.get("thread") or ""
        _require_owner(thread)
        keep = max(0, int(body.get("keep_user_turns", 0)))
        agent = agent_for(mode)
        config = {"configurable": {"thread_id": thread}}

        def _do():
            state = agent.get_state(config)
            messages = (state.values or {}).get("messages", []) or []
            seen = 0
            cut = None  # index of the first message to drop
            for i, m in enumerate(messages):
                if getattr(m, "type", None) == "human":
                    seen += 1
                    if seen == keep + 1:
                        cut = i
                        break
            if cut is None:
                return 0  # fewer turns than asked to keep → nothing to remove
            drop = [RemoveMessage(id=m.id) for m in messages[cut:] if getattr(m, "id", None)]
            if drop:
                agent.update_state(config, {"messages": drop})
            return len(drop)

        removed = await run_in_threadpool(_do)
        from . import exercise_context

        exercise_context.forget(thread)  # the lab files it was shown may be in the dropped turns
        if removed:
            from .session_extract import clamp_reviewed

            await run_in_threadpool(clamp_reviewed, thread)   # rewound turns are reviewed anew
        return {"ok": True, "removed": removed}

    @app.post("/api/assist")
    async def assist(request: Request):
        from starlette.concurrency import run_in_threadpool

        from .assist import lab_files, respond

        if why := _too_many(request, _current_email()):
            return JSONResponse({"error": why}, status_code=429)
        body = await request.json()
        thread = body.get("thread") or ""
        _require_owner(thread)
        prompt = body.get("text", "")
        lab = body.get("lab") if isinstance(body.get("lab"), dict) else {}
        project = await run_in_threadpool(lab_files, lab.get("slug"), str(lab.get("active") or "")) if lab else ""
        reply = await run_in_threadpool(respond, thread, prompt, None, project)
        return {"reply": reply}

    @app.post("/api/feedback")
    async def feedback_submit(request: Request):
        """Record one learner-feedback tap (rating and/or text). Writes to the current
        user's own db via the contextvar, so there is no cross-user risk."""
        from . import feedback

        body = await request.json()
        feedback.record(
            kind=body.get("kind") or "freeform",
            rating=body.get("rating"),
            text=body.get("text"),
            concept=body.get("concept"),
            mode=body.get("mode"),
            thread=body.get("thread"),
        )
        return {"ok": True}

    @app.get("/api/stats")
    def stats() -> dict:
        return progress.stats()

    @app.post("/api/penalise")
    def penalise() -> dict:
        result = progress.penalise("pasted code in the web editor")
        return {"lost": result["lost"], "stats": progress.stats()}

    @app.post("/api/reclaim")
    def reclaim() -> dict:
        return {"reclaimed": progress.reclaim(), "stats": progress.stats()}

    # --- opt-in leaderboard (deployed multi-user) ----------------------------
    # The board only means anything with several accounts, so it's a DEPLOYED-mode feature.
    # Locally there's a single account, so the board is empty and the nav entry hides itself
    # (the SPA reads `deployed` from /api/config). Every route is auth-required (the middleware
    # already 401s unauthenticated /api/* calls); handles are validated + html-escaped on
    # render, and a row never carries email / real name / uid.
    import re as _re

    _HANDLE_RE = _re.compile(r"^[A-Za-z0-9_-]{3,24}$")

    @app.get("/api/priorities")
    def priorities_get() -> dict:
        from . import priorities
        from .db import connect
        conn = connect()
        try:
            goals = [dict(r) for r in conn.execute(
                "SELECT horizon, text, deadline FROM goals WHERE status = 'active' "
                "ORDER BY CASE horizon WHEN 'vision' THEN -1 WHEN 'short' THEN 0 WHEN 'medium' THEN 1 "
                "WHEN 'long' THEN 2 ELSE 3 END")]
        finally:
            conn.close()
        return {"pillars": priorities.list_priorities(), "horizons": list(priorities.HORIZONS),
                "goals": goals}

    @app.post("/api/priorities")
    def priorities_post(payload: dict) -> dict:
        from fastapi import HTTPException

        from . import priorities
        try:
            priorities.save_priorities(list(payload.get("items") or []))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {"pillars": priorities.list_priorities()}

    # --- the Path: sources the learner follows, their items, and the learner's projects ---
    @app.get("/api/path")
    def path_get() -> dict:
        from . import path, path_collect, priorities, project_code, settings
        try:
            today = priorities.todays_focus()
        except Exception:   # no priorities table yet
            today = []
        prefs = settings.get_all()
        projects = [{**p, "code_files": len(project_code.files(p["name"]))} for p in path.list_projects()]
        return {"sources": path.list_sources(), "projects": projects,
                "code_rules": {"keep": sorted(project_code._KEEP), "names": sorted(project_code._KEEP_NAMES),
                               "skip": sorted(project_code._SKIP_FOLDERS), "max_file": project_code.MAX_FILE_BYTES},
                "items": path.item_counts(), "mode": prefs["learning_mode"],
                "daily_topics": prefs["daily_topics"], "today": today,
                "source_kinds": path_collect.readable_kinds()}

    @app.get("/api/path/next")
    def path_next(n: int = 30) -> dict:
        """The Path in order, with the reasons for each place."""
        from . import path_rank, settings
        mode = settings.get_all()["learning_mode"]
        items = path_rank.ranked(limit=max(1, min(n, 100)), mode=mode)
        return {"mode": mode, "items": [{k: it[k] for k in ("id", "title", "author", "minutes", "url", "series", "kind",
                                                             "pillars", "projects", "why", "status")} for it in items]}

    @app.get("/api/path/search")
    def path_search(q: str = "") -> dict:
        """Items the learner follows whose title, author or series has every word of `q`."""
        from . import path
        return {"items": path.search_items(q)}

    @app.get("/api/path/pillar")
    def path_pillar(name: str, n: int = 4) -> dict:
        """What teaches one Forest grove: its best items from the learner's Path, plus counts."""
        from . import path_rank, settings
        items = path_rank.ranked(limit=max(1, min(n, 20)), mode=settings.get_all()["learning_mode"], pillar=name)
        items.sort(key=lambda it: not it.get("card"))           # ones you can prove in the feed first
        return {"pillar": name, **path_rank.pillar_counts(name),
                "items": [{"id": it["id"], "title": it["title"], "author": it["author"], "minutes": it["minutes"],
                           "url": it["url"], "kind": it["kind"], "why": [w for w in it["why"] if not w.startswith("builds ")],
                           "has_card": bool(it.get("card"))} for it in items]}

    @app.get("/api/feed")
    def feed_get(n: int = 10, first: int = 0) -> dict:
        """The feed: the top of the Path that has cards ready, plus what's due for review. When
        fewer cards are ready than asked for, more are made in the background."""
        import json as _json

        from . import path_collect, path_rank, settings, wsclient
        from .scheduling import review_queue

        mode = settings.get_all()["learning_mode"]
        n = max(1, min(n, 30))
        top = path_rank.ranked(limit=n * 4, mode=mode)
        if first:   # opened from a Forest grove: that item's card leads, even if it ranks lower
            from .path import _conn
            conn = _conn()
            try:
                row = conn.execute("SELECT * FROM path_items WHERE id = ? AND card IS NOT NULL", (first,)).fetchone()
            finally:
                conn.close()
            if row:
                lead = {**dict(row), "pillars": _json.loads(row["pillars"] or "[]"), "why": ["from your Forest"]}
                top = [lead] + [t for t in top if t["id"] != first]
        cards = []
        for it in top:
            if not it.get("card"):
                continue
            card = _json.loads(it["card"])
            cards.append({"id": it["id"], "kind": it["kind"], "external_id": it["external_id"], "url": it["url"],
                          "title": it["title"], "author": it["author"], "minutes": it["minutes"],
                          "pillars": it["pillars"], "why": it["why"], "status": it["status"], "card": card})
            if len(cards) >= n:
                break
        lead_card = cards[0] if first and cards and cards[0]["id"] == first else None
        cards.sort(key=lambda c: c["card"].get("check") is None)   # stable: provable cards first
        if lead_card:
            cards.remove(lead_card)
            cards.insert(0, lead_card)
        preparing = False
        readable = wsclient.available()                  # a video needs its transcript; a post carries its own text
        waiting = any(not t.get("card") and (readable or t["kind"] != "video") for t in top)
        if len(cards) < n and waiting:
            preparing = _prepare_cards_async(n - len(cards) + 2, mode)
        return {"mode": mode, "cards": cards, "preparing": preparing, "following": len(path_collect._active_sources()), "reviews": len(review_queue())}

    @contextlib.contextmanager
    def _plain_errors(status: int):
        """A ValueError's message is written for the learner: send it as the error's detail."""
        from fastapi import HTTPException
        try:
            yield
        except (ValueError, TypeError) as e:
            raise HTTPException(status_code=status, detail=str(e)) from e

    _card_jobs: set = set()

    def _prepare_cards_async(count: int, mode: str) -> bool:
        """Make cards for the top of this learner's Path on a background thread (one at a time
        per learner). Returns whether a job is running."""
        from . import path_cards
        _in_background("cards", lambda: path_cards.prepare(n=count, mode=mode))   # if it fails, the next feed load tries again
        return True

    def _in_background(name: str, work) -> None:
        """Run `work` for this learner on a thread, unless the same job is already running for them."""
        import contextvars
        import threading

        from . import config as _config
        key = (str(_config.paths().home), name)
        if key in _card_jobs:
            return
        _card_jobs.add(key)

        def job():
            try:
                work()
            except Exception:  # noqa: BLE001 — a background job never takes the server down
                _log.warning("background job %s failed", name, exc_info=True)
            finally:
                _card_jobs.discard(key)
        threading.Thread(target=contextvars.copy_context().run, args=(job,), daemon=True, name=f"eklavya-{name}").start()

    @app.post("/api/feed/{item_id}/answer")
    def feed_answer(item_id: int, payload: dict) -> dict:
        from fastapi import HTTPException

        from . import path_cards
        try:
            return path_cards.answer(item_id, int(payload.get("choice", -1)),
                                     confidence=max(1, min(3, int(payload.get("confidence") or 2))))
        except (ValueError, TypeError) as e:
            raise HTTPException(status_code=400, detail=str(e))

    @app.post("/api/feed/{item_id}/status")
    def feed_status(item_id: int, payload: dict) -> dict:
        """Save to Path (queued), Not for me (skipped), or watched (seen)."""
        from fastapi import HTTPException

        from . import path
        status = str(payload.get("status") or "")
        if status not in ("queued", "skipped", "seen", "new"):
            raise HTTPException(status_code=400, detail="status must be queued, skipped, seen or new")
        path.set_item_status(item_id, status)
        return {"ok": True}

    # --- papers: the lists, reading one, and questions on highlighted text (papers.py) ---
    @app.get("/api/papers")
    def papers_list() -> dict:
        from . import paper_feed, papers
        return {**papers.lists(), "subjects": paper_feed.subjects()}

    @app.post("/api/papers")
    def papers_add(payload: dict) -> dict:
        """Put a paper on a list: {"url", "shelf": want or now}."""
        from . import papers
        with _plain_errors(400):
            row = papers.add(str(payload.get("url") or ""), "now" if payload.get("shelf") == "now" else "want",
                             str(payload.get("title") or ""), str(payload.get("by") or ""))
            return {k: row[k] for k in ("id", "title", "url", "shelf")}

    @app.get("/api/papers/feed")
    def papers_feed(tab: str = "you", page: int = 0, q: str = "") -> dict:
        """Live papers with a picture, a preview and why each one matters to them (paper_feed.py)."""
        from . import paper_feed
        with _plain_errors(400):
            return paper_feed.feed(tab, page, q)

    @app.post("/api/papers/hide")
    def papers_hide(payload: dict) -> dict:
        from . import paper_feed
        paper_feed.hide(str(payload.get("url") or ""), payload.get("hidden") is not False)
        return {"ok": True}

    @app.get("/api/papers/{item_id}")
    def papers_open(item_id: int) -> dict:
        from . import papers
        with _plain_errors(404):
            return papers.open_paper(item_id)

    @app.post("/api/papers/{item_id}/shelf")
    def papers_move(item_id: int, payload: dict) -> dict:
        from . import papers
        with _plain_errors(400):
            papers.move(item_id, str(payload.get("shelf") or ""))
        return {"ok": True}

    @app.post("/api/papers/{item_id}/guide")
    def papers_guide(item_id: int) -> dict:
        from . import papers
        with _plain_errors(400):
            return papers.guide(item_id)

    @app.post("/api/papers/{item_id}/ask")
    def papers_ask(item_id: int, payload: dict) -> dict:
        """Ask about highlighted text: {"quote", "question"}, or {"mark", "question"} to follow up."""
        from . import papers
        with _plain_errors(400):
            return papers.ask(item_id, str(payload.get("quote") or ""), str(payload.get("question") or ""),
                              int(payload.get("mark") or 0), int(payload.get("nth") or 0))

    @app.post("/api/papers/{item_id}/marks")
    def papers_keep(item_id: int, payload: dict) -> dict:
        from . import papers
        with _plain_errors(400):
            return papers.keep(item_id, str(payload.get("quote") or ""), str(payload.get("note") or ""),
                               int(payload.get("mark") or 0), int(payload.get("nth") or 0))

    @app.delete("/api/papers/{item_id}/marks/{mark_id}")
    def papers_unmark(item_id: int, mark_id: int) -> dict:
        from . import papers
        papers.unmark(item_id, mark_id)
        return {"ok": True}

    @app.post("/api/doubts/{doubt_id}/clear")
    def doubts_clear(doubt_id: int) -> dict:
        from . import doubts
        doubts.clear(doubt_id)
        return {"ok": True}

    # --- what they already watched or read, and what they got out of it (learned.py) ---
    @app.get("/api/learned")
    def learned_list() -> dict:
        from . import learned
        found = learned.notes()
        for n in found:
            if n["state"] == "pending":      # a restart cut its check short: pick it up again
                learned.start(n["id"])
        return {"notes": [learned.public(n) for n in found]}

    @app.get("/api/learned/{note_id}")
    def learned_get(note_id: int) -> dict:
        from . import learned
        with _plain_errors(404):
            return learned.public(learned.get(note_id))

    @app.get("/api/learned/item/{item_id}")
    def learned_item(item_id: int) -> dict:
        """The note on a Path item, or null."""
        from . import learned
        note = learned.for_item(item_id)
        return {"note": learned.public(note) if note else None}

    @app.post("/api/learned")
    def learned_save(payload: dict) -> dict:
        """Save what they got from an item: {"item_id"} or {"what": link or name}, understood, takeaway, unclear,
        test (true: also write a test)."""
        from . import learned
        with _plain_errors(400):
            item = int(payload.get("item_id") or 0) or learned.add(str(payload.get("what") or ""))
            note = learned.save(item, *(str(payload.get(k) or "") for k in ("understood", "takeaway", "unclear")),
                                test=bool(payload.get("test")))
        if note["state"] in ("pending", "waiting"):
            learned.start(note["id"])
        return learned.public(note)

    @app.post("/api/learned/{note_id}/answer")
    def learned_answer(note_id: int, payload: dict) -> dict:
        from . import learned
        with _plain_errors(400):
            return learned.answer(note_id, int(payload.get("question", -1)), payload.get("answer"),
                                  confidence=max(1, min(3, int(payload.get("confidence") or 2))))

    @app.delete("/api/learned/{note_id}")
    def learned_delete(note_id: int) -> dict:
        from . import learned
        with _plain_errors(404):
            learned.remove(note_id)
        return {"ok": True}

    # --- fixing issues in other people's projects (oss.py) ---
    @app.get("/api/open-source")
    def oss_all() -> dict:
        from . import oss
        return oss.public()

    @app.post("/api/open-source/look")
    def oss_look(payload: dict) -> dict:
        """Match projects and find issues, in the background: job is setup, match or find."""
        from . import oss
        jobs = {"setup": ("projects", oss.set_up), "match": ("projects", oss.choose), "find": ("issues", oss.find)}
        with _plain_errors(400):
            if payload.get("job") not in jobs:
                raise ValueError("job must be setup, match or find")
            oss.begin(*jobs[payload["job"]])
        return oss.public()

    @app.post("/api/open-source/repo")
    def oss_repo(payload: dict) -> dict:
        """Add a project by its link, or switch one on or off."""
        from . import oss
        with _plain_errors(400):
            added = oss.add_repo(str(payload["add"])) if payload.get("add") else ""
            if not added:
                oss.set_repo(str(payload.get("repo") or ""), payload.get("active") is True)
        return {**oss.public(), "added": added}

    @app.post("/api/open-source/start")
    def oss_start(payload: dict) -> dict:
        from . import oss
        with _plain_errors(400):
            return oss.start(str(payload.get("issue") or ""))

    @app.post("/api/open-source/me")
    def oss_me(payload: dict) -> dict:
        """Their GitHub user name, the name on their page, and whether the page is public."""
        from . import oss, settings
        with _plain_errors(400):
            if payload.get("github"):
                oss.set_github(str(payload["github"]))
            page = payload.get("page")
            oss.set_page(settings.open_source()["page"] if page is None else page is True, str(payload.get("name") or ""))
        return oss.public()

    @app.post("/api/open-source/pr")
    def oss_pr(payload: dict) -> dict:
        from . import oss
        with _plain_errors(400):
            if payload.get("github"):
                oss.set_github(str(payload["github"]))
            oss.add_pr(str(payload.get("url") or ""), payload.get("unaided") is True, int(payload.get("id") or 0) or None)
        return oss.public()

    @app.post("/api/open-source/{work_id}/{act}")
    def oss_act(work_id: int, act: str, payload: dict) -> dict:
        from . import oss
        with _plain_errors(400):
            if act == "skip":
                oss.skip(work_id)
            elif act == "check":
                oss.check(work_id)
            elif act == "edit":
                oss.edit(work_id, None if payload.get("summary") is None else str(payload["summary"]), payload.get("shown"))
            else:
                raise ValueError("unknown action")
        return oss.public()

    @app.post("/api/path/sources")
    def path_add_source(payload: dict) -> dict:
        from fastapi import HTTPException

        from . import path, path_collect
        try:
            src = path.follow(str(payload.get("kind") or ""), str(payload.get("ref") or ""),
                              str(payload.get("label") or ""), flagged=bool(payload.get("flagged")))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        _in_background(f"read-{src['id']}", lambda: path_collect.read_now(src["id"]))
        return src

    @app.post("/api/path/sources/{source_id}/active")
    def path_source_active(source_id: int, payload: dict) -> dict:
        from . import path
        path.set_source_active(source_id, bool(payload.get("active")))
        return {"ok": True}

    @app.post("/api/path/projects")
    def path_save_projects(payload: dict) -> dict:
        from fastapi import HTTPException

        from . import path
        try:
            path.save_projects(list(payload.get("projects") or []))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {"projects": path.list_projects()}

    @app.post("/api/path/projects/code")
    def project_code_add(payload: dict) -> dict:
        """Bring a project's code in: `files` from the browser's folder picker, or `source`, a link or folder."""
        from fastapi import HTTPException

        from . import exercises, path, project_code
        name = str(payload.get("name") or "")
        if not any(p["name"] == name for p in path.list_projects()):
            raise HTTPException(status_code=404, detail="That project is not in your list.")
        try:
            if payload.get("files"):
                files = project_code.save_files(name, [(str(f["path"]), str(f["text"]).encode()) for f in payload["files"]])
            else:
                files = project_code.bring_in(name, str(payload.get("source") or ""))
        except exercises.ExerciseError as e:
            raise HTTPException(status_code=e.status, detail=str(e)[:1].upper() + str(e)[1:])
        return {"files": len(files)}

    @app.delete("/api/path/projects/code")
    def project_code_remove(name: str) -> dict:
        from . import project_code
        project_code.remove(name)
        return {"ok": True}

    @app.get("/api/leaderboard")
    def leaderboard_get(sort: str = "score", dir: str = "desc") -> dict:
        from . import leaderboard

        return leaderboard.build(sort=sort, direction=dir, me_uid=_current_user_id())

    @app.post("/api/leaderboard/opt-in")
    async def leaderboard_opt_in(request: Request):
        from . import auth, leaderboard

        body = await request.json()
        handle = (body.get("handle") or "").strip()
        if not _HANDLE_RE.match(handle):
            return JSONResponse(
                {"ok": False, "error": "Handle must be 3–24 characters, using letters, "
                                       "numbers, underscores or hyphens."},
                status_code=400,
            )
        uid = _current_user_id()
        if auth.handle_taken(handle, except_uid=uid):
            return JSONResponse({"ok": False, "error": "That handle is already taken."},
                                status_code=409)
        auth.set_leaderboard(uid, True, handle)
        leaderboard.invalidate()
        return leaderboard.build(me_uid=uid)

    @app.post("/api/leaderboard/opt-out")
    def leaderboard_opt_out() -> dict:
        from . import auth, leaderboard

        uid = _current_user_id()
        auth.set_leaderboard(uid, False)
        leaderboard.invalidate()
        return leaderboard.build(me_uid=uid)

    @app.post("/api/upload-resume")
    async def upload_resume(file: UploadFile = File(...)):
        """Accept a résumé / LinkedIn PDF, extract its text, and store it in the current
        user's workspace so onboarding can ground itself in real experience.

        Untrusted input: we enforce a content-type + size cap, extract TEXT ONLY (never
        execute anything), cap the stored length, and write into the per-user workspace
        (auth middleware binds the contextvar in multi-user mode)."""
        from starlette.concurrency import run_in_threadpool

        from . import resume

        _MAX_BYTES = 8 * 1024 * 1024  # 8 MB cap
        ctype = (file.content_type or "").lower()
        name = (file.filename or "").lower()
        if ctype != "application/pdf" and not name.endswith(".pdf"):
            return JSONResponse({"ok": False, "error": "Please upload a PDF file."},
                                status_code=415)
        data = await file.read(_MAX_BYTES + 1)
        if len(data) > _MAX_BYTES:
            return JSONResponse({"ok": False, "error": "File too large (max 8 MB)."},
                                status_code=413)

        text = await run_in_threadpool(resume.extract_pdf_text, data)
        if text.startswith("error:"):
            return JSONResponse({"ok": False, "error": text[len("error:"):].strip()},
                                status_code=422)
        await run_in_threadpool(resume.save_resume, text)
        return {"ok": True, "chars": len(text)}

    @app.post("/api/upload")
    async def upload_file(file: UploadFile = File(...)):
        """Attach a file to the chat: it is saved under the learner's workspace `uploads/` (see
        uploads.py for the type/size limits) and the tutor reads it with its file tools."""
        from starlette.concurrency import run_in_threadpool

        from . import uploads

        data = await file.read(uploads.MAX_FILE_BYTES + 1)
        out = await run_in_threadpool(uploads.save_upload, file.filename or "", data)
        return JSONResponse(out, status_code=200 if out.get("ok") else 400)

    @app.get("/api/chats")
    def chats_list() -> list:
        from .chatstore import list_chats

        return [{**c, "title": c["title"] or _MODE_LABEL.get(c["mode"], "Chat")}
                for c in list_chats()]

    @app.get("/api/chats/{thread_id}")
    def chat_get(thread_id: str) -> dict:
        from .chatstore import get_chat, transcript

        _require_owner(thread_id)
        meta = get_chat(thread_id) or {}
        # A chat left waiting on a command approval can be answered when it is reopened.
        approval = None
        try:
            approval = _pending_approval(agent_for(meta.get("mode") or "practice"),
                                         {"configurable": {"thread_id": thread_id}})
        except Exception:
            _log.exception("could not read a pending approval")
        return {"thread_id": thread_id, "mode": meta.get("mode"),
                "title": meta.get("title") or _MODE_LABEL.get(meta.get("mode"), "Chat"),
                "transcript": transcript(thread_id), "approval": approval}

    @app.patch("/api/chats/{thread_id}")
    async def chat_rename(thread_id: str, request: Request):
        from .chatstore import rename_chat

        _require_owner(thread_id)
        body = await request.json()
        rename_chat(thread_id, body.get("title", ""))
        return {"ok": True}

    @app.delete("/api/chats/{thread_id}")
    def chat_delete(thread_id: str) -> dict:
        from .chatstore import delete_chat

        _require_owner(thread_id)
        delete_chat(thread_id)
        return {"deleted": True}

    # --- canvas artifacts (per-user) ---------------------------------------
    # The tutor's durable lessons/code/HTML/visuals. Per-user via the contextvar the auth
    # middleware binds (single-user resolves to the one implicit user). All CRUD.
    def _with_chat_titles(rows: list) -> list:
        """Stamp each artifact with the title of the chat it came from, so the Library can
        group by chat too. Resolves thread_id → title once per distinct thread."""
        from .chatstore import get_title

        titles: dict[str, str | None] = {}
        for a in rows:
            tid = a.get("thread_id")
            if tid and tid not in titles:
                try:
                    titles[tid] = get_title(tid)
                except Exception:
                    titles[tid] = None
            a["chat"] = (titles.get(tid) if tid else None) or None
        return rows

    @app.post("/api/scenes/normalise")
    async def scenes_normalise(request: Request):
        """Validate/repair a scene spec; the engine renders only what comes back from here."""
        from . import scene_spec

        spec, warnings, errors = scene_spec.validate_scene(await request.body())
        return {"errors": errors} if errors else {"spec": spec, "warnings": warnings}

    @app.post("/api/scenes/saved")
    async def scenes_saved(request: Request):
        """The library id of a chat scene (raw fence text), so the chat can offer "Open in Canvas"."""
        from . import artifact_import

        raw = (await request.body()).decode("utf-8", "replace")
        return {"id": artifact_import.saved_scene_id(raw, request.query_params.get("thread"))}

    @app.get("/api/scenes/examples")
    def scenes_examples() -> dict:
        examples = Path(__file__).resolve().parents[2] / "data" / "scene_examples"
        return {p.stem: json.loads(p.read_text()) for p in sorted(examples.glob("*.json"))}

    # Scene -> video. POST starts a background export (one at a time), GET polls progress, then downloads the file.
    @app.post("/api/scenes/export")
    async def scenes_export(request: Request, fps: int = 30, height: int = 720, format: str = "mp4"):
        from . import scene_export

        try:
            return {"job": scene_export.start_job(await request.body(), fps=fps, height=height, fmt=format)}
        except scene_export.ExportError as e:
            return JSONResponse({"error": str(e)}, status_code=429 if str(e).startswith("busy") else 400)

    @app.get("/api/scenes/export/{job_id}")
    def scenes_export_status(job_id: str):
        from . import scene_export

        status = scene_export.job_status(job_id)
        return status or JSONResponse({"error": "unknown export"}, status_code=404)

    @app.get("/api/scenes/export/{job_id}/file")
    def scenes_export_file(job_id: str):
        from fastapi.responses import FileResponse
        from . import scene_export

        found = scene_export.job_file(job_id)
        if not found:
            return JSONResponse({"error": "export not ready"}, status_code=404)
        path, name = found
        return FileResponse(path, filename=name, media_type="video/mp4" if name.endswith(".mp4") else "video/webm")

    @app.get("/api/artifacts")
    def artifacts_list(kind: str = "", q: str = "", sort: str = "newest", dimension: str = "") -> list:
        from . import artifact_import, artifacts

        # Scan the drop-folder first so a file the tutor wrote (or the learner dropped in)
        # is imported before the Library/Canvas reads — belt-and-braces alongside the
        # turn-end import in the stream.
        try:
            artifact_import.import_new()
        except Exception:
            _log.exception("artifact import failed")
        return _with_chat_titles(artifacts.list_artifacts(
            kind=kind or None, query=q or None, sort=sort, dimension=dimension or None))

    @app.post("/api/artifacts")
    async def artifacts_create(request: Request):
        from . import artifacts

        from fastapi import HTTPException

        body = await request.json()
        content = str(body.get("content", ""))
        if len(content.encode("utf-8")) > 2_000_000:   # same cap as the workspace drop-folder import
            raise HTTPException(status_code=413, detail="over 2 MB")
        return artifacts.create(str(body.get("title") or "Untitled")[:200],
                                body.get("kind", "markdown"), content)

    @app.get("/api/artifacts/{artifact_id}")
    def artifacts_get(artifact_id: int):
        from fastapi import HTTPException

        from . import artifacts

        a = artifacts.get(artifact_id)
        if a is None:
            raise HTTPException(status_code=404)
        return a

    @app.patch("/api/artifacts/{artifact_id}")
    async def artifacts_update(artifact_id: int, request: Request):
        from fastapi import HTTPException

        from . import artifacts

        body = await request.json()
        a = artifacts.update(artifact_id, title=body.get("title"), kind=body.get("kind"),
                             content=body.get("content"), pinned=body.get("pinned"))
        if a is None:
            raise HTTPException(status_code=404)
        return a

    @app.delete("/api/artifacts/{artifact_id}")
    def artifacts_delete(artifact_id: int):
        from fastapi import HTTPException

        from . import artifacts

        if not artifacts.delete(artifact_id):
            raise HTTPException(status_code=404)
        return {"ok": True}

    # --- notes on the learner's PDFs (markdown files in workspace/notes) ---
    @app.get("/api/pdfs")
    def pdfs_list() -> list:
        from . import pdfnotes

        return pdfnotes.list_pdfs()

    @app.get("/api/pdfs/file")
    def pdfs_file(path: str):
        from fastapi import HTTPException
        from fastapi.responses import FileResponse

        from . import pdfnotes

        p = pdfnotes.pdf_path(path)
        if p is None:
            raise HTTPException(status_code=404)
        # inline: shown in the reader, not downloaded
        return FileResponse(p, media_type="application/pdf",
                            headers={"Content-Disposition": f'inline; filename="{p.name}"'})

    @app.get("/api/pdfs/notes")
    def pdfs_notes(path: str):
        from fastapi import HTTPException

        from . import pdfnotes

        if pdfnotes.pdf_path(path) is None:
            raise HTTPException(status_code=404)
        return pdfnotes.get_notes(path)

    @app.post("/api/pdfs/notes")
    async def pdfs_add_note(request: Request):
        from . import pdfnotes

        body = await request.json()
        try:
            return pdfnotes.add_note(str(body.get("path", "")), int(body.get("page") or 0),
                                     str(body.get("text", "")))
        except (ValueError, TypeError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    @app.delete("/api/pdfs/notes")
    def pdfs_delete_note(path: str, i: int):
        from . import pdfnotes

        try:
            return pdfnotes.delete_note(path, i)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    # --- interview campaigns (file-backed, read-only) ----------------------
    # A campaign is a living markdown file the agent maintains in workspace/campaigns/;
    # this just lists them so the launcher can offer a "resume" picker. No CRUD — the
    # agent owns the files via the floor file tools.
    @app.get("/api/campaigns")
    def campaigns_list() -> list:
        from . import campaigns

        return campaigns.list_campaigns()

    # --- multi-file exercises (labs) ---------------------------------------
    # Every path goes through exercises.exercise_path, inside this account's own workspace.
    async def _ex(request: Request, what: str, rate: int, fn, *args):
        """Run one exercise action off the event loop, rate-limited per account, turning a refusal
        into its HTTP status."""
        from starlette.concurrency import run_in_threadpool

        from . import exercises, ratelimit

        if not ratelimit.allow(f"ex{what}:" + (_current_email() or client_ip(request)), rate=rate, per=60,
                               burst=max(10, rate // 4)):
            return JSONResponse({"error": "Too many requests in a short time. Wait a moment."}, status_code=429)
        try:
            result = await run_in_threadpool(fn, *args)
        except exercises.ExerciseError as exc:
            return JSONResponse({"error": str(exc), **exc.extra}, status_code=exc.status)
        return {"ok": True} if result is None else result

    @app.get("/api/ex/catalog")
    async def ex_catalog(request: Request):
        from . import exercises

        return await _ex(request, "read", 240, exercises.list_labs)

    @app.post("/api/ex/start")
    async def ex_start(request: Request):
        """Open an exercise; {"timed": true} starts a timed round from the untouched starter."""
        from . import exercises

        body = await request.json()
        return await _ex(request, "start", 30, exercises.start_lab, body.get("slug"), body.get("timed") is True)

    @app.get("/api/ex/tree")
    async def ex_tree(request: Request, slug: str):
        from . import exercises

        return await _ex(request, "read", 240,
                         lambda: {"manifest": exercises.for_learner(slug), "files": exercises.tree(slug)})

    @app.get("/api/ex/file")
    async def ex_file(request: Request, slug: str, path: str):
        from . import exercises

        return await _ex(request, "read", 240, exercises.read_file, slug, path)

    @app.get("/api/ex/starter")
    async def ex_starter(request: Request, slug: str, path: str):
        """The first version of a file, for "what did I change"."""
        from . import exercises

        return await _ex(request, "read", 240, lambda: {"text": exercises.starter_text(slug, path)})

    @app.get("/api/ex/search")
    async def ex_search(request: Request, slug: str, q: str = ""):
        from . import exercises

        return await _ex(request, "read", 240, exercises.search, slug, q)

    @app.put("/api/ex/file")
    async def ex_save(request: Request):
        from . import exercises

        body = await request.json()
        if_match = request.headers.get("if-match", "").strip('"') or None
        return await _ex(request, "save", 240, exercises.write_file, body.get("slug"), body.get("path"),
                         body.get("text"), if_match)

    @app.post("/api/ex/file/delete")
    async def ex_file_delete(request: Request):
        from . import exercises

        body = await request.json()
        return await _ex(request, "edit", 60, exercises.delete_file, body.get("slug"), body.get("path"))

    @app.post("/api/ex/file/rename")
    async def ex_file_rename(request: Request):
        from . import exercises

        body = await request.json()
        return await _ex(request, "edit", 60, exercises.rename_file, body.get("slug"), body.get("path"),
                         body.get("to"))

    @app.post("/api/ex/reset")
    async def ex_reset(request: Request):
        """Put one file ({"path"}) or the whole exercise back to how it started."""
        from . import exercises

        body = await request.json()
        return await _ex(request, "edit", 60, exercises.reset, body.get("slug"), body.get("path") or "")

    @app.post("/api/ex/delete")
    async def ex_delete(request: Request):
        from . import exercises

        body = await request.json()
        return await _ex(request, "edit", 60, exercises.delete_exercise, body.get("slug"))

    @app.post("/api/ex/stop")
    async def ex_stop(request: Request):
        from . import exercises

        body = await request.json()
        return await _ex(request, "edit", 60, exercises.stop_round, body.get("slug"))

    @app.post("/api/ex/hint")
    async def ex_hint(request: Request):
        from . import exercises

        body = await request.json()
        return await _ex(request, "edit", 60, exercises.next_hint, body.get("slug"))

    @app.post("/api/ex/run")
    async def ex_run(request: Request):
        """Run the open exercise's tests (or one of them), one of its files, or a typed command."""
        from . import exercises

        body = await request.json()
        return await _ex(request, "run", 40, exercises.run, body.get("slug"), body.get("target"),
                         body.get("path") or "", body.get("test") or "", body.get("command") or "")

    @app.post("/api/ex/submit")
    async def ex_submit(request: Request):
        """Run the visible and hidden tests on a clean copy. Hidden tests are named, never explained."""
        from . import exercises

        body = await request.json()
        r = await _ex(request, "run", 40, exercises.submit, body.get("slug"))
        if isinstance(r, JSONResponse):
            return r
        failed = [{"id": t["id"], "message": "" if t["id"].startswith("tests_hidden/") else t["message"]}
                  for t in r["failed"]]
        return {**{k: r[k] for k in ("passed", "total", "all_passed", "visible", "hidden", "timed", "problem")},
                "failed": failed}

    # --- online tests: the page is /test (test_page.py) ----------------------
    @app.get("/api/test")
    async def test_home(request: Request):
        """The kinds of test, past results, and the running test if there is one."""
        from . import online_test, test_langs, test_writer

        return await _ex(request, "read", 240, lambda: {
            "running": online_test.current(), "formats": online_test.formats(), "results": online_test.results(),
            "languages": [{"key": k, "name": test_langs.NAMES[k]} for k in test_langs.available()], "language": online_test.last_language(),
            "missing": [] if config.DEPLOYED else [f"{n}: install {test_langs.INSTALL[k]}" for k, n in test_langs.NAMES.items() if not test_langs.tools(k)],
            "write": {"ready": test_writer.ready(), "kinds": test_writer.KINDS, **test_writer.status()}})

    @app.get("/api/test/result/{test_id}")
    async def test_result(request: Request, test_id: int):
        from . import online_test

        return await _ex(request, "read", 240, online_test.result, test_id)

    @app.post("/api/test/start")
    async def test_start(request: Request):
        from . import online_test

        body = await request.json()
        return await _ex(request, "start", 30, online_test.start, body.get("format"), body.get("custom"), body.get("language"))

    @app.post("/api/test/save")
    async def test_save(request: Request):
        from . import online_test

        b = await request.json()
        return await _ex(request, "save", 240, online_test.save, b.get("id"), b.get("n"), b.get("answer"),
                         b.get("choice"), b.get("clear") is True)

    @app.post("/api/test/language")
    async def test_language(request: Request):
        """Answer a question in another language; returns the running test with its new drafts."""
        from . import online_test

        b = await request.json()
        return await _ex(request, "edit", 60, online_test.language, b.get("id"), b.get("n"), b.get("language"), b.get("answer"))

    @app.post("/api/test/write")
    async def test_write(request: Request):
        """Let the tutor's model write new questions for this learner, in the background."""
        from . import test_writer

        b = await request.json()
        return await _ex(request, "start", 30, test_writer.start, b.get("kind"), b.get("level"), b.get("count", 1))

    @app.get("/api/test/written")
    async def test_written(request: Request):
        from . import test_writer

        return await _ex(request, "read", 240, test_writer.status)

    @app.post("/api/test/drop")
    async def test_drop(request: Request):
        """A question written for this learner is wrong: never ask it again."""
        from . import test_writer

        b = await request.json()
        return await _ex(request, "edit", 60, test_writer.drop, b.get("slug"))

    @app.post("/api/test/note")
    async def test_note(request: Request):
        from . import online_test

        b = await request.json()
        return await _ex(request, "edit", 60, online_test.note, b.get("id"), b.get("what"))

    @app.post("/api/test/run")
    async def test_run(request: Request):
        from . import online_test

        b = await request.json()
        return await _ex(request, "run", 40, online_test.run, b.get("id"), b.get("n"), b.get("answer"), b.get("input"))

    @app.post("/api/test/submit")
    async def test_submit(request: Request):
        from . import online_test

        b = await request.json()
        return await _ex(request, "run", 40, online_test.submit, b.get("id"), b.get("n"), b.get("answer"))

    @app.post("/api/test/finish")
    async def test_finish(request: Request):
        from . import online_test, test_writer

        b = await request.json()

        def done():
            r = online_test.finish(b.get("id"), b.get("sure"))
            if r["format"] in online_test.FORMATS:
                test_writer.refill(online_test.FORMATS[r["format"]])
            return r
        return await _ex(request, "read", 240, done)

    # --- owner-only admin (approve/reject pending signups) -----------------
    # Every route is auth-required (the middleware) AND admin-gated (_require_admin → 404 for
    # non-admins, so the surface's existence isn't disclosed). Visible in the SPA only to the
    # owner (via the is_admin flag on /api/config).
    @app.get("/api/admin/pending")
    def admin_pending() -> dict:
        from . import auth

        _require_admin()
        return {"pending": auth.list_pending()}

    @app.post("/api/admin/approve")
    async def admin_approve(request: Request) -> dict:
        from starlette.concurrency import run_in_threadpool

        from . import auth, emails, mailer

        _require_admin()
        email = ((await request.json()).get("email") or "").strip()
        ok = auth.approve_user(email)
        if ok:
            # tell the user they're in — best-effort, never blocks the approval.
            where = f"at {config.PUBLIC_URL}" if config.PUBLIC_URL else "at the sign-in page"
            hello = "Your account is approved. Sign in and Ekalavya will ask what you want to learn, then plan it with you."
            # SMTP is synchronous and can stall on a slow server; run it off the event loop
            # so it never blocks the single worker.
            await run_in_threadpool(
                mailer.send_email,
                email,
                "Your Ekalavya account is approved",
                f"Good news — your Ekalavya account has been approved. "
                f"You can now sign in {where}.",
                emails.notice("welcome", "You're in", hello, "Sign in", config.PUBLIC_URL and f"{config.PUBLIC_URL}/login"),
            )
        return {"ok": ok}

    @app.post("/api/admin/reject")
    async def admin_reject(request: Request) -> dict:
        from . import auth

        _require_admin()
        email = ((await request.json()).get("email") or "").strip()
        return {"ok": auth.reject_user(email)}

    # --- auth (always on) --------------------------------------------------
    # The web app is always account-backed: login/logout routes + the session middleware
    # are always mounted. Locally (DEPLOYED off) the middleware auto-logs-in the resolved
    # local account so a solo user isn't forced through the form; deployed enforces the
    # full email+password flow (+ optional signup-approval).
    _mount_auth(app)

    return app


def _mount_auth(app) -> None:
    """Add the login/logout routes + the auth middleware."""
    from starlette.responses import HTMLResponse, RedirectResponse

    from . import auth, config
    from .db import init_db
    from .middleware import AuthMiddleware, clear_session, issue_session

    from fastapi import Request

    # Fail loudly now (at app construction) if the signing secret is missing — better than
    # a first-request 500.
    from .middleware import _secret

    _secret()

    def _auth_page(start: str, error: str, notice: str = "", token: str = "") -> str:
        # one themed template serves both tabs and the two password-reset steps; `start` picks which is active on load.
        # `open_on_form` lets the client reveal the auth card + jump to it straightaway when
        # the visitor arrives anywhere but /login (or bounces back with an error), skipping the hero scroll.
        # error/notice come from the query string (pre-auth) — HTML-escape before injecting.
        esc_error = html.escape(error)
        esc_notice = html.escape(notice)
        note = ("This is a small private server: the owner approves each request. To start now, run it on your own computer from GitHub."
                if config.SIGNUP_APPROVAL else "The one refused a teacher taught himself. Begin the same way.")
        return (_LOGIN.replace("{{start}}", start)
                .replace("{{site}}", html.escape(config.PUBLIC_URL.rstrip("/"))).replace("{{signup_note}}", note)
                .replace("{{open_on_form}}", "false" if start == "login" else "true")
                .replace("{{token}}", html.escape(token))
                .replace("{{error}}", esc_error and f'<div class="err">{esc_error}</div>' or "")
                .replace("{{notice}}", esc_notice and f'<div class="notice">{esc_notice}</div>' or ""))

    def _begin_session(uid: str):
        """Create the user's home/db on first entry and hand back a logged-in redirect."""
        config.set_current_home(config.user_home(uid))
        config.ensure_home()
        init_db()
        resp = RedirectResponse("/", status_code=303)
        issue_session(resp, uid)
        return resp

    @app.get("/login", response_class=HTMLResponse)
    def login_form(error: str = "", notice: str = "") -> str:
        return _auth_page("login", error, notice)

    @app.get("/signup", response_class=HTMLResponse)
    def signup_form(error: str = "", notice: str = "") -> str:
        return _auth_page("signup", error, notice)

    @app.post("/login")
    async def login_submit(request: Request):
        form = await request.form()
        email = (form.get("email") or "").strip()
        password = form.get("password") or ""
        ip = client_ip(request)  # real client behind a trusted proxy; else request.client.host
        if auth.is_locked(email, ip):
            return RedirectResponse("/login?error=Too+many+attempts.+Try+again+later.",
                                    status_code=303)
        uid = auth.verify_login(email, password)
        if uid is None:
            auth.record_failure(email, ip)
            return RedirectResponse("/login?error=Invalid+email+or+password.",
                                    status_code=303)
        auth.reset_failures(email, ip)
        # credentials are right, but an unapproved account can't enter yet
        user = auth.get_user(uid)
        if user and user.get("status") != "active":
            return RedirectResponse(
                "/login?notice=Your+account+is+awaiting+approval+by+the+owner.",
                status_code=303)
        return _begin_session(uid)

    @app.post("/signup")
    async def signup_submit(request: Request):
        from urllib.parse import quote

        from . import ratelimit

        # Rate-limit signups per IP (abuse / admin-inbox flooding / email enumeration).
        if not ratelimit.allow("signup:" + client_ip(request), rate=5, per=3600, burst=5):
            return RedirectResponse(
                "/signup?error=" + quote("Too many attempts — please try again later."),
                status_code=303)
        form = await request.form()
        email = (form.get("email") or "").strip()
        password = form.get("password") or ""
        # when the approval gate is on, new accounts land pending and must be approved
        # (`eklavya approve <email>`) before they can log in — no self-service access.
        pending = config.SIGNUP_APPROVAL
        try:
            uid = auth.create_user(email, password, status="pending" if pending else "active")
        except ValueError as exc:
            return RedirectResponse(f"/signup?error={quote(str(exc))}", status_code=303)
        if pending:
            # Best-effort: notify the owner that someone is awaiting approval. Never blocks signup.
            from starlette.concurrency import run_in_threadpool

            from . import emails, mailer

            if config.ADMIN_EMAIL:
                who = email.strip().lower()
                where = (f"{config.PUBLIC_URL}/admin" if config.PUBLIC_URL
                         else "the Admin page in the app")
                # SMTP is synchronous and can stall; run it off the event loop.
                await run_in_threadpool(
                    mailer.send_email,
                    config.ADMIN_EMAIL,
                    "New Ekalavya signup — awaiting your approval",
                    f"{who} just signed up and is awaiting your approval.\n\n"
                    f"Approve or reject them at {where}.",
                    emails.notice("welcome", "Someone wants to join", f"{who} just signed up and is waiting for your approval.",
                                  "Approve or reject", config.PUBLIC_URL and f"{config.PUBLIC_URL}/admin"),
                )
            return RedirectResponse(
                "/login?notice=" + quote("Your request has been sent to the owner — "
                                         "you'll get an email once it's approved."),
                status_code=303)
        return _begin_session(uid)

    @app.get("/forgot", response_class=HTMLResponse)
    def forgot_form(error: str = "", notice: str = "") -> str:
        return _auth_page("forgot", error, notice)

    @app.post("/forgot")
    async def forgot_submit(request: Request):
        from urllib.parse import quote

        from starlette.background import BackgroundTask

        from . import emails, mailer, ratelimit

        if not (mailer.email_enabled() and config.PUBLIC_URL):   # the link never uses the Host header: a visitor can set that
            return RedirectResponse("/forgot?error=" + quote("This server can't send email yet. Ask the person who runs it."),
                                    status_code=303)
        if not ratelimit.allow("forgot:" + client_ip(request), rate=5, per=3600, burst=5):
            return RedirectResponse("/forgot?error=" + quote("Too many attempts. Please try again in an hour."), status_code=303)
        email = ((await request.form()).get("email") or "").strip().lower()
        user, send = auth.get_user_by_email(email), None
        if user and user["status"] == "active" and ratelimit.allow("forgot-to:" + user["id"], rate=3, per=3600, burst=3):
            link = f"{config.PUBLIC_URL.rstrip('/')}/reset?token={auth.reset_token(user['id'])}"
            text = ("Use this link to choose a new password. It works once, for one hour. "
                    "If you did not ask for it, ignore this email: your password stays as it is.")
            send = BackgroundTask(mailer.send_email, user["email"], "Choose a new Ekalavya password", f"{text}\n\n{link}",
                                  emails.notice("welcome", "Choose a new password", text, "Choose a new password", link))
        # The same answer, equally fast, whether or not the account exists: the email goes out afterwards.
        return RedirectResponse("/forgot?notice=" + quote("If that email has an account, a link is on its way. It works for one hour. Check your spam folder too."),
                                status_code=303, background=send)

    @app.get("/reset", response_class=HTMLResponse)
    def reset_form(token: str = "", error: str = ""):
        from urllib.parse import quote

        if auth.uid_from_reset_token(token) is None:
            return RedirectResponse("/forgot?error=" + quote("That link has expired or was already used. Ask for a new one."), status_code=303)
        return _auth_page("reset", error, token=token)

    @app.post("/reset")
    async def reset_submit(request: Request):
        from urllib.parse import quote

        form = await request.form()
        token, password = form.get("token") or "", form.get("password") or ""
        uid = auth.uid_from_reset_token(token)
        if uid is None:
            return reset_form(token)
        try:
            auth.set_password(uid, password)
        except ValueError as exc:
            return RedirectResponse(f"/reset?token={quote(token)}&error={quote(str(exc))}", status_code=303)
        auth.reset_failures(auth.get_user(uid)["email"], client_ip(request))
        resp = RedirectResponse("/login?notice=" + quote("Your password is changed. Log in with the new one."), status_code=303)
        clear_session(resp)
        return resp

    @app.post("/logout")
    def logout():
        resp = RedirectResponse("/login", status_code=303)
        clear_session(resp)
        return resp

    # Middleware runs on EVERY request: resolve the session → set the per-user contextvar
    # → gate unauthenticated access.
    app.add_middleware(AuthMiddleware)


# --- the single-page front-end ---------------------------------------------

_INDEX = r"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover,interactive-widget=resizes-content"><title>Ekalavya</title>
<link rel="stylesheet" href="/static/fonts.css">
<link rel="stylesheet" href="/static/papers.css">
<link rel="stylesheet" href="/static/katex/katex.min.css">
<link rel="stylesheet" href="/static/hljs-github-dark.min.css">
<link rel="stylesheet" href="/static/driver.css">
<style>
/* ===== Option E · cinematic-forest practice arena (product mode) =====
   The full palette + fonts of the shared design system, inlined here (the SPA is a single
   served string). Same class/id hooks the JS drives — only the look changes. */
:root{
--indigo-night:#101528;--indigo-deep:#0b1122;--void:#0a0d1c;
--stone:#231d18;--stone-dark:#181310;--stone-warm:#3a2f26;
--parch:#e8dcc0;--parch-dim:#cfc0a0;--parch-mute:#bfa982;
--gold:#e7b64b;--gold-bright:#f7d98a;--gold-deep:#b8862f;--gold-ember:#8a5e1f;
--vermilion:#d63b2a;--vermilion-deep:#8f2318;--vermilion-glow:#ff5a3c;
--peacock:#2ea3a0;--peacock-bright:#57d3ce;--peacock-deep:#124d4c;
--forest:#2f6b3c;--forest-lit:#52a061;
--line-gold:rgba(231,182,75,.28);--line-soft:rgba(231,182,75,.14);--ink:#0a0c18;
--r-sm:8px;--r-md:12px;--r-lg:16px;--r-pill:999px;
--f-display:'Cinzel',serif;--f-title:'Marcellus',serif;--f-body:'Spectral',serif;
--f-serif:'Cormorant Garamond',serif;--f-deva:'Tiro Devanagari Hindi',serif;
--f-mono:'JetBrains Mono',ui-monospace,monospace;
/* aliases so the arena markup's colour intents map onto the semantic ramp */
--bg:var(--void);--panel:rgba(35,29,24,.5);--panel2:rgba(6,9,20,.5);--line:var(--line-soft);
--ink2:var(--parch);--dim:var(--parch-dim);--acc:var(--gold);--cyan:var(--peacock-bright);
--violet:var(--gold-bright);--amber:var(--gold-bright);--mono:var(--f-mono);
/* surface tokens — kept identical to dashboard.py `_CSS` (its :root). The iframe
   pages share that _CSS; _INDEX has its own :root, so without these the mode modal,
   leaderboard and admin cards render with no fill/border/shadow. */
--card-surface:linear-gradient(168deg,rgba(46,38,30,.72) 0%,rgba(28,26,42,.7) 34%,rgba(13,14,28,.82) 100%);
--card-edge:1px solid rgba(231,182,75,.22);
--card-lift:inset 0 1px 0 rgba(247,217,138,.16), inset 0 20px 42px -34px rgba(247,217,138,.14), 0 22px 46px -28px rgba(0,0,0,.7), 0 3px 12px -6px rgba(0,0,0,.5);
--panel-inner:linear-gradient(165deg,rgba(38,32,26,.42),rgba(10,13,26,.5));
--panel-inner-lift:inset 0 1px 0 rgba(231,182,75,.07), 0 4px 12px -8px rgba(0,0,0,.5);
--hero-aura:radial-gradient(120% 90% at 80% -10%, rgba(231,182,75,.11), transparent 62%);
/* motion tokens: --dur-1, --dur-2 and --ease are the ones in static/eklavya.css. --t-ui is what a control may
   animate; --mv scales every movement and is 0 under reduced motion, which leaves only the fades. */
--dur-1:120ms;--dur-2:240ms;--ease:cubic-bezier(.22,.7,.25,1);--ease-drawer:cubic-bezier(.32,.72,0,1);--mv:1;
--t-ui:color .15s ease,background-color .15s ease,border-color .15s ease,box-shadow .15s ease,opacity .15s ease,filter .15s ease,transform .16s var(--ease),scale .16s var(--ease)}
@media(prefers-reduced-motion:reduce){:root{--mv:0}}
body.calm-motion{--mv:0}
*{box-sizing:border-box}html,body{height:100%}
body{margin:0;font-family:var(--f-body);color:var(--parch);-webkit-font-smoothing:antialiased;
background-color:var(--indigo-night);
background-image:radial-gradient(1200px 700px at 78% 2%,rgba(46,163,160,.08),transparent 60%),radial-gradient(900px 600px at 12% 6%,rgba(231,182,75,.07),transparent 55%);
background-attachment:fixed;display:flex;flex-direction:column;height:100vh;overflow:hidden}
/* cinematic app-bar — warm indigo with a hairline-gold underline + faint top glow,
   so the chrome reads as the same crafted world as /welcome (not a flat toolbar). */
header{display:flex;align-items:center;gap:12px;padding:13px 22px;position:relative;
background:linear-gradient(120deg,rgba(35,29,24,.66),rgba(12,10,20,.78));
box-shadow:inset 0 1px 0 rgba(231,182,75,.08),0 10px 30px -22px #000}
header::after{content:"";position:absolute;left:0;right:0;bottom:0;height:1px;
background:linear-gradient(90deg,transparent,var(--line-gold) 22%,var(--line-gold) 78%,transparent)}
.brand{display:flex;flex-direction:column;gap:2px}
.logo{font-family:var(--f-display);font-weight:800;font-size:20px;letter-spacing:.12em;display:flex;align-items:center;gap:9px}
.logo .bowmark{filter:drop-shadow(0 2px 8px rgba(231,182,75,.4))}
.logo .g{color:transparent;background:linear-gradient(180deg,#fff6df,var(--gold-bright) 45%,var(--gold) 75%,var(--gold-deep));-webkit-background-clip:text;background-clip:text}
/* Solid-colour fallback for every gradient-clipped heading on browsers that lack
   background-clip:text — otherwise the text would render transparent/invisible. Modern
   browsers support the clip, so this block never applies and the gradient look is unchanged. */
@supports not ((-webkit-background-clip:text) or (background-clip:text)){
  .logo .g,.treehead .g,.cerbox .clvl,.loop .step .n{color:var(--gold-bright);background:none}
  .dbig{color:var(--vermilion-glow);background:none}
}
.creed{font-family:var(--f-serif);font-style:italic;color:var(--gold-bright);font-size:12.5px;white-space:nowrap;opacity:.85}
.tab{font-family:var(--f-mono);letter-spacing:.1em;text-transform:uppercase;font-size:12px;color:var(--parch-dim);
background:none;border:1px solid transparent;padding:7px 13px;border-radius:4px;cursor:pointer;transition:var(--t-ui)}
.tab:hover{color:var(--gold-bright)}
.tab.on{color:var(--gold-bright);border-color:var(--line-gold);background:rgba(231,182,75,.08)}
/* the editor toggle must read as a button even while the editor is closed */
#edtoggle{color:var(--gold-bright);border-color:var(--line-gold)}
@media(hover:hover) and (pointer:fine){#edtoggle:hover{background:rgba(231,182,75,.1)}}
#edtoggle.on{background:rgba(231,182,75,.16)}
.spacer{flex:1}
/* header overflow menu — desktop-neutral: the tray is display:contents (no box, no layout
   change) and the ⋯ button is hidden. Both only come alive inside the phone media query. */
.hdr-tray{display:contents}
/* these act on the chat, so they show only where the chat is */
body:not([data-view="practice"]) #wrapbtn,body:not([data-view="practice"]) #edtoggle{display:none}
.hdr-more{display:none}
.hdr-mode{display:none}   /* phones only: the mode picker inside the ⋯ menu */
.mmore{display:none}       /* phones only: the bottom nav's More sheet */
.ed-back{display:none}
.scrolllatest{display:none}   /* the scroll-to-latest FAB is a phones-only affordance */
/* provider chip — compact pill, not raw wrapped debug text */
.who{font-family:var(--f-mono);font-size:12px;letter-spacing:.06em;color:var(--parch-dim);text-transform:uppercase;
 background:rgba(6,9,20,.5);border:1px solid var(--line-gold);border-radius:999px;padding:5px 11px;
 white-space:nowrap;flex:none;cursor:default}
.who:empty{display:none}
button.who{cursor:pointer} button.who:hover{color:var(--gold-bright)}
/* in-chat model picker: a chip by the message box + a small popover above it */
.modelpick{flex:none;align-self:center;display:flex;align-items:center;gap:4px;max-width:9.5em;font-family:var(--f-mono);
 font-size:12px;color:var(--parch-dim);background:rgba(6,9,20,.5);border:1px solid var(--line-soft);border-radius:999px;
 padding:5px 9px;cursor:pointer;white-space:nowrap}
.modelpick span:first-child{overflow:hidden;text-overflow:ellipsis}
.modelpick:hover{color:var(--gold-bright);border-color:var(--line-gold)}
.mpop{position:absolute;left:12px;bottom:72px;z-index:30;width:min(320px,calc(100% - 24px));background:#0d1124;
 border:1px solid var(--line-gold);border-radius:10px;padding:12px;box-shadow:0 12px 30px -10px rgba(0,0,0,.7);
 display:flex;flex-direction:column;gap:10px;font-size:13px;color:var(--parch)}
.mpop[hidden]{display:none}
.mpop .mp-h{font-family:var(--f-mono);font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--gold-bright)}
.mpop label{display:flex;flex-direction:column;gap:4px;font-size:12px;color:var(--parch-dim)}
.mpop label[hidden]{display:none}
.mpop select{font:inherit;font-size:13px;color:var(--parch);background:#0a0d1c;border:1px solid var(--line-soft);border-radius:6px;padding:7px 8px}
.mpop .mp-note{font-size:12px;color:var(--parch-mute);line-height:1.45}
main{flex:1;min-height:0;display:grid;grid-template-columns:auto 1fr}
@media (min-width:901px){
 main{grid-template-rows:minmax(0,1fr)}   /* the window's height, however tall the sidebar is; the sidebar scrolls */
 #prail{overflow-y:auto;scrollbar-width:none}
 #prail::-webkit-scrollbar{display:none}
 #prail>*{flex-shrink:0}
}
@media (min-width:901px) and (max-height:960px){   /* with Admin and Leaderboard shown too, the menu still fits */
 #prail{padding-top:14px !important;padding-bottom:10px !important;gap:1px !important}
 #prail .rail-item{padding-top:5px !important;padding-bottom:5px !important}
}
@media (min-width:901px) and (max-height:880px){   /* a laptop: the whole menu fits without scrolling */
 #prail{padding-top:12px !important;padding-bottom:8px !important;gap:1px !important}
 #prail .rail-sub{display:none !important}
 #prail .rail-item{padding-top:4px !important;padding-bottom:4px !important}
 #prail .rail-group{margin:6px 12px 3px !important}
 #prail .rail-new{margin-bottom:6px !important}
}
/* ashram left rail — the SINGLE desktop nav (top tabs removed). Warm indigo panel with a
   hairline-gold right edge + faint atmospheric glow, grouped Practice / Progress. */
#prail{width:190px;padding:20px 14px 16px;display:flex;flex-direction:column;gap:3px;position:relative;
 background:linear-gradient(175deg,rgba(35,29,24,.34),rgba(8,11,26,.5));
 box-shadow:inset -1px 0 0 var(--line-soft),inset 0 20px 60px -50px rgba(231,182,75,.5)}
#prail::after{content:"";position:absolute;top:0;bottom:0;right:0;width:1px;
 background:linear-gradient(180deg,transparent,var(--line-gold) 30%,var(--line-gold) 70%,transparent)}
#prail .rail-group{font-family:var(--f-mono);font-size:12px;letter-spacing:.14em;text-transform:uppercase;
 color:var(--gold);opacity:.8;margin:12px 12px 6px;display:flex;align-items:center;gap:8px}
#prail .rail-group:first-child{margin-top:2px}
#prail .rail-group::after{content:"";flex:1;height:1px;background:linear-gradient(90deg,var(--line-soft),transparent)}
#prail .rail-item{display:flex;align-items:center;gap:11px;font-family:var(--f-title);font-size:14.5px;color:var(--parch-dim);
 padding:7px 12px;border-radius:7px;cursor:pointer;border:1px solid transparent;transition:var(--t-ui);position:relative}
@media(hover:hover) and (pointer:fine){#prail .rail-item:hover{color:var(--gold-bright);background:rgba(231,182,75,.05)}}
#prail .rail-item.on{color:var(--gold-bright);background:linear-gradient(90deg,rgba(231,182,75,.14),rgba(231,182,75,.02));border-color:var(--line-gold)}
#prail .rail-item.on::before{content:"";position:absolute;left:0;top:8px;bottom:8px;width:2px;border-radius:2px;
 background:linear-gradient(180deg,var(--gold-bright),var(--gold-deep));box-shadow:0 0 8px rgba(231,182,75,.5)}
#prail .rail-item svg{flex:none}
#prail a.rail-item{text-decoration:none}
#prail .rail-item[hidden]{display:none}   /* Admin/Leaderboard stay hidden unless unlocked */
#prail .rl{display:flex;flex-direction:column;line-height:1.15;min-width:0}
#prail .rail-sub{font:12.5px/1.25 var(--f-body);color:var(--parch-mute);margin-top:1px;white-space:nowrap}
.helpbtn{flex:none;position:relative;width:32px;height:32px;border-radius:50%;border:1px solid var(--line-gold);background:rgba(231,182,75,.06);
 color:var(--gold-bright);font:600 14px/1 var(--f-title);cursor:pointer;padding:0;margin-right:6px}
@media(hover:hover) and (pointer:fine){.helpbtn:hover{background:rgba(231,182,75,.16)}}
.showme{display:inline-flex;align-items:center;gap:4px;margin:2px;padding:3px 10px;border-radius:999px;border:1px solid var(--line-gold);
 background:rgba(231,182,75,.08);color:var(--gold-bright);font:500 12.5px/1.4 var(--f-mono);cursor:pointer}
@media(hover:hover) and (pointer:fine){.showme:hover{background:rgba(231,182,75,.18)}}
/* the tutor's reply bubble is parchment: ink text there, gold only as the edge */
.msg.ai .showme{color:#4a3208;background:rgba(231,182,75,.24);border-color:rgba(140,98,30,.5)}
@media(hover:hover) and (pointer:fine){.msg.ai .showme:hover{background:rgba(231,182,75,.4)}}
.helpbtn.pulse,#edtoggle.pulse{animation:ekpulse 1.8s ease-in-out infinite}
@keyframes ekpulse{0%,100%{box-shadow:0 0 0 0 rgba(231,182,75,.55)}50%{box-shadow:0 0 0 7px rgba(231,182,75,0)}}
@media (prefers-reduced-motion:reduce){.helpbtn.pulse,#edtoggle.pulse{animation:none;box-shadow:0 0 0 2px rgba(231,182,75,.5)}}
.forestready{align-self:stretch;margin:6px 0;padding:16px 18px;border-radius:12px;border:1px solid var(--line-gold);
 background:linear-gradient(160deg,rgba(42,160,157,.12),rgba(231,182,75,.06))}
.forestready .fr-t{font:600 17px/1.3 var(--f-title);color:var(--gold-bright)}
.forestready .fr-d{margin:6px 0 12px;color:var(--parch);font-size:14.5px;line-height:1.55}
.forestready button{min-height:44px;padding:10px 16px;border-radius:9px;border:1px solid var(--gold);cursor:pointer;
 background:linear-gradient(180deg,var(--gold-bright),var(--gold));color:#2a1c07;font:600 14.5px var(--f-title)}
.guide-ov{position:fixed;inset:0;z-index:9000;display:none;align-items:center;justify-content:center;padding:16px;background:rgba(4,6,14,.72)}
.guide-ov.on{display:flex}
.guide-card{position:relative;width:min(640px,100%);max-height:min(86dvh,900px);overflow:auto;padding:22px 24px 26px;border-radius:14px;
 background:#101528;border:1px solid var(--line-gold);box-shadow:0 30px 80px -20px rgba(0,0,0,.9);color:var(--parch)}
.guide-card h2{margin:0 0 6px;font:600 22px/1.25 var(--f-title);color:var(--gold-bright)}
.guide-card h3{margin:20px 0 6px;font:12px/1.4 var(--f-mono);letter-spacing:.2em;text-transform:uppercase;color:var(--gold)}
.guide-card .gd-lead{margin:0 0 12px;color:var(--parch-dim);line-height:1.55}
.guide-card .gd-row{display:grid;grid-template-columns:minmax(120px,34%) 1fr;gap:12px;padding:7px 0;border-top:1px solid var(--line-soft);font-size:14px;line-height:1.5}
.guide-card .gd-row b{color:var(--parch);font-weight:600}
.guide-card .gd-row span{color:var(--parch-dim)}
.guide-card .gd-x{position:absolute;top:10px;right:12px;width:36px;height:36px;border:0;background:none;color:var(--parch-dim);font-size:24px;cursor:pointer}
#storyov{position:fixed;inset:0;z-index:10000;background:#0a0d1c}
#storyov iframe{border:0;width:100%;height:100%;display:block}
.guide-card .gd-tour{min-height:40px;padding:8px 14px;border-radius:8px;border:1px solid var(--line-gold);background:rgba(231,182,75,.08);
 color:var(--gold-bright);font:600 14px var(--f-title);cursor:pointer}
@media (max-width:560px){.guide-card .gd-row{grid-template-columns:1fr;gap:2px}}
.driver-popover.ek-tour{background:#101528;color:var(--parch);border:1px solid var(--line-gold);border-radius:12px;max-width:320px}
.driver-popover.ek-tour .driver-popover-title{font:600 17px/1.3 var(--f-title);color:var(--gold-bright)}
.driver-popover.ek-tour .driver-popover-description{font-family:var(--f-body);font-size:14.5px;line-height:1.55;color:var(--parch)}
.driver-popover.ek-tour .driver-popover-progress-text{color:var(--parch-dim)}
.driver-popover.ek-tour .driver-popover-footer button{background:rgba(231,182,75,.1);color:var(--gold-bright);border:1px solid var(--line-gold);
 text-shadow:none;font:600 13px var(--f-title);padding:6px 12px;border-radius:7px}
.driver-popover.ek-tour .driver-popover-close-btn{color:var(--parch-dim)}
.driver-popover.ek-tour .driver-popover-arrow-side-left.driver-popover-arrow{border-left-color:#101528}
.driver-popover.ek-tour .driver-popover-arrow-side-right.driver-popover-arrow{border-right-color:#101528}
.driver-popover.ek-tour .driver-popover-arrow-side-top.driver-popover-arrow{border-top-color:#101528}
.driver-popover.ek-tour .driver-popover-arrow-side-bottom.driver-popover-arrow{border-bottom-color:#101528}
#prail .rail-mini-hud{margin-top:auto;padding:14px 10px 4px;position:relative;display:flex;align-items:center;gap:9px;cursor:pointer;border-radius:9px;transition:background .15s}
@media(hover:hover) and (pointer:fine){#prail .rail-mini-hud:hover{background:rgba(231,182,75,.06)}}
#prail .rail-mini-hud::before{content:"";position:absolute;left:12px;right:12px;top:0;height:1px;
 background:linear-gradient(90deg,transparent,var(--line-gold),transparent)}
#prail .rmh-meta{flex:1;min-width:0}
#prail .rmh-name{font-family:var(--f-title);font-size:14px;color:var(--parch);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#prail .rmh-title{font:12.5px/1.3 var(--f-body);color:var(--gold);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:2px}
#prail .rmh-caret{color:var(--parch-dim);font-size:9px;flex:none}
/* top-left "new session" — the AI-app convention (Claude/ChatGPT new-chat), pinned to the
   head of the rail so starting fresh is always one click top-left, not buried in the drawer. */
#prail .rail-new{display:flex;align-items:center;justify-content:center;gap:8px;width:100%;margin:2px 0 12px;
 padding:11px 12px;border-radius:9px;cursor:pointer;font-family:var(--f-title);font-size:14px;letter-spacing:.02em;
 color:#1c1407;background:linear-gradient(135deg,var(--gold-bright),var(--gold-deep));
 border:1px solid var(--gold-bright);box-shadow:0 6px 18px -8px rgba(231,182,75,.7),inset 0 1px 0 rgba(255,255,255,.3);
 transition:var(--t-ui)}
@media(hover:hover) and (pointer:fine){#prail .rail-new:hover{filter:brightness(1.07);transform:translateY(calc(-1px*var(--mv)));box-shadow:0 10px 24px -8px rgba(231,182,75,.85),inset 0 1px 0 rgba(255,255,255,.35)}}
#prail .rail-new svg{flex:none}
.acctmenu{position:absolute;left:12px;right:12px;bottom:72px;z-index:80;padding:13px 13px 12px;border-radius:11px;
 background:linear-gradient(160deg,rgba(30,24,18,.98),rgba(16,12,7,.98));border:1px solid var(--line-gold);box-shadow:0 18px 44px -12px rgba(0,0,0,.78)}
.acctmenu[hidden]{display:none}
.acctmenu .am-hd{font-family:var(--f-mono);font-size:12px;letter-spacing:.22em;text-transform:uppercase;color:var(--parch-dim);margin-bottom:5px}
.acctmenu .am-email{font-family:var(--f-body);font-size:12.5px;color:var(--parch);word-break:break-all;line-height:1.35;margin-bottom:11px}
.acctmenu .am-logout{width:100%;background:rgba(214,59,42,.13);color:var(--vermilion-glow);border:1px solid rgba(214,59,42,.5);border-radius:7px;padding:9px;font-family:var(--f-title);font-size:13px;letter-spacing:.02em;cursor:pointer;transition:background .15s}
@media(hover:hover) and (pointer:fine){.acctmenu .am-logout:hover{background:rgba(214,59,42,.24)}}
#content{min-height:0;min-width:0;position:relative}
#practice{display:grid;grid-template-columns:var(--chat-share,1fr) 1fr;height:100%}
/* labs need room for the file list, the code and the results: about two thirds, with its own remembered size */
#practice.labwide{grid-template-columns:var(--lab-chat-share,34%) 1fr}
/* reading one artifact from the Library: the Canvas takes the whole page */
body.art-reader #practice,body.art-reader #practice.labwide{grid-template-columns:1fr}
body.art-reader #practice.nocode > .col:not(.chat){display:flex}
body.art-reader #practice .col.chat,body.art-reader .edtoolbar,body.art-reader #canvastabs{display:none}
.readerbar{display:flex;align-items:center;gap:10px;padding:10px 14px;border-bottom:1px solid var(--line-soft);background:rgba(6,9,20,.6);flex-wrap:wrap}
.readerbar .rb-title{flex:1;min-width:0;font-family:var(--f-title);font-size:15px;color:var(--parch);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.readerbar button{font-family:var(--f-mono);font-size:12px;letter-spacing:.06em;color:var(--parch-dim);background:none;border:1px solid var(--line-gold);border-radius:6px;padding:8px 11px;cursor:pointer;min-height:36px}
.readerbar button:hover{color:var(--gold-bright);border-color:var(--gold)}
@media(max-width:900px){#practice,#practice.labwide{grid-template-columns:1fr;grid-template-rows:1fr 1fr}}
#practice.nocode,#practice.nocode.labwide{grid-template-columns:1fr;grid-template-rows:1fr}       /* editor hidden → chat full width */
#practice.nocode > .col:not(.chat){display:none}
#practice.nocode > .col.chat{border-right:none}
.col{display:flex;flex-direction:column;min-height:0;min-width:0}
.col.chat{border-right:1px solid var(--line-soft)}
/* drag the divider to resize chat vs editor (desktop; phones stack them) */
.col.chat{position:relative}
.splitter{position:absolute;top:0;bottom:0;right:-5px;width:10px;cursor:col-resize;z-index:5;touch-action:none}
.splitter::after{content:"";position:absolute;top:50%;left:3px;width:4px;height:44px;margin-top:-22px;border-radius:3px;
 background:var(--line-gold);opacity:.35;transition:opacity .15s}
.splitter:hover::after,.splitter.drag::after{opacity:1;background:var(--gold)}
#practice.nocode .splitter,body.art-reader .splitter{display:none}
@media(max-width:900px){.splitter{display:none}}
.log{flex:1;overflow-y:auto;padding:18px 20px;display:flex;flex-direction:column;gap:14px}
/* empty/loading state for the chat column — never a blank void before the first drill */
.arena-welcome{margin:auto;flex-shrink:0;max-width:380px;text-align:center;padding:32px 20px;animation:fadein .24s ease}
.arena-welcome .aw-mark{opacity:.9;filter:drop-shadow(0 0 14px rgba(231,182,75,.25))}
.arena-welcome .aw-deva{font-family:var(--f-deva);font-size:26px;color:var(--gold);letter-spacing:.08em;margin:10px 0 2px}
.arena-welcome .aw-title{font-family:var(--f-display);font-weight:700;font-size:18px;color:var(--parch);letter-spacing:.03em}
.arena-welcome .aw-sub{font-family:var(--f-body);font-size:13.5px;color:var(--parch-mute);margin-top:8px;line-height:1.5}
.arena-welcome .aw-begin{margin-top:16px;font:600 13px var(--f-body);color:var(--gold);background:transparent;border:1px solid var(--gold);border-radius:999px;padding:7px 18px;cursor:pointer;text-wrap:balance}
.arena-welcome .aw-actions{display:flex;gap:10px;justify-content:center;flex-wrap:wrap}
.arena-welcome .aw-pick{border-color:var(--line-gold);color:var(--parch-dim)}
/* under the onboarding threshold card the welcome is just the buttons: the card already greets */
.onb-threshold ~ .arena-welcome{padding-top:8px}
.onb-threshold ~ .arena-welcome .aw-mark,.onb-threshold ~ .arena-welcome .aw-deva,.onb-threshold ~ .arena-welcome .aw-title{display:none}
/* before onboarding there is no "weakest spot" to pick yet: greyed out, with the reason in the label */
.arena-welcome .aw-pick:disabled,#chooser-ov .ekch-pick:disabled{opacity:.42;cursor:not-allowed;background:transparent}
.arena-welcome .aw-begin:hover,.arena-welcome .aw-begin:focus-visible{background:rgba(231,182,75,.14)}
/* onboarding threshold (template C) — a framed "Cross the threshold / प्रवेश" intro */
.onb-threshold{position:relative;flex-shrink:0;text-align:center;margin:6px 0 4px;padding:30px 26px 26px;border:1px solid var(--line-gold);border-radius:8px;
 background:linear-gradient(160deg,rgba(35,29,24,.55),rgba(10,14,26,.65));box-shadow:var(--sh-deep);overflow:hidden;animation:fadein .24s ease}
.onb-threshold::before,.onb-threshold::after{content:"";position:absolute;width:16px;height:16px;border:1.5px solid var(--gold);opacity:.6}
.onb-threshold::before{top:9px;left:9px;border-right:0;border-bottom:0}
.onb-threshold::after{bottom:9px;right:9px;border-left:0;border-top:0}
.onb-threshold .onb-eye{font-family:var(--f-mono);font-size:12px;letter-spacing:.22em;text-transform:uppercase;color:var(--peacock-bright);margin-bottom:12px}
.onb-threshold .onb-h{font-family:var(--f-display);font-weight:800;font-size:clamp(24px,4vw,34px);color:var(--parch);line-height:1.08}
.onb-threshold .onb-h .em{color:var(--gold-bright)}
.onb-threshold .onb-deva{font-family:var(--f-deva);font-size:20px;color:var(--gold-bright);margin-top:8px}
.onb-threshold .onb-sub{font-family:var(--f-body);font-size:14.5px;color:var(--parch-dim);max-width:52ch;margin:14px auto 0;line-height:1.55}
.onb-steps{display:flex;gap:8px;justify-content:center;margin:16px auto 0}
.onb-steps i{width:34px;height:4px;border-radius:2px;background:var(--line-soft)}
.onb-steps i.on{background:linear-gradient(90deg,var(--gold-deep),var(--gold-bright))}
.msg{max-width:92%;padding:14px 17px;line-height:1.55;font-size:15px;overflow-wrap:anywhere;font-family:var(--f-body)}
/* the guru speaks on aged Pithora paper (light bubble → dark text) */
.msg.ai{align-self:flex-start;background:linear-gradient(180deg,#ead9b6,#dfcaa0);border:1px solid #c6ac7d;
 border-radius:4px 12px 12px 12px;color:#2a2010;box-shadow:var(--sh-deep);position:relative}
.msg.ai::after{content:"";position:absolute;inset:0;pointer-events:none;opacity:.5;border-radius:inherit;
 background-image:radial-gradient(rgba(87,67,38,.16) 1px,transparent 1.3px);background-size:14px 14px}
.msg.ai>*{position:relative;z-index:1}
.msg.you{align-self:flex-end;background:linear-gradient(160deg,rgba(18,77,76,.4),rgba(8,20,20,.6));
 border:1px solid rgba(46,163,160,.35);border-radius:12px 4px 12px 12px;color:var(--parch)}
.msg.ai .who{font-family:var(--f-mono);letter-spacing:.16em;font-size:12px;color:#5f3d10;font-weight:600;text-transform:uppercase;margin-bottom:5px}
.msg.you .who{font-family:var(--f-mono);letter-spacing:.16em;font-size:12px;color:var(--peacock-bright);text-transform:uppercase;margin-bottom:5px}
.msg pre{background:rgba(20,15,8,.9) !important;border:1px solid rgba(231,182,75,.2);border-radius:8px;padding:12px;overflow-x:auto}
.msg.you pre{background:rgba(6,9,20,.7) !important;border-color:var(--line-soft)}
.msg code{font-family:var(--f-mono);font-size:13px}
.msg.ai pre code{color:var(--peacock-bright)}
.msg p{margin:6px 0}.msg h1,.msg h2,.msg h3{font-family:var(--f-display);margin:10px 0 4px;color:inherit;font-weight:700}
.msg.ai a{color:#7a4e10}
.msg.you a{color:var(--peacock-bright)}
.msg blockquote{border-left:3px solid var(--gold);margin:8px 0;padding:2px 12px;color:#6b4710;font-style:italic}
.msg.you blockquote{border-left-color:var(--peacock);color:var(--parch-dim)}
/* markdown tables (the guru's results tables): ruled, and scroll sideways rather than overflow */
.msg table,.art-md table{border-collapse:collapse;margin:10px 0;display:block;max-width:100%;overflow-x:auto}
.msg th,.msg td{border:1px solid rgba(120,90,40,.35);padding:5px 10px;text-align:left}
.msg.ai th{background:rgba(120,90,40,.12);font-weight:600}
.msg.you th,.msg.you td{border-color:var(--line-soft)}
.art-md th,.art-md td{border:1px solid var(--line-soft);padding:6px 12px;text-align:left;font-family:var(--f-body);font-size:14px;color:var(--parch-dim)}
.art-md th{color:var(--parch);background:rgba(231,182,75,.06)}
.mermaid{background:rgba(6,9,16,.85);border:1px solid var(--line-soft);border-radius:8px;padding:10px;text-align:center}
.mermaid svg{max-width:100% !important;height:auto}
#tree .mermaid{background:transparent;border:0}#tree .mermaid svg{max-width:100% !important;height:auto}
/* degraded-markdown fallback (a markdown lib failed to load): show readable escaped text */
.md-fallback{white-space:pre-wrap;word-break:break-word;font-family:var(--f-body);margin:0}
.resumebar{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:9px 12px 0}
.resumebar.hidden{display:none}
.resumehint{font-family:var(--f-body);font-size:12px;color:var(--parch-mute);opacity:.85}
.resumehint.ok{color:var(--peacock-bright);opacity:1}
.resumehint.bad{color:#e08a7a;opacity:1}
.inbar{display:flex;gap:8px;padding:12px;border-top:1px solid var(--line-soft);background:rgba(6,9,20,.5)}
.inbar textarea{flex:1;background:rgba(6,9,20,.6);border:1px solid var(--line-gold);border-radius:6px;color:var(--parch);
padding:11px 14px;font-family:var(--f-body);font-size:14px;resize:none;max-height:150px;line-height:1.45;overflow-y:auto;outline:none;transition:var(--t-ui)}
@media (min-width:901px) and (max-width:1700px){#practice:not(.nocode) .rw-t{display:none} #practice:not(.nocode) .rewind{font-size:17px;padding-left:11px;padding-right:11px}}
.inbar textarea:focus{border-color:var(--gold);box-shadow:0 0 0 3px rgba(231,182,75,.14)}
::placeholder{color:var(--parch-mute);opacity:1}
.inbar textarea::placeholder{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
button.attach{flex:none;align-self:stretch;min-width:44px;display:flex;align-items:center;justify-content:center;
 background:rgba(6,9,20,.6);border:1px solid var(--line-gold);border-radius:6px;color:var(--parch-dim);cursor:pointer}
button.attach:hover{color:var(--gold-bright);border-color:var(--gold)}
.attachrow{display:flex;flex-wrap:wrap;gap:6px;padding:8px 12px 0;background:rgba(6,9,20,.5)}
.attachrow .chip{font-family:var(--f-mono);font-size:12px;color:var(--parch);border:1px solid var(--line-gold);border-radius:12px;padding:4px 6px 4px 10px;display:flex;align-items:center;gap:6px}
.attachrow .chip.bad{color:var(--vermilion-glow);border-color:var(--vermilion-glow)}
.attachrow .chip button{background:none;border:none;color:var(--parch-mute);cursor:pointer;font-size:13px;min-width:24px;min-height:24px}
button.send{font-family:var(--f-title);letter-spacing:.04em;font-size:15px;
background:linear-gradient(180deg,var(--gold-bright),var(--gold) 55%,var(--gold-deep));
color:#2a1c07;border:none;border-radius:4px;padding:0 20px;font-weight:600;cursor:pointer;
box-shadow:0 6px 20px -6px rgba(231,182,75,.55),inset 0 1px 0 rgba(255,255,255,.4);transition:var(--t-ui)}
@media(hover:hover) and (pointer:fine){button.send:hover{filter:brightness(1.07)}}
button.send.stop{background:rgba(6,9,20,.75);color:var(--gold-bright);border:1px solid var(--gold-deep);box-shadow:none}
/* conversation controls (#36): rewind button + per-message edit + Esc-cancel note */
button.rewind{font-family:var(--f-mono);letter-spacing:.08em;text-transform:uppercase;font-size:12px;
 background:rgba(6,9,20,.5);color:var(--parch-dim);border:1px solid var(--line-gold);border-radius:4px;
 padding:0 12px;cursor:pointer;transition:var(--t-ui);white-space:nowrap}
@media(hover:hover) and (pointer:fine){button.rewind:hover{color:var(--gold-bright);border-color:var(--gold-deep);background:rgba(231,182,75,.08)}}
button.rewind:disabled{opacity:.4;cursor:default}
.msg.you{position:relative}
.msg.you .editbtn{position:absolute;top:-9px;right:8px;font-family:var(--f-mono);font-size:12px;letter-spacing:.08em;
 text-transform:uppercase;color:var(--peacock-bright);background:rgba(6,9,20,.9);border:1px solid rgba(46,163,160,.4);
 border-radius:4px;padding:2px 8px;cursor:pointer;opacity:0;transition:var(--t-ui)}
.msg.you:hover .editbtn,.msg.you .editbtn:focus-visible{opacity:1}
.msg.you .editbtn:hover{color:var(--peacock-bright);border-color:var(--peacock)}
.msg.you.editing{outline:1px dashed var(--gold-deep);outline-offset:3px;width:88%}
.edaside{display:flex;align-items:center;flex-wrap:wrap;gap:4px 14px;padding:6px 14px;border-bottom:1px solid var(--line-soft);background:rgba(231,182,75,.07);color:var(--parch-dim);font-size:14px}
.edaside[hidden],.col[data-ed^="lab"] .edaside{display:none}
.edaside span{flex:1 1 auto}
.edaside button{min-height:32px;background:none;border:0;color:var(--gold-bright);font:14px var(--f-body);text-decoration:underline;text-underline-offset:3px;cursor:pointer}
.msg.you .editarea{width:100%;min-height:60px;background:rgba(6,9,20,.7);border:1px solid var(--line-gold);border-radius:6px;
 color:var(--parch);padding:9px 11px;font-family:var(--f-body);font-size:14px;resize:vertical;outline:none}
.msg.you .editbtns{display:flex;gap:8px;margin-top:8px}
.msg.you .editbtns button{font-family:var(--f-mono);font-size:12px;letter-spacing:.06em;text-transform:uppercase;
 border-radius:4px;padding:5px 12px;cursor:pointer;border:1px solid var(--line-gold);background:rgba(6,9,20,.5);color:var(--parch-dim)}
.msg.you .editbtns button.save{color:var(--gold-bright);border-color:var(--gold-deep);background:rgba(231,182,75,.1)}
.ek-saved{font-family:var(--f-mono);font-size:12px;letter-spacing:.03em;color:#5f3d10;margin:8px 2px 12px}
.ek-saved button{background:none;border:0;padding:0;font:inherit;font-weight:600;color:#7a4e10;cursor:pointer;text-decoration:underline;text-underline-offset:3px}
.ek-saved button:hover{color:#4a2f0c}
.cancelnote{font-family:var(--f-mono);font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--parch-mute);margin-top:8px;opacity:.75}
.edtoolbar{display:flex;gap:8px;align-items:center;padding:9px 14px;border-bottom:1px solid var(--line-soft);background:rgba(6,9,20,.5)}
.edtoolbar select{background:rgba(6,9,20,.7);color:var(--parch);border:1px solid var(--line-gold);border-radius:5px;padding:6px 9px;font-family:var(--f-mono);font-size:12px}
.edtoolbar .grow{flex:1}
@media (min-width:901px){ .edtoolbar{flex-wrap:wrap} .edtoolbar button,.edtoolbar .seg span{white-space:nowrap} }
@media (min-width:901px) and (max-width:1250px){ header .hud .prog,header .hud .rank{display:none} header button{white-space:nowrap} }   /* the ring still shows the level */
@media (min-width:901px) and (max-width:1560px){ .edtoolbar{gap:6px;padding-left:10px;padding-right:10px} .edtoolbar .grow{min-width:0;margin:0 -6px} .edtoolbar button{padding-left:10px !important;padding-right:10px !important} .edtoolbar .seg span{padding-left:8px;padding-right:8px} }   /* a narrow pane gets a second row, never a cut-off Submit */
/* ===== visual game-mode chooser ===== */
.modelaunch{background:linear-gradient(180deg,rgba(231,182,75,.14),rgba(20,15,10,.5));color:var(--gold-bright);
  border:1px solid var(--line-gold);border-radius:var(--r-sm);padding:7px 12px;font-family:var(--f-title);font-size:12px;
  cursor:pointer;display:flex;align-items:center;gap:7px;transition:var(--t-ui);min-height:34px}
@media(hover:hover) and (pointer:fine){.modelaunch:hover{border-color:var(--gold);background:linear-gradient(180deg,rgba(231,182,75,.22),rgba(20,15,10,.5))}}
.modelaunch .ml-g{font-size:13px}.modelaunch .ml-caret{opacity:.6;font-size:10px}
.modes-ov{position:fixed;inset:0;z-index:1200;display:none;align-items:center;justify-content:center;
  background:rgba(6,8,18,.72);backdrop-filter:blur(4px);padding:24px}
.modes-ov.on{display:flex}
.modes-card{width:100%;max-width:860px;max-height:88vh;overflow:auto;background:var(--card-surface);
  border:var(--card-edge);border-radius:var(--r-lg);box-shadow:var(--card-lift),0 40px 90px -30px rgba(0,0,0,.8);padding:26px}
.modes-h{font-family:var(--f-display);font-weight:700;font-size:22px;color:var(--parch);margin:0 0 18px;text-align:center;letter-spacing:.02em}
.modes-grid{display:grid;grid-template-columns:repeat(3,1fr);grid-auto-rows:1fr;gap:12px}
.modetile{display:flex;gap:13px;align-items:flex-start;text-align:left;padding:15px 16px;border-radius:var(--r-md);cursor:pointer;
  background:var(--panel-inner);border:1px solid var(--line-soft);box-shadow:var(--panel-inner-lift);transition:var(--t-ui);color:var(--parch)}
@media(hover:hover) and (pointer:fine){.modetile:hover{border-color:var(--gold);transform:translateY(calc(-2px*var(--mv)))}}
.modetile.cur{border-color:var(--gold);box-shadow:0 0 0 1px var(--gold) inset}
.modetile .mt-g{font-size:26px;line-height:1;flex:none}
.mt-body{display:flex;flex-direction:column;gap:3px}
.mt-t{font-family:var(--f-title);font-size:14px;color:var(--parch)}
.mt-d{font-family:var(--f-body);font-size:12px;color:var(--parch-dim);line-height:1.4}
.modetile.red .mt-g{color:var(--vermilion-glow)} .modetile.red:hover{border-color:var(--vermilion-glow)}
.modetile.gold .mt-g{color:var(--gold-bright)}
.modetile.dragon .mt-g{color:#e7b64b;text-shadow:0 0 10px rgba(231,182,75,.55)} .modetile.dragon:hover{border-color:#e7b64b}
.modetile.teal .mt-g,.modetile.peacock .mt-g{color:var(--peacock-bright)}
.modetile.forest .mt-g{color:var(--forest-lit)}
@media(max-width:600px){.modes-grid{grid-template-columns:1fr}}
/* ===== P4 post-login chooser — "Constellation of the Archer". All namespaced ekch- and
   scoped to #chooser-ov so it never collides with the rest of the app. Animations auto-quiet
   under body.calm-motion (global rule above). Devanagari uses the vendored --f-deva. ===== */
/* Fully opaque + no backdrop-filter: the Forest 2D scene renders right behind this overlay and is
   constantly animating; letting it show through a translucent/blurred backdrop caused whole-screen
   flicker (every frame re-sampled the moving scene). An opaque cover occludes it entirely. */
#chooser-ov{padding:0;background:#0a0d1c;backdrop-filter:none;-webkit-backdrop-filter:none}
#chooser-ov .ekch-root{position:relative;width:100%;height:100%;overflow:auto}
#chooser-ov .ekch-bg{position:fixed;inset:0;overflow:hidden;z-index:0;
  background:radial-gradient(120% 80% at 50% -6%,#1a2547 0%,#121a38 30%,#0b1024 58%,#0a0d1c 82%),linear-gradient(180deg,#10163200 0%,#0a0d1c 92%)}
#chooser-ov .ekch-watermark{position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);width:900px;height:900px;opacity:.06;pointer-events:none;
  background:conic-gradient(from 0deg,transparent 0 2.5deg,var(--gold) 2.5deg 3deg,transparent 3deg 15deg),radial-gradient(circle,transparent 28%,var(--gold) 28.3%,transparent 29%),radial-gradient(circle,transparent 40%,var(--gold) 40.3%,transparent 41%),radial-gradient(circle,transparent 49%,var(--gold) 49.3%,transparent 50%);
  -webkit-mask:radial-gradient(circle,#000 50%,transparent 51%);mask:radial-gradient(circle,#000 50%,transparent 51%)}
#chooser-ov .ekch-watermark2{position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);width:520px;height:520px;opacity:.05;pointer-events:none;
  background:conic-gradient(from 0deg,transparent 0 10deg,var(--gold-bright) 10deg 11deg,transparent 11deg 30deg);
  -webkit-mask:radial-gradient(circle,transparent 30%,#000 31%,#000 49%,transparent 50%);mask:radial-gradient(circle,transparent 30%,#000 31%,#000 49%,transparent 50%)}
#chooser-ov .ekch-crestglow{position:absolute;top:40px;left:50%;transform:translateX(-50%);width:620px;height:340px;pointer-events:none;
  background:radial-gradient(ellipse at center,rgba(231,182,75,.14),rgba(231,182,75,.05) 45%,transparent 72%)}
#chooser-ov .ekch-dim{position:absolute;inset:0;background:radial-gradient(88% 82% at 50% 50%,rgba(4,6,14,.5),rgba(4,6,14,.82))}
#chooser-ov .ekch-stars{position:absolute;inset:0;background-image:radial-gradient(1.4px 1.4px at 12% 18%,rgba(255,255,255,.7),transparent),radial-gradient(1.2px 1.2px at 28% 8%,rgba(255,255,255,.5),transparent),radial-gradient(1.6px 1.6px at 62% 14%,rgba(255,255,255,.6),transparent),radial-gradient(1.1px 1.1px at 82% 6%,rgba(255,255,255,.5),transparent),radial-gradient(1.3px 1.3px at 91% 22%,rgba(255,255,255,.45),transparent),radial-gradient(1px 1px at 8% 44%,rgba(255,255,255,.4),transparent),radial-gradient(1.2px 1.2px at 95% 55%,rgba(255,255,255,.4),transparent),radial-gradient(1.2px 1.2px at 45% 4%,rgba(255,255,255,.5),transparent)}
/* god-rays: static (no animated blur / no screen-blend — both were flicker sources). */
#chooser-ov .ekch-godray{position:absolute;top:-18%;left:50%;transform:translateX(-50%) rotate(4deg);width:520px;height:1200px;background:linear-gradient(180deg,rgba(231,182,75,.12),rgba(231,182,75,.03) 45%,transparent 72%);opacity:.7}
#chooser-ov .ekch-godray.b2{transform:translateX(-52%) rotate(-7deg);width:300px;opacity:.5}
#chooser-ov .ekch-godray.b3{transform:translateX(-46%) rotate(11deg);width:240px;opacity:.4}
#chooser-ov .ekch-embers{position:absolute;inset:0;pointer-events:none;background-image:radial-gradient(2px 2px at 18% 70%,rgba(231,182,75,.5),transparent),radial-gradient(1.6px 1.6px at 34% 82%,rgba(247,217,138,.45),transparent),radial-gradient(2px 2px at 66% 76%,rgba(231,182,75,.4),transparent),radial-gradient(1.5px 1.5px at 78% 88%,rgba(247,217,138,.4),transparent),radial-gradient(1.8px 1.8px at 52% 92%,rgba(231,182,75,.35),transparent),radial-gradient(1.4px 1.4px at 88% 66%,rgba(247,217,138,.4),transparent),radial-gradient(1.6px 1.6px at 10% 90%,rgba(231,182,75,.4),transparent)}
#chooser-ov .ekch-temple{position:absolute;bottom:96px;left:50%;transform:translateX(-50%);width:130px;height:150px;opacity:.4;pointer-events:none;background:linear-gradient(180deg,rgba(231,182,75,.5),rgba(231,182,75,.16) 60%,transparent);clip-path:polygon(50% 0,55% 10%,52% 10%,55% 22%,51% 22%,55% 36%,50% 36%,58% 54%,58% 62%,66% 62%,66% 100%,34% 100%,34% 62%,42% 62%,42% 54%,50% 36%,45% 36%,49% 22%,45% 22%,48% 10%,45% 10%)}
#chooser-ov .ekch-treeline{position:absolute;bottom:0;left:0;right:0;height:220px;background:radial-gradient(70px 130px at 10% 100%,#050710 60%,transparent 62%),radial-gradient(90px 160px at 24% 100%,#060812 60%,transparent 62%),radial-gradient(60px 120px at 40% 100%,#050710 60%,transparent 62%),radial-gradient(95px 175px at 56% 100%,#070a16 60%,transparent 62%),radial-gradient(65px 130px at 72% 100%,#050710 60%,transparent 62%),radial-gradient(90px 160px at 88% 100%,#060812 60%,transparent 62%),radial-gradient(55px 110px at 96% 100%,#050710 60%,transparent 62%),radial-gradient(60px 120px at 4% 100%,#060812 60%,transparent 62%),linear-gradient(180deg,transparent,#04060e 72%)}
#chooser-ov .ekch-vignette{position:absolute;inset:0;box-shadow:inset 0 0 360px 110px rgba(0,0,0,.82);pointer-events:none}
#chooser-ov .ekch-fc{position:fixed;width:64px;height:64px;z-index:6;opacity:.5;pointer-events:none;color:var(--gold-deep)}
#chooser-ov .ekch-fc.tl{top:26px;left:26px}#chooser-ov .ekch-fc.tr{top:26px;right:26px;transform:scaleX(-1)}
#chooser-ov .ekch-fc.bl{bottom:26px;left:26px;transform:scaleY(-1)}#chooser-ov .ekch-fc.br{bottom:26px;right:26px;transform:scale(-1)}
/* dismiss control — gold ✕ ringed in a hairline circle, on-theme; sits above every scene layer */
#chooser-ov .ekch-signout{position:fixed;top:24px;left:104px;z-index:20;margin:0}   /* clear of the corner flourish */
#chooser-ov .ekch-signout button{font-family:var(--f-mono);font-size:12px;letter-spacing:.06em;color:var(--parch);cursor:pointer;
  background:rgba(9,12,24,.9);border:1px solid var(--line-gold);border-radius:var(--r-pill);padding:0 16px;min-height:38px}
#chooser-ov .ekch-signout button:hover{color:var(--gold-bright);border-color:var(--line-gold)}
#chooser-ov .ekch-close{position:fixed;top:20px;right:20px;z-index:20;width:38px;height:38px;padding:0;
  display:flex;align-items:center;justify-content:center;cursor:pointer;color:var(--gold);
  background:rgba(9,12,24,.6);border:1px solid var(--line-gold);border-radius:var(--r-pill);
  box-shadow:0 4px 14px -6px rgba(0,0,0,.8);transition:var(--t-ui)}
@media(hover:hover) and (pointer:fine){#chooser-ov .ekch-close:hover{color:var(--gold-bright);border-color:var(--gold);background:rgba(231,182,75,.14)}}
#chooser-ov .ekch-close{top:24px;right:104px}   /* mirrors Sign out: clear of the corner flourish */
@media(max-width:700px){#chooser-ov .ekch-fc.tl,#chooser-ov .ekch-fc.tr{display:none}
  #chooser-ov .ekch-fc.bl,#chooser-ov .ekch-fc.br{display:none}
  #chooser-ov .ekch-signout{left:16px;top:16px}#chooser-ov .ekch-close{right:16px;top:16px}}
#chooser-ov .ekch-close svg{width:18px;height:18px}
#chooser-ov .ekch-wrap{position:relative;z-index:5;min-height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:34px 20px;text-align:center}
#chooser-ov .ekch-dev{font-family:var(--f-deva)}
#chooser-ov .ekch-crest{position:relative;display:flex;flex-direction:column;align-items:center;margin-bottom:4px}
#chooser-ov .ekch-emblem{position:relative;width:104px;height:104px;margin-bottom:8px}
#chooser-ov .ekch-chakra{position:absolute;inset:0;opacity:.85;background:conic-gradient(from 0deg,transparent 0 5deg,rgba(231,182,75,.65) 5deg 6deg,transparent 6deg 15deg);-webkit-mask:radial-gradient(circle,transparent 42%,#000 43%,#000 50%,transparent 51%);mask:radial-gradient(circle,transparent 42%,#000 43%,#000 50%,transparent 51%)}
#chooser-ov .ekch-ring{position:absolute;inset:0;border-radius:50%;border:1.5px solid rgba(231,182,75,.6);box-shadow:0 0 26px -4px rgba(231,182,75,.5),inset 0 0 22px rgba(231,182,75,.12)}
#chooser-ov .ekch-ring2{position:absolute;inset:10px;border-radius:50%;border:1px dashed rgba(231,182,75,.42)}
#chooser-ov .ekch-emblem svg{position:absolute;inset:0;width:100%;height:100%}
#chooser-ov .ekch-kicker{font-family:var(--f-display);color:var(--gold);letter-spacing:.42em;font-size:12px;text-shadow:0 0 18px rgba(231,182,75,.5);display:flex;align-items:center;gap:10px}
#chooser-ov .ekch-kicker .ekch-dev{font-size:15px;letter-spacing:.14em;color:var(--gold-bright)}
#chooser-ov .ekch-h1line{display:flex;align-items:center;gap:22px;margin:8px 0 6px}
#chooser-ov .ekch-orn{width:90px;height:1px;background:linear-gradient(90deg,transparent,var(--gold));position:relative}
#chooser-ov .ekch-orn.r{background:linear-gradient(90deg,var(--gold),transparent)}
#chooser-ov .ekch-orn::after{content:"\2756";position:absolute;right:-6px;top:-10px;color:var(--gold);font-size:11px}
#chooser-ov .ekch-orn.r::after{right:auto;left:-6px}
#chooser-ov .ekch-h1{font-family:var(--f-display);font-weight:800;font-size:34px;color:var(--gold-bright);letter-spacing:.01em;margin:0;text-shadow:0 0 40px rgba(231,182,75,.5),0 2px 4px rgba(0,0,0,.9)}
#chooser-ov .ekch-sub{font-family:var(--f-body);font-style:italic;color:var(--parch-dim);font-size:15px;margin:0 0 6px;text-shadow:0 2px 8px rgba(0,0,0,.9)}
#chooser-ov .ekch-devnag{font-family:var(--f-title);color:var(--gold-deep);font-size:13px;letter-spacing:.34em;margin:2px 0 0;opacity:.9}
#chooser-ov .ekch-seclbl{font-family:var(--f-display);font-size:12px;letter-spacing:.28em;color:var(--gold);margin:16px 0 10px;opacity:.85}
#chooser-ov .ekch-pillars{display:flex;flex-wrap:wrap;gap:8px;justify-content:center;max-width:980px}
#chooser-ov .ekch-chip{font-family:var(--f-body);font-size:12px;color:var(--parch-dim);padding:6px 13px;border-radius:var(--r-pill);cursor:pointer;position:relative;background:rgba(9,12,24,.66);border:1px solid var(--line-gold);display:flex;align-items:center;gap:7px;transition:var(--t-ui);box-shadow:0 4px 14px -6px rgba(0,0,0,.8)}
#chooser-ov .ekch-chip .ekch-pct{font-family:var(--f-display);font-size:12px;color:var(--parch-mute)}
#chooser-ov .ekch-chip .ekch-bar{position:absolute;left:6px;right:6px;bottom:2px;height:2px;border-radius:2px;background:rgba(79,214,192,.2)}
#chooser-ov .ekch-chip .ekch-bar::after{content:"";position:absolute;left:0;top:0;bottom:0;width:var(--p,0%);background:var(--peacock-bright);border-radius:2px;box-shadow:0 0 6px var(--peacock-bright)}
@media(hover:hover) and (pointer:fine){#chooser-ov .ekch-chip:hover{border-color:var(--gold);color:var(--parch)}}
#chooser-ov .ekch-chip.sel{background:linear-gradient(180deg,rgba(79,214,192,.2),rgba(9,12,24,.7));border-color:var(--peacock-bright);color:var(--parch);box-shadow:0 0 22px -4px var(--peacock-bright)}
#chooser-ov .ekch-chip.sel .ekch-pct{color:var(--gold-bright)}
#chooser-ov .ekch-constel{display:grid;grid-template-columns:repeat(5,minmax(160px,186px));grid-auto-rows:1fr;gap:16px 16px;justify-content:center;margin-top:2px}
#chooser-ov .ekch-panel{position:relative;padding:18px 16px 16px;border-radius:var(--r-lg);cursor:pointer;text-align:center;transition:var(--t-ui);background:radial-gradient(120% 120% at 50% 0%,rgba(22,28,50,.74),rgba(9,12,24,.68));border:1px solid var(--acc,var(--gold));box-shadow:0 0 0 4px rgba(0,0,0,.35),0 14px 40px -12px rgba(0,0,0,.9),0 0 26px -8px var(--acc,var(--gold));color:var(--parch);font:inherit;display:flex;flex-direction:column;align-items:center}
#chooser-ov .ekch-panel::before{content:"";position:absolute;inset:5px;border-radius:var(--r-md);border:1px solid rgba(255,255,255,.06);pointer-events:none}
#chooser-ov .ekch-kal{position:absolute;width:16px;height:16px;pointer-events:none;opacity:.72;color:var(--acc,var(--gold))}
#chooser-ov .ekch-kal.tl{top:7px;left:7px}#chooser-ov .ekch-kal.tr{top:7px;right:7px;transform:scaleX(-1)}
#chooser-ov .ekch-kal.bl{bottom:7px;left:7px;transform:scaleY(-1)}#chooser-ov .ekch-kal.br{bottom:7px;right:7px;transform:scale(-1)}
#chooser-ov .ekch-glyph{font-size:28px;color:var(--acc,var(--gold));margin-bottom:8px;text-shadow:0 0 20px var(--acc,var(--gold));display:inline-flex}
/* hand-drawn mode glyphs: monochrome SVG that inherits the tile's accent colour + soft gold glow */
.ekg{width:1em;height:1em;display:block}
#chooser-ov .ekch-glyph .ekg{width:34px;height:34px}
.modetile .mt-g .ekg{width:26px;height:26px}
#chooser-ov .ekch-tt{font-family:var(--f-display);font-size:15px;font-weight:600;color:var(--parch);margin-bottom:5px;letter-spacing:.02em}
#chooser-ov .ekch-td{font-family:var(--f-body);font-size:12px;line-height:1.42;color:var(--parch-dim)}
@media(hover:hover) and (pointer:fine){#chooser-ov .ekch-panel:hover{transform:translateY(calc(-3px*var(--mv)));box-shadow:0 0 0 4px rgba(0,0,0,.35),0 22px 50px -12px rgba(0,0,0,.9),0 0 44px -4px var(--acc,var(--gold))}}
#chooser-ov .ekch-reviews{display:flex;align-items:center;gap:12px;margin:14px auto;padding:9px 18px;border-radius:var(--r-pill);border:1px solid var(--peacock-bright);background:rgba(18,77,76,.28);color:var(--parch);font-family:var(--f-body);font-size:14px;cursor:pointer;box-shadow:0 0 22px -8px var(--peacock-bright);transition:var(--t-ui)}
#chooser-ov .ekch-reviews[hidden]{display:none}
@media(hover:hover) and (pointer:fine){#chooser-ov .ekch-reviews:hover{background:rgba(18,77,76,.45)}}
#chooser-ov .ekch-reviews b{color:var(--peacock-bright);font-weight:600}
#chooser-ov .ekch-rv-g{display:inline-flex;width:18px;height:18px;color:var(--peacock-bright)}
#chooser-ov .ekch-rv-g svg{width:18px;height:18px}
#chooser-ov .ekch-rv-go{font-family:var(--f-mono);font-size:12px;color:var(--gold);letter-spacing:.04em}
.arena-welcome .aw-review{border-color:var(--peacock-bright);color:var(--parch)}
#chooser-ov .ekch-panel.ekch-pick{border-style:dashed;background:radial-gradient(120% 120% at 50% 0%,rgba(18,22,40,.55),rgba(9,12,24,.5))}
/* Resume-a-campaign strip — read-only list of living campaigns, themed to the chooser's dark glass. */
#chooser-ov .ekch-camplist{display:flex;flex-direction:column;gap:9px;width:100%;max-width:560px;margin:0 auto}
#chooser-ov .ekch-camp{display:flex;align-items:center;gap:12px;text-align:left;width:100%;padding:11px 14px;cursor:pointer;min-height:44px;background:rgba(9,12,24,.66);border:1px solid var(--line-gold);border-radius:var(--r-md);color:var(--parch);transition:var(--t-ui);box-shadow:0 4px 14px -6px rgba(0,0,0,.8)}
@media(hover:hover) and (pointer:fine){#chooser-ov .ekch-camp:hover{border-color:var(--gold)}}
#chooser-ov .ekch-camp:focus-visible{outline:none;border-color:var(--gold);box-shadow:0 0 0 2px rgba(231,182,75,.4)}
#chooser-ov .ekch-camp .ekch-cg{flex:none;color:var(--gold-deep);width:20px;height:20px}
#chooser-ov .ekch-camp .ekch-cg .ekg{width:20px;height:20px}
#chooser-ov .ekch-cbody{display:flex;flex-direction:column;gap:3px;min-width:0;flex:1}
#chooser-ov .ekch-ct{font-family:var(--f-title);font-size:14px;color:var(--parch);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#chooser-ov .ekch-cm{font-family:var(--f-mono);font-size:12px;letter-spacing:.04em;color:var(--parch-mute)}
#chooser-ov .ekch-cpill{flex:none;font-family:var(--f-mono);font-size:12px;letter-spacing:.08em;text-transform:uppercase;padding:3px 9px;border-radius:var(--r-pill);border:1px solid currentColor;background:rgba(6,9,20,.5)}
#chooser-ov .ekch-cpill.active{color:var(--peacock-bright)}
#chooser-ov .ekch-cpill.won{color:var(--gold-bright)}
#chooser-ov .ekch-cpill.lost{color:var(--vermilion-glow)}
#chooser-ov .ekch-cpill.withdrawn{color:var(--parch-mute)}
#chooser-ov .ekch-cpast{font-family:var(--f-body);font-size:12.5px;color:var(--parch-dim);margin:8px 2px 0;letter-spacing:.02em}
#chooser-ov .ekch-camp.past{opacity:.78;border-style:dashed}
#chooser-ov .ekch-crow{display:flex;gap:8px;align-items:stretch}
#chooser-ov .ekch-crow .ekch-camp{flex:1 1 auto;min-width:0}
#chooser-ov .ekch-cclose{flex:none;font-family:var(--f-body);font-size:13px;color:var(--parch-dim);background:transparent;
 border:1px solid var(--line-gold);border-radius:var(--r-md);padding:0 12px;min-height:44px;cursor:pointer}
#chooser-ov .ekch-cclose:hover{color:var(--gold-bright);border-color:var(--gold)}
#chooser-ov .ekch-cempty{font-family:var(--f-body);font-style:italic;font-size:13px;color:var(--parch-dim);line-height:1.55;padding:12px 16px;text-align:center;border:1px dashed var(--line-gold);border-radius:var(--r-md);background:rgba(6,9,20,.35);max-width:560px;margin:0 auto}
/* NO filter/will-change on the chooser's bg layers: filter(blur/drop-shadow)+will-change on large
   animated layers made Chrome's compositor flash those layers BLACK (top god-ray row + bottom ember
   row). Glow now comes from gradients/opacity only; the sole motion is transform-only rotation
   (mandala + chakra), which is GPU-safe and cannot black-flash. */
@keyframes ekchSpin{to{transform:translate(-50%,-50%) rotate(360deg)}}
@keyframes ekchSpinR{to{transform:translate(-50%,-50%) rotate(-360deg)}}
@keyframes ekchRot{to{transform:rotate(360deg)}}
@keyframes ekchEmber{0%{transform:translateY(6px);opacity:.4}50%{opacity:.8}100%{transform:translateY(-12px);opacity:.4}}
@media(max-width:1060px){#chooser-ov .ekch-constel{grid-template-columns:repeat(2,minmax(140px,1fr))}}
@media(max-width:560px){#chooser-ov .ekch-h1{font-size:26px}}
button.submit{font-family:var(--f-title);letter-spacing:.02em;font-size:13px;background:rgba(231,182,75,.08);color:var(--gold-bright);border:1px solid var(--gold-deep);
border-radius:var(--r-sm);padding:8px 15px;font-weight:600;cursor:pointer;transition:var(--t-ui)}
@media(hover:hover) and (pointer:fine){button.submit:hover{background:rgba(231,182,75,.16)}}
button.ghost{background:rgba(6,9,20,.5);color:var(--parch-dim);border:1px solid var(--line-gold);border-radius:var(--r-sm);padding:8px 13px;cursor:pointer;font-family:var(--f-title);font-size:13px;transition:var(--t-ui)}
/* inline button icon — small line-art SVG replacing an emoji glyph in a text button/label */
.bico{display:inline-block;width:14px;height:14px;vertical-align:-2px;margin-right:6px;flex:none}
.cedit .bico{width:13px;height:13px;margin-right:0;vertical-align:-2px}
button.ghost:hover{color:var(--gold-bright);border-color:var(--gold-deep)}
button.ghost.run{color:var(--peacock-bright);border-color:rgba(46,163,160,.4)}
button.ghost.run:hover{color:var(--peacock-bright);border-color:var(--peacock)}
button:disabled{opacity:.42;cursor:default}
#editor{flex:1;min-height:0;min-width:0}
/* ── Labs: multi-file exercises. The scratch editor stays the default; .col[data-ed] switches
   the pane to the lab list ("labs") or an open lab ("lab"). ── */
#edwrap{flex:1;min-height:0;min-width:0;display:flex;position:relative}
#edmain{flex:1;min-width:0;min-height:0;display:flex;flex-direction:column}
.exbar,.exlist,.extree,.extabs,#exres{display:none}
.col[data-ed="lab"] .exbar,.col[data-ed="lab"] .extabs{display:flex}
.col[data-ed="lab"].treeopen .extree{display:block}
.col[data-ed="lab"] #exres:not(.hidden){display:flex}
.col[data-ed="lab"] #edtests,.col[data-ed^="lab"] .edtoolbar .run,.col[data-ed^="lab"] .edtoolbar .submit{display:none}
.col[data-ed="labs"] .exlist{display:flex}
.col[data-ed="labs"] #edwrap,.col[data-ed="labs"] #edtests,.col[data-ed="labs"] #exres{display:none}
.exbar{gap:8px;align-items:center;padding:7px 14px;border-bottom:1px solid var(--line-soft);background:rgba(6,9,20,.35);flex:none}
.exbar .grow{flex:1}
.exbar .ex-title{font-family:var(--f-title);font-size:14px;color:var(--parch);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
.exbar button{flex:none}
.extree{width:210px;flex:none;overflow:auto;border-right:1px solid var(--line-soft);background:rgba(6,9,20,.55);padding:6px 0;font-family:var(--f-mono);font-size:12px}
.extree summary{list-style:none;cursor:pointer;color:var(--parch-mute);padding:5px 10px;white-space:nowrap}
.extree summary::-webkit-details-marker{display:none}
.extree summary::before{content:'▾';display:inline-block;width:12px;font-size:10px}
.extree details:not([open]) > summary::before{content:'▸'}
.extree .ext-f{display:flex;align-items:center;gap:6px;width:100%;text-align:left;background:none;border:0;color:var(--parch-dim);
 padding:5px 10px;cursor:pointer;font:inherit;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.extree .ext-f:hover,.extree summary:hover{color:var(--gold-bright)}
.extree .ext-f.on{color:var(--gold-bright);background:rgba(231,182,75,.08)}
.extree .ext-f svg,.extabs svg{flex:none;opacity:.7}
.extabs{overflow-x:auto;border-bottom:1px solid var(--line-soft);background:rgba(6,9,20,.5);flex:none;scrollbar-width:thin}
.ext-tab{display:inline-flex;align-items:center;gap:6px;padding:0 4px 0 12px;min-height:34px;font-family:var(--f-mono);font-size:12px;color:var(--parch-dim);
 border-right:1px solid var(--line-soft);cursor:pointer;white-space:nowrap;flex:none}
.ext-tab:hover{color:var(--parch)}
.ext-tab.on{color:var(--gold-bright);background:#0a1018;box-shadow:inset 0 2px 0 var(--gold)}
.ext-tab .ext-dot{width:7px;height:7px;border-radius:50%;background:var(--gold)}
.ext-tab .ext-x{background:none;border:0;color:var(--parch-mute);cursor:pointer;font-size:15px;line-height:1;padding:6px 7px;border-radius:4px}
.ext-tab .ext-x:hover{color:var(--gold-bright);background:rgba(231,182,75,.1)}
.exconflict{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:8px 14px;background:rgba(143,35,24,.22);border-bottom:1px solid rgba(214,59,42,.45);
 font-family:var(--f-body);font-size:14px;color:var(--parch)}
.exconflict[hidden]{display:none}
.exconflict span{flex:1;min-width:180px}
.ed-test.ex-test{align-items:flex-start}
.ex-test .et-i{margin-top:1px}
#exres{max-height:45%}
.ex-tb{flex:1;min-width:0;display:flex;flex-direction:column;gap:5px}
.ex-file{font-family:var(--f-mono);font-size:12px;color:var(--parch-mute)}
.ex-why{font-family:var(--f-mono);font-size:12px;line-height:1.5;color:#ff9aa9;white-space:pre-wrap;word-break:break-word}
.ex-locs{display:flex;flex-wrap:wrap;gap:4px 14px}
.ex-loc{font-family:var(--f-mono);font-size:12px;color:var(--peacock-bright);background:none;border:0;padding:2px 0;cursor:pointer;
 text-decoration:underline;text-underline-offset:3px}
.ex-loc:hover{color:var(--gold-bright)}
.ex-detail summary,.ex-out summary{font-family:var(--f-mono);font-size:12px;color:var(--parch-mute);cursor:pointer}
.ex-detail pre,.ex-out pre{margin:6px 0 0;padding:9px 11px;max-height:30vh;overflow:auto;background:rgba(0,0,0,.28);border-radius:6px;
 font-family:var(--f-mono);font-size:12px;line-height:1.5;color:var(--parch);white-space:pre-wrap;word-break:break-word}
.ex-out{padding:9px 16px;border-top:1px solid var(--line-soft)}
.ex-note{padding:11px 16px;font-family:var(--f-body);font-size:14px;color:var(--parch-dim)}
#exres .rohead .grow{flex:1}
#exres .ed-tests-h button{background:none;border:0;color:var(--parch-mute);font-family:var(--f-mono);font-size:12px;letter-spacing:.06em;cursor:pointer;padding:4px 6px}
#exres .ed-tests-h button:hover{color:var(--gold-bright)}
.exlist{flex:1;min-height:0;overflow-y:auto;flex-direction:column;gap:14px;padding:22px 24px}
.exl-h{font-family:var(--f-display);font-size:20px;color:var(--parch);margin:0}
.exl-sub{font-family:var(--f-body);font-size:15px;line-height:1.55;color:var(--parch-dim);margin:0;max-width:640px}
.exl-card{border:1px solid var(--line-gold);border-radius:var(--r-md);background:rgba(9,12,24,.66);padding:15px 17px;display:flex;flex-direction:column;gap:8px;max-width:640px}
/* long unbroken names (a file, a function) break inside their card instead of running out of it */
.exl-card,.fc-in,.pv-main,.pv-group summary,.os-steps,.artcard,.lib-phead,.pr-item{overflow-wrap:anywhere}
.exl-card h3{margin:0;font-family:var(--f-title);font-size:17px;font-weight:400;color:var(--parch)}
.exl-meta{font-family:var(--f-mono);font-size:12px;letter-spacing:var(--ls-meta);color:var(--parch-mute)}
.exl-card p{margin:0;font-family:var(--f-body);font-size:14.5px;line-height:1.55;color:var(--parch-dim)}
.exl-card .submit{align-self:flex-start;margin-top:4px}
.exl-err{font-family:var(--f-body);font-size:14px;color:#ff9aa9;margin:0}
.exlist > .ghost{align-self:flex-start}
.exbrief{flex:1;min-height:0;overflow-y:auto;padding:20px 26px 28px;outline:none}
.exbrief[hidden]{display:none}
.exbrief > *{max-width:760px}
.exbrief h1{font-size:23px;margin-top:0}.exbrief h2{font-size:17px;margin-top:22px}.exbrief h3{font-size:15px}
.exbrief p,.exbrief li{font-size:15.5px;line-height:1.6;color:var(--parch)}
.exbrief ul,.exbrief ol{padding-left:24px;margin:0 0 14px}.exbrief li{margin:5px 0}
.exbrief:not([hidden]) ~ #editor{display:none}
#exfind{display:block;width:calc(100% - 16px);margin:4px 8px 8px;padding:6px 9px;font-family:var(--f-mono);font-size:12px;color:var(--parch);
 background:rgba(0,0,0,.28);border:1px solid var(--line-gold);border-radius:6px}
#exfind:focus-visible{outline:none;border-color:var(--gold)}
#exfound button{display:block;width:100%;text-align:left;background:none;border:0;border-top:1px solid var(--line-soft);padding:7px 10px;cursor:pointer;
 font-family:var(--f-mono);font-size:12px;line-height:1.45;color:var(--parch-dim);overflow-wrap:anywhere}
#exfound button b{display:block;font-weight:400;color:var(--peacock-bright)}
#exfound button:hover{background:rgba(231,182,75,.08);color:var(--parch)}
#exfound p{margin:0;padding:7px 10px;font-family:var(--f-body);font-size:13.5px;color:var(--parch-mute)}
.asshead button{margin-left:auto;font-family:var(--f-title);font-size:12px;color:var(--parch-dim);background:none;border:1px solid var(--line-gold);border-radius:6px;padding:4px 10px;cursor:pointer}
.col[data-ed^="lab"] #assistpanel{height:34%}
.col[data-ed^="lab"] #assistpanel:has(.asslog:empty){height:auto}.col[data-ed^="lab"] .asslog:empty{display:none}
#assistpanel.folded,.col[data-ed^="lab"] #assistpanel.folded{height:auto}
#assistpanel.folded .asslog,#assistpanel.folded .assbar{display:none}
.exl-filters{display:flex;flex-wrap:wrap;gap:7px}
.exl-filters button{font-family:var(--f-title);font-size:13px;color:var(--parch-dim);background:none;border:1px solid var(--line-gold);
 border-radius:var(--r-pill);padding:6px 13px;cursor:pointer}
.exl-filters button[aria-pressed="true"]{color:var(--gold-bright);border-color:var(--gold-deep);background:rgba(231,182,75,.1)}
.exl-firm{display:inline-flex;align-items:center;gap:8px;font-family:var(--f-body);font-size:14px;color:var(--parch-dim);margin-left:4px}
.exl-firm select{font-family:var(--f-title);font-size:13px;color:var(--parch);background:#11172a;border:1px solid var(--line-gold);border-radius:var(--r-sm);padding:6px 9px;max-width:190px}
.exl-search{width:100%;max-width:640px;box-sizing:border-box;font-family:var(--f-body);font-size:15px;color:var(--parch);background:#11172a;border:1px solid var(--line-gold);border-radius:var(--r-sm);padding:9px 12px}
.exl-src summary{padding:7px 0;font-family:var(--f-mono);font-size:12px;color:var(--parch-mute);cursor:pointer}
.exl-src p{font-size:13.5px;margin-top:6px;overflow-wrap:anywhere}.exl-src a{color:var(--peacock-bright)}
.exl-acts{display:flex;flex-wrap:wrap;gap:8px;margin-top:4px}
.exl-card .exl-acts .submit{margin:0}
.exl-card.running{border-color:var(--gold)}
.exl-last{color:var(--parch-dim)}.exl-last.all{color:var(--peacock-bright)}
.ex-clock{flex:none;font-family:var(--f-mono);font-size:13px;font-variant-numeric:tabular-nums;color:var(--gold-bright);border:1px solid var(--gold-deep);
 border-radius:var(--r-pill);padding:4px 11px}
.ex-clock[hidden]{display:none}
.ex-clock.low{color:var(--vermilion-glow);border-color:rgba(214,59,42,.6)}
.ex-morewrap{position:relative;flex:none}
.ex-menu{position:absolute;right:0;top:calc(100% + 6px);z-index:30;min-width:236px;padding:6px;display:flex;flex-direction:column;
 background:#11172a;border:1px solid var(--line-gold);border-radius:10px;box-shadow:0 18px 36px -14px rgba(0,0,0,.85)}
.ex-menu[hidden]{display:none}
.exbar .ex-menu button{font-family:var(--f-body);font-size:14.5px;text-align:left;color:var(--parch);background:none;border:0;border-radius:6px;padding:8px 11px;cursor:pointer}
.exbar .ex-menu button:hover,.exbar .ex-menu button:focus-visible{background:rgba(231,182,75,.1);color:var(--gold-bright);outline:none}
.exbar .ex-menu hr{border:0;border-top:1px solid var(--line-soft);margin:5px 4px;width:auto}
.exdiff{position:absolute;inset:0;z-index:8;display:flex;flex-direction:column;background:#0a1018}
.exdiff[hidden]{display:none}
.exdiff-h{display:flex;align-items:center;gap:12px;padding:8px 14px;border-bottom:1px solid var(--line-soft);font-family:var(--f-body);font-size:14px;color:var(--parch-dim)}
.exdiff-h span{flex:1;min-width:0}
#exdiffed{flex:1;min-height:0}
.excmd{display:none;align-items:center;gap:8px;padding:8px 14px;border-top:1px solid var(--line-gold);background:rgba(6,9,20,.62);flex:none}
.col[data-ed="lab"] .excmd:not([hidden]){display:flex}
.excmd label{font-family:var(--f-mono);font-size:13px;color:var(--parch-mute)}
.excmd input{flex:1;min-width:0;font-family:var(--f-mono);font-size:13px;color:var(--parch);background:rgba(0,0,0,.28);border:1px solid var(--line-gold);border-radius:6px;padding:7px 10px}
.excmd input:focus-visible{outline:none;border-color:var(--gold)}
.ex-rowacts{display:flex;flex-wrap:wrap;gap:4px 16px}
.ex-rowacts button{font-family:var(--f-title);font-size:13px;color:var(--gold-bright);background:none;border:0;padding:2px 0;cursor:pointer;text-decoration:underline;text-underline-offset:3px}
.ex-sure{padding:14px 16px;display:flex;flex-direction:column;gap:11px}
.ex-sure p{margin:0;font-family:var(--f-body);font-size:15px;line-height:1.5;color:var(--parch)}
.ex-sure div{display:flex;flex-wrap:wrap;gap:8px}
.ex-score{padding:13px 16px;font-family:var(--f-body);font-size:15px;line-height:1.5;color:var(--parch)}
.ex-score b{font-family:var(--f-title);font-weight:600;color:var(--gold-bright)}
.ex-hint{border-top:1px solid var(--line-gold);padding:13px 16px;font-family:var(--f-body);font-size:15px;line-height:1.55;color:var(--parch)}
.edprop .edp-file{display:block;font-family:var(--f-mono);font-size:12px;color:var(--parch-mute);margin-top:4px}
/* run output block (Run button → sandbox stdout/stderr) */
/* Run output, shown in the editor pane below the code (NOT the chat) — persists across
   messages, and the output body scrolls instead of clipping. */
.ed-run{border-bottom:1px solid var(--line-gold)}
.ed-run[hidden]{display:none}
.ed-run .rohead{font-family:var(--f-mono);font-size:12px;letter-spacing:.02em;color:var(--parch-dim);
 padding:9px 14px;display:flex;align-items:center;gap:7px}
.ed-run .rohead .ok{color:var(--peacock-bright)} .ed-run .rohead .bad{color:var(--vermilion-glow)}
.ed-run pre{margin:0;padding:0 14px 11px;font-family:var(--f-mono);font-size:12.5px;line-height:1.5;
 white-space:pre-wrap;word-break:break-word;color:var(--parch);max-height:34vh;overflow:auto}
.ed-run pre.roerr{color:#ff9aa9}
.ed-run .roempty{padding:0 14px 11px;font-family:var(--f-mono);font-size:12px;color:var(--parch-mute)}
/* themed error card (template §5): "The arrow found no wind" + Retry */
.errcard{align-self:stretch;display:flex;flex-direction:column;align-items:center;text-align:center;gap:8px;
 border:1px solid rgba(214,59,42,.4);border-radius:12px;background:rgba(20,8,6,.55);padding:20px 18px}
.errcard svg{opacity:.9}
.errcard .ek{font-family:var(--f-mono);font-size:12px;letter-spacing:.16em;text-transform:uppercase;color:var(--vermilion-glow)}
.errcard .et{font-family:var(--f-display);font-weight:700;font-size:17px;color:var(--parch)}
.errcard .ed{font-family:var(--f-body);font-size:13px;color:var(--parch-dim);max-width:320px;line-height:1.5}
.errcard button{margin-top:4px;font-family:var(--f-title);font-size:13px;letter-spacing:.02em;color:var(--gold-bright);
 background:rgba(231,182,75,.08);border:1px solid var(--gold-deep);border-radius:4px;padding:8px 18px;cursor:pointer}
@media(hover:hover) and (pointer:fine){.errcard button:hover{background:rgba(231,182,75,.16)}}
/* live test-arrow panel (template D's .ed-tests) — per-check pass/fail below the editor */
.ed-tests{border-top:1px solid var(--line-gold);background:rgba(6,9,20,.62);display:flex;flex-direction:column;flex:none;max-height:60%;overflow-y:auto}
.ed-tests-h{display:flex;align-items:center;justify-content:space-between;padding:10px 16px;
 font-family:var(--f-mono);font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--parch-dim)}
.ed-tests-h .et-count{color:var(--peacock-bright);letter-spacing:.06em}
.ed-tests-h .et-count b{color:var(--gold-bright);font-size:12px}
.ed-test{display:flex;align-items:center;gap:11px;padding:9px 16px;border-top:1px solid var(--line-soft)}
.ed-test .et-i{flex:none;width:20px;height:20px;border-radius:50%;display:grid;place-items:center}
.ed-test.pass .et-i{color:#2a1c07;background:radial-gradient(circle,var(--gold-bright),var(--gold-deep));box-shadow:0 0 10px rgba(231,182,75,.35)}
.ed-test.fail .et-i{color:var(--vermilion-glow);border:1px solid rgba(214,59,42,.55);background:rgba(143,35,24,.22)}
.ed-test .et-n{flex:1;font-family:var(--f-body);font-size:14px;color:var(--parch)}
.ed-test.fail .et-n{color:var(--parch-dim)}
.ed-test .et-t{font-family:var(--f-mono);font-size:12px;letter-spacing:.06em;color:var(--parch-mute)}
.ed-test.fail .et-t{color:var(--vermilion-glow)}
.ed-tests-f{display:flex;align-items:center;gap:12px;padding:12px 16px;border-top:1px solid var(--line-soft);flex-wrap:wrap}
.ed-tests-f .et-hint{flex:1;min-width:180px;font-family:var(--f-serif);font-style:italic;font-size:14px;color:var(--parch-dim)}
.ed-tests-f .et-hint code{font-family:var(--f-mono);font-size:12px;color:var(--peacock-bright);font-style:normal}
/* Editor↔Canvas segmented control (template D) */
.seg{display:flex;gap:3px;border:1px solid var(--line-soft);border-radius:6px;padding:3px;background:rgba(6,9,20,.5)}
.seg span{font-family:var(--f-mono);font-size:12px;letter-spacing:.06em;padding:6px 13px;border-radius:4px;color:var(--parch-dim);display:flex;align-items:center;gap:6px;cursor:pointer}
.seg span.on{background:linear-gradient(180deg,rgba(231,182,75,.16),rgba(20,15,10,.7));color:var(--gold-bright)}
/* Canvas panel — the guru's rendered artifact (template E), inside the right pane */
#canvaspane{flex:1;display:none;flex-direction:column;min-height:0}
.col.canvasmode #editor,.col.canvasmode #edtests{display:none}
.col.canvasmode #edwrap,.col.canvasmode .exbar,.col.canvasmode .exlist,.col.canvasmode #exres{display:none !important}
.col.canvasmode #canvaspane{display:flex}
.canvas-tabs{display:flex;gap:4px;padding:8px 12px;border-bottom:1px solid var(--line-soft);align-items:center;overflow-x:auto}
.artpill{font-family:var(--f-mono);font-size:12px;padding:5px 11px;border-radius:20px;border:1px solid var(--line-soft);color:var(--parch-dim);white-space:nowrap;display:inline-flex;gap:6px;align-items:center;cursor:pointer}
.artpill:hover{color:var(--gold-bright)} .artpill.on{border-color:var(--gold-deep);color:var(--gold-bright);background:rgba(231,182,75,.08)}
.artpill .k{opacity:.6}
/* keyboard focus ring for the focusable click-controls (a11y) */
.seg span:focus-visible,.artpill:focus-visible,.lib-pill:focus-visible,.artcard:focus-visible{outline:2px solid var(--gold);outline-offset:2px}
.canvas-body{flex:1;padding:20px 24px;overflow:auto;position:relative}
.art-md h3{font-family:var(--f-display);font-weight:700;font-size:22px;color:var(--parch);margin:0 0 4px}
.art-md .adeva{font-family:var(--f-deva);font-size:15px;color:var(--gold-bright);margin-bottom:16px}
.art-md p{font-family:var(--f-body);font-size:15px;color:var(--parch-dim);line-height:1.65;margin:0 0 14px}
.art-md p b{color:var(--parch)} .art-md h1,.art-md h2{font-family:var(--f-display);color:var(--parch);margin:14px 0 6px}
.art-md .callout,.art-md blockquote{border-left:2px solid var(--gold);padding:10px 16px;background:rgba(231,182,75,.05);border-radius:0 6px 6px 0;font-family:var(--f-serif);font-style:italic;color:var(--parch);margin:14px 0}
.art-md pre{background:rgba(6,9,16,.85) !important;border:1px solid var(--line-soft);border-radius:8px;padding:12px;overflow-x:auto}
.art-md code{font-family:var(--f-mono);font-size:13px;color:var(--peacock-bright)}
.selpop{position:absolute;z-index:5;background:linear-gradient(180deg,var(--stone-warm),var(--stone-dark));border:1px solid var(--gold);border-radius:20px;padding:7px 14px;font-family:var(--f-title);font-size:13px;color:var(--gold-bright);box-shadow:0 10px 26px -8px rgba(0,0,0,.7);display:none;gap:8px;align-items:center;white-space:nowrap;cursor:pointer}
.selpop.on{display:inline-flex}
.selpop::after{content:"";position:absolute;bottom:-6px;left:26px;width:10px;height:10px;background:var(--stone-dark);border-right:1px solid var(--gold);border-bottom:1px solid var(--gold);transform:rotate(45deg)}
.art-codewrap{display:flex;align-items:flex-start;font:13.5px/1.65 var(--f-mono);background:#070a16;border:1px solid var(--line-soft);border-radius:10px;overflow:auto;max-height:78vh}
.art-gutter{position:sticky;left:0;flex:0 0 auto;white-space:pre;text-align:right;padding:16px 12px 16px 14px;color:#5f5a52;background:#070a16;border-right:1px solid rgba(231,182,75,.10);user-select:none}
.art-codeblock{margin:0;padding:16px 18px;flex:1 1 auto;min-width:0;background:none;border:0;overflow:visible}
.art-codeblock code,.art-codeblock code.hljs{font:inherit;background:none;padding:0;white-space:pre;color:#ddd6c6;display:block;overflow:visible}
.art-codehead{display:flex;align-items:center;gap:10px;margin:0 0 8px;font-family:var(--f-mono);font-size:12px;color:var(--parch-mute)}
.art-codehead .lang{color:var(--peacock-bright)}
.askpop{position:fixed;z-index:60;background:linear-gradient(180deg,var(--stone-warm),var(--stone-dark));border:1px solid var(--gold);border-radius:20px;padding:7px 14px;font-family:var(--f-title);font-size:13px;color:var(--gold-bright);box-shadow:0 10px 26px -8px rgba(0,0,0,.7);display:none;align-items:center;white-space:nowrap;cursor:pointer}
.askpop.on{display:inline-flex}
.edprop{margin:12px 0 4px;border:1px solid var(--gold-deep);border-radius:10px;background:#11172a;overflow:hidden;box-shadow:0 10px 24px -14px rgba(0,0,0,.6)}
.edprop .edp-why{padding:10px 14px;font-size:14px;color:var(--parch)}
.edprop .edp-why b{color:var(--gold-bright);font-weight:600;margin-right:6px}
.edprop .edp-diff{font:12.5px/1.55 var(--f-mono);border-top:1px solid var(--line-soft);border-bottom:1px solid var(--line-soft);max-height:260px;overflow:auto}
.edprop .edp-diff div{white-space:pre;padding:0 14px}
.edprop .edp-diff .del{background:rgba(214,59,42,.13);color:#f0b1a4}
.edprop .edp-diff .add{background:rgba(82,160,97,.14);color:#b7e3bd}
.edprop .edp-diff .ctx{color:#8d8778}.edprop .edp-diff .ctx::before{content:"  "}
.edprop .edp-diff .del::before{content:"- ";opacity:.6}.edprop .edp-diff .add::before{content:"+ ";opacity:.6}
.edprop .edp-btns{display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding:10px 14px}
.edprop button{font-family:var(--f-title);font-size:13px;border-radius:6px;padding:6px 14px;cursor:pointer;border:1px solid var(--gold-deep);background:rgba(231,182,75,.12);color:var(--gold-bright)}
.edprop button.no{background:transparent;border-color:var(--line-gold);color:var(--parch-dim)}
.edprop button:disabled{opacity:.45;cursor:default}
.edprop .edp-state{font-size:13px;color:var(--parch-dim)}
.ek-applied{background:rgba(82,160,97,.22)}
.art-code{font-family:var(--f-mono);font-size:13px;line-height:1.7;background:rgba(6,9,16,.85);border:1px solid var(--line-soft);border-radius:8px;padding:16px;white-space:pre-wrap;overflow:auto;color:var(--parch)}
.art-vizframe{width:100%;min-height:74vh;border:1px solid var(--line-soft);border-radius:8px;background:#0b0f17;display:block}
.canvas-empty{color:var(--parch-dim);font-family:var(--f-body);text-align:center;padding:50px 20px}
/* highlight-to-ask echo in chat (template D's .art-echo) */
.art-echo{display:flex;gap:8px;align-items:flex-start;border-left:2px solid var(--gold);padding:8px 12px;background:rgba(231,182,75,.06);border-radius:0 6px 6px 0;margin-bottom:8px;max-width:86%;align-self:flex-end}
.art-echo .lbl{font-family:var(--f-mono);font-size:12px;letter-spacing:.1em;text-transform:uppercase;color:var(--gold);margin-bottom:3px}
.art-echo .q{font-family:var(--f-serif);font-style:italic;font-size:13px;color:var(--parch)}
#prog,#profile{display:none;height:100%}
#prog iframe,#profile iframe{width:100%;height:100%;border:0;background:var(--indigo-night)}
#library,#settings,#leaderboard,#admin,#priorities{display:none;height:100%;overflow-y:auto}
/* ===== Feed: one idea per screen, swipe up for the next; Path tab = the order behind it ===== */
#feed{display:none;height:100%;flex-direction:column;min-height:0}
.fd-tabs{display:flex;gap:4px;justify-content:center;padding:10px 12px 6px;flex:none}
.fd-head{flex:none;padding:14px 16px 4px}
.fd-head h2{margin:0 auto 2px;max-width:600px;font-family:var(--f-display);font-weight:700;font-size:26px;color:var(--parch);line-height:1.1}
.fd-head p{margin:0 auto;max-width:600px;font:14px/1.5 var(--f-body);color:var(--parch-dim)}
/* these pages are a left-aligned column of 760px, and their first line belongs to it */
body:not([data-rail="feed"]) .fd-head{padding-top:18px}
body:not([data-rail="feed"]) :is(.fd-head h2,.fd-head p){max-width:760px}
@media(max-width:900px){   /* phone: title and links on one line, so the card keeps its room */
 body[data-rail="feed"] .fd-head{display:flex;flex-wrap:wrap;align-items:baseline;gap:0 14px;padding-top:10px}
 body[data-rail="feed"] .fd-head h2,body[data-rail="feed"] .fd-head p{margin:0}
 body[data-rail="feed"] .fd-lead{display:none}
}
.fd-head a,.fd-empty a{color:var(--gold-bright);text-decoration:underline;text-underline-offset:3px;white-space:nowrap}
.fd-tab{min-height:38px;padding:7px 18px;border-radius:var(--r-pill);border:1px solid var(--line-soft);background:none;
  color:var(--parch-dim);font:500 14px var(--f-title);letter-spacing:.04em;cursor:pointer}
.fd-tab[aria-selected=true]{border-color:var(--gold);color:var(--gold-bright);background:rgba(231,182,75,.08)}
.fd-tab:focus-visible,.fd-btn:focus-visible,.fd-opt:focus-visible{outline:2px solid var(--peacock-bright);outline-offset:2px}
.feedlist{flex:1;min-height:0;overflow-y:auto;scroll-snap-type:y mandatory;overscroll-behavior:contain;scrollbar-width:none}
.feedlist::-webkit-scrollbar{display:none}
.fcard{height:100%;scroll-snap-align:start;scroll-snap-stop:always;display:flex;align-items:center;justify-content:center;padding:10px 14px}
.fc-in > *{flex-shrink:0}
.fc-in{width:min(600px,100%);max-height:100%;display:flex;flex-direction:column;gap:12px;overflow-y:auto;
  padding:16px 16px 0;border-radius:var(--r-lg);border:1px solid var(--line-gold);
  background:linear-gradient(180deg,rgba(16,21,40,.92),rgba(10,13,28,.96));box-shadow:0 18px 40px -18px rgba(0,0,0,.75)}
.fc-media{position:relative;width:100%;aspect-ratio:16/9;max-height:min(34vh,300px);border-radius:var(--r-md);overflow:hidden;background:#000;flex:none}
.fc-media img,.fc-media iframe{position:absolute;inset:0;width:100%;height:100%;border:0;object-fit:cover}
.fc-play{position:absolute;inset:0;display:grid;place-items:center;background:linear-gradient(0deg,rgba(0,0,0,.55),rgba(0,0,0,.05));
  border:0;cursor:pointer;color:#fff}
.fc-play span{display:grid;place-items:center;width:64px;height:64px;border-radius:50%;background:rgba(10,13,28,.78);
  border:1px solid var(--gold);box-shadow:0 8px 24px -8px rgba(0,0,0,.8);transition:transform .2s var(--ease)}
@media(hover:hover) and (pointer:fine){.fc-play:hover span{transform:scale(calc(1 + .06*var(--mv)))}}
.fc-clip{position:absolute;left:10px;bottom:10px;padding:3px 9px;border-radius:var(--r-pill);background:rgba(10,13,28,.82);
  color:var(--parch);font:500 12px var(--f-mono);font-variant-numeric:tabular-nums}
.fc-why{display:flex;flex-wrap:wrap;gap:6px}
.fc-chip{padding:3px 10px;border-radius:var(--r-pill);font:500 12.5px var(--f-body);color:var(--peacock-bright);
  border:1px solid rgba(87,211,206,.35);background:rgba(46,163,160,.08)}
.fc-chip.skill{color:var(--gold-bright);border-color:var(--line-gold);background:rgba(231,182,75,.07)}
.fc-hook{margin:0;font:600 clamp(20px,2.6vw,25px)/1.25 var(--f-title);color:var(--parch);text-wrap:balance}
.fc-idea{margin:0;color:var(--parch-dim);font-size:16px;line-height:1.6;max-width:62ch}
.fc-idea.clamp{display:-webkit-box;-webkit-line-clamp:4;-webkit-box-orient:vertical;overflow:hidden}
.fc-more{align-self:flex-start;margin:-13px 0 -7px;padding:9px 0;border:0;background:none;color:var(--gold);font:500 14px var(--f-body);cursor:pointer;text-decoration:underline;text-underline-offset:3px}
.fc-meta{color:var(--parch-mute);font-size:13.5px}
.fc-check{display:flex;flex-direction:column;gap:8px;padding-top:4px}
.fc-q{font:600 16.5px/1.45 var(--f-body);color:var(--parch)}
.fd-opt{min-height:44px;text-align:left;padding:10px 14px;border-radius:var(--r-md);border:1px solid var(--line-soft);
  background:rgba(255,255,255,.02);color:var(--parch);font:15px/1.4 var(--f-body);cursor:pointer;transition:var(--t-ui)}
.fd-opt:hover:not(:disabled){border-color:var(--gold)}
.fd-opt.right{border-color:var(--forest-lit);background:rgba(82,160,97,.16)}
.fd-opt.wrong{border-color:var(--vermilion);background:rgba(214,59,42,.12)}
.fd-opt:disabled{cursor:default;color:var(--parch);opacity:1}
.fc-check.done .fd-opt:not(.right):not(.wrong){opacity:.5}
.fc-explain{color:var(--parch-dim);font-size:15px;line-height:1.55}
.fc-explain b{color:var(--forest-lit)}.fc-explain b.no{color:var(--vermilion-glow)}
.fc-actions{position:sticky;bottom:0;display:flex;flex-wrap:wrap;gap:8px;margin-top:auto;padding:10px 0 16px;
  background:#0b0f20;box-shadow:0 -14px 16px -10px #0b0f20}
.fd-btn{display:inline-flex;align-items:center;gap:7px;min-height:44px;padding:9px 15px;border-radius:var(--r-pill);
  border:1px solid var(--line-gold);background:none;color:var(--parch);font:500 14.5px var(--f-body);cursor:pointer;text-decoration:none}
.fd-btn.primary{background:linear-gradient(180deg,var(--gold-bright),var(--gold));color:#2a1c07;border-color:var(--gold);font-weight:600}
.fd-btn:hover{border-color:var(--gold-bright)}
.fd-btn.on{color:var(--gold-bright);border-color:var(--gold)}
.fc-actions .fd-btn{padding:9px 13px}   /* the five buttons stay on one row */
.fc-explain{scroll-margin-bottom:90px}   /* clear of the buttons stuck to the bottom */
.fc-end{text-align:center;align-items:center}
.fc-end .fc-hook{font-family:var(--f-display);letter-spacing:.03em}
.fd-empty{margin:auto;max-width:34em;padding:24px;text-align:center;color:var(--parch-dim);line-height:1.6}
/* Path tab */
.pathv{flex:1;min-height:0;overflow-y:auto;padding:8px 16px 40px}
.pathv section{max-width:760px;margin:0 auto 26px}
.pathv h3{margin:0 0 10px;font:600 18px var(--f-title);color:var(--gold-bright)}
.pv-sub{margin:-4px 0 12px;color:var(--parch-mute);font-size:14px}
.pv-row{display:flex;gap:12px;align-items:baseline;padding:10px 0;border-bottom:1px solid var(--line-soft)}
.pv-rank{flex:none;width:2.2em;color:var(--gold);font:600 14px var(--f-mono);font-variant-numeric:tabular-nums}
.pv-main{flex:1;min-width:0}
.pv-name{color:var(--parch);font-weight:600}
.pv-why{color:var(--parch-dim);font-size:14px;line-height:1.5}
.pv-side{flex:none;color:var(--parch-mute);font-size:13px;font-variant-numeric:tabular-nums}
@media (max-width:560px){.pv-row{flex-wrap:wrap}.pv-main{flex-basis:calc(100% - 3em)}.pv-side{margin-left:2.2em;margin-top:-4px}
  .fd-btn{padding:9px 12px}}
.pv-modes{display:flex;flex-wrap:wrap;gap:8px}
.pv-topics{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-top:12px}
.pv-tl{font:14px/1.4 var(--f-body);color:var(--parch-dim);margin-right:4px}
.pv-topic{min-width:44px;min-height:40px;padding:8px 14px;border-radius:var(--r-md);border:1px solid var(--line-soft);background:none;color:var(--parch);cursor:pointer;font:14px var(--f-body)}
.pv-topic[aria-pressed="true"]{border-color:var(--gold);color:var(--gold-bright)}
@media (max-width:520px){.pv-tl{flex-basis:100%;margin-right:0}}   /* phones: label above, the four choices on one row */
.pv-mode{flex:1 1 200px;text-align:left;padding:12px 14px;border-radius:var(--r-md);border:1px solid var(--line-soft);background:none;color:var(--parch);cursor:pointer;font:14px/1.45 var(--f-body)}
.pv-mode b{display:block;font:600 15px var(--f-title);color:var(--parch)}
.pv-mode[aria-pressed=true]{border-color:var(--gold);background:rgba(231,182,75,.07)}
.pv-add{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
.pv-add select,.pv-add input{min-height:40px;padding:8px 10px;border-radius:var(--r-sm);border:1px solid var(--line-soft);background:rgba(10,13,28,.7);color:var(--parch);font:14px var(--f-body)}
.pv-add input{flex:1 1 180px}
.pv-err{color:var(--vermilion-glow);font-size:14px;margin-top:6px}
.pv-said{color:var(--parch-dim);font-size:14px;margin:6px 0 10px}
.pv-warn{color:var(--gold-bright)}
.pv-name a{color:inherit;text-decoration:underline;text-decoration-color:var(--line-gold);text-underline-offset:3px}
.pv-name a:hover{color:var(--gold-bright)}
.pv-group summary{display:flex;align-items:center;justify-content:space-between;gap:12px;min-height:44px;cursor:pointer;color:var(--parch);font-weight:600;border-bottom:1px solid var(--line-soft)}
.pv-group summary::before{content:"▸";color:var(--gold);font-size:12px;margin-right:-2px}
.pv-group[open] summary::before{content:"▾"}
.pv-group summary .pv-side{margin:0 0 0 auto;font-weight:400}
.pv-stop{flex:none;min-height:44px;padding:4px 0 4px 8px;background:none;border:0;color:var(--parch-mute);font:13px var(--f-body);text-decoration:underline;text-underline-offset:3px;cursor:pointer}
.pv-stop:hover{color:var(--parch)}
.pj-ways{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px;margin-bottom:14px}
.pj-ways button{display:block;text-align:left;padding:14px 16px;min-height:44px;border:1px solid var(--line);border-radius:10px;background:none;color:var(--parch);font:15px/1.45 var(--f-body);cursor:pointer}
.pj-ways button:hover{border-color:var(--gold)}
.pj-ways b{display:block;margin-bottom:3px}
.pj-ways span{color:var(--parch-mute);font-size:14px}
.pv-group .pv-row{align-items:center;flex-wrap:nowrap;padding:3px 0}
.pv-group .pv-side{margin-left:0;margin-top:0}
.pv-topics + .pv-sub{margin-top:10px}
/* what you've learned from: the list, and the note dialog */
.pv-note{flex:none;min-height:44px;padding:4px 0 4px 10px;background:none;border:0;color:var(--gold);font:500 13.5px var(--f-body);text-decoration:underline;text-underline-offset:3px;cursor:pointer}
.pv-note:hover{color:var(--gold-bright)}
.ln-row{display:block;width:100%;text-align:left;padding:13px 0;background:none;border:0;border-bottom:1px solid var(--line-soft);color:var(--parch);cursor:pointer;font:15px/1.5 var(--f-body)}
.ln-row b{display:block;font-weight:600}.ln-row:hover b{color:var(--gold-bright)}
.ln-row span{display:block;color:var(--parch-dim);font-size:14px}
.ln-row .ln-tag,.ln-tag{display:inline-block;margin:0 8px 0 0;color:var(--parch-mute)}
.ln-row .ln-tag.got,.ln-tag.got{color:var(--forest-lit)}.ln-row .ln-tag.partly,.ln-tag.partly{color:var(--gold-bright)}.ln-row .ln-tag.lost,.ln-tag.lost{color:var(--vermilion-glow)}
#pjsrc + .pv-sub{margin-top:12px}
#pvnext > .pv-sub{margin-top:12px}
#lndlg{width:min(640px,calc(100vw - 20px));max-width:none;max-height:min(88dvh,900px);padding:0;border:1px solid var(--line-gold);border-radius:var(--r-md);background:#0d1224;color:var(--parch);overflow:hidden}
#lndlg[open]{display:flex;flex-direction:column}
#lndlg::backdrop{background:rgba(4,6,14,.72)}
.ln-top{display:flex;align-items:flex-start;gap:12px;padding:16px 18px 10px;flex:none}
.ln-top h3{flex:1;margin:0;font:600 19px/1.3 var(--f-title);overflow-wrap:anywhere}
.ln-x{flex:none;width:44px;height:44px;margin:-8px -10px 0 0;border:0;background:none;color:var(--parch-dim);font-size:22px;cursor:pointer}
.ln-body{padding:0 18px 14px;overflow-y:auto;flex:1;min-height:0;font:15px/1.6 var(--f-body)}
.ln-body h4{margin:18px 0 6px;font:600 15px var(--f-title);color:var(--gold-bright)}
.ln-body p{margin:0 0 8px;color:var(--parch-dim);overflow-wrap:anywhere}.ln-body ul{margin:0;padding-left:20px;color:var(--parch-dim)}.ln-body li{margin-bottom:4px}
.ln-body a{color:var(--gold-bright)}
.ln-body label{display:block;margin:16px 0 6px;font-weight:600}
.ln-body textarea{width:100%;box-sizing:border-box;min-height:84px;padding:10px 12px;border:1px solid var(--line-soft);border-radius:var(--r-sm);background:rgba(10,13,28,.7);color:var(--parch);font:16px/1.5 var(--f-body);resize:vertical}
.ln-body textarea:focus-visible,.ln-lv button:focus-visible{outline:2px solid var(--peacock-bright);outline-offset:1px}
.ln-lv{display:flex;flex-wrap:wrap;gap:8px}
.ln-lv button{flex:1 1 84px;min-height:44px;padding:8px 12px;border:1px solid var(--line-soft);border-radius:var(--r-md);background:none;color:var(--parch);font:15px var(--f-body);cursor:pointer}
.ln-lv button[aria-pressed=true]{border-color:var(--gold);color:var(--gold-bright);background:rgba(231,182,75,.08)}
.ln-foot{display:flex;flex-wrap:wrap;gap:8px;padding:12px 18px 16px;border-top:1px solid var(--line-soft);flex:none}
.ln-foot .pv-err{flex-basis:100%;margin:0}
.ln-q{padding:14px 0;border-top:1px solid var(--line-soft);display:flex;flex-direction:column;gap:8px}
.ln-q:first-of-type{border-top:0}
.ln-sure{display:flex;flex-wrap:wrap;align-items:center;gap:6px;color:var(--parch-dim);font-size:14px}
.ln-sure button{min-height:44px;padding:4px 12px;border:1px solid var(--line-soft);border-radius:var(--r-pill);background:none;color:var(--parch-dim);font:14px var(--f-body);cursor:pointer}
.ln-sure button[aria-pressed=true]{border-color:var(--gold);color:var(--gold-bright)}
/* open source: issues, their steps, merged work */
.pathv section>p a{color:var(--gold-bright);text-underline-offset:3px;overflow-wrap:anywhere}
.pathv section>p{margin:0 0 12px;color:var(--parch-dim);font:15px/1.6 var(--f-body)}
.os-item{padding:16px 0;border-bottom:1px solid var(--line-soft)}
.os-item h4{margin:2px 0 6px;font:600 17px/1.35 var(--f-title);overflow-wrap:anywhere}
.os-item h4 a{color:var(--parch);text-decoration:underline;text-decoration-color:var(--line-gold);text-underline-offset:3px}
.os-item h4 a:hover{color:var(--gold-bright)}
.os-item p{margin:0 0 8px;color:var(--parch-dim);font:15px/1.6 var(--f-body);overflow-wrap:anywhere}
.os-item p.pv-why{font-size:14px}.os-item p.pv-warn{color:var(--gold-bright)}
.os-acts{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
.os-acts a.fd-btn{text-decoration:none}
.os-steps{display:flex;flex-wrap:wrap;gap:4px 18px;margin:0 0 6px;padding-left:20px;font:14px/1.7 var(--f-body);color:var(--parch-mute)}
.os-steps li{margin-right:10px}.os-steps .done{color:var(--forest-lit)}.os-steps .now{color:var(--gold-bright);font-weight:600}
.pv-group .pv-row.os-repo{padding:10px 0}
.ln-body input{width:100%;box-sizing:border-box;min-height:44px;padding:8px 12px;border:1px solid var(--line-soft);border-radius:var(--r-sm);background:rgba(10,13,28,.7);color:var(--parch);font:16px var(--f-body)}
@media (max-width:560px){.pv-add select,.pv-add input[name=ref]{flex:1 1 100%}}
.admin-wrap{padding:26px 26px 60px;max-width:820px;margin:0 auto}
.admin-wrap .stitle{font-family:var(--f-title);font-size:22px;color:var(--gold-bright);margin-bottom:4px}
.admin-wrap .ssub{font-family:var(--f-body);font-size:13.5px;color:var(--parch-dim);margin-bottom:20px}
.pendrow{display:flex;align-items:center;gap:14px;padding:14px 16px;border:1px solid var(--line-soft);border-radius:10px;background:var(--card-surface);margin-bottom:10px}
.pendrow .pemail{font-family:var(--f-mono);font-size:13.5px;color:var(--parch);font-weight:600}
.pendrow .pwhen{font-family:var(--f-mono);font-size:12px;color:var(--parch-mute);margin-top:3px}
.pendrow .pmeta{flex:1;min-width:0}
.pendrow .pbtns{display:flex;gap:8px;flex:none}
.pendrow .p-approve,.pendrow .p-reject{font-family:var(--f-mono);font-size:12px;padding:7px 14px;border-radius:7px;cursor:pointer;border:1px solid var(--line-gold);background:rgba(231,182,75,.1);color:var(--gold-bright)}
.pendrow .p-reject{border-color:var(--vermilion-deep);background:rgba(214,59,42,.1);color:var(--vermilion-glow)}
.admin-empty{padding:40px;text-align:center;color:var(--parch-dim);font-family:var(--f-body)}
/* settings screen (template K) — setrows + toggles */
.settings{padding:26px 26px 60px;max-width:720px;margin:0 auto}
.settings .stitle{font-family:var(--f-display);font-weight:700;font-size:24px;color:var(--parch);margin-bottom:4px}
.settings .ssub{font-family:var(--f-serif);font-style:italic;font-size:14px;color:var(--parch-dim);margin-bottom:16px}
/* group the rows under a titled section on a faint carved panel so the page reads as a crafted
   surface, not a few rows floating in a void. Purely structural — no new settings. */
.set-sec{margin-top:8px;padding:6px 18px 10px;border:1px solid var(--line-soft);border-radius:var(--r-lg);
  background:linear-gradient(160deg,rgba(35,29,24,.34),rgba(10,14,26,.42));box-shadow:var(--panel-inner-lift)}
.set-sechd{font-family:var(--f-mono);font-size:12px;letter-spacing:.24em;text-transform:uppercase;
  color:var(--gold);opacity:.8;display:flex;align-items:center;gap:10px;margin:12px 2px 2px}
.set-sechd::after{content:"";flex:1;height:1px;background:linear-gradient(90deg,var(--line-gold),transparent)}
/* ornamental closing rule — a centred gold diamond on a hairline, the same motif as the arena */
.set-foot{display:flex;align-items:center;justify-content:center;margin:26px auto 0;max-width:420px;position:relative}
.set-foot::before,.set-foot::after{content:"";height:1px;flex:1;background:linear-gradient(90deg,transparent,var(--line-gold))}
.set-foot::after{background:linear-gradient(90deg,var(--line-gold),transparent)}
.set-foot-glyph{color:var(--gold);opacity:.7;font-size:13px;padding:0 14px}
.setrow[hidden]{display:none}
.setrow{display:flex;align-items:center;gap:18px;padding:18px 4px;border-bottom:1px solid var(--line-soft)}
.setrow:last-child{border-bottom:0}
.setrow .si{flex:1}
.setrow .st{font-family:var(--f-title);font-size:16px;color:var(--parch)}
.setrow .sd{font-family:var(--f-body);font-size:13px;color:var(--parch-dim);margin-top:2px}
.toggle{width:52px;height:28px;border-radius:var(--r-pill);background:rgba(6,9,20,.7);border:1px solid var(--line-gold);position:relative;flex:none;cursor:pointer}
.toggle.on{background:linear-gradient(90deg,var(--gold-deep),var(--gold));border-color:var(--gold)}
.toggle i{position:absolute;top:2px;left:2px;width:22px;height:22px;border-radius:50%;background:var(--parch);transition:transform var(--dur-2) var(--ease),background-color var(--dur-2) ease}
.toggle.on i{transform:translateX(24px);background:#2a1c07}
.toggle.danger.on{background:linear-gradient(90deg,var(--vermilion-deep),var(--vermilion));border-color:var(--vermilion)}
.setrow select{background:rgba(6,9,20,.7);color:var(--parch);border:1px solid var(--line-gold);border-radius:5px;padding:8px 11px;font-family:var(--f-mono);font-size:12px;cursor:pointer}
.setrow select:disabled{opacity:.5}
/* MOBILE (phones): stack each setting's label ABOVE a full-width control so the Provider
   dropdown never collapses the label into a skinny column or overflows off the right edge.
   Desktop keeps the inline label|control row (rule above). */
@media(max-width:560px){
 .setrow{flex-direction:column;align-items:stretch;gap:12px;padding:16px 2px}
 .setrow .si{flex:none}
 .setrow select{width:100%;font-size:16px;padding:12px 12px;min-height:44px}   /* 16px stops iOS zoom */
 .setrow .toggle{align-self:flex-start}     /* toggles read fine at their own size, left-aligned */
 .lb-set .lb-set-top{flex-direction:column;align-items:stretch;gap:12px}
}
/* Settings → Leaderboard section: handle input + join/leave + note */
.lb-set{display:flex;flex-direction:column;gap:12px;padding:18px 4px;border-bottom:1px solid var(--line-soft)}
.lb-set .lb-set-top{display:flex;align-items:flex-start;gap:18px}
.lb-set .lb-set-top .si{flex:1}
.lb-set-controls{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.lb-set-controls input{background:rgba(6,9,20,.7);color:var(--parch);border:1px solid var(--line-gold);border-radius:5px;
  padding:9px 12px;font-family:var(--f-mono);font-size:13px;min-width:180px}
.lb-set-controls input:focus{outline:none;border-color:var(--gold)}
.lb-btn{font-family:var(--f-title);font-size:14px;padding:9px 18px;border-radius:6px;border:1px solid var(--gold-deep);
  background:linear-gradient(180deg,rgba(231,182,75,.18),rgba(20,15,10,.7));color:var(--gold-bright);cursor:pointer}
@media(hover:hover) and (pointer:fine){.lb-btn:hover{border-color:var(--gold);background:linear-gradient(180deg,rgba(231,182,75,.28),rgba(20,15,10,.7))}}
.lb-btn.leave{border-color:var(--vermilion-deep);color:var(--vermilion-glow);background:rgba(143,35,24,.14)}
.lb-set .lb-note{font-family:var(--f-serif);font-style:italic;font-size:13px;color:var(--parch-dim)}
.lb-set .lb-err{font-family:var(--f-mono);font-size:12px;color:var(--vermilion-glow);min-height:1em}
.lb-set .lb-ok{color:var(--forest-lit)}

/* Leaderboard view (deployed only) — forest/award-tier styling */
.lb-wrap{padding:26px 26px 60px;max-width:1080px;margin:0 auto}
/* Priorities page: Now / Next / Later / Paused columns of pillars */
.pr-wrap{padding:26px 26px 60px;max-width:1180px;margin:0 auto}
.pr-wrap .lb-head{justify-content:space-between;align-items:center}
.pr-suggest{font-family:var(--f-title);font-size:14px;color:#1a1206;background:linear-gradient(180deg,var(--gold-bright),var(--gold));border:none;border-radius:8px;padding:10px 16px;cursor:pointer;min-height:40px}
.pr-goals{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:10px;margin-top:14px}
.pr-goal{border:1px solid var(--line-soft);border-radius:8px;padding:10px 12px;background:rgba(6,9,20,.35);display:flex;flex-direction:column;gap:4px}
.pr-goal .pr-h{font-family:var(--f-mono);font-size:12px;letter-spacing:.16em;text-transform:uppercase;color:var(--gold-bright)}
.pr-goal .pr-gt{font-family:var(--f-body);font-size:13px;color:var(--parch-dim);display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.pr-goal.vision{grid-column:1/-1;border-color:var(--gold-deep);background:rgba(231,182,75,.05)}
.pr-goal.vision .pr-gt{-webkit-line-clamp:unset;color:var(--parch)}
.pr-goal .pr-gd{font-family:var(--f-mono);font-size:12px;color:var(--parch-mute)}
.pr-cols{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;margin-top:18px}
.pr-col{min-width:0;background:var(--card-surface);border:1px solid var(--line-soft);border-radius:10px;padding:12px;min-height:120px}
.pr-col h3{font-family:var(--f-mono);font-size:12px;letter-spacing:.18em;text-transform:uppercase;color:var(--gold-bright);margin:2px 4px 10px}
.pr-col h3 small{display:block;font-family:var(--f-serif);font-style:italic;letter-spacing:0;text-transform:none;color:var(--parch-dim);font-size:12px;margin-top:3px}
.pr-item{border:1px solid var(--line-soft);border-radius:8px;padding:9px 10px;margin-bottom:8px;background:rgba(6,9,20,.35);display:flex;flex-direction:column}
.pr-item .pr-name{font-family:var(--f-title);font-size:14px;color:var(--parch)}
.pr-item .pr-sub{font-family:var(--f-mono);font-size:12px;color:var(--parch-mute);margin-top:2px}
.pr-item .pr-note{font-family:var(--f-body);font-size:12.5px;line-height:1.45;color:var(--parch-dim);margin-top:5px}
.pr-item .pr-warn{font-family:var(--f-serif);font-style:italic;font-size:12.5px;color:var(--vermilion-glow);margin-top:5px}
.pr-item .pr-acts{position:relative;display:flex;gap:6px;margin-top:auto;padding-top:9px}
.pr-item .pr-acts .pr-to{padding:4px 12px;margin-right:auto}
.pr-item .pr-acts button:disabled{opacity:.4;cursor:default}
.pr-menu{position:absolute;left:0;top:calc(100% + 6px);z-index:30;min-width:180px;padding:6px;display:flex;flex-direction:column;background:#0d1124;border:1px solid var(--line-gold);border-radius:10px;box-shadow:0 18px 44px -14px rgba(0,0,0,.85);transform-origin:30px 0}
.pr-menu.up{top:auto;bottom:calc(100% + 2px);transform-origin:30px 100%}
.pr-item .pr-acts .pr-menu button{border:0;padding:8px 12px 8px 30px;text-align:left;font:15px var(--f-body);color:var(--parch);position:relative}
.pr-item .pr-acts .pr-menu button:focus-visible,.pr-item .pr-acts .pr-menu button:hover{background:rgba(231,182,75,.1);color:var(--gold-bright);outline:none}
.pr-item .pr-menu button[aria-checked="true"]::before{content:"✓";position:absolute;left:11px;color:var(--gold)}
.pr-msg{font:14px var(--f-body);color:var(--vermilion-glow)}
.pr-item .pr-acts button{font-family:var(--f-mono);font-size:12px;color:var(--parch-dim);background:none;border:1px solid var(--line-soft);border-radius:5px;padding:4px 7px;cursor:pointer;min-height:34px;min-width:34px}
.pr-item .pr-acts button:not(:disabled):hover{color:var(--gold-bright);border-color:var(--gold-deep)}
.pr-empty{font-family:var(--f-serif);font-style:italic;font-size:13px;color:var(--parch-mute);padding:4px}
.pr-unset{margin-top:18px}
.pr-unset summary{padding:9px 0;cursor:pointer;font-family:var(--f-mono);font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:var(--parch-dim)}
.pr-unset .pr-cols{grid-template-columns:repeat(auto-fill,minmax(230px,1fr));grid-auto-rows:1fr;gap:12px}
.pr-unset .pr-item{margin-bottom:0}
@media(max-width:900px){.pr-cols{grid-template-columns:1fr}.pr-item .pr-acts button{min-height:44px;min-width:44px}}
@media(pointer:coarse){.pr-item .pr-acts button{min-height:44px;min-width:44px}}
.lb-head{display:flex;align-items:flex-end;gap:14px;margin-bottom:6px;flex-wrap:wrap}
.lb-head .lb-title{font-family:var(--f-display);font-weight:700;font-size:26px;color:var(--parch);line-height:1.1}
.lb-head .lb-sub{font-family:var(--f-serif);font-style:italic;font-size:15px;color:var(--parch-dim)}
.lb-banner{display:flex;align-items:center;gap:12px;margin:16px 0;padding:14px 18px;border-radius:9px;
  border:1px solid var(--gold-deep);background:var(--hero-aura),linear-gradient(100deg,rgba(46,38,30,.7),rgba(12,10,20,.82));
  box-shadow:var(--panel-inner-lift)}
.lb-banner .lb-rank-n{font-family:var(--f-display);font-weight:800;font-size:22px;color:var(--gold-bright)}
.lb-banner.cta{border-left:3px solid var(--gold);cursor:pointer}
.lb-banner.cta:hover{border-color:var(--gold)}
.lb-banner .lb-cta-link{margin-left:auto;font-family:var(--f-mono);font-size:12px;color:var(--gold-bright);text-decoration:underline}
.lb-tablewrap{border:1px solid var(--line-soft);border-radius:10px;overflow:auto;background:var(--card-surface);box-shadow:var(--card-lift)}
table.lb{width:100%;border-collapse:collapse;border-spacing:0;min-width:760px}
table.lb th{font-family:var(--f-mono);font-size:12px;letter-spacing:.05em;text-transform:uppercase;color:var(--parch-mute);
  text-align:right;padding:12px 14px;border-bottom:1px solid var(--line-gold);cursor:pointer;white-space:nowrap;user-select:none}
table.lb th.tl{text-align:left}
table.lb th:hover{color:var(--gold-bright)}
table.lb th .arrow{color:var(--gold-bright);font-size:9px}
table.lb td{font-family:var(--f-mono);font-size:13px;color:var(--parch-dim);text-align:right;padding:11px 14px;
  border-bottom:1px solid var(--line-soft);white-space:nowrap;font-variant-numeric:tabular-nums}
table.lb td.tl{text-align:left}
table.lb tr:last-child td{border-bottom:0}
table.lb .lb-rank{color:var(--parch-mute);width:48px}
table.lb .lb-handle{font-family:var(--f-title);font-size:15px;color:var(--parch)}
table.lb tr.me{background:linear-gradient(90deg,rgba(231,182,75,.14),rgba(231,182,75,.03))}
table.lb tr.me td{color:var(--parch)}
table.lb tr.me .lb-handle{color:var(--gold-bright)}
table.lb tr.me .lb-handle::after{content:"you";font-family:var(--f-mono);font-size:12px;letter-spacing:.08em;
  margin-left:8px;padding:2px 6px;border-radius:4px;border:1px solid var(--gold-deep);color:var(--gold-bright);vertical-align:middle}
/* prestige styling on the Unassisted-skill column — the honesty flex */
table.lb .lb-unassist{color:var(--peacock-bright);font-weight:600}
table.lb th.lb-unassist{color:var(--peacock-bright)}
table.lb .lb-score{color:var(--gold-bright);font-weight:600}
table.lb th.lb-score{color:var(--gold-bright)}
.lb-tip{position:relative;display:inline-flex;align-items:center;gap:4px}
.lb-tip .lb-tip-mark{width:14px;height:14px;border-radius:50%;border:1px solid var(--gold-deep);color:var(--gold-bright);
  font-size:12px;display:inline-flex;align-items:center;justify-content:center;font-style:normal}
/* fixed, placed by lbTip(): inside the scrolling table box it was clipped and added a scroll area */
.lb-tip .lb-tip-body{position:fixed;top:0;left:0;width:260px;max-width:calc(100vw - 16px);background:linear-gradient(180deg,var(--stone-warm),var(--stone-dark));
  border:1px solid var(--gold-deep);border-radius:8px;padding:11px 13px;font-family:var(--f-body);font-size:12px;
  color:var(--parch);line-height:1.5;text-align:left;text-transform:none;letter-spacing:0;box-shadow:var(--sh-deep);
  opacity:0;visibility:hidden;transition:opacity .15s;z-index:60;white-space:normal;font-weight:400}
.lb-tip:hover .lb-tip-body,.lb-tip:focus-within .lb-tip-body{opacity:1;visibility:visible}
.lb-empty{padding:40px 20px;text-align:center;font-family:var(--f-serif);font-style:italic;font-size:15px;color:var(--parch-dim)}
/* reduced-motion: still the celebratory/ambient animations (respects the toggle + OS) */
/* manual toggle OR OS media query → still every animation, including pseudo-elements
   (the celebratory/ambient keyframes winpop/bloom/sheen/dpulse/slowspin/pop/#achtoast::after
   ride on elements + ::before/::after, so gate all three). */
body.calm-motion *,body.calm-motion *::before,body.calm-motion *::after{animation:none !important}
@media(prefers-reduced-motion:reduce){*,*::before,*::after{animation:none !important}}
/* Artifacts Library — the Scriptorium (template F) */
.lib-sep{width:1px;height:16px;background:currentColor;opacity:.3;display:inline-block}
.lib{padding:26px 26px 60px;width:100%;min-width:0;max-width:1080px;margin:0 auto}
.lib-top{display:flex;align-items:center;gap:14px;margin-bottom:20px;flex-wrap:wrap}
.lib-top .lt-title{font-family:var(--f-display);font-weight:700;font-size:26px;color:var(--parch);line-height:1.1}
.lib-top .lt-sub{font-family:var(--f-serif);font-style:italic;font-size:15px;color:var(--parch-dim)}
.lib-import{font-family:var(--f-body);font-size:14px;color:var(--gold-bright);background:rgba(231,182,75,.08);border:1px solid var(--line-gold);border-radius:999px;padding:8px 16px;cursor:pointer;margin-right:10px;white-space:nowrap}
.lib-import:hover{border-color:var(--gold)}
.lib-search{flex:1;min-width:220px;position:relative}
.lib-search input{width:100%;background:rgba(6,9,20,.6);border:1px solid var(--line-gold);border-radius:6px;color:var(--parch);
 padding:11px 38px 11px 14px;font-family:var(--f-body);font-size:14px;outline:none}
.lib-search input:focus{border-color:var(--gold)}
.lib-search .ls-ic{position:absolute;right:12px;top:11px;color:var(--gold)}
.lib-filters{display:flex;align-items:center;gap:8px;margin-bottom:16px;flex-wrap:wrap}
.lib-group-toggle{display:inline-flex;gap:6px}
.lib-gap{flex:1}
@media(max-width:560px){.lib-gap{flex-basis:100%}.lib-sep{display:none}}   /* a new line: sorting is not one more filter */
.lib-pill{font-family:var(--f-mono);font-size:12px;letter-spacing:.04em;color:var(--parch-dim);background:rgba(6,9,20,.5);
 border:1px solid var(--line-soft);border-radius:999px;padding:7px 14px;cursor:pointer;transition:var(--t-ui)}
.lib-pill:hover{color:var(--gold-bright)} .lib-pill.on{color:var(--gold-bright);border-color:var(--gold-deep);background:rgba(231,182,75,.1)}
.lib-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;grid-auto-rows:1fr}
@media(max-width:1180px) and (min-width:901px){.lib-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:900px){.lib-grid{grid-template-columns:minmax(0,1fr)}}
/* artifacts grouped by pillar */
.lib-groups{display:flex;flex-direction:column;gap:26px}
.lib-pgroup .lib-grid{margin-top:10px}
.lib-phead{display:flex;align-items:center;gap:10px;padding-bottom:6px;border-bottom:1px solid var(--line-soft)}
.lib-phead .lp-name{font-family:var(--f-display);font-size:16px;letter-spacing:.01em;color:var(--parch)}
.lib-phead .lp-n{font-family:var(--f-mono);font-size:12px;color:var(--gold-deep);border:1px solid var(--line-gold);border-radius:20px;padding:1px 8px}
.artcard{position:relative;padding:18px 20px;display:flex;flex-direction:column;gap:8px;cursor:pointer;
 border:1px solid rgba(231,182,75,.22);border-radius:var(--r-md);
 background:linear-gradient(168deg,rgba(46,38,30,.72) 0%,rgba(28,26,42,.7) 34%,rgba(13,14,28,.82) 100%);
 box-shadow:inset 0 1px 0 rgba(247,217,138,.14),0 20px 44px -30px rgba(0,0,0,.7),0 3px 10px -6px rgba(0,0,0,.5);transition:var(--t-ui)}
@media(hover:hover) and (pointer:fine){.artcard:hover{border-color:rgba(231,182,75,.4);box-shadow:inset 0 1px 0 rgba(247,217,138,.2),0 14px 34px -16px rgba(231,182,75,.4),0 20px 44px -28px rgba(0,0,0,.75)}}
.artcard.feat{grid-row:span 2;background:linear-gradient(165deg,rgba(35,29,24,.92),rgba(12,10,20,.94))}
.artcard .atype{font-family:var(--f-mono);font-size:12px;letter-spacing:.12em;text-transform:uppercase;display:inline-flex;gap:6px;align-items:center}
.artcard .atype.markdown{color:var(--peacock-bright)}.artcard .atype.code{color:var(--gold-bright)}.artcard .atype.html{color:var(--forest-lit)}.artcard .atype.viz{color:var(--vermilion-glow)}
.artcard h4{font-family:var(--f-title);font-size:17px;color:var(--parch);margin:2px 0}
.artcard p{font-family:var(--f-body);font-size:13px;color:var(--parch-dim);margin:0;line-height:1.5;
 display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.artcard .ameta{font-family:var(--f-mono);font-size:12px;color:var(--parch-mute);margin-top:auto;padding-top:8px;letter-spacing:.04em;display:flex;gap:12px;flex-wrap:wrap}
.artcard .apin{position:absolute;top:8px;right:8px;width:36px;height:36px;background:none;border:none;cursor:pointer;font-size:16px;color:var(--parch-mute)}
.artcard .apin.on{color:var(--gold-bright);opacity:1}
.lib-empty{grid-column:1/-1;text-align:center;padding:50px 20px;color:var(--parch-dim);font-family:var(--f-body)}
/* on-theme primary CTA for empty states (Scriptorium / Effectiveness) — warm gold, gentle glow */
.empty-cta-wrap{margin-top:18px}
.empty-cta{font-family:var(--f-title);font-size:14px;letter-spacing:.02em;cursor:pointer;
  color:#2a1c07;background:linear-gradient(180deg,var(--gold-bright),var(--gold) 55%,var(--gold-deep));
  border:1px solid var(--gold-deep);border-radius:var(--r-pill);padding:11px 24px;
  box-shadow:0 8px 22px -10px rgba(231,182,75,.7),inset 0 1px 0 rgba(255,246,223,.5);transition:var(--t-ui)}
@media(hover:hover) and (pointer:fine){.empty-cta:hover{filter:brightness(1.06);box-shadow:0 10px 28px -8px rgba(231,182,75,.85)}}
.lib-newbtn{font-family:var(--f-title);font-size:13px;background:linear-gradient(180deg,var(--gold-bright),var(--gold) 55%,var(--gold-deep));
 color:#2a1c07;border:none;border-radius:4px;padding:10px 18px;font-weight:600;cursor:pointer}
/* ===== Documents: the learner's PDFs, read with notes per page ===== */
.lib-docs{margin-bottom:22px}
.lib-docs .lib-phead{margin-bottom:10px}
.ld-row{display:flex;gap:12px;flex-wrap:wrap}
.ld-card{display:flex;align-items:center;gap:12px;min-width:240px;max-width:360px;flex:1 1 260px;padding:12px 14px;cursor:pointer;
 border:1px solid rgba(231,182,75,.22);border-radius:var(--r-md);background:linear-gradient(168deg,rgba(46,38,30,.6),rgba(13,14,28,.8));
 color:var(--parch);text-align:left;font:inherit;transition:var(--t-ui)}
.ld-card:hover{border-color:rgba(231,182,75,.45)}
.ld-card .ld-ic{flex:none;width:34px;height:42px;border:1px solid var(--gold-deep);border-radius:4px;display:grid;place-items:center;
 font-family:var(--f-mono);font-size:12px;color:var(--gold-bright);background:rgba(231,182,75,.08)}
.ld-card .ld-name{font-family:var(--f-title);font-size:15px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ld-card .ld-meta{font-family:var(--f-mono);font-size:12px;color:var(--parch-mute);letter-spacing:.04em}
.ld-add{border-style:dashed;color:var(--parch-dim);justify-content:center;max-width:220px}
#pdfreader{position:fixed;inset:0;z-index:1100;display:none;background:var(--void,#0a0d1c);flex-direction:column}
#pdfreader.on{display:flex}
.pr-bar{display:flex;align-items:center;gap:12px;padding:10px 16px;border-bottom:1px solid var(--line-gold)}
.pr-bar .pr-title{font-family:var(--f-title);font-size:16px;color:var(--parch);flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.pr-bar a,.pr-bar button{font-family:var(--f-mono);font-size:12px;letter-spacing:.04em;color:var(--parch-dim);background:rgba(6,9,20,.5);
 border:1px solid var(--line-soft);border-radius:999px;padding:7px 14px;cursor:pointer;text-decoration:none;min-height:34px}
.pr-bar a:hover,.pr-bar button:hover{color:var(--gold-bright)}
.pr-body{flex:1;display:grid;grid-template-columns:minmax(0,1fr) 360px;min-height:0}
.pr-body iframe{width:100%;height:100%;border:0;background:#2b2b2b}
.pr-notes{border-left:1px solid var(--line-gold);display:flex;flex-direction:column;min-height:0;padding:14px 16px;gap:12px}
.pr-notes h3{font-family:var(--f-display);font-size:15px;color:var(--parch);margin:0}
.pr-form{display:flex;flex-direction:column;gap:8px}
.pr-form label{font-family:var(--f-mono);font-size:12px;color:var(--parch-dim);display:flex;align-items:center;gap:8px}
.pr-form input,.pr-form textarea{background:rgba(6,9,20,.6);border:1px solid var(--line-gold);border-radius:6px;color:var(--parch);
 font-family:var(--f-body);font-size:15px;padding:8px 10px;outline:none}
.pr-form input{width:80px}
.pr-form textarea{min-height:90px;resize:vertical}
.pr-form input:focus,.pr-form textarea:focus{border-color:var(--gold)}
.pr-form .pr-save{align-self:flex-start}
.pr-list{flex:1;overflow:auto;display:flex;flex-direction:column;gap:10px;min-height:0}
.pr-note{border:1px solid var(--line-soft);border-radius:8px;padding:9px 11px;background:rgba(6,9,20,.45)}
.pr-note .pn-top{display:flex;align-items:center;gap:8px;font-family:var(--f-mono);font-size:12px;color:var(--parch-mute)}
.pr-note .pn-page{color:var(--gold-bright);background:none;border:1px solid var(--line-gold);border-radius:999px;padding:2px 9px;cursor:pointer;font:inherit;min-height:26px}
.pr-note .pn-del{margin-left:auto;background:none;border:none;color:var(--parch-mute);cursor:pointer;font-size:15px;min-width:30px;min-height:30px}
.pr-note .pn-del:hover{color:var(--vermilion-glow)}
.pr-note .pn-text{font-family:var(--f-body);font-size:14px;color:var(--parch);white-space:pre-wrap;margin-top:6px;line-height:1.5}
.pr-empty{font-family:var(--f-body);font-style:italic;color:var(--parch-dim);font-size:14px}
@media(max-width:900px){.pr-body{grid-template-columns:1fr;grid-template-rows:55% 45%}
 .pr-notes{border-left:0;border-top:1px solid var(--line-gold);padding-bottom:calc(14px + env(safe-area-inset-bottom))}}
/* ===== Skill Tree — D's data-driven FOREST MAP (groves on a winding path) =====
   Art lifted from Ekalavya-Template-v2 §4; the SVG is now generated from live data. */
/* full-bleed: the map fills the content area (no floating rounded debug box, spec §13) */
#tree{display:none;height:100%;flex-direction:column;min-height:0;position:relative}   /* tab switch toggles display:flex */
.treehead{display:flex;align-items:center;gap:12px;flex-wrap:wrap;flex:none;
 padding:11px 20px;position:absolute;top:0;left:0;right:0;z-index:6;pointer-events:none;
 background:linear-gradient(180deg,rgba(6,9,20,.55),transparent)}
.treehead>*{pointer-events:auto}
.treehead .ttitle{font-family:var(--f-display);font-weight:700;letter-spacing:.02em;font-size:18px;color:var(--parch)}
.treehead .tsub{font-family:var(--f-mono);font-size:12px;color:var(--parch-mute);letter-spacing:.02em}
.treehead .g{color:transparent;background:linear-gradient(180deg,#fff6df,var(--gold-bright) 45%,var(--gold) 75%,var(--gold-deep));-webkit-background-clip:text;background-clip:text}
.treehead .grow{flex:1}
/* the map is edge-to-edge; the SVG covers the pane (slice) so it always fills, no letterbox */
.mapframe{flex:1;min-height:0;overflow:hidden;display:flex;background:#141026;position:relative}
.mapframe svg{display:block;width:100%;height:100%;flex:1;min-height:0}
.road-empty{margin:auto;max-width:420px;padding:40px;text-align:center;font-family:var(--f-mono);
 font-size:13px;line-height:1.6;color:var(--parch-dim)}
/* ===== Forest Atlas: tracks by stage (static/forest_atlas.js) ===== */
#tree.atlas-on .treehead{position:relative;background:linear-gradient(180deg,#0d1124,#0b0f20);border-bottom:1px solid var(--line-soft);padding:10px 20px;gap:10px 14px}
#tree.atlas-on .treehead .grow{display:none}
.atl-sum{display:none}
#tree.atlas-on .atl-sum{display:flex;flex-wrap:wrap;gap:8px;align-items:center;flex-basis:100%}
.as-chip{display:inline-flex;align-items:center;gap:7px;min-height:32px;padding:5px 12px;border-radius:var(--r-pill);
 font:500 12px var(--f-mono);color:var(--parch-dim);background:rgba(6,9,20,.6);border:1px solid var(--line-soft);cursor:pointer;
 transition:border-color .16s,color .16s;max-width:100%}
.as-chip b{min-width:0;color:var(--parch);font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.as-chip:hover{border-color:var(--line-gold);color:var(--parch)}
.as-chip svg{width:15px;height:15px;flex:none;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.as-here{overflow:hidden;color:var(--gold-bright);border-color:var(--line-gold)}
.as-next{max-width:min(520px,100%);white-space:nowrap;color:#1c1407;background:linear-gradient(135deg,var(--gold-bright),var(--gold));border-color:transparent}
.as-next b{color:#1c1407}.as-next:hover{color:#1c1407;filter:brightness(1.06)}
.as-prog{display:flex;flex-direction:column;gap:4px;font:12px var(--f-mono);color:var(--parch-dim);padding:0 4px}
.as-prog b{color:var(--parch)}
.as-bar{display:block;height:4px;border-radius:2px;background:rgba(231,182,75,.16);overflow:hidden;min-width:140px}
.as-bar i{display:block;height:100%;background:var(--gold);border-radius:2px}
.forestatlas{position:absolute;inset:0;display:none}
#tree.atlas-on .forestatlas{display:block}
.atl-svg{display:block;width:100%;height:100%;touch-action:none;cursor:grab;user-select:none;-webkit-user-select:none;outline:none}
.atl-svg.panning{cursor:grabbing}
.atl-node{cursor:pointer;transition:opacity .18s}
.atl-node:focus{outline:none}
.atl-node:focus-visible .atl-card{stroke:#fff6df;stroke-width:2.6}
.atl-card{fill:url(#atl-c-open);stroke:rgba(87,211,206,.55);stroke-width:1.3;transition:stroke .16s}
.atl-node:hover .atl-card{stroke-width:2}
.st-progress .atl-card{fill:url(#atl-c-prog);stroke:rgba(231,182,75,.7)}
.st-mastered .atl-card{fill:url(#atl-c-mast);stroke:var(--gold);stroke-width:1.7}
.st-locked .atl-card{fill:url(#atl-c-lock);stroke:rgba(207,192,160,.34);stroke-dasharray:5 4}
.loose .atl-card{fill:url(#atl-c-prog);stroke:rgba(231,182,75,.5);stroke-dasharray:2 3}
/* manuscript inner rule, canopy over each grove, dotted rosette round the ring */
.atl-inner{fill:none;stroke:rgba(87,211,206,.13);stroke-width:1;pointer-events:none}
.st-progress .atl-inner,.loose .atl-inner{stroke:rgba(231,182,75,.14)}
.st-mastered .atl-inner{stroke:rgba(255,211,122,.32)}
.st-locked .atl-inner{stroke:rgba(207,192,160,.07)}
.atl-crown path{fill:#17392d;stroke:rgba(82,160,97,.5);stroke-width:1}
.st-progress .atl-crown path,.loose .atl-crown path{fill:#1d3a26;stroke:rgba(231,182,75,.42)}
.st-mastered .atl-crown path{fill:#5a4515;stroke:var(--gold-bright)}
.st-locked .atl-crown path{fill:#1a2036;stroke:rgba(207,192,160,.18);stroke-dasharray:2 3}
.atl-bloom{fill:var(--gold-bright)}
.atl-rosette{fill:none;stroke:rgba(87,211,206,.45);stroke-width:1.6;stroke-linecap:round;stroke-dasharray:0 4.19}
.st-progress .atl-rosette,.loose .atl-rosette{stroke:rgba(231,182,75,.5)}
.st-mastered .atl-rosette{stroke:var(--gold-bright)}
.st-locked .atl-rosette{stroke:rgba(207,192,160,.22)}
.pr-now .atl-card{stroke:var(--gold-bright);stroke-width:2.4;stroke-dasharray:none}
.pr-paused{opacity:.55}
.atl-node.is-sel .atl-card{stroke:#fff6df;stroke-width:2.6}
.atl-glow{animation:atlBreath 5.6s ease-in-out infinite alternate;pointer-events:none}
@keyframes atlBreath{from{opacity:.55}to{opacity:1}}
.atl-ring-track{fill:none;stroke:rgba(231,182,75,.2);stroke-width:3.5}
.st-open .atl-ring-track{stroke:rgba(87,211,206,.35)}
.st-locked .atl-ring-track{stroke:rgba(207,192,160,.2)}
.atl-ring{fill:none;stroke:var(--gold);stroke-width:3.5;stroke-linecap:round}
.atl-ico path{fill:none;stroke:var(--gold-bright);stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.st-locked .atl-ico path{stroke:#a3967d}
.atl-pct{font:600 12px var(--f-mono);fill:var(--peacock-bright);text-anchor:middle}
.st-progress .atl-pct{fill:var(--gold-bright)}
.atl-pct.full{font-size:12px;letter-spacing:-.04em}
.atl-tag{font:600 12px var(--f-mono);letter-spacing:.02em;fill:var(--peacock-bright)}
.st-progress .atl-tag,.loose .atl-tag{fill:var(--gold)}
.st-mastered .atl-tag{fill:var(--gold-bright)}
.st-locked .atl-tag{fill:#9d917a}
.atl-title{font:16px var(--f-title);fill:#efe4c8}
.st-locked .atl-title{fill:#ab9f88}
.atl-meta{font:12px var(--f-mono);fill:var(--parch-mute)}
.atl-dot{fill:var(--gold)}
.st-locked .atl-meta{fill:#94896f}
.atl-badge rect{fill:var(--gold);stroke:#0b0f20;stroke-width:1.5}
.atl-badge text{font:700 12px var(--f-mono);letter-spacing:.02em;fill:#1c1407}
.pr-next .atl-badge rect{fill:#1d1a20;stroke:var(--gold)}.pr-next .atl-badge text{fill:var(--gold-bright)}
.pr-later .atl-badge rect{fill:#141a30;stroke:rgba(207,192,160,.5)}.pr-later .atl-badge text{fill:var(--parch-dim)}
.pr-paused .atl-badge rect{fill:#1b1f30;stroke:rgba(207,192,160,.4)}.pr-paused .atl-badge text{fill:var(--parch-dim)}
.atl-here{pointer-events:none}
.atl-here-ring{fill:none;stroke:var(--gold-bright);stroke-width:2;stroke-linecap:round;stroke-dasharray:0 6}
.atl-here rect:not(.atl-here-ring),.atl-here>g>path{fill:var(--gold-bright)}
.atl-here .atl-diya path{fill:#3a2408}
.atl-here text{font:700 12px var(--f-mono);letter-spacing:.04em;fill:#1c1407}
.atl-stage{font:600 12px var(--f-mono);letter-spacing:.14em;fill:#a5987e}
.atl-stage-n{font:600 13px var(--f-display);letter-spacing:.14em;fill:#d9c08a}
.atl-rule{stroke:rgba(231,182,75,.1);stroke-width:1}
.atl-rule-gem{fill:#0f1430;stroke:rgba(231,182,75,.32);stroke-width:1}
.atl-sky{pointer-events:none}
.atl-edge{fill:none;stroke:rgba(201,161,78,.5);stroke-width:1.6;transition:opacity .18s}
.atl-edge.met{stroke:var(--gold)}
.atl-edge.implied{display:none}
.atl-bridge{transition:opacity .18s}
.atl-bridge-line{fill:none;stroke:var(--peacock-bright);stroke-width:1.8;stroke-dasharray:7 6;stroke-linecap:round;opacity:.8}
.atl-bridge-glow{fill:none;stroke:var(--peacock-bright);stroke-width:7;stroke-linecap:round;opacity:.09;pointer-events:none}
.atl-bridge-hit{fill:none;stroke:transparent;stroke-width:18;pointer-events:stroke;cursor:help}
.atl-bridge-knot{cursor:help}
.atl-bridge-knot rect{fill:#0c1a26;stroke:var(--peacock-bright);stroke-width:1.5}
.atl-bridge:hover .atl-bridge-glow,.focusing .atl-bridge.nb .atl-bridge-glow{opacity:.18}
.atl-bridge-knot text{font:700 12px var(--f-mono);fill:var(--peacock-bright);pointer-events:none}
.atl-bridge:hover .atl-bridge-line{opacity:1;stroke-width:2.6}
.focusing .atl-node:not(.nb){opacity:.3}
.focusing .atl-edge{opacity:.1}
.focusing .atl-edge.hl-in{opacity:1;stroke:var(--gold-bright);stroke-width:2.6;display:inline}
.focusing .atl-edge.hl-out{opacity:1;stroke:var(--peacock-bright);stroke-width:2.2;display:inline}
.focusing .atl-bridge:not(.nb){opacity:.14}
.focusing .atl-bridge.nb .atl-bridge-line{opacity:1;stroke-width:2.4}
.focusing .atl-here{opacity:.5}
.atl-tip{position:absolute;z-index:9;display:none;max-width:340px;padding:11px 13px;border-radius:10px;pointer-events:none;
 background:linear-gradient(170deg,rgba(14,26,38,.98),rgba(9,13,26,.98));border:1px solid rgba(87,211,206,.5);box-shadow:inset 0 0 0 3px rgba(9,13,26,.98),inset 0 0 0 4px rgba(87,211,206,.12),0 14px 30px -12px rgba(0,0,0,.8);color:var(--parch)}
.atl-tip-h{font:600 12px var(--f-mono);color:var(--peacock-bright);margin-bottom:6px}
.atl-tip-row+.atl-tip-row{margin-top:8px;padding-top:8px;border-top:1px solid rgba(87,211,206,.18)}
.atl-tip-k{font:12px var(--f-mono);color:var(--parch-dim);line-height:1.45}
.atl-tip-x{font:13.5px/1.45 var(--f-body);color:var(--parch);margin-top:3px}
.atl-ctl{position:absolute;left:12px;bottom:12px;z-index:6;display:none;gap:6px;flex-wrap:wrap}
#tree.atlas-on .atl-ctl{display:flex}
.atl-ctl button{display:inline-flex;align-items:center;gap:6px;min-height:36px;min-width:36px;padding:0 10px;justify-content:center;
 border-radius:9px;background:rgba(8,11,24,.88);border:1px solid var(--line-gold);color:var(--parch-dim);font:500 12px var(--f-mono);cursor:pointer;transition:color .16s,border-color .16s}
.atl-ctl button:hover,.atl-ctl button[aria-expanded="true"]{color:var(--gold-bright);border-color:var(--gold)}
.atl-ctl svg{width:16px;height:16px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.atl-legend{position:absolute;left:12px;bottom:58px;z-index:7;width:320px;max-height:calc(100% - 76px);overflow-y:auto;overscroll-behavior:contain;padding:12px 14px;border-radius:12px;
 background:linear-gradient(170deg,rgba(27,24,36,.98),rgba(9,12,26,.98));border:1px solid var(--line-gold);box-shadow:inset 0 0 0 3px rgba(9,12,26,.98),inset 0 0 0 4px rgba(231,182,75,.12),0 16px 34px -14px rgba(0,0,0,.8)}
.lg-h{font:600 13px var(--f-display);letter-spacing:.14em;text-transform:uppercase;color:var(--gold);margin:0 0 6px}
.lg-sub{font:600 13px var(--f-title);letter-spacing:.04em;color:var(--gold);margin:10px 0 4px;padding-top:8px;border-top:1px solid var(--line-soft)}
.lg-lvs{display:grid;grid-template-columns:1fr 1fr;gap:2px 10px}
.lg-lv{display:flex;align-items:center;gap:7px;font:12.5px/1.3 var(--f-body);color:var(--parch);padding:2px 0;cursor:help}
.lg-lv b{font-weight:600}.lg-lv i{color:var(--parch-mute);font-size:12px}
.lg-lv .lv-svg{width:34px;height:11px;flex:none}
.lg-note{font:12px/1.4 var(--f-body);color:var(--parch-mute);margin-top:4px}
.atl-legend[hidden]{display:none}
.lg-row{display:flex;align-items:center;gap:10px;font:13px/1.35 var(--f-body);color:var(--parch);padding:3px 0}
.lg-row svg{width:40px;height:12px;flex:none;overflow:visible}
.lg-sw{width:40px;height:16px;border-radius:5px;flex:none;border:1.5px solid rgba(87,211,206,.6);background:linear-gradient(#17203f,#0f152b)}
.lg-sw.st-progress{border-color:rgba(231,182,75,.75);background:linear-gradient(#231f36,#15152a)}
.lg-sw.st-mastered{border-color:var(--gold);background:linear-gradient(#3d3117,#211a0e)}
.lg-sw.st-locked{border:1.5px dashed rgba(207,192,160,.45);background:linear-gradient(#121831,#0c1022)}
.lg-sw.now{border:2px solid var(--gold-bright);box-shadow:0 0 14px 2px rgba(247,217,138,.35)}
.lg-edge{fill:none;stroke:var(--gold);stroke-width:1.5;stroke-linecap:round;stroke-linejoin:round}
.lg-tip,.lg-diya{fill:var(--gold-bright)}
.lg-bridge{fill:none;stroke:var(--peacock-bright);stroke-width:1.8;stroke-dasharray:7 6;stroke-linecap:round}
.lg-bridge-glow{fill:none;stroke:var(--peacock-bright);stroke-width:7;stroke-linecap:round;opacity:.12}
.lg-hint{font:12px/1.45 var(--f-mono);color:var(--parch-mute);margin-top:8px;padding-top:8px;border-top:1px solid var(--line-soft)}
.atl-panel{position:absolute;top:60px;right:12px;bottom:12px;width:380px;z-index:7;overflow-y:auto;overscroll-behavior:contain;
 padding:18px 18px 24px;border-radius:14px;background:linear-gradient(170deg,rgba(27,24,36,.98),rgba(11,14,29,.98));
 border:1px solid var(--line-gold);box-shadow:0 26px 50px -22px rgba(0,0,0,.85);color:var(--parch)}
.atl-panel[hidden]{display:none}
.atl-panel svg,.atl-ctl svg,.atl-legend svg{flex:none}   /* .mapframe svg stretches the map svg; not these icons */
.atl-panel button{font-family:inherit}
.ap-x{position:absolute;top:10px;right:10px;width:36px;height:36px;border-radius:9px;border:1px solid transparent;background:none;color:var(--parch-dim);cursor:pointer;display:grid;place-items:center}
.ap-x:hover{color:var(--gold-bright);border-color:var(--line-soft)}
.ap-x svg,.ap-go svg{width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:1.9;stroke-linecap:round;stroke-linejoin:round}
.ap-tag{font:600 12px var(--f-mono);letter-spacing:.08em;text-transform:uppercase;color:var(--peacock-bright);padding-right:40px}
.ap-tag.st-progress{color:var(--gold)}.ap-tag.st-mastered{color:var(--gold-bright)}.ap-tag.st-locked{color:#a99c84}
.ap-h{font:400 22px/1.25 var(--f-title);color:var(--parch);margin:6px 40px 12px 0;text-wrap:balance}
.ap-seg{display:flex;gap:2px;margin:4px 0 8px}
.ap-seg i{flex:1;height:8px;border-radius:2px;background:rgba(207,192,160,.16)}
.ap-seg i.cs-done{background:var(--gold)}.ap-seg i.cs-avail{background:rgba(87,211,206,.6)}
.ap-stat{font:12.5px var(--f-mono);color:var(--parch-dim);margin:0 0 4px}.ap-stat b{color:var(--parch)}
.ap-sec{font:600 13px var(--f-title);letter-spacing:.04em;color:var(--gold);margin:20px 0 8px}
.ap-p{font:14px/1.5 var(--f-body);color:var(--parch-dim);margin:0 0 6px}.ap-p b{color:var(--parch);font-weight:600}.ap-p a{color:var(--gold-bright);text-underline-offset:3px}
.ap-mono{font:12.5px/1.5 var(--f-mono)}
.ap-warn{font:13px/1.45 var(--f-body);color:#ffb59f;background:rgba(214,59,42,.1);border:1px solid rgba(255,90,60,.3);border-radius:8px;padding:7px 10px;margin:8px 0 0}
.ap-pri{display:flex;gap:4px;flex-wrap:wrap}
.ap-learn{display:flex;flex-direction:column;gap:2px}
.ap-li{display:grid;grid-template-columns:1fr auto;gap:2px 10px;align-items:center;padding:8px 0;border-bottom:1px solid var(--line-soft)}
.ap-li a{color:var(--parch);font:14px/1.4 var(--f-body);text-decoration:none}
.ap-li a:hover{color:var(--gold-bright);text-decoration:underline;text-underline-offset:3px}
.ap-lm{grid-column:1;color:var(--parch-mute);font-size:12.5px}
.ap-lt{grid-row:1/3;grid-column:2;min-height:34px;padding:0 12px;border-radius:var(--r-pill);border:1px solid var(--gold);
  background:none;color:var(--gold-bright);font:500 12.5px var(--f-body);cursor:pointer;white-space:nowrap}
@media(hover:hover) and (pointer:fine){.ap-lt:hover{background:rgba(231,182,75,.1)}}
.ap-lc{color:var(--parch-mute);font-size:12.5px;margin:6px 0 0}
.ap-pri button{min-height:34px;padding:0 12px;border-radius:8px;border:1px solid var(--line-soft);background:rgba(6,9,20,.5);color:var(--parch-dim);font:500 12px var(--f-mono);cursor:pointer}
.ap-pri button:hover{color:var(--parch);border-color:var(--line-gold)}
.ap-pri button[aria-pressed="true"]{color:#1c1407;background:var(--gold);border-color:var(--gold);font-weight:700}
.ap-pri button:disabled{opacity:.5;cursor:progress}
.ap-go{display:flex;align-items:center;justify-content:flex-start;gap:9px;width:100%;margin-top:16px;min-height:44px;padding:9px 14px;border-radius:10px;border:0;cursor:pointer;text-align:left;
 font:600 14px/1.35 var(--f-body);color:#1c1407;background:linear-gradient(135deg,var(--gold-bright),var(--gold))}
.ap-go:hover{filter:brightness(1.06)}.ap-go b{font-weight:700}.ap-go span{flex:1;text-align:left}
.ap-need{margin:0;padding:0;list-style:none}
.ap-need li{display:flex;flex-wrap:wrap;gap:4px 8px;align-items:baseline;font:14px/1.45 var(--f-body);color:var(--parch);padding:4px 0}
.ap-link{background:none;border:0;padding:2px 0;color:var(--peacock-bright);font:12px var(--f-mono);cursor:pointer;text-decoration:underline;text-underline-offset:3px}
.ap-chips{display:flex;flex-wrap:wrap;gap:6px}
.ap-chip{display:inline-flex;align-items:center;gap:7px;min-height:32px;padding:4px 11px;border-radius:var(--r-pill);border:1px solid var(--line-soft);background:rgba(6,9,20,.5);color:var(--parch);font:13px var(--f-body);cursor:pointer;text-align:left}
.ap-chip i{font:normal 12px var(--f-mono);color:var(--parch-mute)}
.ap-chip:hover{border-color:var(--line-gold)}
.ap-dot{width:9px;height:9px;border-radius:50%;flex:none;border:1.5px solid var(--peacock-bright)}
.st-progress>.ap-dot{border-color:var(--gold);background:rgba(231,182,75,.4)}
.st-mastered>.ap-dot{border-color:var(--gold);background:var(--gold)}
.st-locked>.ap-dot{border:1.5px dashed #a99c84}
.ap-bridge{border:1px dashed rgba(87,211,206,.4);border-radius:10px;padding:9px 11px;margin-bottom:8px}
.ap-bk{font:12px/1.45 var(--f-mono);color:var(--parch-dim)}.ap-bk span{color:var(--peacock-bright)}
.ap-bridge p{font:13.5px/1.45 var(--f-body);color:var(--parch);margin:5px 0 2px}
.ap-list{display:flex;flex-direction:column;gap:4px;margin-top:10px}
.ap-row{display:grid;grid-template-columns:auto 1fr auto;grid-template-rows:auto auto;column-gap:10px;align-items:center;text-align:left;padding:9px 10px;border-radius:9px;border:1px solid var(--line-soft);background:rgba(6,9,20,.45);color:var(--parch);cursor:pointer}
.ap-row:hover{border-color:var(--line-gold)}
.ap-row .ap-dot{grid-row:1/3}
.ap-rn{font:14px var(--f-body)}.ap-rm{font:12px var(--f-mono);color:var(--parch-mute);grid-column:2}
.ap-pz{grid-row:1/3;grid-column:3;font:700 12px var(--f-mono);padding:3px 8px;border-radius:var(--r-pill);border:1px solid var(--gold);color:var(--gold-bright)}
.ap-pz.pz-now{background:var(--gold);color:#1c1407}
.ap-cl{list-style:none;margin:0;padding:0;counter-reset:c}
.ap-cl li{display:flex;align-items:flex-start;gap:10px;padding:7px 0;border-top:1px solid rgba(231,182,75,.08);font:13.5px/1.4 var(--f-body);color:var(--parch)}
.ap-cl li.cs-lock{color:#b3a78f}
.ap-cdot{width:10px;height:10px;border-radius:50%;flex:none;margin-top:5px;border:1.5px dashed #a99c84}
.cs-avail .ap-cdot{border:1.5px solid var(--peacock-bright);background:rgba(87,211,206,.25)}
.cs-done .ap-cdot{border:1.5px solid var(--gold);background:var(--gold)}
.ap-ct{flex:1;min-width:0;overflow-wrap:anywhere}
.ap-cn{display:block;font:12px/1.4 var(--f-mono);color:#9d917a;margin-top:2px}
/* concept mastery: five arrow-feather notches + the English level name (Sanskrit in the tooltip) */
.lv{display:inline-flex;align-items:center;gap:6px;margin-top:4px;padding:1px 8px 1px 5px;border-radius:var(--r-pill);border:1px solid var(--line-soft);background:rgba(6,9,20,.45);font:12px/1.5 var(--f-mono);color:var(--parch-dim);cursor:help}
.atl-panel .lv-svg{width:34px;height:11px;flex:none;overflow:visible}
.lv-shaft{stroke:rgba(207,192,160,.3);stroke-width:1;fill:none}
.lv-n{fill:none;stroke:rgba(207,192,160,.32);stroke-width:1.5;stroke-linecap:round;stroke-linejoin:round}
.lv-n.on{stroke:var(--peacock-bright)}
.lv-4 .lv-n.on,.lv-5 .lv-n.on{stroke:var(--gold-bright)}
.lv-2 .lv-en,.lv-3 .lv-en{color:var(--peacock-bright)}
.lv-sa{font-family:var(--f-serif);font-style:italic;color:var(--parch-dim);letter-spacing:0;text-transform:none}.lv-4 .lv-en,.lv-5 .lv-en{color:var(--gold-bright)}
.lv-5{border-color:var(--line-gold)}
.ap-cgo{flex:none;min-height:30px;padding:0 10px;border-radius:7px;border:1px solid rgba(87,211,206,.5);background:none;color:var(--peacock-bright);font:600 12px var(--f-mono);cursor:pointer}
@media(hover:hover) and (pointer:fine){.ap-cgo:hover{background:rgba(87,211,206,.1)}}
.atl-panel .sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
.atl-retry{margin-left:6px;font:inherit;color:var(--gold-bright);background:none;border:1px solid var(--line-gold);border-radius:6px;padding:4px 10px;cursor:pointer}
.ekch-chip.ekch-all{border-style:dashed;color:var(--gold-bright)}
@media (prefers-reduced-motion:reduce){.atl-glow{animation:none}.atl-node,.atl-edge,.atl-bridge{transition:none}}
body.calm-motion .atl-glow{animation:none}
@media(max-width:820px){
 #tree.atlas-on .treehead{padding:8px 12px}
 #tree.atlas-on .atl-sum{flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;padding-bottom:2px}
 #tree.atlas-on .atl-sum::-webkit-scrollbar{display:none}
 #tree.atlas-on .atl-sum{-webkit-mask-image:linear-gradient(90deg,#000 85%,transparent);mask-image:linear-gradient(90deg,#000 85%,transparent);padding-right:30px}
 .as-chip,.as-prog{flex:none}
 .as-next{max-width:300px}
 .atl-panel{top:auto;left:0;right:0;bottom:0;width:auto;max-height:66%;border-radius:16px 16px 0 0;border-bottom:0;padding:16px 16px 22px}
 .atl-ctl button{min-height:44px;min-width:44px}
 .atl-ctl button span{display:none}
 .atl-legend{bottom:66px;width:min(320px,calc(100vw - 24px));max-height:calc(100% - 84px)}
 .ap-pri button{min-height:44px;flex:1}
 .ap-cgo{min-height:40px}
}
.grove{transition:filter .2s}
.grove:not(.locked){cursor:pointer}
.grove:not(.locked):hover{filter:brightness(1.15) drop-shadow(0 0 14px rgba(231,182,75,.45))}
.grove.locked{cursor:default}
.hud{pointer-events:none}
@media(max-width:820px){.treehead{padding:8px 12px}.treehead .ttitle{font-size:15px}.treehead .tsub{display:none}}
.treeempty{margin:auto;padding:50px;text-align:center;max-width:440px;color:var(--parch-dim)}
.hidden{display:none !important}
.thinking{font-family:var(--f-body);font-style:italic;color:#5c4a2a}
.thinking i{font-style:normal;animation:thinkdot 1.2s infinite}
.thinking i:nth-child(2){animation-delay:.2s}.thinking i:nth-child(3){animation-delay:.4s}
@keyframes thinkdot{0%,60%,100%{opacity:.2}30%{opacity:1}}
@media (prefers-reduced-motion:reduce){.thinking i{animation:none}}
.dim{color:var(--parch-dim)} .typing:after{content:'▍';color:var(--gold);animation:blink 1s steps(2) infinite}
@keyframes blink{50%{opacity:0}}
/* thinking trace (tool calls/results, collapsed by default) — the guru at work */
.trace{margin:0 0 8px;border:1px solid var(--line-soft);border-radius:9px;background:rgba(6,9,20,.55);overflow:hidden}
.trace .tsum{list-style:none;cursor:pointer;padding:8px 13px;font-family:var(--f-mono);font-size:12px;
 letter-spacing:.02em;color:var(--peacock-bright);user-select:none;display:flex;align-items:center;gap:6px}
.trace .tsum::-webkit-details-marker{display:none}
.trace .tsum:before{content:'▸';color:var(--gold);font-size:10px}
.trace[open] .tsum:before{content:'▾'}
.trace[open] .tsum{border-bottom:1px solid var(--line-soft);color:var(--gold-bright)}
.trace .tbody{padding:8px 13px;display:flex;flex-direction:column;gap:4px}
.tline{font-family:var(--f-mono);font-size:12px;color:var(--parch-dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tline.call{color:var(--gold-bright)} .tline.res{color:var(--peacock-bright)}
/* 1-tap learner feedback ("did that land?") — unobtrusive, after the guru's reply */
.fbrow{display:flex;align-items:center;gap:8px;margin:8px 0 2px;font-family:var(--f-mono);font-size:12px;color:var(--parch-mute)}
.fbrow .fblbl{letter-spacing:.04em}
.fbrow button{cursor:pointer;background:rgba(6,9,20,.5);border:1px solid var(--line-soft);border-radius:7px;
 padding:2px 8px;font-size:13px;line-height:1;color:var(--parch-dim);transition:var(--t-ui)}
@media(hover:hover) and (pointer:fine){.fbrow button:hover{border-color:var(--gold)}}
.fbrow.done{color:var(--forest-lit)}
/* Inside the guru's light parchment bubble the dark-theme washes above turn muddy grey with
   low-contrast text, so the label, step list and feedback row get parchment inks instead. */
.msg .who{background:none;border:none;padding:0;border-radius:0}
.msg.ai .trace{background:rgba(255,250,236,.55);border-color:#c6ac7d}
.msg.ai .trace .tsum{color:#5f3d10}
.msg.ai .trace .tsum:before{color:#8a5e1f}
.msg.ai .trace[open] .tsum{color:#4a2f0c;border-bottom-color:#d6c296}
.msg.ai .tline{color:#4a3a22}
.msg.ai .tline.call{color:#7a4e10} .msg.ai .tline.res{color:#1d5552}
.msg.ai .fbrow{color:#5c4a2a}
.msg.ai .fbrow button{background:rgba(255,250,236,.7);border-color:#c6ac7d;color:#3d2c12}
.msg.ai .fbrow button:hover{border-color:#8a5e1f}
.msg.ai .fbrow.done{color:#2f5a2a}
/* bash approval card */
.approve{margin:2px 0 8px;border:1px solid var(--gold);border-radius:11px;background:linear-gradient(160deg,rgba(35,29,24,.9),rgba(20,15,8,.92));padding:14px 16px;box-shadow:0 10px 30px -12px rgba(231,182,75,.4)}
.approve .ah{font-family:var(--f-title);letter-spacing:.02em;color:var(--gold-bright);font-size:13px;margin-bottom:8px}
.approve .acmd{font-family:var(--f-mono);font-size:12px;background:rgba(6,9,20,.75);border:1px solid var(--line-soft);border-radius:6px;
 padding:9px 11px;color:var(--peacock-bright);white-space:pre-wrap;word-break:break-all;margin-bottom:8px}
.approve .awhy{font-family:var(--f-body);font-size:13px;color:var(--parch-dim);margin-bottom:12px}
.approve .abtns{display:flex;flex-wrap:wrap;gap:9px}
.approve button{font-family:var(--f-title);letter-spacing:.02em;border-radius:4px;padding:9px 18px;cursor:pointer;font-weight:600;border:1px solid;font-size:13px}
.approve .ok{background:rgba(231,182,75,.1);color:var(--gold-bright);border-color:var(--gold-deep)}
.approve .all{background:none;color:var(--parch);border-color:var(--line-soft)}
.approve .no{background:rgba(143,35,24,.2);color:var(--vermilion-glow);border-color:rgba(214,59,42,.5)}
/* chats drawer */
#chatsbtn{font-family:var(--f-mono);letter-spacing:.08em;font-size:12px;text-transform:uppercase;color:var(--parch-dim);background:rgba(6,9,20,.5);
 border:1px solid var(--line-gold);border-radius:4px;padding:8px 12px;cursor:pointer;margin-left:4px;transition:var(--t-ui)}
#chatsbtn:hover{color:var(--gold-bright);border-color:var(--gold-deep)}
@media(min-width:901px){#chatsbtn{display:none}}  /* desktop: Chats lives in the left rail */
#penaltybtn{font-family:var(--f-mono);font-size:12px;color:var(--parch-dim);background:rgba(6,9,20,.5);border:1px solid var(--line-gold);
 border-radius:4px;padding:7px 11px;cursor:pointer;margin-right:4px;transition:var(--t-ui)}
#penaltybtn:hover{border-color:var(--gold-deep)}
.timerwrap{position:relative;display:inline-flex}
#timerbtn,#wrapbtn{font-family:var(--f-mono);font-size:12px;color:var(--parch-dim);background:rgba(6,9,20,.5);border:1px solid var(--line-gold);border-radius:4px;padding:7px 11px;cursor:pointer;margin-right:4px;transition:var(--t-ui)}
#timerbtn:hover,#wrapbtn:hover{color:var(--gold-bright);border-color:var(--gold-deep)}
#timerbtn.on{color:var(--gold-bright);border-color:var(--gold)}
.tmenu{position:absolute;top:calc(100% + 6px);right:0;z-index:80;min-width:186px;padding:11px;border-radius:10px;
 background:linear-gradient(160deg,rgba(30,24,18,.98),rgba(16,12,7,.98));border:1px solid var(--line-gold);box-shadow:0 16px 40px -12px rgba(0,0,0,.75)}
.tmenu[hidden]{display:none}
.tmenu .tm-h{font-family:var(--f-mono);font-size:12px;letter-spacing:.2em;text-transform:uppercase;color:var(--parch-dim);margin-bottom:8px}
.tmenu .tm-row{display:flex;gap:6px;margin-bottom:8px}
.tmenu .tm-row button{flex:1;font-family:var(--f-mono);font-size:12px;color:var(--parch);background:rgba(231,182,75,.08);border:1px solid var(--line-soft);border-radius:6px;padding:7px 0;cursor:pointer}
@media(hover:hover) and (pointer:fine){.tmenu .tm-row button:hover{background:rgba(231,182,75,.2);border-color:var(--gold-deep)}}
.tmenu .tm-custom{width:100%;font-family:var(--f-body);font-size:12px;color:var(--parch-dim);background:none;border:1px dashed var(--line-soft);border-radius:6px;padding:7px;cursor:pointer;margin-bottom:6px}
.tmenu .tm-custom:hover{color:var(--parch);border-color:var(--gold-deep)}
.tmenu .tm-stop{width:100%;font-family:var(--f-mono);font-size:12px;color:var(--vermilion-glow);background:rgba(214,59,42,.1);border:1px solid rgba(214,59,42,.4);border-radius:6px;padding:7px;cursor:pointer}
.sysline{align-self:center;font-family:var(--f-mono);font-size:12px;color:var(--gold-deep);background:rgba(231,182,75,.06);border:1px solid var(--line-soft);border-radius:20px;padding:6px 16px;margin:4px 0}
#penaltybtn.armed{color:var(--vermilion-glow);border-color:rgba(214,59,42,.5)}
#drawerscrim{position:fixed;inset:0;z-index:900;background:rgba(2,6,12,.62);opacity:0;pointer-events:none;transition:opacity .2s ease;backdrop-filter:blur(1.5px)}
#drawerscrim.open{opacity:1;pointer-events:auto;transition-duration:.3s}
#drawer{position:fixed;top:0;left:0;bottom:0;width:300px;max-width:88vw;z-index:910;transform:translateX(calc(-105%*var(--mv)));opacity:var(--mv);visibility:hidden;
 transition:transform .2s var(--ease),opacity .2s ease,visibility .2s;display:flex;flex-direction:column;
 background:linear-gradient(180deg,#1c1712,#0b0912);border-right:1px solid var(--line-gold);box-shadow:2px 0 30px #000c}
#drawer.open{transform:none;opacity:1;visibility:visible;transition-duration:.3s;transition-timing-function:var(--ease-drawer)}
.drawerhead{display:flex;align-items:center;gap:10px;padding:14px 16px;border-bottom:1px solid var(--line-soft)}
.drawerhead .t{font-family:var(--f-mono);letter-spacing:.16em;font-size:12px;color:var(--gold-bright);text-transform:uppercase}
.drawerhead .x{margin-left:auto;background:none;border:none;color:var(--parch-dim);cursor:pointer;font-size:18px}
.newchat{margin:12px;font-family:var(--f-title);letter-spacing:.02em;font-size:13px;background:rgba(231,182,75,.08);color:var(--gold-bright);
 border:1px solid var(--gold-deep);border-radius:8px;padding:10px 13px;cursor:pointer;text-align:left}
@media(hover:hover) and (pointer:fine){.newchat:hover{background:rgba(231,182,75,.16)}}
.chatlist{flex:1;overflow-y:auto;padding:4px 8px}
.chatitem{display:flex;align-items:center;gap:9px;padding:10px 12px;border-radius:8px;cursor:pointer;border:1px solid transparent;transition:var(--t-ui)}
@media(hover:hover) and (pointer:fine){.chatitem:hover{background:rgba(6,9,20,.4);border-color:var(--line-soft)}}
.chatitem.active{background:rgba(6,9,20,.4);border-color:var(--line-gold)}
.chatitem .ci{flex:1;min-width:0}
.chatitem .ct{font-family:var(--f-body);font-size:13px;color:var(--parch);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.chatitem:hover .ct{color:var(--gold-bright)}
.chatitem .cm{font-family:var(--f-mono);font-size:12px;color:var(--parch-mute);margin-top:2px}
.chatitem .cedit{opacity:0;color:var(--parch-mute);background:none;border:none;cursor:pointer;font-size:12px;flex:none}
.chatitem:hover .cedit{opacity:1}
@media(hover:none){.chatitem .cedit{opacity:.75}}  /* touch screens have no hover: keep rename/delete visible */
.chatitem .cdel:hover{color:#e05252}
/* AI-assistant drawer (AI-enabled interview mode) */
#assistpanel{display:flex;flex-direction:column;height:42%;border-bottom:1px solid var(--line-soft);background:linear-gradient(180deg,rgba(20,28,40,.55),rgba(10,14,26,.7))}
.asshead{font-family:var(--f-title);font-size:13px;color:var(--peacock-bright);
 padding:9px 13px;border-bottom:1px solid var(--line-soft);display:flex;gap:8px;align-items:center}
.asslog{flex:1;min-height:0;overflow-y:auto;padding:11px 13px;display:flex;flex-direction:column;gap:8px;font-size:13.5px;line-height:1.5;font-family:var(--f-body)}
.asslog .am{padding:8px 11px;border-radius:9px;max-width:92%}
.asslog .am.you{align-self:flex-end;background:rgba(22,32,46,.8);border:1px solid rgba(140,170,200,.3);color:var(--parch)}
.asslog .am.bot{align-self:flex-start;background:rgba(18,20,40,.7);border:1px solid rgba(87,101,120,.4);color:var(--parch-dim)}
.asslog .am pre{background:rgba(6,9,16,.85) !important;border:1px solid var(--line-soft);border-radius:8px;padding:9px;overflow-x:auto}
.asslog .am code{font-family:var(--f-mono);font-size:12.5px}
.asshint{color:var(--parch-mute);font-weight:400;font-size:12px;font-family:var(--f-mono)}
.assbar{display:flex;gap:6px;padding:8px 12px;border-top:1px solid var(--line-soft)}
.assbar input{flex:1;background:rgba(6,9,20,.6);border:1px solid var(--line-gold);border-radius:6px;color:var(--parch);padding:9px 11px;font-size:13px;font-family:var(--f-body);outline:none}
.assbar input:focus{border-color:var(--gold)}
/* game HUD — the template's radial rank-ring (XP as a continuous ring, not an emoji+bar) */
.hud{display:flex;align-items:center;gap:11px;font-family:var(--f-mono);font-size:12px}
.hud .rank-ring{transform:rotate(-90deg)}
.hud .flame{color:var(--gold-bright)}
.hud .rank{color:var(--peacock-bright);font-family:var(--f-title);font-size:13px}
.hud .prog{color:var(--parch-dim)} .hud .prog b{color:var(--gold-bright)}
/* death / loss overlay — re-themed from Dark-Souls to epic-not-punitive (template §5):
   "YOUR AIM FALTERED / पुण्य क्षीण", vermilion stone-cracks, a gold Merit badge. */
#death{position:fixed;inset:0;z-index:100;display:none;place-items:center;
 background:radial-gradient(circle at 50% 42%,rgba(60,14,10,.9),rgba(6,4,10,.985) 72%);backdrop-filter:blur(4px)}
#death.on{display:grid}
@keyframes fadein{from{opacity:0}to{opacity:1}}
.deathcard{position:relative;text-align:center;max-width:540px;padding:34px 36px;overflow:hidden;border-radius:8px;
 background:radial-gradient(circle at 50% 30%,rgba(46,16,12,.9),rgba(10,7,14,.94) 78%);
 border:1px solid rgba(214,59,42,.5);box-shadow:0 26px 70px -18px rgba(0,0,0,.9)}
.deathcard .cracks{position:absolute;inset:0;pointer-events:none;opacity:.5}
.deathcard .dcontent{position:relative;z-index:2}
.deathcard .de{font-family:var(--f-mono);font-size:12px;letter-spacing:.22em;text-transform:uppercase;color:var(--vermilion-glow);margin-bottom:12px}
.dbig{font-family:var(--f-display);font-weight:800;font-size:clamp(34px,6vw,64px);letter-spacing:.1em;line-height:1.05;
 color:transparent;background:linear-gradient(180deg,#ffb9ac,var(--vermilion) 55%,var(--vermilion-deep));
 -webkit-background-clip:text;background-clip:text;text-shadow:0 0 40px rgba(214,59,42,.45);animation:dpulse 2.4s ease infinite}
@keyframes dpulse{50%{opacity:.86}}
.ddeva{font-family:var(--f-deva);font-size:22px;color:var(--vermilion-glow);margin-top:6px}
.deathsub{font-family:var(--f-serif);font-style:italic;color:var(--parch);margin:16px auto 0;font-size:16px;line-height:1.6;max-width:440px;text-shadow:0 1px 3px rgba(0,0,0,.7)}
.deathsub b{color:var(--vermilion-glow);font-style:normal}
.dnote{font-family:var(--f-body);font-size:13.5px;color:var(--parch-dim);margin-top:10px}
.lmerit{margin:22px auto 0;display:inline-flex;align-items:center;gap:12px;padding:12px 22px;border:1px solid var(--gold);border-radius:4px;background:rgba(231,182,75,.08)}
.lmerit .deva{font-family:var(--f-deva);font-size:18px;color:var(--gold)}
.lmerit .mn{font-family:var(--f-display);font-weight:700;font-size:20px;color:var(--gold-bright)}
.lmerit .ml{font-family:var(--f-mono);font-size:12px;letter-spacing:.12em;text-transform:uppercase;color:var(--parch-dim);text-align:left}
#death button{font-family:var(--f-title);letter-spacing:.04em;margin-top:18px;background:rgba(143,35,24,.2);color:var(--vermilion-glow);
 border:1px solid rgba(214,59,42,.55);border-radius:4px;padding:11px 26px;cursor:pointer;font-weight:600;font-size:14px}
@media(hover:hover) and (pointer:fine){#death button:hover{background:rgba(143,35,24,.35)}}
/* reclaim toast — merit reclaimed, teal-bordered sheen (template's .toast) */
#reclaim{position:fixed;top:66px;left:50%;transform:translateX(-50%);z-index:90;display:none;
 gap:14px;align-items:center;
 background:linear-gradient(120deg,rgba(35,29,24,.99),rgba(16,12,8,.99));border:1px solid var(--peacock-bright);color:var(--parch);
 padding:13px 22px;border-radius:5px;box-shadow:0 14px 44px -8px rgba(0,0,0,.7),0 0 22px -6px rgba(46,163,160,.5)}
#reclaim.on{display:flex}
#reclaim .rc-badge{flex:none;color:var(--peacock-bright)}
#reclaim .rc-info .rc-e{font-family:var(--f-mono);font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:var(--peacock-bright);margin-bottom:2px}
#reclaim .rc-info .rc-n{font-family:var(--f-display);font-weight:800;font-size:16px;color:var(--gold-bright);text-shadow:0 1px 3px rgba(0,0,0,.6)}
#reclaim .rc-info .rc-d{font-family:var(--f-body);font-size:12.5px;color:var(--parch)}
/* win-pulse — a ~1.3s felt moment for every real win (audit: rewards weren't felt) */
#winpulse{position:fixed;top:46%;left:50%;transform:translate(-50%,-50%);z-index:95;display:none;
  flex-direction:column;align-items:center;gap:5px;pointer-events:none;padding:22px 40px;border-radius:18px;
  background:radial-gradient(circle,rgba(30,24,14,.97),rgba(12,10,20,.95) 62%,rgba(12,10,20,.86) 100%);
  border:1px solid var(--gold);box-shadow:0 18px 50px -12px rgba(0,0,0,.85),0 0 34px -6px rgba(231,182,75,.5)}
#winpulse.on{display:flex;animation:winpop 1.3s cubic-bezier(.2,.7,.3,1) both}
@keyframes winpop{0%{opacity:0;transform:translate(-50%,-46%) scale(.92)}18%{opacity:1;transform:translate(-50%,-50%) scale(1.03)}30%{transform:translate(-50%,-50%) scale(1)}
  70%{opacity:1;transform:translate(-50%,-50%) scale(1)}100%{opacity:0;transform:translate(-50%,-56%) scale(1)}}
#winpulse .wp-spark{font-size:46px;line-height:1;color:var(--gold-bright);text-shadow:0 0 22px rgba(231,182,75,.9),0 2px 6px rgba(0,0,0,.7)}
#winpulse .wp-t{font-family:var(--f-display);font-weight:800;font-size:20px;color:#fff6df;text-shadow:0 1px 4px rgba(0,0,0,.75)}
#winpulse .wp-n{font-family:var(--f-mono);font-weight:700;font-size:14px;letter-spacing:.05em;color:var(--gold-bright);text-shadow:0 1px 3px rgba(0,0,0,.7)}
.calm-motion #winpulse.on{animation:none;opacity:1}
/* achievement toast (template §5) — transient, top-centre, gold-leaf sheen */
#achtoast{position:fixed;top:66px;left:50%;transform:translateX(-50%);z-index:95;display:none;gap:16px;align-items:center;
 padding:16px 20px;border:1px solid var(--gold);border-radius:5px;overflow:hidden;max-width:min(440px,92vw);
 background:linear-gradient(120deg,rgba(35,29,24,.99),rgba(16,12,8,.99));box-shadow:0 14px 44px -8px rgba(0,0,0,.7),0 0 22px -6px rgba(231,182,75,.55)}
#achtoast.on{display:flex}
#achtoast::after{content:"";position:absolute;top:0;left:-40%;width:40%;height:100%;
 background:linear-gradient(100deg,transparent,rgba(255,246,223,.25),transparent);animation:sheen 3.2s ease-in-out 2}
@keyframes sheen{0%{left:-40%}60%,100%{left:120%}}
#achtoast .badge{flex:0 0 auto}
#achtoast .tinfo .te{font-family:var(--f-mono);font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:var(--gold-bright);margin-bottom:3px}
#achtoast .tinfo .tn{font-family:var(--f-display);font-weight:800;font-size:18px;color:#fff6df;text-shadow:0 1px 3px rgba(0,0,0,.6)}
#achtoast .tinfo .td{font-family:var(--f-body);font-size:14px;color:var(--parch)}
/* level-up ceremony (template §5) — gold bloom + spinning chakra rays + twin diyas */
#wrapcard{position:fixed;inset:0;z-index:101;display:none;place-items:center;padding:18px;
 background:radial-gradient(circle at 50% 40%,rgba(30,24,14,.95),rgba(6,4,10,.985) 72%);backdrop-filter:blur(4px)}
#wrapcard.on{display:grid}
.wrapbox{position:relative;width:min(640px,100%);max-height:calc(100vh - 36px);overflow:auto;border-radius:8px;
 background:radial-gradient(120% 60% at 50% 0%,rgba(231,182,75,.10),transparent 60%),linear-gradient(180deg,#141a2e,#0b1022);
 border:1px solid var(--gold);box-shadow:0 26px 70px -18px rgba(0,0,0,.9);padding:30px 32px 24px}
.wrapbox .we{font-family:var(--f-mono);font-size:12px;letter-spacing:.22em;text-transform:uppercase;color:var(--peacock-bright)}
.wrapbox h2{font-family:var(--f-display);font-weight:700;font-size:clamp(26px,5vw,36px);margin:8px 0 2px;color:var(--gold-bright)}
.wrapbox .wdeva{font-family:var(--f-deva);color:var(--parch);font-size:17px}
.wrapbox .wstats{color:var(--parch-dim);font-size:14px;margin:6px 0 4px}
.wrapbox .wsec{margin-top:20px}
.wrapbox .wsec h3{font-family:var(--f-title);font-size:15px;font-weight:400;color:var(--gold);margin:0 0 8px}
.wrapbox ul{list-style:none;margin:0;padding:0}
.wrapbox li{display:flex;justify-content:space-between;gap:14px;padding:7px 0;border-top:1px solid var(--line-soft);
 color:var(--parch);font-size:15px;animation:wrapin .4s var(--ease) both}
.wrapbox li .d{flex:0 0 auto;color:var(--peacock-bright);font-family:var(--f-mono);font-size:12.5px}
.wrapbox .ok li::before{content:"✓";color:var(--forest-lit);margin-right:10px}
.wrapbox .ok li{justify-content:flex-start}
.wrapbox .again li{justify-content:flex-start}.wrapbox .again li::before{content:"↻";color:var(--clay);margin-right:10px}
.wrapbox .wnext{color:var(--parch);font-size:15.5px;line-height:1.6;border:1px solid var(--line-gold);border-radius:6px;
 padding:12px 14px;background:rgba(231,182,75,.05)}
.wrapbox .wnext.pending{color:var(--parch-mute);font-style:italic}
.wrapbox .wfoot{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-top:22px;flex-wrap:wrap}
.wrapbox .wfoot small{color:var(--parch-mute);font-size:12.5px}
.wrapbox button{font-family:var(--f-title);background:#1c160d;color:var(--gold-bright);border:1px solid var(--gold-deep);
 border-radius:4px;padding:9px 22px;cursor:pointer;font-weight:600}
@keyframes wrapin{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
#ceremony{position:fixed;inset:0;z-index:101;display:none;place-items:center;
 background:radial-gradient(circle at 50% 45%,rgba(30,24,14,.96),rgba(6,4,10,.985) 72%);backdrop-filter:blur(4px)}
#ceremony.on{display:grid}
.cerbox{position:relative;min-height:340px;min-width:min(520px,92vw);border-radius:6px;overflow:hidden;display:flex;align-items:center;justify-content:center;
 background:radial-gradient(circle at center,rgba(34,27,15,.97),rgba(8,6,14,.98) 70%);border:1px solid var(--gold);box-shadow:0 26px 70px -18px rgba(0,0,0,.9)}
.cerbox .rays{position:absolute;top:50%;left:50%;width:640px;height:640px;transform:translate(-50%,-50%);opacity:.55;animation:slowspin 40s linear infinite,raysin .9s var(--ease) both;
 -webkit-mask-image:radial-gradient(circle,transparent 0 24%,#000 46%);mask-image:radial-gradient(circle,transparent 0 24%,#000 46%)}
@keyframes slowspin{to{transform:translate(-50%,-50%) rotate(360deg)}}
.cerbox .ccontent{position:relative;text-align:center;z-index:2;padding:24px 34px}
.cerbox .ccontent::before{content:'';position:absolute;inset:-18px -40px;z-index:-1;border-radius:50%;
 background:radial-gradient(closest-side,rgba(8,6,14,.92),rgba(8,6,14,.7) 60%,transparent)}
@keyframes raysin{from{opacity:0;scale:.7}}
.cerbox .bloom>*{animation:bloom .6s var(--ease) both}
.cerbox .bloom .ce{animation-delay:.12s}.cerbox .bloom .clvl{animation:bloomlvl .8s var(--ease) .18s both}
.cerbox .bloom .cdeva{animation-delay:.38s}.cerbox .bloom .ctitle{animation-delay:.46s}
@keyframes bloom{from{opacity:0;transform:translateY(8px)}}
@keyframes bloomlvl{from{opacity:0;transform:scale(.9);filter:blur(4px)}}
.cerbox .ce{font-family:var(--f-mono);font-size:12px;letter-spacing:.22em;text-transform:uppercase;color:var(--peacock-bright);margin-bottom:8px}
.cerbox .clvl{font-family:var(--f-display);font-weight:900;font-size:64px;line-height:1;color:transparent;
 background:linear-gradient(180deg,#fff6df,var(--gold) 55%,var(--gold-deep));-webkit-background-clip:text;background-clip:text;text-shadow:0 4px 30px rgba(231,182,75,.5)}
.cerbox .cdeva{font-family:var(--f-deva);font-size:20px;color:var(--parch);opacity:.95;margin-top:6px;text-shadow:0 1px 3px rgba(0,0,0,.6)}
.cerbox .ctitle{font-family:var(--f-serif);font-style:italic;font-size:18px;color:var(--parch);margin-top:8px;text-shadow:0 1px 3px rgba(0,0,0,.6)}
.cerbox .ctitle b{color:var(--gold-bright);font-style:normal}
.cerbox .diya{position:absolute;bottom:26px}.cerbox .diya.d1{left:60px}.cerbox .diya.d2{right:60px}
.cerbox .flick{animation:flick 1.6s ease-in-out infinite,lampin .5s var(--ease) .7s backwards;transform-box:fill-box;transform-origin:center bottom}
.cerbox .d2 .flick{animation-delay:-.7s,.86s}
@keyframes lampin{from{opacity:0;scale:.5}}
@keyframes flick{0%,100%{transform:scale(1) rotate(-2deg)}50%{transform:scale(1.08) rotate(2deg)}}
#ceremony button{position:absolute;bottom:18px;left:50%;transform:translateX(-50%);font-family:var(--f-title);letter-spacing:.04em;
 background:#1c160d;color:var(--gold-bright);border:1px solid var(--gold-deep);border-radius:4px;padding:9px 22px;cursor:pointer;font-weight:600;z-index:3}
*:focus-visible{outline:2px solid var(--gold-bright);outline-offset:2px;border-radius:3px}
.sh-deep{--sh-deep:0 24px 60px -20px rgba(0,0,0,.8)}
:root{--sh-deep:0 24px 60px -20px rgba(0,0,0,.8)}
/* mobile radial bottom-nav (template §7): a centre 'practice' orb + four sections */
#mnav{display:none;justify-content:space-around;align-items:flex-end;padding:8px 10px 12px;
 border-top:1px solid var(--line-gold);background:linear-gradient(180deg,rgba(35,29,24,.6),rgba(8,11,32,.95));
 position:sticky;bottom:0;z-index:80}
#mnav .ni{display:flex;flex-direction:column;align-items:center;justify-content:flex-end;gap:4px;font-family:var(--f-mono);font-size:10px;
 letter-spacing:.06em;color:var(--parch-dim);text-transform:uppercase;background:none;border:none;cursor:pointer;
 padding:6px 8px;min-width:56px;min-height:48px}
/* #6 — with 8 nav items the labels truncate on a phone. Below the common breakpoints, shrink the
   per-item footprint (smaller label, tighter padding, no min-width) so all 8 fit without clipping;
   under 360px drop to icons-only (label hidden) but keep a ≥44px tap height. */
@media(max-width:430px){#mnav{padding:8px 4px 12px}#mnav .ni{min-width:0;padding:6px 3px;font-size:12px;letter-spacing:0;gap:3px}}
@media(max-width:360px){#mnav .ni .nlabel{display:none}#mnav .ni{min-height:46px}}
#mnav .ni.on{color:var(--gold-bright)}
#mnav .ni.center{margin-top:-24px}
#mnav .ni.center .orb{width:52px;height:52px;border-radius:50%;background:radial-gradient(circle at 40% 35%,var(--gold-bright),var(--gold-deep));
 display:flex;align-items:center;justify-content:center;box-shadow:0 8px 22px -6px rgba(231,182,75,.7),inset 0 1px 0 rgba(255,255,255,.5);border:2px solid rgba(255,246,223,.3)}
/* mobile: header stays a single compact bar; the bottom radial nav is the primary nav */
@media(max-width:900px){
 header{flex-wrap:wrap;gap:10px;padding:10px 14px}
 .creed{display:none}
 .tab{padding:14px 13px}                 /* >=44px hit area */
 .hud{font-size:12px;gap:8px}
 #prail{display:none}                 /* the rail is desktop-only; mobile uses the radial nav */
 main{grid-template-columns:1fr;overflow-x:hidden}
 #content{overflow-x:hidden}
 body{overflow:auto}
 #mnav{display:flex}
 /* the editor toolbar must wrap on narrow screens — root cause of the horizontal overflow */
 .edtoolbar{flex-wrap:wrap}
 .edtoolbar .grow{flex-basis:100%;height:0}
 #chatsbtn,#penaltybtn{padding:14px 12px}   /* >=44px hit area */
 .edtoolbar select{padding:14px 10px}
 .seg span{padding:14px 12px}
 .edtoolbar button{padding-top:12px;padding-bottom:12px}
 /* #4 — the editor-only header controls + the XP HUD only make sense in the Arena. On every
    OTHER SPA view (forest/overview/leaderboard/profile/library/settings/admin) they wasted
    ~200px of precious phone height, so hide them there and let the view own the screen. The
    EKALAVYA brand stays as a slim identity bar. */
 body:not([data-view="practice"]) #chatsbtn,
 body:not([data-view="practice"]) #edtoggle,
 body:not([data-view="practice"]) #penaltybtn,
 body:not([data-view="practice"]) .timerwrap,
 body:not([data-view="practice"]) #hud{display:none}
 /* #1 — the Forest gets a full-height pane: no header chrome above it (per the rule above), and
    the map fills the viewport minus the bottom nav so it's actually usable, not a thin strip. */
 body[data-view="tree"] header{padding:8px 14px}
 body[data-view="tree"] #tree{min-height:calc(100dvh - 118px)}
 .mapframe{touch-action:none}            /* let the map's pinch/pan own the gesture */
}
/* #5 — LANDSCAPE phones (short viewport): header + toolbar + input + nav ate the whole height,
   pushing the editor/chat off-screen. Collapse the header to ONE compact row and trim vertical
   padding so the Arena body keeps the remaining height. */
@media(max-height:480px) and (max-width:1000px){
 header{flex-wrap:nowrap;overflow-x:auto;padding:5px 10px;gap:7px;-webkit-overflow-scrolling:touch}
 header>*{flex:0 0 auto}
 .creed{display:none}
 .tab,#chatsbtn,#penaltybtn,.timerwrap>button,#wrapbtn{padding:8px 10px;min-height:38px}
 .hud{font-size:12px;gap:6px}
 #mnav{padding:3px 8px 4px}
 #mnav .ni{min-height:38px;padding:3px 6px;font-size:12px;gap:1px}
 #mnav .ni.center{margin-top:-14px}
 #mnav .ni.center .orb{width:40px;height:40px}
 .resumebar{display:none}   /* reclaim the optional résumé-upload row for the editor/chat in landscape */
}
/* ===== #6/#7 — per-view mobile polish (tables, cards, chooser, inputs) ===== */
@media(max-width:560px){
 /* #7 — the mode-chooser tiles: single column + wrap long descriptions so nothing clips the
    right edge; roomy tap area. */
 .modes-grid{grid-template-columns:1fr}
 .modes-card{padding:20px 16px}
 .mt-d{overflow-wrap:anywhere}
 .modetile{padding:14px}
 /* #6 — Leaderboard: trim the side gutters so more of the (horizontally-scrollable) table shows,
    and make the scroll affordance obvious. The .lb-tablewrap already scrolls; just give it room. */
 .lb-wrap{padding:20px 12px 60px}
 .lb-tablewrap{-webkit-overflow-scrolling:touch}
 table.lb th,table.lb td{padding:9px 10px}
 /* #6 — Admin pending card: stack Approve/Reject BELOW the email/timestamp so the buttons never
    overlap a long email. Full-width, thumb-sized. */
 .admin-wrap{padding:20px 14px 60px}
 .pendrow{flex-direction:column;align-items:stretch;gap:12px}
 .pendrow .pbtns{width:100%}
 .pendrow .p-approve,.pendrow .p-reject{flex:1;text-align:center;padding:12px 14px;min-height:44px}
 /* #7 — chat input: on narrow screens the Send button crowded the placeholder. Let the textarea
    shrink freely and keep Send compact so the placeholder stays readable. */
 .inbar{gap:6px;padding:10px}
 .inbar textarea{min-width:0;font-size:16px}   /* 16px stops iOS auto-zoom on focus */
 .inbar .send{flex:none;padding:0 14px}
 /* mv — Settings Provider row: the <select> is a wide sibling of .si, so the horizontal
    setrow shoved it off the right edge (clipped) and squeezed the label to a sliver. Stack
    the row and let the select go full-width. Toggle rows stay horizontal (toggles are narrow).
    Scoped to rows that contain a select so nothing else is touched. */
 .setrow:has(select){flex-direction:column;align-items:stretch;gap:10px}
 .setrow select{width:100%;font-size:16px;padding:12px 12px}   /* 16px stops iOS auto-zoom */
}
/* ============================================================================
   MOBILE CHAT-FIRST ARENA (phones only, ≤900px). Models the interaction of
   Claude/ChatGPT mobile — a full-height scrolling conversation with a sticky
   auto-growing bottom input — skinned entirely in Eklavya's dark+gold world.
   The code Editor + Canvas become an on-demand near-fullscreen slide-over
   (hidden by default). Desktop split-pane is untouched (this whole block is
   inside a phone media query + JS ek-mobile gate). ============================ */
@media(max-width:900px){
 /* the arena owns a fixed viewport slab: header + sticky bottom-nav frame it, the
    chat conversation fills everything between. dvh keeps it honest when the URL bar or
    keyboard changes the visible height (interactive-widget=resizes-content shrinks 100dvh
    to the band above the keyboard, so no keyboard-height math is needed). */
 body[data-view="practice"]{--kb:0px}      /* retained as a 0 default for the editor slide-over calc */
 body[data-view="practice"] #content{position:relative}
 body[data-view="practice"] #practice{
   display:flex;flex-direction:column;
   height:calc(var(--vvh,100dvh) - var(--ek-hdr,52px) - var(--ek-nav,64px) - env(safe-area-inset-top,0px));
   min-height:0}
 /* While the learner is typing (input focused → keyboard up) hide the bottom nav and reclaim its
    band, so the composer sits DIRECTLY on top of the keyboard (Claude/ChatGPT) with no dead gap.
    interactive-widget=resizes-content already shrinks 100dvh to the area above the keyboard, so
    this needs NO keyboard-height math — focus/blur alone drives it, which killed the old
    double-count that left a void between the composer and the keyboard. */
 body[data-view="practice"].kbtyping #practice{height:calc(var(--vvh,100dvh) - var(--ek-hdr,52px) - env(safe-area-inset-top,0px))}
 body[data-view="practice"].kbtyping{height:var(--vvh,100dvh)}   /* iOS: nothing below the composer to scroll to */
 body[data-view="practice"].kbtyping #mnav{display:none}
 /* ── chat column = the whole arena; a real message thread ── */
 body[data-view="practice"] #practice > .col.chat{
   flex:1 1 auto;min-height:0;border-right:none;display:flex;flex-direction:column}
 body[data-view="practice"] .log{
   padding:18px 12px 10px;gap:14px;-webkit-overflow-scrolling:touch;scroll-behavior:smooth}
 /* ── message rhythm à la Claude/ChatGPT, re-skinned: the guru speaks on Pithora parchment
    (left), the learner in a teal reed bubble (right). No per-turn eyebrow labels — alignment +
    treatment carry who's speaking (labels are desktop-only chrome), so the thread breathes. ── */
 body[data-view="practice"] .msg{max-width:84%;font-size:16px;padding:12px 15px;line-height:1.62;
   border-radius:16px}
 body[data-view="practice"] .msg.ai{border-radius:6px 16px 16px 16px}
 body[data-view="practice"] .msg.you{border-radius:16px 6px 16px 16px}
 body[data-view="practice"] .msg .who{display:none}       /* drop the ALL-CAPS label on every bubble */
 body[data-view="practice"] .msg + .msg{margin-top:2px}   /* consecutive turns already have gap:14px */
 body[data-view="practice"] .msg p{margin:4px 0}
 body[data-view="practice"] .msg p:first-child{margin-top:0}
 body[data-view="practice"] .msg p:last-child{margin-bottom:0}
 body[data-view="practice"] .msg code{font-size:13.5px}
 /* code blocks: a dark, legible, horizontally-scrollable surface even inside the parchment
    bubble — never let a long line burst the bubble or the viewport. */
 body[data-view="practice"] .msg pre{max-width:100%;margin:8px 0;border-radius:10px;
   -webkit-overflow-scrolling:touch}
 body[data-view="practice"] .msg pre code{font-size:12.5px;line-height:1.5}
 body[data-view="practice"] .msg ul,
 body[data-view="practice"] .msg ol{padding-left:20px;margin:6px 0}
 body[data-view="practice"] .msg blockquote{margin:8px 0}
 /* the log fills all space between header and the (résumé bar +) composer; its content scrolls.
    In the EMPTY state its single child is the welcome hero, which `margin:auto` centres — so the
    hero sits in the middle of the message area (chat-app empty-state), never floating high with a
    void beneath. `justify-content:center` reinforces this when the hero is the only child. */
 body[data-view="practice"] .log{justify-content:center}
 body[data-view="practice"] .log:has(.msg),
 body[data-view="practice"] .log:has(.sysline){justify-content:flex-start}   /* once chatting, top-align the thread */
 /* the résumé-upload row is optional chrome — on phones keep it to a single compact line (drop
    the two-line hint) so it doesn't inflate the bottom block and shove the hero upward. */
 body[data-view="practice"] .resumebar{padding:6px 12px 0}
 body[data-view="practice"] .resumehint{display:none}
 /* ── sticky bottom composer (Claude/ChatGPT pattern), pinned to the bottom ALWAYS (empty state
    too) and above the keyboard. `margin-top:auto` guarantees it hugs the bottom even when the log
    is short, so there is never a dead void below the input. ── */
 body[data-view="practice"] .col.chat .inbar{
   position:sticky;bottom:0;z-index:6;margin-top:auto;
   gap:8px;padding:10px 12px;   /* no bottom inset: the nav (which carries it) or the keyboard is always below */
   background:linear-gradient(180deg,rgba(10,14,26,.72),rgba(8,11,24,.94));
   border-top:1px solid var(--line-gold);align-items:flex-end}
 /* the textarea must be tall enough for ONE line of the (shortened) placeholder — no clip. It
    auto-grows as the learner types, capped at ~26dvh so a long draft never swallows the thread
    (it scrolls internally past that, like Claude/ChatGPT). */
 body[data-view="practice"] .inbar textarea{
   font-size:16px;padding:12px 15px;border-radius:16px;max-height:26dvh;
   min-height:48px;line-height:1.35;background:rgba(6,9,20,.72);border-color:var(--line-gold)}
 body[data-view="practice"] .inbar textarea::placeholder{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
 body[data-view="practice"] .inbar .send{
   flex:none;align-self:stretch;border-radius:12px;padding:0 18px;min-height:48px}
 body[data-view="practice"] .inbar .rewind{align-self:stretch;min-height:48px}
 /* scroll-to-latest FAB (Claude/ChatGPT pattern): a small gold pill that appears when the
    learner has scrolled up, floating just above the composer, never over the input or nav. */
 body[data-view="practice"] .scrolllatest{
   display:flex;align-items:center;justify-content:center;position:absolute;
   left:50%;transform:translateX(-50%);bottom:72px;
   z-index:7;width:38px;height:38px;border-radius:50%;cursor:pointer;
   color:var(--gold-bright);background:linear-gradient(180deg,rgba(30,24,18,.96),rgba(14,11,26,.96));
   border:1px solid var(--line-gold);box-shadow:0 8px 22px -8px rgba(0,0,0,.8);font-size:17px;
   opacity:0;pointer-events:none;transition:opacity .2s}
 body[data-view="practice"] .scrolllatest.show{opacity:1;pointer-events:auto}
 body[data-view="practice"] .scrolllatest[hidden]{display:none}
 /* the empty-state hero: a touch larger so it reads as a proper centred empty-state, never dwarfs
    a live thread (the :has rule above top-aligns real messages). */
 body[data-view="practice"] .arena-welcome{max-width:320px;padding:18px 20px;margin:auto}
 body[data-view="practice"] .arena-welcome .aw-deva{font-size:30px}
 body[data-view="practice"] .arena-welcome .aw-title{font-size:20px}
 body[data-view="practice"] .arena-welcome .aw-sub{font-size:14.5px}
 /* ── Editor + Canvas: an on-demand slide-over, HIDDEN by default on phones ── */
 body[data-view="practice"] #practice > .col:not(.chat){
   position:fixed;left:0;top:0;width:100vw;max-width:100vw;
   height:calc(var(--vvh,100dvh) - var(--kb));z-index:1150;
   background:var(--indigo-night);overflow-x:hidden;
   /* closed: shove it a FULL viewport down (not 101% of its own possibly-shrunk height) so a
      keyboard-shortened slab can never leave the editor toolbar peeking below the composer. */
   transform:translateY(100dvh);transition:transform .32s var(--ease-drawer);
   box-shadow:0 -18px 50px -12px rgba(0,0,0,.75);
   will-change:transform;display:flex;flex-direction:column;overscroll-behavior:contain}
 body[data-view="practice"].ed-open #practice > .col:not(.chat){transform:none}
 /* even when the desktop 'nocode' class is set, the mobile slide-over rule owns visibility */
 body[data-view="practice"] #practice.nocode > .col:not(.chat){display:flex}
 /* slide-over header: a clear "← Chat" way back + the mode + Run/Submit within reach */
 body[data-view="practice"] .edtoolbar{
   position:sticky;top:0;z-index:2;flex-wrap:wrap;gap:8px;
   padding:calc(8px + env(safe-area-inset-top,0px)) 12px 8px;
   background:linear-gradient(180deg,rgba(20,16,10,.96),rgba(12,10,20,.96));
   border-bottom:1px solid var(--line-gold)}
 body[data-view="practice"] .ed-back{
   display:inline-flex;align-items:center;gap:6px;order:-1;
   font-family:var(--f-title);font-size:14px;color:var(--gold-bright);
   background:rgba(231,182,75,.1);border:1px solid var(--line-gold);border-radius:8px;
   padding:9px 13px;min-height:44px;cursor:pointer}
 body[data-view="practice"] .edtoolbar button,
 body[data-view="practice"] .edtoolbar .modelaunch{min-height:44px}
 /* the Editor/Canvas seg + Run/Submit must never clip off the right edge: let the seg wrap
    to its own full-width row and keep the action buttons roomy. */
 body[data-view="practice"] .edtoolbar .seg{flex:1 1 100%;order:5;justify-content:center}
 body[data-view="practice"] .edtoolbar .grow{display:none}
 body[data-view="practice"] .edtoolbar .modelaunch{flex:1 1 auto;min-width:0;overflow:hidden;
   white-space:nowrap;text-overflow:ellipsis;padding-left:12px;padding-right:12px}
 /* Run/New/Submit share one row and shrink evenly so Submit never clips off the edge */
 body[data-view="practice"] .edtoolbar .run,
 body[data-view="practice"] .edtoolbar .submit,
 body[data-view="practice"] .edtoolbar > .ghost{order:6;flex:1 1 0;min-width:0;
   padding-left:8px;padding-right:8px;white-space:nowrap}
 body[data-view="practice"] .edtoolbar{width:100%;max-width:100vw}
 /* Labs shares the Editor/Canvas row, so Run and Submit keep their room on the row below */
 body[data-view="practice"] .edtoolbar .seg{flex:1 1 60%}
 body[data-view="practice"] .edtoolbar > .ghost.labs{order:5;flex:0 0 auto;padding-left:16px;padding-right:16px}
 body[data-view="practice"] .edtoolbar .run,
 body[data-view="practice"] .edtoolbar .submit,
 body[data-view="practice"] .edtoolbar > .ghost:not(.labs){flex-basis:25%}
 body[data-view="practice"] #editor{flex:1 1 auto;min-height:0;width:100%;max-width:100vw}
 /* Labs on a phone: the file list is a drawer over the editor, every control is a 44px target */
 body[data-view="practice"] #edwrap{width:100%;max-width:100vw}
 body[data-view="practice"] .extree{position:absolute;top:0;bottom:0;left:0;width:min(80vw,300px);z-index:6;font-size:14px;
   background:rgba(8,11,22,.98);box-shadow:14px 0 32px -12px rgba(0,0,0,.85)}
 body[data-view="practice"] .extree .ext-f,body[data-view="practice"] .extree summary{min-height:44px;display:flex;align-items:center}
 body[data-view="practice"] .ext-tab{min-height:44px}
 body[data-view="practice"] .ext-tab .ext-x{padding:12px 10px}
 body[data-view="practice"] .exbar{flex-wrap:wrap;padding:8px 12px;max-width:100vw}
 body[data-view="practice"] .exbar .ex-title{order:-1}
 body[data-view="practice"] .exbar .grow{display:none}
 body[data-view="practice"] .exbar button{flex:1 1 auto;min-height:44px;padding-left:8px;padding-right:8px}
 body[data-view="practice"] #exres{max-height:48%}
 body[data-view="practice"] .ex-loc{padding:10px 0}
 body[data-view="practice"] .exlist{padding:18px 14px}
 body[data-view="practice"] .col[data-ed^="lab"] .edtoolbar > .ghost:not(.labs){display:none}
 body[data-view="practice"] .exl-firm select,body[data-view="practice"] .exl-search{min-height:44px;font-size:16px}
 body[data-view="practice"] .exl-src summary{padding:10px 0}
 body[data-view="practice"] .exl-filters button,body[data-view="practice"] .exl-acts button{min-height:44px}
 body[data-view="practice"] .exbar .ex-morewrap{flex:1 1 auto;display:flex}
 body[data-view="practice"] .exbar .ex-menu{position:fixed;left:12px;right:12px;top:auto;bottom:12px}
 body[data-view="practice"] .exbar .ex-clock{order:-1;margin-left:auto}
 body[data-view="practice"] .exbar .ex-title{flex:1 1 0;min-width:55%}
 body[data-view="practice"] .excmd input{font-size:16px;min-height:44px}
 body[data-view="practice"] .excmd button,body[data-view="practice"] .ex-sure button{min-height:44px}
 body[data-view="practice"] .ex-rowacts button{padding:10px 0}
 body[data-view="practice"] #canvaspane{flex:1 1 auto;min-height:0;width:100%;max-width:100vw}
 /* ── condensed header: a slim identity + a compact overflow menu, no wrapping ── */
 body[data-view="practice"] header{flex-wrap:nowrap;gap:8px;padding:8px 12px;
   min-height:52px;overflow:visible}
 body[data-view="practice"] header .logo{font-size:16px}
 body[data-view="practice"] header .brand .bowmark svg{width:15px;height:19px}
 /* fold the editor-only session controls into a tap-to-open ⋯ menu */
 body[data-view="practice"] .hdr-more{
   display:inline-flex;align-items:center;justify-content:center;flex:none;
   width:44px;height:44px;border-radius:10px;cursor:pointer;
   color:var(--gold-bright);background:rgba(231,182,75,.08);border:1px solid var(--line-gold);
   font-size:19px;line-height:1}
 /* the tray (penalty/Timer/Wrap-up) collapses to nothing on phones until ⋯ opens it as a
    stacked popover. Chats + Editor stay as visible pills in the slim bar. */
 body[data-view="practice"] .hdr-tray{display:none}
 body[data-view="practice"].hdrmenu .hdr-tray{display:flex}
 body[data-view="practice"] .hdr-tray{
   position:absolute;top:calc(100% + 6px);right:10px;z-index:120;
   flex-direction:column;gap:8px;width:min(250px,74vw);padding:12px;
   background:linear-gradient(160deg,rgba(30,24,18,.99),rgba(14,11,26,.99));
   border:1px solid var(--line-gold);border-radius:12px;
   box-shadow:0 20px 50px -14px rgba(0,0,0,.8)}
 body[data-view="practice"] .hdr-tray > #penaltybtn,
 body[data-view="practice"] .hdr-tray > #wrapbtn{
   display:flex;width:100%;justify-content:flex-start;text-align:left;
   border-radius:8px;min-height:46px}
 body[data-view="practice"] .hdr-tray > .timerwrap{display:block;width:100%}
 body[data-view="practice"] .hdr-tray > .timerwrap > button{width:100%;min-height:46px}
 /* the Chats + Editor pills stay in the slim bar; compact HUD chip beside them */
 body[data-view="practice"] #chatsbtn,
 body[data-view="practice"] #edtoggle{flex:none;min-height:44px;padding:10px 11px;border-radius:9px}
 body[data-view="practice"] .hud{font-size:12px;gap:5px;flex:0 1 auto;min-width:0;
   flex-wrap:nowrap;overflow:hidden;max-width:38vw}
 body[data-view="practice"] .hud .rank{display:none}
 body[data-view="practice"] .hud .prog{display:none}   /* the ring + streak flame carry the HUD; the verbose 'Lv N · % → R' text is desktop-only */
 body[data-view="practice"] .hud svg{width:24px;height:24px;flex:none}
 body[data-view="practice"] header .spacer{flex:1 1 0;min-width:0}
 body[data-view="practice"] header .who{display:none}   /* provider chip is redundant chrome on a phone header */
 /* when the slide-over editor is open, keep the bottom nav out of the way */
 body[data-view="practice"].ed-open #mnav{display:none}
}
@media(max-width:900px) and (max-height:520px){
 /* landscape phones: the composer must not eat the whole slab */
 body[data-view="practice"] .inbar textarea{max-height:120px;min-height:40px}
}
@media(max-width:400px){
 /* very narrow phones: tighten the slim bar so brand + Chats + Editor + HUD + ⋯ all fit
    without pushing the ⋯ off the right edge. Chats collapses to its icon, HUD to the ring. */
 body[data-view="practice"] header{gap:5px;padding:8px 10px}
 body[data-view="practice"] header .logo{font-size:13px;letter-spacing:.05em}
 body[data-view="practice"] #chatsbtn,
 body[data-view="practice"] #edtoggle{padding:10px 6px;font-size:12px;letter-spacing:0}
 body[data-view="practice"] .helpbtn{width:28px;height:28px;margin-right:0}
 body[data-view="practice"] .hud{max-width:30px}
 body[data-view="practice"] .hud .flame{display:none}
}
/* ============================================================================
   PHONE + TABLET COMPATIBILITY PASS. Every rule below sits inside a small-screen
   (≤1024px) or touch-only (hover:none / pointer:coarse) media query, so laptops and
   desktops render exactly as before. ============================================ */
/* Touch screens have no hover: keep hover-revealed controls visible and thumb-sized, and drop
   hover "lift" transforms that would otherwise stick after a tap. */
@media(hover:none){
 html{-webkit-tap-highlight-color:rgba(231,182,75,.16)}
 .chatitem{padding-top:4px;padding-bottom:4px;padding-right:2px}
 .chatitem .cedit{opacity:.85;width:44px;height:44px;display:inline-flex;align-items:center;justify-content:center;border-radius:8px}
 .chatitem .cedit .bico{width:16px;height:16px}
}
/* Coarse pointers (phones, tablets): 16px fields stop iOS zooming in on focus; small chips get an
   invisible 44px hit area (the drawn chip keeps its size). */
@media(pointer:coarse){
 input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=file]):not([type=color]),select,textarea{font-size:16px}
 .lib-pill,.fbrow button,.arena-welcome .aw-begin,.modelpick,button.who{position:relative}
 .lib-pill::after,.arena-welcome .aw-begin::after,.modelpick::after,button.who::after{content:"";position:absolute;left:0;right:0;top:50%;height:44px;transform:translateY(-50%)}
 .fbrow button::after,.helpbtn::after{content:"";position:absolute;left:50%;top:50%;width:44px;height:44px;transform:translate(-50%,-50%)}
 table.lb th{padding-top:16px;padding-bottom:16px}
 .artcard .apin{top:4px;right:4px;width:44px;height:44px}
 .fc-more{margin:-18px 0 -12px;padding:14px 0}
 .resumebar button.ghost,.newchat,.empty-cta{min-height:44px}
 #chooser-ov .ekch-close{width:44px;height:44px}
 #chooser-ov .ekch-chip::after{content:"";position:absolute;left:0;right:0;top:50%;height:44px;transform:translateY(-50%)}
}
/* iPhone notch / home indicator (viewport-fit=cover): keep the app clear of the safe areas. */
@media(max-width:1024px){
 body{padding-top:env(safe-area-inset-top,0px);padding-left:env(safe-area-inset-left,0px);padding-right:env(safe-area-inset-right,0px)}
 #drawer{padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px);padding-left:env(safe-area-inset-left,0px)}
 .drawerhead .x{width:44px;height:44px;margin:-10px -10px -10px auto;font-size:22px}
 .chatitem .ct{font-size:14px}
 .modes-ov{padding:max(24px,env(safe-area-inset-top,0px)) max(24px,env(safe-area-inset-right,0px)) max(24px,env(safe-area-inset-bottom,0px)) max(24px,env(safe-area-inset-left,0px))}
 .modes-card{max-height:88dvh}
}
/* Tablets in the desktop layout (901–1024px, e.g. iPad landscape / iPad Pro portrait): the rail
   + split pane leave too little width for one editor toolbar row, so let it wrap. */
@media(min-width:901px) and (max-width:1024px){
 .edtoolbar{flex-wrap:wrap}
 .edtoolbar .grow{display:none}
}
/* touch screens in the desktop layout (iPads): thumb-sized header controls */
@media(min-width:901px) and (pointer:coarse){
 header .tab,#penaltybtn,#timerbtn,#wrapbtn,#chatsbtn{min-height:44px}
}
@media(max-width:900px){
 body{height:100dvh}   /* 100vh is the tallest viewport on phones: the bottom nav sat under the URL bar */
 /* bottom nav: five slots (the rest are in the More sheet) + the home-indicator inset */
 #mnav{padding-bottom:calc(12px + env(safe-area-inset-bottom,0px))}
 #mnav .ni{flex:1 1 0;min-width:0;max-width:96px;min-height:48px;padding:6px 2px;font-size:12px;letter-spacing:0}
 #mnav .ni .nlabel{display:inline}
 .mmore.open{display:flex}
 .mmore{flex-direction:column;position:fixed;z-index:85;right:max(10px,env(safe-area-inset-right,0px));
   bottom:calc(var(--ek-nav,72px) + 8px);width:min(260px,calc(100vw - 20px));max-height:calc(100dvh - var(--ek-nav,72px) - 24px);overflow-y:auto;
   padding:8px;gap:2px;border-radius:12px;background:linear-gradient(160deg,rgba(30,24,18,.99),rgba(14,11,26,.99));
   border:1px solid var(--line-gold);box-shadow:0 20px 50px -14px rgba(0,0,0,.8)}
 .mmore .mm-item{display:flex;align-items:center;gap:12px;width:100%;min-height:48px;padding:10px 12px;border-radius:8px;
   font-family:var(--f-title);font-size:16px;color:var(--parch-dim);background:none;border:1px solid transparent;cursor:pointer;text-align:left}
 .mmore a.mm-item{text-decoration:none}
 .mmore .mm-item[hidden]{display:none}
 .mmore .mm-item.on{color:var(--gold-bright);border-color:var(--line-gold);background:rgba(231,182,75,.08)}
 .mmore .mm-item svg{flex:none}
 .mmore .mm-logout{margin:4px 0 0;padding-top:4px;border-top:1px solid var(--line-soft)}
 .mmore .mm-logout .mm-item{color:var(--vermilion-glow)}
 /* the arena ⋯ menu also offers the mode picker (it otherwise lives in the editor slide-over) */
 body[data-view="practice"] .hdr-tray > .hdr-mode{display:flex;align-items:center;gap:6px;width:100%;min-height:46px;
   border-radius:8px;padding:9px 12px;font-family:var(--f-title);font-size:14px;color:var(--gold-bright);
   background:rgba(231,182,75,.08);border:1px solid var(--line-gold);cursor:pointer;text-align:left}
 /* the editor slide-over covers the notch in landscape */
 body[data-view="practice"] #practice > .col:not(.chat){padding-left:env(safe-area-inset-left,0px);padding-right:env(safe-area-inset-right,0px)}
 /* a long code line scrolls inside its bubble instead of widening the thread */
 body[data-view="practice"] .msg{min-width:0;overflow-wrap:anywhere}
 body[data-view="practice"] .msg pre{overflow-x:auto}
 body[data-view="practice"] .log > .onb-threshold{flex-shrink:0}   /* the intro card was squashed and clipped its last line */
}
@media(max-width:560px){
 /* Forest: the title and the floating map-style switch collide on a phone, so the title row
    takes its own band above the map. */
 .treehead{position:relative;background:none}
}
@media(max-height:480px) and (max-width:1000px){
 #mnav{padding-bottom:calc(4px + env(safe-area-inset-bottom,0px))}
 #mnav .ni{min-height:38px;padding:3px 6px;font-size:12px;gap:1px}
}
/* ===== Motion: one place for what opens, closes and is pressed =====
   Panels are display:none when closed. `display … allow-discrete` keeps them on screen while they leave, and
   @starting-style gives the first frame when they arrive: plain transitions, so a second click turns them round
   midway. A browser without these simply shows and hides them as before. */
:where(button,select,.artpill,.seg span,.ext-tab){transition:var(--t-ui)}
button:where(:not(:disabled)):active,.rail-item:active,.rail-mini-hud:active,.artpill:active,.lib-pill:active,.empty-cta:active{scale:calc(1 - .03*var(--mv))}
button.modetile:active,button.ekch-panel:active:not(:disabled),.artcard:active:not(:has(button:active)),button.ld-card:active,button.ekch-camp:active,button.fd-opt:active:not(:disabled),button.mm-item:active,button.ap-row:active{scale:calc(1 - .015*var(--mv))}
button.fc-play:active{scale:none}
/* menus and popovers grow out of the control that opened them */
.mpop,.acctmenu,.tmenu,.ex-menu,.pr-menu,.atl-legend,.selpop,.askpop{transition:opacity .16s var(--ease),transform .16s var(--ease),display .16s allow-discrete}
.mpop{transform-origin:70px 100%}.acctmenu,.atl-legend,.selpop,.askpop{transform-origin:30px 100%}.tmenu,.ex-menu{transform-origin:calc(100% - 24px) 0}
.mpop[hidden],.acctmenu[hidden],.tmenu[hidden],.ex-menu[hidden],.atl-legend[hidden],.selpop:not(.on),.askpop:not(.on){opacity:0;transform:scale(calc(1 - .05*var(--mv)));pointer-events:none;transition-duration:.11s}
/* overlays: the backdrop fades, the card settles */
.modes-ov,.guide-ov,#wrapcard,#ceremony,#death{opacity:0;pointer-events:none;transition:opacity .16s ease,display .16s allow-discrete}
.modes-ov.on,.guide-ov.on,#wrapcard.on,#ceremony.on,#death.on{opacity:1;pointer-events:auto;transition-duration:.24s}
.modes-card,.guide-card,.wrapbox,.cerbox,.deathcard{transform:scale(calc(1 - .03*var(--mv)));transition:transform .16s var(--ease)}
.on>.modes-card,.on>.guide-card,.on>.wrapbox,.on>.cerbox,.on>.deathcard{transform:none;transition-duration:.24s}
#chooser-ov:not(.on){transition-duration:.12s}
#pdfreader{opacity:0;transform:translateY(calc(12px*var(--mv)));pointer-events:none;transition:opacity .14s ease,transform .14s var(--ease),display .14s allow-discrete}
#pdfreader.on{opacity:1;transform:none;pointer-events:auto;transition-duration:.22s}
/* the chooser covers the map at once (its scene is off by then), so only what is on it arrives: crest, then tiles */
#chooser-ov.on .ekch-crest{animation:risein .32s var(--ease) backwards}
#chooserModesGrid>*{animation:risein .3s var(--ease) var(--d,30ms) backwards}
#chooserModesGrid>:nth-child(5n+2){--d:65ms}#chooserModesGrid>:nth-child(5n+3){--d:95ms}#chooserModesGrid>:nth-child(5n+4){--d:120ms}#chooserModesGrid>:nth-child(5n){--d:140ms}
@keyframes risein{from{opacity:0;transform:translateY(12px)}}
/* messages from the top: they come down from the edge and go back to it */
#reclaim,#achtoast{opacity:0;transform:translate(-50%,calc(-120%*var(--mv)));transition:opacity .25s ease,transform .25s var(--ease),display .25s allow-discrete}
#reclaim.on,#achtoast.on{opacity:1;transform:translate(-50%,0);transition-duration:.4s}
/* the grove panel comes in from its own edge */
.atl-panel{transition:opacity .22s var(--ease),transform .22s var(--ease),display .22s allow-discrete}
.atl-panel[hidden]{opacity:0;transform:translateX(calc(28px*var(--mv)));pointer-events:none;transition-duration:.15s}
@starting-style{
 .mpop,.acctmenu,.tmenu,.ex-menu,.pr-menu,.atl-legend,.selpop.on,.askpop.on{opacity:0;transform:scale(calc(1 - .05*var(--mv)))}
 .modes-ov.on:not(#chooser-ov),.guide-ov.on,#wrapcard.on,#ceremony.on,#death.on{opacity:0}
 .on>.modes-card,.on>.guide-card,.on>.wrapbox,.on>.cerbox,.on>.deathcard{transform:scale(calc(1 - .03*var(--mv)))}
 #pdfreader.on{opacity:0;transform:translateY(calc(12px*var(--mv)))}
 #reclaim.on,#achtoast.on{opacity:0;transform:translate(-50%,calc(-120%*var(--mv)))}
 .atl-panel{opacity:0;transform:translateX(calc(28px*var(--mv)))}
}
@media(max-width:820px){   /* phones: the grove panel is a sheet */
 .atl-panel{transition-duration:.3s;transition-timing-function:var(--ease-drawer)}
 .atl-panel[hidden]{opacity:var(--mv);transform:translateY(calc(100%*var(--mv)));transition-duration:.2s}
 @starting-style{.atl-panel{opacity:var(--mv);transform:translateY(calc(100%*var(--mv)))}}
}
@media(max-width:900px){
 .mmore,body[data-view="practice"] .hdr-tray{opacity:0;transform:scale(calc(1 - .05*var(--mv)));pointer-events:none;transition:opacity .11s var(--ease),transform .11s var(--ease),display .11s allow-discrete}
 .mmore{transform-origin:calc(100% - 36px) 100%}body[data-view="practice"] .hdr-tray{transform-origin:calc(100% - 22px) 0}
 .mmore.open,body[data-view="practice"].hdrmenu .hdr-tray{opacity:1;transform:none;pointer-events:auto;transition-duration:.18s}
 @starting-style{.mmore.open,body[data-view="practice"].hdrmenu .hdr-tray{opacity:0;transform:scale(calc(1 - .05*var(--mv)))}}
 .ex-menu{transform-origin:50% 100%}
}
/* reduced motion: knobs jump, the phone editor fades in place of sliding, scrolling is immediate */
body.calm-motion .toggle i{transition:background-color var(--dur-2) ease}
body.calm-motion .log{scroll-behavior:auto!important}
@media(max-width:900px){
 body.calm-motion[data-view="practice"] #practice > .col:not(.chat){transform:none;opacity:0;visibility:hidden;transition:opacity .16s ease,visibility .16s}
 body.calm-motion[data-view="practice"].ed-open #practice > .col:not(.chat){opacity:1;visibility:visible}
}
</style></head><body data-view="practice">
<header>
  <div class="brand"><div class="logo"><span class="bowmark"><svg width="18" height="23" viewBox="0 0 58 76" aria-hidden="true"><path d="M14 6 C40 24 40 52 14 70" stroke="#e7b64b" stroke-width="4" stroke-linecap="round" fill="none"/><line x1="14" y1="6" x2="14" y2="70" stroke="#57d3ce" stroke-width="1.6"/><line x1="14" y1="38" x2="50" y2="38" stroke="#f7d98a" stroke-width="2.4"/><path d="M50 38 l-7 -5 M50 38 l-7 5" stroke="#f7d98a" stroke-width="2.4" stroke-linecap="round"/></svg></span> <span class="g">EKALAVYA</span></div><div class="creed">self-study · practice · mastery</div></div>
  <div class="spacer"></div>
  <!-- .hdr-tray is display:contents on desktop (transparent to layout → desktop pixel-identical);
       on phones it becomes a tap-to-open overflow popover so the slim bar stays chat-first. -->
  <button id="chatsbtn" onclick="openDrawer()">☰ Chats</button>
  <button class="tab" id="edtoggle" onclick="toggleEditor()" title="Open or close the code editor" aria-pressed="false">▤ Editor</button>
  <!-- .hdr-tray is display:contents on desktop (transparent to layout → desktop pixel-identical);
       on phones these three fold into a tap-to-open ⋯ popover so the slim bar stays chat-first. -->
  <div class="hdr-tray">
  <button class="hdr-mode" onclick="document.body.classList.remove('hdrmenu');openModes()" title="Choose a mode"><span class="ml-g">◈</span> <span class="hdr-modelabel">Daily practice</span> <span class="ml-caret">▾</span></button>
  <button id="penaltybtn" onclick="togglePenalty()" title="When on, pasting in a finished solution costs points and your streak. Click to turn it on or off.">Cheat penalty: off</button>
  <span class="timerwrap">
    <button id="timerbtn" onclick="toggleTimerMenu(event)" title="Optional focus timer — never ends the session on its own">⏱ Timer</button>
    <div id="timermenu" class="tmenu" hidden>
      <div class="tm-h">Focus timer · optional</div>
      <div class="tm-row"><button onclick="startTimer(15)">15m</button><button onclick="startTimer(25)">25m</button><button onclick="startTimer(45)">45m</button><button onclick="startTimer(60)">60m</button></div>
      <button class="tm-custom" onclick="customTimer()">Custom…</button>
      <button class="tm-stop" onclick="stopTimer()">Stop timer</button>
    </div>
  </span>
  <button id="wrapbtn" onclick="endSession()" title="Finish this session: Ekalavya sums it up and saves your progress"><svg class="bico" viewBox="0 0 24 24" fill="none" aria-hidden="true"><rect x="6" y="6" width="12" height="12" rx="2" stroke="currentColor" stroke-width="1.6"/></svg>End session</button>
  </div>
  <button class="helpbtn" onclick="openGuide()" title="Guide &amp; tour: what every button does" aria-label="Help: guide and tour">?</button>
  <div class="hud" id="hud"></div>
  <button class="hdr-more" aria-label="Session menu" onclick="toggleHdrMenu(event)">⋯</button>
  <button type="button" class="who" id="who" onclick="openModelPicker(event)" aria-haspopup="dialog" aria-controls="mpop"></button>
</header>
<main>
  <nav id="prail" aria-label="Sections">
    <button class="rail-new" onclick="showChooser()" title="Begin a new session: choose a topic or a mode">
      <svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>
      <span>New session</span>
    </button>
    <div class="rail-group">Practice</div>
    <div class="rail-item on" data-rail="practice" onclick="railGo('practice')" title="Train with Ekalavya: chat, code editor and drills"><svg width="17" height="17" viewBox="0 0 24 24" fill="none"><path d="M4 12 C10 7 14 7 20 12 C14 17 10 17 4 12" stroke="currentColor" stroke-width="1.6"/><line x1="4" y1="12" x2="20" y2="12" stroke="currentColor" stroke-width="1.6"/></svg><span class="rl"><span>Arena</span><small class="rail-sub">practice</small></span></div>
    <div class="rail-item" data-rail="feed" onclick="railGo('feed')" title="Short cards from the videos, papers and posts you follow: watch, prove it, grow your Forest"><svg width="17" height="17" viewBox="0 0 24 24" fill="none"><rect x="6" y="3" width="12" height="18" rx="2.5" stroke="currentColor" stroke-width="1.6"/><path d="M10.5 9.5v5l4-2.5z" fill="currentColor"/></svg><span class="rl"><span>Feed</span><small class="rail-sub">from your sources</small></span></div>
    <div class="rail-item" data-rail="path" onclick="railGo('path')" title="What you follow, your projects, and the order the Feed serves it in"><svg width="17" height="17" viewBox="0 0 24 24" fill="none"><circle cx="6" cy="19" r="2" stroke="currentColor" stroke-width="1.6"/><circle cx="18" cy="5" r="2" stroke="currentColor" stroke-width="1.6"/><path d="M8 19h6a3.5 3.5 0 0 0 0-7h-4a3.5 3.5 0 0 1 0-7h6" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg><span class="rl"><span>Your Path</span><small class="rail-sub">what comes next</small></span></div>
    <div class="rail-item" data-rail="papers" onclick="railGo('papers')" title="Research papers: what to read, and help while you read"><svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 3h9l4 4v14H6z"/><path d="M9 12h7M9 16h5"/></svg><span class="rl"><span>Papers</span><small class="rail-sub">read and ask</small></span></div>
    <div class="rail-item" data-rail="oss" onclick="railGo('oss')" title="Real issues to fix in projects that teach your topics, and your merged work"><svg width="17" height="17" viewBox="0 0 24 24" fill="none"><path d="M7 4v10M7 14a3 3 0 100 6 3 3 0 000-6zM17 4a3 3 0 100 6 3 3 0 000-6zM17 10c0 4-4 5-7.5 6" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg><span class="rl"><span>Open source</span><small class="rail-sub">fix real issues</small></span></div>
    <a class="rail-item" data-rail="test" href="/test" title="A timed coding test like the ones companies send, with a clock and hidden cases"><svg width="17" height="17" viewBox="0 0 24 24" fill="none"><circle cx="12" cy="13" r="8" stroke="currentColor" stroke-width="1.6"/><path d="M12 9v4l3 2M9 2h6" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg><span class="rl"><span>Online test</span><small class="rail-sub">timed job tests</small></span></a>
    <div class="rail-item rail-chats" role="button" tabindex="0" onclick="openDrawer()" onkeydown="if(event.key==='Enter')openDrawer()" title="Your past chats — open, rename or delete them"><svg width="17" height="17" viewBox="0 0 24 24" fill="none"><path d="M4 5h16v11H9l-5 4z" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/><line x1="8" y1="9" x2="16" y2="9" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><line x1="8" y1="12" x2="13" y2="12" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg><span>Chats</span></div>
    <div class="rail-item" data-rail="tree" onclick="railGo('tree')" title="Your skill map: every topic from your setup, growing as you master it"><svg width="17" height="17" viewBox="0 0 24 24" fill="none"><path d="M12 21V11M12 11a5 5 0 100-8 5 5 0 000 8z" stroke="currentColor" stroke-width="1.5"/></svg><span class="rl"><span>Forest Map</span><small class="rail-sub">your skill map</small></span></div>
    <div class="rail-item" data-rail="library" onclick="railGo('library')" title="Everything Ekalavya wrote for you: lessons, code, visuals and scenes"><svg width="17" height="17" viewBox="0 0 24 24" fill="none"><path d="M6 4h11a2 2 0 0 1 2 2v14H8a2 2 0 0 1-2-2z" stroke="currentColor" stroke-width="1.6"/></svg><span class="rl"><span>Library</span><small class="rail-sub">saved lessons</small></span></div>
    <div class="rail-group">Progress</div>
    <div class="rail-item" data-rail="priorities" onclick="railGo('priorities')" title="Choose which topics to work on now, next and later"><svg width="17" height="17" viewBox="0 0 24 24" fill="none"><path d="M5 6h14M5 12h10M5 18h6" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg><span>Priorities</span></div>
    <div class="rail-item" data-rail="prog" onclick="railGo('prog')" title="Your level, streak, goals and how much you have improved"><svg width="17" height="17" viewBox="0 0 24 24" fill="none"><path d="M3 11 L12 4 L21 11 V21 H3 Z" stroke="currentColor" stroke-width="1.6"/></svg><span class="rl"><span>Overview</span><small class="rail-sub">progress &amp; stats</small></span></div>
    <div class="rail-item rail-lb" data-rail="leaderboard" onclick="railGo('leaderboard')" hidden><svg width="17" height="17" viewBox="0 0 24 24" fill="none"><path d="M8 21h8M12 17v4M6 4h12v4a6 6 0 01-12 0z" stroke="currentColor" stroke-width="1.5"/><path d="M6 5H3v2a3 3 0 003 3M18 5h3v2a3 3 0 01-3 3" stroke="currentColor" stroke-width="1.5"/></svg> Leaderboard</div>
    <div class="rail-item" data-rail="profile" onclick="railGo('profile')" title="What Ekalavya knows about you — view or edit it"><svg width="17" height="17" viewBox="0 0 24 24" fill="none"><path d="M12 12a4 4 0 100-8 4 4 0 000 8z" stroke="currentColor" stroke-width="1.5"/><path d="M5 20c0-3.3 3.1-6 7-6s7 2.7 7 6" stroke="currentColor" stroke-width="1.5"/></svg> Profile</div>
    <div class="rail-item rail-settings" data-rail="settings" onclick="railGo('settings')" title="AI provider, reminders and other preferences"><svg width="17" height="17" viewBox="0 0 24 24" fill="none"><path d="M12 15a3 3 0 100-6 3 3 0 000 6z" stroke="currentColor" stroke-width="1.5"/><path d="M19 12a7 7 0 00-.1-1l2-1.5-2-3.4-2.3 1a7 7 0 00-1.7-1L16.5 2h-9l-.4 2.6a7 7 0 00-1.7 1l-2.3-1-2 3.4 2 1.5a7 7 0 000 2l-2 1.5 2 3.4 2.3-1a7 7 0 001.7 1L7.5 22h9l.4-2.6a7 7 0 001.7-1l2.3 1 2-3.4-2-1.5c.1-.3.1-.7.1-1z" stroke="currentColor" stroke-width="1.2"/></svg> Settings</div>
    <div class="rail-item rail-admin" data-rail="admin" onclick="railGo('admin')" hidden><svg width="17" height="17" viewBox="0 0 24 24" fill="none"><path d="M12 3l7 3v5c0 4.4-3 8.5-7 10-4-1.5-7-5.6-7-10V6z" stroke="currentColor" stroke-width="1.5"/><path d="M9 12l2 2 4-4" stroke="currentColor" stroke-width="1.5"/></svg> Admin</div>
    <div class="rail-mini-hud" id="acctbtn" role="button" tabindex="0" title="Account & sign out" onclick="toggleAcct(event)">
      <div class="rmh-meta"><div class="rmh-name" id="railname">You</div><div class="rmh-title" id="railtitle">Level 1</div></div>
      <span class="rmh-caret">▴</span>
    </div>
    <div class="acctmenu" id="acctmenu" hidden>
      <div class="am-hd">Signed in as</div>
      <div class="am-email" id="am_email">—</div>
      <form method="post" action="/logout"><button type="submit" class="am-logout">⎋ Log out</button></form>
    </div>
  </nav>
  <div id="content">
  <div id="practice" class="nocode">
    <div class="col chat">
      <div class="splitter" id="splitter" role="separator" aria-orientation="vertical" aria-label="Drag to resize the chat and the code editor" title="Drag to resize the chat and the editor"></div>
      <div class="log" id="log"><div class="arena-welcome" id="arenawelcome">
        <div class="aw-mark"><svg width="46" height="58" viewBox="0 0 58 76" aria-hidden="true"><path d="M14 6 C40 24 40 52 14 70" stroke="#e7b64b" stroke-width="4" stroke-linecap="round" fill="none"/><line x1="14" y1="6" x2="14" y2="70" stroke="#57d3ce" stroke-width="1.6"/><line x1="14" y1="38" x2="50" y2="38" stroke="#f7d98a" stroke-width="2.4"/><path d="M50 38 l-7 -5 M50 38 l-7 5" stroke="#f7d98a" stroke-width="2.4" stroke-linecap="round"/></svg></div>
        <div class="aw-deva">एकलव्य</div>
        <div class="aw-title">Nock the first arrow</div>
        <div class="aw-sub" id="awsub">Say hello or ask for a drill below, and Ekalavya takes it from there.</div>
        <div class="aw-actions"><button type="button" class="aw-begin" id="awbegin" onclick="beginSession()">Start a session</button>
        <button type="button" class="aw-begin aw-pick" onclick="pickWeakest()">◎ Ekalavya picks my weakest spot</button>
        <button type="button" class="aw-begin aw-review" onclick="startReviews()" hidden></button></div>
      </div></div>
      <button class="scrolllatest" id="scrolllatest" aria-label="Scroll to latest" onclick="scrollToLatest()" hidden>↓</button>
      <div class="resumebar hidden" id="resumebar">
        <input type="file" id="resumefile" accept="application/pdf,.pdf" hidden onchange="uploadResume()">
        <button class="ghost" onclick="document.getElementById('resumefile').click()"><svg class="bico" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M7 3h7l4 4v14H7z" stroke="currentColor" stroke-width="1.6"/><path d="M14 3v4h4" stroke="currentColor" stroke-width="1.6"/></svg>Upload résumé / LinkedIn PDF (optional)</button>
        <span class="resumehint" id="resumehint">grounds your setup in your real experience · export LinkedIn via “Save to PDF”</span>
      </div>
      <div class="attachrow" id="attachrow" hidden></div>
      <div class="mpop" id="mpop" role="dialog" aria-label="Choose the AI model" hidden></div>
      <div class="inbar">
        <button class="rewind" id="rewindbtn" title="Rewind — drop the last exchange and try again (its message returns to the box)" onclick="rewind()" aria-label="Rewind the last exchange" hidden>↶<span class="rw-t"> Rewind</span></button>
        <input type="file" id="attachfile" hidden multiple onchange="attachFiles()" accept=".pdf,.txt,.md,.csv,.json,.py,.ipynb,.tex,.png,.jpg,.jpeg,.webp,.gif">
        <button class="attach" id="attachbtn" title="Attach a file (PDF, text, code, data, image)" aria-label="Attach a file" onclick="document.getElementById('attachfile').click()"><svg width="17" height="17" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M20 11.5l-7.8 7.8a5 5 0 01-7.1-7.1l8.5-8.5a3.3 3.3 0 014.7 4.7l-8.5 8.5a1.7 1.7 0 01-2.4-2.4l7.8-7.8" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg></button>
        <button type="button" class="modelpick" id="modelpick" onclick="openModelPicker(event)" aria-haspopup="dialog" aria-controls="mpop" title="Which AI answers: tap to change the provider or model"><span id="modelpicklbl">AI</span><span class="ml-caret">▾</span></button>
        <textarea id="chatin" rows="1" placeholder="Type your answer…" title="Enter sends; Shift+Enter starts a new line" autocomplete="off"></textarea>
        <button class="send" onclick="sendOrStop()" aria-label="Send">Send</button>
      </div>
    </div>
    <div class="col">
      <div class="edtoolbar">
        <button class="ed-back" onclick="closeEditorMobile()" title="Back to the conversation">← Chat</button>
        <button class="modelaunch" onclick="openModes()" title="Choose a mode"><span class="ml-g">◈</span> <span id="modelabel">Daily practice</span> <span class="ml-caret">▾</span></button>
        <select id="mode" onchange="newSession()" style="display:none">
          <option value="practice">Daily practice</option>
          <option value="chat">Free chat</option>
          <option value="mock">Mock interview</option>
          <option value="aiinterview">AI-enabled interview</option>
          <option value="gauntlet">The Gauntlet</option>
          <option value="blitz">Rapid recall</option>
          <option value="boss">Trial of mastery</option>
          <option value="takehome">Take-home</option>
          <option value="campaign">Interview campaign</option>
          <option value="onboard">First-time setup</option>
          <option value="assess">Ability test</option>
        </select>
        <div class="seg" id="rightseg" role="tablist" aria-label="Right pane">
          <span class="on" data-pane="editor" onclick="showPane('editor')" role="tab" tabindex="0" aria-selected="true">▤ Editor</span>
          <span data-pane="canvas" onclick="showPane('canvas')" role="tab" tabindex="0" aria-selected="false">✦ Canvas</span>
        </div>
        <span class="grow"></span>
        <button class="ghost labs" onclick="openLabs()" title="Labs: small multi-file projects. Read the code, run the tests, fix what fails.">Labs</button>
        <button class="ghost" onclick="newSession()">↻ New</button>
        <button class="ghost run" onclick="runCode()">▶ Run</button>
        <button class="submit" onclick="submitCode()">✓ Submit code</button>
      </div>
      <div id="modes" class="modes-ov" onclick="if(event.target===this)closeModes()">
        <div class="modes-card">
          <div class="modes-h">Choose a mode</div>
          <div class="modes-grid" id="modesgrid"></div>
        </div>
      </div>
      <div id="assistpanel" class="hidden">
        <div class="asshead"><svg class="bico" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 3l1.8 6.2L20 11l-6.2 1.8L12 19l-1.8-6.2L4 11l6.2-1.8z" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/></svg>AI Assistant <span class="asshint">— allowed here, but it's imperfect. Verify it.</span><button type="button" onclick="assistFold(this)" aria-expanded="true">Hide</button></div>
        <div class="asslog" id="asslog"></div>
        <div class="assbar">
          <input id="assin" placeholder="ask the AI assistant for help…" autocomplete="off">
          <button class="ghost" onclick="sendAssist()">Ask</button>
        </div>
      </div>
      <div class="exbar" id="exbar">
        <button class="ghost" onclick="toggleExTree()" aria-controls="extree" title="Show or hide the list of files">Files</button>
        <span class="ex-title" id="extitle"></span>
        <span class="ex-clock" id="exclock" role="timer" hidden></span>
        <span class="grow"></span>
        <button class="ghost" onclick="exCommand()" title="Type a command: pytest or python, with options">Command</button>
        <button class="ghost run" id="exrunfile" onclick="exRun('file')" title="Run the Python file that is open">▶ Run file</button>
        <button class="ghost run" id="exruntests" onclick="exRun('tests')" title="Save every file, then run all the tests">▶ Run tests</button>
        <button class="submit" id="exsubmit" onclick="exSubmit()" title="Run the hidden checks too, then Ekalavya grades it">Submit</button>
        <span class="ex-morewrap"><button class="ghost" id="exmore" onclick="exMenu(event)" aria-haspopup="menu" aria-expanded="false" aria-controls="exmenu">More</button>
          <span class="ex-menu" id="exmenu" role="menu" hidden></span></span>
      </div>
      <div class="exlist" id="exlist"></div>
      <div id="edwrap">
        <nav class="extree" aria-label="Lab files">
          <input id="exfind" type="search" placeholder="Find in all files" aria-label="Find in all files" autocomplete="off" spellcheck="false" oninput="exFind()">
          <div id="exfound" hidden></div>
          <div id="extree"></div>
        </nav>
        <div id="edmain">
          <div class="extabs" id="extabs" role="tablist" aria-label="Open files"></div>
          <div class="exconflict" id="exconflict" role="alert" hidden></div>
          <div class="exbrief art-md" id="exbrief" tabindex="0" aria-label="The brief" hidden></div>
          <div class="edaside" id="edaside" hidden><span>Your code from last time was put aside.</span><button type="button" onclick="takeScratch(true)">Bring it back</button><button type="button" onclick="takeScratch(false)">Discard</button></div>
          <div id="editor"></div>
        </div>
        <div class="exdiff" id="exdiff" hidden>
          <div class="exdiff-h"><span id="exdiffttl"></span><button class="ghost" onclick="exCloseDiff()">Close</button></div>
          <div id="exdiffed"></div>
        </div>
      </div>
      <form class="excmd" id="excmd" hidden onsubmit="event.preventDefault();exRun('command')">
        <label for="excmdin">$</label>
        <input id="excmdin" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="pytest -k name -x   or   python demo.py">
        <button class="ghost run">Run</button>
      </form>
      <div class="ed-tests hidden" id="exres" aria-live="polite"></div>
      <div class="ed-tests hidden" id="edtests">
        <div class="ed-run" id="edrun" hidden></div>
        <div class="ed-tests-h"><span>Tests</span><span class="et-count" id="etcount"><b>0</b> / 0 pass</span></div>
        <div class="et-list" id="etlist"></div>
        <div class="ed-tests-f"><span class="et-hint" id="ethint">Run your code: each check shows here as a pass or a fail.</span>
          <button class="submit" style="flex:none" onclick="submitCode()">✓ Submit</button></div>
      </div>
      <div id="canvaspane">
        <div class="readerbar" id="readerbar" hidden>
          <button onclick="closeReader();railGo('library')">← Library</button>
          <span class="rb-title" id="rbtitle"></span>
          <button id="rbchat" onclick="readerOpenChat()" hidden>Continue in its chat</button>
          <button onclick="closeReader()">Ask about it</button>
        </div>
        <div class="canvas-tabs" id="canvastabs"></div>
        <div class="canvas-body" id="canvasbody"><div class="canvas-empty">Nothing open. When Ekalavya writes a lesson and you save it to your Canvas, it shows here.</div></div>
        <div class="selpop" id="selpop" onclick="askSelection()">Ask about this ✦</div>
        <div class="askpop" id="askpop" role="button" tabindex="0" onmousedown="event.preventDefault()" onclick="askPopGo()">Ask about this ✦</div>
      </div>
    </div>
  </div>
  <div id="prog"><iframe id="progframe" src="/progress" onload="window._passReducedMotion&&_passReducedMotion(this)"></iframe></div>
  <div id="profile"><iframe id="pframe" src="/profile" onload="window._passReducedMotion&&_passReducedMotion(this)"></iframe></div>
  <div id="tree">
    <div class="treehead">
      <span class="ttitle"><span class="g">The Forest of Mastery</span></span>
      <span class="tsub" id="treesub">every topic on one map · tap one to see inside</span>
      <span class="grow"></span>
      <div class="atl-sum" id="atlasSum" aria-live="polite"></div>
    </div>
    <div class="mapframe">
      <div id="forestatlas" class="forestatlas"></div>
      <div class="atl-ctl" id="atlasCtl" role="toolbar" aria-label="Map controls">
        <button type="button" onclick="ForestAtlas.zoomBy(1.25)" aria-label="Zoom in" title="Zoom in"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 6v12M6 12h12"/></svg></button>
        <button type="button" onclick="ForestAtlas.zoomBy(0.8)" aria-label="Zoom out" title="Zoom out"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 12h12"/></svg></button>
        <button type="button" id="atlFit" onclick="ForestAtlas.fit()" aria-label="Fit the whole map" title="Fit the whole map"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg><span>Fit</span></button>
        <button type="button" id="atlHere" onclick="ForestAtlas.locate()" aria-label="Go to where I am" title="Go to where I am"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="6"/><path d="M12 2v4M12 18v4M2 12h4M18 12h4"/></svg><span>Where I am</span></button>
        <button type="button" id="atlLegendBtn" onclick="toggleAtlasLegend()" aria-expanded="false" aria-controls="atlasLegend" aria-label="Legend" title="What the marks mean"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/></svg><span>Legend</span></button>
      </div>
      <div class="atl-legend" id="atlasLegend" role="region" aria-label="Legend" hidden></div>
      <aside class="atl-panel" id="atlasPanel" aria-label="Topic details" hidden></aside></div>
  </div>
  <div id="library"></div>
  <div id="pdfreader" role="dialog" aria-modal="true" aria-labelledby="prtitle">
    <div class="pr-bar"><span class="pr-title" id="prtitle"></span>
      <a id="propen" target="_blank" rel="noopener">Open in a new tab</a>
      <button onclick="closePdf()">✕ Close</button></div>
    <div class="pr-body"><iframe id="prframe" title="PDF"></iframe>
      <div class="pr-notes"><h3>Notes</h3>
        <div class="pr-form"><label>Page <input id="prpage" type="number" min="1" value="1" inputmode="numeric"></label>
          <textarea id="prtext" placeholder="A question, an idea, something to revisit…"></textarea>
          <button class="lib-newbtn pr-save" onclick="pdfSaveNote()">Save note</button></div>
        <div class="pr-list" id="prlist"></div></div></div>
  </div>
  <input type="file" id="pdfupload" accept="application/pdf,.pdf" hidden onchange="uploadPdf()">
  <div id="settings"></div>
  <div id="priorities"></div>
  <div id="feed"></div>
  <div id="papers"></div>
  <div id="leaderboard"></div>
  <div id="admin"></div>
  </div>
</main>
<!-- P4: post-login choice screen. TOP-LEVEL (sibling of <main>) so it is NOT inside
     #practice (which is display:none on the Forest landing — that hid the reused overlay). -->
<div id="chooser-ov" class="modes-ov">
  <div class="ekch-root">
    <svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>
      <g id="ekch-kal"><path d="M2 2 L2 8 M2 2 L8 2" stroke="currentColor" stroke-width="1.1" fill="none" stroke-linecap="round"/><path d="M2 2 C8 4, 9 9, 13 12" stroke="currentColor" stroke-width=".9" fill="none"/><circle cx="13" cy="12" r="1.2" fill="currentColor"/></g>
      <g id="ekch-flourish"><path d="M8 8 L26 8 M8 8 L8 26" stroke="currentColor" stroke-width="1.4" fill="none" stroke-linecap="round"/><path d="M8 8 C22 12, 30 20, 34 34 C36 42, 44 44, 50 40" stroke="currentColor" stroke-width="1.1" fill="none"/><path d="M34 34 C30 40, 24 40, 22 34 C21 30, 25 27, 28 30 C30 32, 28 35, 26 34" stroke="currentColor" stroke-width=".9" fill="none"/><circle cx="50" cy="40" r="2" fill="currentColor"/><path d="M14 14 C20 15, 22 21, 20 27" stroke="currentColor" stroke-width=".8" fill="none"/><path d="M8 20 C13 20, 15 16, 14 12" stroke="currentColor" stroke-width=".8" fill="none"/></g>
    </defs></svg>
    <div class="ekch-bg" aria-hidden="true">
      <div class="ekch-watermark"></div><div class="ekch-watermark2"></div>
      <div class="ekch-godray"></div><div class="ekch-godray b2"></div><div class="ekch-godray b3"></div>
      <div class="ekch-stars"></div><div class="ekch-embers"></div>
      <div class="ekch-temple"></div><div class="ekch-treeline"></div>
      <div class="ekch-crestglow"></div><div class="ekch-dim"></div><div class="ekch-vignette"></div>
    </div>
    <form method="post" action="/logout" class="ekch-signout"><button type="submit" title="Sign out and go back to the login screen">⎋ Sign out</button></form>
    <button type="button" class="ekch-close" aria-label="Close" title="Close (Esc)" onclick="closeChooser()">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6 L18 18 M18 6 L6 18" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" fill="none"/></svg>
    </button>
    <svg class="ekch-fc tl" viewBox="0 0 64 64" aria-hidden="true"><use href="#ekch-flourish"/></svg>
    <svg class="ekch-fc tr" viewBox="0 0 64 64" aria-hidden="true"><use href="#ekch-flourish"/></svg>
    <svg class="ekch-fc bl" viewBox="0 0 64 64" aria-hidden="true"><use href="#ekch-flourish"/></svg>
    <svg class="ekch-fc br" viewBox="0 0 64 64" aria-hidden="true"><use href="#ekch-flourish"/></svg>
    <div class="ekch-wrap" onclick="if(event.target===this)closeChooser()">
      <div class="ekch-crest">
        <div class="ekch-emblem">
          <div class="ekch-chakra"></div><div class="ekch-ring"></div><div class="ekch-ring2"></div>
          <svg viewBox="0 0 100 100" aria-hidden="true">
            <path d="M34 22 C58 34, 58 66, 34 78" fill="none" stroke="#f7d98a" stroke-width="3.4" stroke-linecap="round"/>
            <path d="M34 22 C28 27, 28 33, 33 37" fill="none" stroke="#f7d98a" stroke-width="3.4" stroke-linecap="round"/>
            <path d="M34 78 C28 73, 28 67, 33 63" fill="none" stroke="#f7d98a" stroke-width="3.4" stroke-linecap="round"/>
            <path d="M34 22 L30 50 L34 78" fill="none" stroke="rgba(231,182,75,.85)" stroke-width="1.4"/>
            <line x1="30" y1="50" x2="76" y2="50" stroke="#f7d98a" stroke-width="2.6" stroke-linecap="round"/>
            <path d="M76 50 L69 45 M76 50 L69 55 M76 50 L71 50" fill="none" stroke="#f7d98a" stroke-width="2.4" stroke-linecap="round"/>
            <path d="M30 50 L36 45 M30 50 L36 55 M33 50 L38 46 M33 50 L38 54" fill="none" stroke="rgba(247,217,138,.9)" stroke-width="1.5" stroke-linecap="round"/>
          </svg>
        </div>
        <div class="ekch-kicker"><span class="ekch-dev">एकलव्य</span> · FOREST OF MASTERY</div>
      </div>
      <div class="ekch-h1line"><span class="ekch-orn"></span><h2 class="ekch-h1">◈ What shall we work on?</h2><span class="ekch-orn r"></span></div>
      <p class="ekch-sub">Pick a topic or a mode, or let Ekalavya choose your weakest spot.</p>
      <div class="ekch-devnag ekch-dev">धनुर्विद्या · the discipline of the bow</div>
      <div class="ekch-seclbl" id="chooserGrovesLbl">◑&nbsp;&nbsp;CHOOSE A TOPIC</div>
      <div class="ekch-pillars" id="chooserGroves"></div>
      <button type="button" class="ekch-reviews" id="chooserReviews" onclick="startReviews()" hidden></button>
      <div class="ekch-seclbl">◈&nbsp;&nbsp;CHOOSE A MODE</div>
      <div class="ekch-constel" id="chooserModesGrid"></div>
      <div class="ekch-seclbl">◇&nbsp;&nbsp;LABS</div>
      <div class="ekch-camplist"><button type="button" class="ekch-camp" onclick="openLabsFromChooser()">
        <span class="ekch-cg" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" width="20" height="20"><path d="M4 5h6l2 2h8v12H4z"/><path d="M9 13l2 2 4-4"/></svg></span>
        <div class="ekch-cbody"><div class="ekch-ct">Labs: small codebases to debug and build</div>
        <div class="ekch-cm" id="chooserLabsLine">Debugging, building, algorithms and take-homes, timed or not</div></div></button></div>
      <div class="ekch-seclbl">◷&nbsp;&nbsp;ONLINE TESTS</div>
      <div class="ekch-camplist"><button type="button" class="ekch-camp" onclick="location.href='/test'">
        <span class="ekch-cg" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" width="20" height="20"><circle cx="12" cy="13" r="8"/><path d="M12 9v4l3 2M9 2h6"/></svg></span>
        <div class="ekch-cbody"><div class="ekch-ct">Online test: as companies send them</div>
        <div class="ekch-cm">HackerRank, CodeSignal, Codility, HackerEarth, Mettl and others: new questions, a clock, hidden cases</div></div></button></div>
      <div class="ekch-seclbl">◆&nbsp;&nbsp;RESUME A CAMPAIGN</div>
      <div class="ekch-camplist" id="chooserCampList"></div>
    </div>
  </div>
</div>
<nav id="mnav" aria-label="Sections">
  <button class="ni" data-rail="prog" onclick="railGo('prog')" title="Your level, streak, goals and progress"><svg width="20" height="20" viewBox="0 0 24 24" fill="none"><path d="M3 11 L12 4 L21 11 V21 H3 Z" stroke="currentColor" stroke-width="1.6"/></svg><span class="nlabel">Progress</span></button>
  <button class="ni" data-rail="tree" onclick="railGo('tree')" title="Your Forest Map: every topic from your setup"><svg width="20" height="20" viewBox="0 0 24 24" fill="none"><path d="M12 21V11M12 11a5 5 0 100-8 5 5 0 000 8z" stroke="currentColor" stroke-width="1.5"/></svg><span class="nlabel">Forest</span></button>
  <button class="ni center" data-rail="practice" onclick="railGo('practice')" title="Train with Ekalavya: chat, code editor and drills"><span class="orb"><svg width="24" height="24" viewBox="0 0 24 24" fill="none"><path d="M4 12 C10 7 14 7 20 12 C14 17 10 17 4 12" stroke="#2a1c07" stroke-width="2"/><line x1="4" y1="12" x2="20" y2="12" stroke="#2a1c07" stroke-width="2"/></svg></span><span class="nlabel" style="margin-top:2px">Practice</span></button>
  <button class="ni" data-rail="feed" onclick="railGo('feed')" title="Short cards from what you follow: watch, prove it, grow your Forest"><svg width="20" height="20" viewBox="0 0 24 24" fill="none"><rect x="6" y="3" width="12" height="18" rx="2.5" stroke="currentColor" stroke-width="1.6"/><path d="M10.5 9.5v5l4-2.5z" fill="currentColor"/></svg><span class="nlabel">Feed</span></button>
  <button class="ni mnav-more" id="mnavmore" onclick="toggleMoreNav(event)" aria-haspopup="true" aria-expanded="false" aria-controls="mmore"><svg width="20" height="20" viewBox="0 0 24 24" fill="none"><circle cx="5" cy="12" r="1.6" fill="currentColor"/><circle cx="12" cy="12" r="1.6" fill="currentColor"/><circle cx="19" cy="12" r="1.6" fill="currentColor"/></svg><span class="nlabel">More</span></button>
</nav>
<!-- phones only: the sections that do not fit the bottom bar. #mnav (and so this sheet) never shows on desktop. -->
<div id="mmore" class="mmore" role="menu" aria-label="More sections">
  <button class="mm-item" onclick="moreGo('chats')"><svg width="20" height="20" viewBox="0 0 24 24" fill="none"><path d="M4 5h16v11H9l-5 4z" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/></svg><span>Chats</span></button>
  <button class="mm-item" data-rail="path" onclick="moreGo('path')"><svg width="20" height="20" viewBox="0 0 24 24" fill="none"><circle cx="6" cy="19" r="2" stroke="currentColor" stroke-width="1.6"/><circle cx="18" cy="5" r="2" stroke="currentColor" stroke-width="1.6"/><path d="M8 19h6a3.5 3.5 0 0 0 0-7h-4a3.5 3.5 0 0 1 0-7h6" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg><span>Your Path</span></button>
  <button class="mm-item" data-rail="papers" onclick="moreGo('papers')"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3h9l4 4v14H6z"/><path d="M9 12h7M9 16h5"/></svg><span>Papers</span></button>
  <button class="mm-item" data-rail="oss" onclick="moreGo('oss')"><svg width="20" height="20" viewBox="0 0 24 24" fill="none"><path d="M7 4v10M7 14a3 3 0 100 6 3 3 0 000-6zM17 4a3 3 0 100 6 3 3 0 000-6zM17 10c0 4-4 5-7.5 6" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg><span>Open source</span></button>
  <a class="mm-item" data-rail="test" href="/test"><svg width="20" height="20" viewBox="0 0 24 24" fill="none"><circle cx="12" cy="13" r="8" stroke="currentColor" stroke-width="1.6"/><path d="M12 9v4l3 2M9 2h6" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg><span>Online test</span></a>
  <button class="mm-item" data-rail="library" onclick="moreGo('library')"><svg width="20" height="20" viewBox="0 0 24 24" fill="none"><path d="M6 4h11a2 2 0 0 1 2 2v14H8a2 2 0 0 1-2-2z" stroke="currentColor" stroke-width="1.6"/></svg><span>Library</span></button>
  <button class="mm-item" data-rail="priorities" onclick="moreGo('priorities')"><svg width="20" height="20" viewBox="0 0 24 24" fill="none"><path d="M5 6h14M5 12h10M5 18h6" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg><span>Priorities</span></button>
  <button class="mm-item mnav-lb" data-rail="leaderboard" onclick="moreGo('leaderboard')" hidden><svg width="20" height="20" viewBox="0 0 24 24" fill="none"><path d="M8 21h8M12 17v4M6 4h12v4a6 6 0 01-12 0z" stroke="currentColor" stroke-width="1.5"/><path d="M6 5H3v2a3 3 0 003 3M18 5h3v2a3 3 0 01-3 3" stroke="currentColor" stroke-width="1.5"/></svg><span>Leaderboard</span></button>
  <button class="mm-item" onclick="closeMoreNav();openGuide()"><svg width="20" height="20" viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="9" stroke="currentColor" stroke-width="1.5"/><path d="M9.5 9.5a2.5 2.5 0 114 2c-1 .6-1.5 1.2-1.5 2.3M12 17h.01" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg><span>Guide &amp; tour</span></button>
  <button class="mm-item" data-rail="settings" onclick="moreGo('settings')"><svg width="20" height="20" viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="3" stroke="currentColor" stroke-width="1.5"/><path d="M12 4v3M12 17v3M4 12h3M17 12h3" stroke="currentColor" stroke-width="1.5"/></svg><span>Settings</span></button>
  <button class="mm-item" data-rail="profile" onclick="moreGo('profile')"><svg width="20" height="20" viewBox="0 0 24 24" fill="none"><path d="M12 12a4 4 0 100-8 4 4 0 000 8z" stroke="currentColor" stroke-width="1.5"/><path d="M5 20c0-3.3 3.1-6 7-6s7 2.7 7 6" stroke="currentColor" stroke-width="1.5"/></svg><span>Profile</span></button>
  <button class="mm-item mnav-admin" data-rail="admin" onclick="moreGo('admin')" hidden><svg width="20" height="20" viewBox="0 0 24 24" fill="none"><path d="M12 3l7 3v5c0 4.4-3 8.5-7 10-4-1.5-7-5.6-7-10V6z" stroke="currentColor" stroke-width="1.5"/><path d="M9 12l2 2 4-4" stroke="currentColor" stroke-width="1.5"/></svg><span>Admin</span></button>
  <form method="post" action="/logout" class="mm-logout"><button type="submit" class="mm-item">⎋ Log out</button></form>
</div>

<div id="drawerscrim" onclick="closeDrawer()"></div>
<div id="drawer">
  <div class="drawerhead"><span class="t">Chats</span><button class="x" onclick="closeDrawer()">×</button></div>
  <button class="newchat" onclick="newChat()">+ New chat</button>
  <div class="chatlist" id="chatlist"></div>
</div>

<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs><linearGradient id="ringGrad" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#b8862f"/><stop offset="1" stop-color="#f7d98a"/></linearGradient></defs></svg>

<div id="death"><div class="deathcard">
  <svg class="cracks" viewBox="0 0 400 360" preserveAspectRatio="none"><g stroke="#d63b2a" stroke-width="1" fill="none" opacity=".7"><path d="M200 0 L190 90 L230 150 L200 220 L240 300 L210 360"/><path d="M190 90 L120 130 L60 110"/><path d="M230 150 L310 140 L360 180"/><path d="M200 220 L130 250 L70 240"/></g></svg>
  <div class="dcontent">
    <div class="de">◆ The round is lost</div>
    <div class="dbig">YOUR AIM<br>FALTERED</div>
    <div class="ddeva">पुण्य क्षीण · merit lost</div>
    <div class="deathsub" id="deathsub"></div>
    <div class="lmerit"><span class="deva">XP</span><span class="mn" id="deathmerit">−0 XP</span><span class="ml">lost ·<br>every miss teaches</span></div>
    <div class="dnote">Type your next answer yourself to win the XP back.</div>
    <button onclick="dismissDeath()">Continue</button>
  </div>
</div></div>
<div id="achtoast"><span class="badge"><svg width="46" height="46" viewBox="0 0 52 52" fill="none"><path d="M26 3 L48 15 V37 L26 49 L4 37 V15 Z" fill="#231d18" stroke="#e7b64b" stroke-width="1.5"/><path d="M26 9 L43 18 V34 L26 43 L9 34 V18 Z" fill="none" stroke="#f7d98a" stroke-width="1" opacity=".6"/><path d="M26 16 v14 M22 30 h8 M26 16 c-3 2 -3 6 0 8 c3 -2 3 -6 0 -8" stroke="#f7d98a" stroke-width="1.6" fill="none"/><circle cx="26" cy="24" r="2" fill="#d63b2a"/></svg></span><div class="tinfo"><div class="te">◆ Achievement unlocked</div><div class="tn" id="achname">—</div><div class="td" id="achdesc">—</div></div></div>

<div id="wrapcard" role="dialog" aria-modal="true" aria-labelledby="wraptitle"><div class="wrapbox">
  <div class="we">◆ Session complete</div>
  <h2 id="wraptitle">Well practised</h2>
  <div class="wdeva">सत्र सम्पन्न · the session is complete</div>
  <div class="wstats" id="wrapstats"></div>
  <div class="wsec" id="wrapok"><h3>Cleared</h3><ul class="ok"></ul></div>
  <div class="wsec" id="wrapagain"><h3>To revisit</h3><ul class="again"></ul></div>
  <div class="wsec" id="wrapback"><h3>Comes back</h3><ul></ul></div>
  <div class="wsec"><h3>Next time</h3><div class="wnext pending" id="wrapnext">Writing the note for next time…</div></div>
  <div class="wfoot"><small id="wraptx"></small><button type="button" onclick="dismissWrap()">Continue</button></div>
</div></div>
<div id="ceremony"><div class="cerbox">
  <svg class="rays" viewBox="0 0 200 200" fill="none"><g id="ceremonyrays" stroke="#f7d98a" stroke-width=".7"></g></svg>
  <div class="ccontent bloom">
    <div class="ce">◆ Level up</div>
    <div class="clvl" id="cerlvl">RANK</div>
    <div class="cdeva">दीप प्रज्वलित · another lamp is lit</div>
    <div class="ctitle" id="certitle">You are now <b>—</b></div>
  </div>
  <svg class="diya d1" width="46" height="34" viewBox="0 0 46 34"><path d="M4 20 Q23 34 42 20 L38 24 Q23 30 8 24 Z" fill="#b8862f"/><ellipse cx="23" cy="20" rx="20" ry="6" fill="#3a2f26"/><g class="flick"><path d="M23 4 C27 12 25 17 23 18 C21 17 19 12 23 4Z" fill="#f7d98a"/></g></svg>
  <svg class="diya d2" width="46" height="34" viewBox="0 0 46 34"><path d="M4 20 Q23 34 42 20 L38 24 Q23 30 8 24 Z" fill="#b8862f"/><ellipse cx="23" cy="20" rx="20" ry="6" fill="#3a2f26"/><g class="flick"><path d="M23 4 C27 12 25 17 23 18 C21 17 19 12 23 4Z" fill="#f7d98a"/></g></svg>
  <button onclick="dismissCeremony()">Continue</button>
</div></div>

<div id="reclaim"><span class="rc-badge"><svg width="34" height="34" viewBox="0 0 24 24" fill="none"><path d="M14 3h7v7l-9 9-5-5z" stroke="currentColor" stroke-width="1.6"/><line x1="5" y1="14" x2="10" y2="19" stroke="currentColor" stroke-width="1.6"/><line x1="3" y1="21" x2="7" y2="17" stroke="currentColor" stroke-width="1.6"/></svg></span><div class="rc-info"><div class="rc-e">◆ XP won back</div><div class="rc-n" id="reclaimn">+0 XP restored</div><div class="rc-d">The forest forgives the honest.</div></div></div>
<div id="winpulse"><span class="wp-spark">✦</span><span class="wp-t">Struck true</span><span class="wp-n">+0 XP</span></div>

<!-- marked / dompurify / highlight.js are vendored locally (like Chart.js/three/KaTeX) so the
     editor + markdown keep working offline / behind a firewall. -->
<script type="module" src="/static/scenes/engine.js"></script>
<script type="module" src="/static/scenes/export.js"></script>
<script src="/static/marked.min.js"></script>
<script src="/static/purify.min.js"></script>
<script src="/static/highlight.min.js"></script>
<!-- mermaid + Monaco are vendored locally (static/) so the app works fully offline /
     air-gapped, exactly like three/chart/katex/highlight/marked/purify. -->
<script src="/static/mermaid.min.js"></script>
<script src="/static/driver.js.iife.js"></script>
<!-- KaTeX must run BEFORE Monaco's AMD loader defines define.amd, or its UMD registers as an
     AMD module instead of setting window.katex — so: no defer, and above the loader. -->
<script src="/static/katex/katex.min.js"></script>
<script src="/static/katex/contrib/auto-render.min.js"></script>
<script src="/static/monaco/vs/loader.js"></script>
<script src="/static/forest_atlas.js"></script>
<script src="/static/papers.js"></script>
<script>
// mermaid is vendored locally; if it somehow failed to load, degrade gracefully rather
// than throwing at boot (diagrams simply render as their raw code blocks).
if(window.mermaid){ mermaid.initialize({startOnLoad:false, theme:'dark', securityLevel:'loose',
  flowchart:{useMaxWidth:true, htmlLabels:true}}); }
else { console.warn('mermaid failed to load — diagrams will show as code'); window.mermaid={run:function(){}, initialize:function(){}}; }
let thread = crypto.randomUUID(), mode = 'practice', editor = null, streaming = false;
let _leaving = null;      // while a reply is being left for another chat: resolves when it has stopped
let streamAbort = null;   // AbortController for the in-flight /api/stream (Esc cancels)
let turns = [];           // one entry per user turn: {text, you, ai} DOM handles, for rewind/edit
let biggestPaste = 0, deathOnCheat = false;  // anti-cheat: size of the largest paste; whether a trigger penalises
const STUB = "# write your solution here\n";
// mirror of progress.looks_pasted — only a big paste dominating a code-like solution counts
function looksPasted(code, biggest){
  code=(code||'').trim();
  if(!code || biggest < 240) return false;
  if(biggest < 0.6*code.length) return false;
  return /\b(def|return|for|while|class|import)\b|[={}()]/.test(code);
}
// the chat box: same rule, but only in drill modes and only for a message that defines a function
// or class (mirror of progress.looks_pasted_into_chat / CHAT_GUARDED_MODES)
let biggestChatPaste = 0;
const CHAT_GUARDED = new Set(['practice','gauntlet','blitz','boss','mock']);
function looksChatPasted(text, biggest){ return looksPasted(text, biggest) && /\b(def|class)\s+\w+/.test(text||''); }
// The scratch editor's code is kept in this browser as it is typed, per account, so a reload never loses it.
// A new session starts with an empty editor; what was there is put aside and one click brings it back.
let _me=null, _scratchReady=false, _scratchTimer=0;
const _scratchKey=which=>'ek_scratch_'+which+':'+_me;
function scratchText(){ const m=ex ? scratchModel : (editor && editor.getModel()); return m ? m.getValue() : ''; }
function isStub(c){ return !c.trim() || c.trim()===STUB.trim(); }
function saveScratch(){ if(!_scratchReady) return; try{ localStorage.setItem(_scratchKey('now'), scratchText()); }catch(_){} }
function restoreScratch(){   // needs both the editor and to know whose code it is
  if(_scratchReady || !editor || _me===null) return; _scratchReady=true;
  let c=''; try{ c=localStorage.getItem(_scratchKey('now'))||''; }catch(_){}
  if(!isStub(c) && isStub(scratchText())) (ex ? scratchModel : editor).setValue(c);
  offerScratch();
}
function putScratchAside(){
  const c=scratchText();
  if(!isStub(c)){ try{ localStorage.setItem(_scratchKey('aside'), c); }catch(_){} }
  (ex ? scratchModel : editor).setValue(STUB); saveScratch(); offerScratch();
}
function offerScratch(){
  let c=''; try{ c=localStorage.getItem(_scratchKey('aside'))||''; }catch(_){}
  document.getElementById('edaside').hidden=isStub(c);
}
function takeScratch(back){
  let c=''; try{ c=localStorage.getItem(_scratchKey('aside'))||''; localStorage.removeItem(_scratchKey('aside')); }catch(_){}
  if(back && !isStub(c)){ const now=scratchText(); (ex ? scratchModel : editor).setValue(isStub(now) ? c : now.replace(/\s*$/,'\n\n\n')+c); saveScratch(); }
  document.getElementById('edaside').hidden=true;
}
let lastSentCode = '';   // editor code the agent has already seen this chat — avoids re-sending unchanged code
function editorCode(){ if(!editor || ex) return ''; const c=editor.getValue(); return c.trim()===STUB.trim()?'':c; }

// Nothing is sent to the model until the learner acts. Typing a first message starts the session
// (the chat row and the session row are created then, not on page load); this is the welcome
// button, for a learner who would rather be led: it sends the mode's canned opener.
function beginSession(){
  if(streaming && !_leaving) return;
  const k=window._kickoffCfg && window._kickoffCfg[mode];
  if(k) stream(k);
}
// view switching — driven by the ashram left rail + the mobile bottom-nav.
// The rail carries Practice/Overview(prog)/Forest Map(tree)/Library/Settings.
// Dashboard+Journey+Effectiveness are now ONE unified Overview.
function showView(v){
  const pf=document.getElementById('pframe');
  if(document.body.dataset.view==='profile' && pf.contentWindow && pf.contentWindow.unsaved && pf.contentWindow.unsaved()
     && !confirm('Your changes to the profile are not saved. Leave without saving?')) return;
  const rail=v;                               // the nav entry to light up
  if(v==='path'){ _fd.tab='path'; v='feed'; } // the Path shares the Feed's container
  else if(v==='learned'){ _fd.tab='learned'; v='feed'; }
  else if(v==='oss'){ _fd.tab='oss'; v='feed'; }
  else if(v==='feed') _fd.tab='feed';
  const DISP={practice:'grid',prog:'block',profile:'block',tree:'flex',library:'flex',settings:'block',leaderboard:'block',admin:'block',priorities:'block',feed:'flex',papers:'flex'};
  for(const id of Object.keys(DISP)){ const el=document.getElementById(id); if(el) el.style.display = (id===v)?DISP[id]:'none'; }
  // Mark the active rail on <body> so CSS can (on mobile) hide the editor-only header controls
  // + the XP HUD on non-Arena views, reclaiming ~200px, and give the Forest a full-height pane.
  document.body.setAttribute('data-view', v);
  document.body.dataset.rail=rail;
  if(v!=='practice' && document.body.classList.contains('art-reader')) closeReader();
  // keep both nav surfaces in sync with the active view
  document.querySelectorAll('#prail .rail-item,#mnav .ni').forEach(x=>x.classList.toggle('on', x.dataset.rail===rail));
  syncMoreNav();   // phones: light up "More" when the active view lives in its sheet
  // re-apply the mobile chat-first Practice layout every time Practice is (re-)shown — this setup
  // used to run once at boot, so reaching Practice AFTER landing on the Forest left it broken.
  noteAddress(rail);
  if(v==='practice'){ if(typeof syncMobilePractice==='function') syncMobilePractice(); }
  if(v==='prog') document.getElementById('progframe').src='/progress';   // reload → latest metrics
  if(v==='profile') document.getElementById('pframe').src='/profile';  // reload → latest profile/goals
  if(v==='tree'){ showMap(); maybeStartTour(); }
  if(v==='library') loadLibrary();
  if(v==='settings') loadSettings();
  if(v==='priorities') loadPriorities();
  if(v==='feed') loadFeed();
  if(v==='papers') loadPapers();
  if(v==='leaderboard') loadLeaderboard();
  if(v==='admin') loadAdmin();
}
function railGo(v){ showView(v); }
// Every section, and every chat, has its own address: Reload stays where you are and Back goes to the last page.
const ADDRESS={practice:'/arena',feed:'/feed',path:'/path',learned:'/learned',oss:'/open-source',papers:'/papers',tree:'/forest',library:'/library',priorities:'/priorities',
  prog:'/overview',profile:'/me',settings:'/settings',leaderboard:'/leaderboard',admin:'/admin'};
let _booted=false;
function noteAddress(rail){
  if(!_booted || _ekHistNav || !ADDRESS[rail]) return;
  const chat=rail==='practice' && document.querySelector('#log .msg'), to=ADDRESS[rail]+(chat?'?chat='+thread:'');
  if(to===location.pathname+location.search) return;
  const st=history.state||{}, same=location.pathname===ADDRESS[rail];   // the same page: only the chat became known
  history[st.ek!=='chooser' && (!st.v || same) ? 'replaceState' : 'pushState']({ek:'app',v:rail},'',to);
}
function openAddress(){   // show what the address names (Back, Forward)
  const v=Object.keys(ADDRESS).find(k=>ADDRESS[k]===location.pathname)||'tree', chat=new URLSearchParams(location.search).get('chat');
  if(v==='practice' && chat && chat!==thread) openChat(chat);
  else if(v!==document.body.dataset.rail) showView(v);
  else if(v==='papers') loadPapers();   // its subjects, searches and papers each have an address
}
document.querySelectorAll('#prail .rail-item:not(a)').forEach(x=>{ x.tabIndex=0; x.setAttribute('role','button');
  x.addEventListener('keydown',e=>{ if(e.target===x && (e.key==='Enter'||e.key===' ')){ e.preventDefault(); x.click(); } }); });
// Chat | editor divider: drag to resize (desktop). The chat's share is remembered per browser.
(function(){
  const sp=document.getElementById('splitter'), pr=document.getElementById('practice'); if(!sp||!pr) return;
  // the plain editor and the labs each remember their own size
  const which=()=>pr.classList.contains('labwide') ? ['--lab-chat-share','ek_lab_chat_share'] : ['--chat-share','ek_chat_share'];
  const apply=(f,name)=>{ name=name||which()[0]; if(f) pr.style.setProperty(name,(f*100).toFixed(1)+'%'); else pr.style.removeProperty(name); };
  try{ [['--lab-chat-share','ek_lab_chat_share'],['--chat-share','ek_chat_share']].forEach(w=>{ const f=parseFloat(localStorage.getItem(w[1])); if(f>0) apply(f,w[0]); }); }catch(e){}
  sp.addEventListener('pointerdown',e=>{
    e.preventDefault(); sp.setPointerCapture(e.pointerId); sp.classList.add('drag');
    const box=pr.getBoundingClientRect(); let f=null;
    const move=ev=>{ f=Math.min(.75,Math.max(.2,(ev.clientX-box.left)/box.width)); apply(f); };
    const up=()=>{ sp.classList.remove('drag'); sp.removeEventListener('pointermove',move); sp.removeEventListener('pointerup',up);
      if(f){ try{ localStorage.setItem(which()[1],String(f)); }catch(err){} } };
    sp.addEventListener('pointermove',move); sp.addEventListener('pointerup',up);
  });
  sp.addEventListener('dblclick',()=>{ apply(null); try{ localStorage.removeItem(which()[1]); }catch(e){} });  // back to the default
})();
/* Phones: the bottom bar keeps five slots; the other sections (Chats, Priorities, Leaderboard,
   Profile, Settings, Admin, Log out) live in a "More" sheet that opens above the bar. The bar and
   the sheet are display:none on desktop, so none of this is reachable there. */
function syncMoreNav(){
  const b=document.getElementById('mnavmore'), sheet=document.getElementById('mmore'); if(!b||!sheet) return;
  const v=document.body.dataset.rail||document.body.dataset.view;
  b.classList.toggle('on', !!sheet.querySelector('.mm-item[data-rail="'+v+'"]'));
  sheet.querySelectorAll('.mm-item[data-rail]').forEach(x=>x.classList.toggle('on', x.dataset.rail===v));
}
function closeMoreNav(){
  const sheet=document.getElementById('mmore'); if(sheet) sheet.classList.remove('open');
  const b=document.getElementById('mnavmore'); if(b) b.setAttribute('aria-expanded','false');
}
function toggleMoreNav(e){
  if(e) e.stopPropagation();
  const sheet=document.getElementById('mmore'), open=!sheet.classList.contains('open');
  sheet.classList.toggle('open', open);
  document.getElementById('mnavmore').setAttribute('aria-expanded', open?'true':'false');
}
function moreGo(v){
  closeMoreNav();
  if(v==='chats'){ openDrawer(); return; }
  railGo(v);
}
document.addEventListener('click',function(e){
  const sheet=document.getElementById('mmore');
  if(sheet && sheet.classList.contains('open') && !e.target.closest('#mmore')) closeMoreNav();
});

// Keyboard a11y: primary click-only controls (segmented tabs, artifact/library pills, artifact
// cards) are focusable spans/divs — let Enter/Space activate them like a button. Delegated so it
// covers dynamically-rendered pills/cards too. Only fires when the focused element IS the control
// (not a nested <button>, e.g. the artcard pin).
document.addEventListener('keydown',function(e){
  if(e.key!=='Enter' && e.key!==' ' && e.key!=='Spacebar') return;
  const t=e.target;
  if(t && t.matches && t.matches('#rightseg span[role=tab],.artpill,.lib-pill,.artcard')){
    e.preventDefault(); t.click();
  }
});

/* ===== Settings screen (template K) — setrows + toggles + provider selector ===== */
// Reduced motion is on when EITHER the saved setting OR the OS media query asks for it —
// so celebratory/ambient animations are quieted at boot, not only after visiting Settings.
// The class is ours alone: Monaco sets and clears its own 'reduce-motion' on <body>.
function _osReduceMotion(){ return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches); }
function applyReducedMotion(on){ document.body.classList.toggle('calm-motion', !!on || _osReduceMotion());
  document.querySelectorAll('#progframe,#pframe').forEach(_passReducedMotion); }
function _passReducedMotion(f){ try{ f.contentDocument.documentElement.classList.toggle('calm-motion', document.body.classList.contains('calm-motion')); }catch(_){} }
function saveSetting(patch){
  return fetch('/api/settings',{method:'PUT',headers:{'Content-Type':'application/json'},
    body:JSON.stringify(patch)}).then(r=>{ if(!r.ok) throw new Error('save failed'); return r.json(); })
    .catch(e=>{ if(document.body.dataset.view==='settings'){ alert('That setting could not be saved. Check your connection and try again.'); loadSettings(); } throw e; });
}
function modelOpts(models,active){
  return (models||[]).map(m=>"<option value=\""+esc(m)+"\""+(m===active?" selected":"")+">"+esc(m)+"</option>").join('');
}
// Reminder emails: one email that bundles what is due, at the learner's own hour and frequency.
const EMAIL_FREQS=[['daily','Every day'],['weekdays','Weekdays only'],['every2','Every 2 days'],['every3','Every 3 days'],['weekly','Once a week']];
const EMAIL_KINDS=[['reviews','Reviews due','The concepts you are about to forget, most overdue first.'],
  ['quiet','Gone quiet','One note if you have not practised for 4 days. Never repeated for the same break.'],
  ['next','Next on your Path','The next few videos, papers or posts worth your time, and why each is there.'],
  ['digest','Weekly field digest','Once a week: the best new things from what you follow, and what you proved.']];
function hourLabel(h){ return (h%12||12)+':00 '+(h<12?'am':'pm'); }
function emailSettingsRows(s,tog){
  const k=s.email_kinds||{}, on=!!s.review_emails;
  const freq=EMAIL_FREQS.map(f=>"<option value='"+f[0]+"'"+(f[0]===s.email_frequency?" selected":"")+">"+f[1]+"</option>").join('');
  let hours=''; for(let h=0;h<24;h++) hours+="<option value='"+h+"'"+(h===s.email_hour?" selected":"")+">"+hourLabel(h)+"</option>";
  return "<div class='setrow' id='sr-remind'><div class='si'><div class='st'>Reminder emails</div><div class='sd'>One short email that bundles what is due. Never more than one a day, none if you already practised that day, and every email has a one-click unsubscribe.</div></div>"+tog(on,false)+"</div>"+
    "<div class='setrow sr-email-sub'"+(on?"":" hidden")+"><div class='si'><div class='st'>How often</div><div class='sd'>Sent at this hour in your own timezone.</div></div>"+
    "<span><select id='emailfreq'>"+freq+"</select> <select id='emailhour'>"+hours+"</select></span></div>"+
    EMAIL_KINDS.map(x=>"<div class='setrow sr-email-sub' id='sr-ek-"+x[0]+"'"+(on?"":" hidden")+"><div class='si'><div class='st'>"+x[1]+"</div><div class='sd'>"+x[2]+"</div></div>"+tog(k[x[0]]!==false,false)+"</div>").join('');
}
function wireEmailSettings(wire){
  const subs=()=>document.querySelectorAll('.sr-email-sub');
  wire('#sr-remind','review_emails',on=>{ subs().forEach(r=>r.hidden=!on); saveSetting({email_asked:true}); });
  document.getElementById('emailfreq').onchange=e=>saveSetting({email_frequency:e.target.value});
  document.getElementById('emailhour').onchange=e=>saveSetting({email_hour:+e.target.value});
  EMAIL_KINDS.forEach(x=>{ const t=document.querySelector('#sr-ek-'+x[0]+' .toggle');
    const flip=()=>{ const on=!t.classList.contains('on'); t.classList.toggle('on',on); t.setAttribute('aria-checked',on);
      saveSetting({email_kinds:{[x[0]]:on}}); };
    t.onclick=flip; t.onkeydown=e=>{ if(e.key===' '||e.key==='Enter'){e.preventDefault();flip();} }; });
}
// Asked once, right after onboarding: "Want a nudge by email? How often?"
function addEmailAskCard(){
  fetch('/api/settings').then(r=>r.json()).then(s=>{
    if(!s.email_available || s.email_asked) return;
    const d=el('forestready emailask');
    d.innerHTML='<div class="fr-t">Want a nudge by email?</div>'+
      '<div class="fr-d">One short email when reviews are due or you have gone quiet, at 9 am your time. Change it or turn it off any time in Settings.</div>'+
      EMAIL_FREQS.filter(f=>f[0]!=='every2').map(f=>'<button type="button" data-f="'+f[0]+'">'+f[1]+'</button> ').join('')+
      '<button type="button" class="ghost" data-f="">No thanks</button>';
    d.querySelectorAll('button').forEach(b=>b.onclick=()=>{
      const f=b.dataset.f;
      saveSetting(f?{review_emails:true,email_frequency:f,email_asked:true}:{review_emails:false,email_asked:true}).then(()=>{
        d.innerHTML='<div class="fr-d">'+(f?'Done: reminder emails are on ('+EMAIL_FREQS.find(x=>x[0]===f)[1].toLowerCase()+').':'No emails. You can turn them on in Settings.')+'</div>'; });
    });
    document.getElementById('log').appendChild(d); scroll();
  }).catch(()=>{});
}
function loadSettings(){
  fetch('/api/settings').then(r=>r.json()).then(s=>{
    applyReducedMotion(s.reduced_motion);
    const autoOpt="<option value='auto'"+(s.active_provider==='auto'?" selected":"")+">Auto (sticky · fails over on exhaustion)</option>";
    const provOpts=autoOpt+(s.providers||[]).map(p=>
      "<option value='"+p.key+"'"+(p.key===s.active_provider?" selected":"")+(p.configured?"":" disabled")+">"+
      p.label+(p.configured?"":" · "+p.why_not)+"</option>").join('');
    const tog=(on,danger)=>"<div class='toggle"+(danger?" danger":"")+(on?" on":"")+"' role='switch' tabindex='0' aria-checked='"+(!!on)+"'><i></i></div>";
    document.getElementById('settings').innerHTML=
     "<div class='settings'>"+
     "<div class='stitle'>Settings</div><div class='ssub'>How Ekalavya teaches, and how it grades.</div>"+
     "<div class='set-sec'><div class='set-sechd'>Teaching and grading</div>"+
     "<div class='setrow' id='sr-cheat'><div class='si'><div class='st'>Cheat penalty</div><div class='sd'>Paste in a finished solution and you lose XP and your streak. Type the next answer yourself to win the XP back.</div></div>"+tog(s.death_on_cheat,true)+"</div>"+
     "<div class='setrow' id='sr-motion'><div class='si'><div class='st'>Reduced motion</div><div class='sd'>Turns off celebrations and moving effects. Follows your device's own setting by default.</div></div>"+tog(s.reduced_motion,false)+"</div>"+
     "<div class='setrow' id='sr-voice'><div class='si'><div class='st'>Guru voice</div><div class='sd'>On: the forest guru, with archery and epic talk. Off: a plain, friendly mentor. Grading is the same either way.</div></div>"+tog(s.guru_voice,false)+"</div>"+
     "<div class='setrow' id='sr-round'><div class='si'><div class='st'>What Ekalavya sees in a timed lab</div><div class='sd'>Like the real round: in a live round it watches your code and the first line of each failing test, as an interviewer would. In a take-home it sees nothing until you submit.</div></div>"+
     "<select id='roundselect'>"+[['real','Like the real round'],['all','Always my code and failures'],['none','Nothing until I submit']].map(o=>"<option value='"+o[0]+"'"+(o[0]===s.round_view?" selected":"")+">"+o[1]+"</option>").join('')+"</select></div>"+
     (s.email_available?emailSettingsRows(s,tog):"")+
     "<div class='setrow' id='sr-prov'><div class='si'><div class='st'>Provider</div><div class='sd'>Which model powers the tutor. You can pick any provider that has a key"+(_deployed?"":", or the Claude Code or Antigravity app on this computer, with the login it already has")+".</div><div class='sd' id='provproblem' role='status'>"+esc(s.provider_problem)+"</div></div>"+
     "<select id='provselect'>"+provOpts+"</select></div>"+
     "<div class='setrow' id='sr-model'"+(s.active_provider==='auto'?" hidden":"")+"><div class='si'><div class='st'>Model</div><div class='sd'>Listed from the provider when it offers a list, otherwise a built-in set.</div></div>"+
     "<select id='modelselect'>"+modelOpts(s.models,s.active_model)+"</select></div>"+
     "<div class='setrow' id='sr-redo'><div class='si'><div class='st'>Update my onboarding</div><div class='sd'>Tell Ekalavya what has changed: goals, deadlines, level, what to focus on. It starts from what it already knows and changes only what you name, or starts over if you ask. Your history, XP and earned skill ratings are kept.</div></div>"+
     "<button type='button' class='ghost' onclick='updateOnboarding()'>Update my onboarding</button></div>"+
     (_deployed?lbSettingsSection():"")+
     "</div>"+
     "<div class='set-foot' aria-hidden='true'><span class='set-foot-glyph'>✦</span></div>"+
     "</div>";
    if(_deployed) wireLbSettings();
    // wire the toggles
    const wire=(sel,key,after)=>{ const t=document.querySelector(sel+' .toggle');
      const flip=()=>{ const on=!t.classList.contains('on'); t.classList.toggle('on',on); t.setAttribute('aria-checked',on);
        saveSetting({[key]:on}).then(()=>after&&after(on)); };
      t.onclick=flip; t.onkeydown=e=>{ if(e.key===' '||e.key==='Enter'){e.preventDefault();flip();} }; };
    wire('#sr-cheat','death_on_cheat',on=>{ deathOnCheat=on; updatePenaltyBtn(); });
    wire('#sr-motion','reduced_motion',on=>applyReducedMotion(on));
    wire('#sr-voice','guru_voice');
    document.getElementById('roundselect').onchange=e=>saveSetting({round_view:e.target.value});
    if(s.email_available) wireEmailSettings(wire);
    const modelRow=document.getElementById('sr-model'), modelSel=document.getElementById('modelselect');
    const refreshWho=()=>fetch('/api/config').then(r=>r.json()).then(c=>setWho(c));
    document.getElementById('provselect').onchange=e=>{
      const key=e.target.value;
      modelSel.disabled=true;   // until this provider's list is here: an app takes a few seconds
      saveSetting({provider:key}).then(saved=>{
        modelSel.disabled=false;
        modelRow.hidden=(key==='auto');
        document.getElementById('provproblem').textContent=saved.provider_problem;
        if(key!=='auto') modelSel.innerHTML=modelOpts(saved.models,saved.active_model);
        refreshWho();
      });
    };
    modelSel.onchange=e=>{ saveSetting({model:e.target.value}).then(refreshWho); };
  }).catch(()=>{ document.getElementById('settings').innerHTML="<div class='settings'><div class='ssub'>could not load settings.</div></div>"; });
}

/* ===== Admin (owner-only: approve/reject pending signups) ===== */
function loadAdmin(){
  const root=document.getElementById('admin');
  fetch('/api/admin/pending').then(r=>{ if(!r.ok) throw new Error('forbidden'); return r.json(); }).then(d=>{
    const rows=(d.pending||[]).map(u=>
      "<div class='pendrow'><div class='pmeta'><div class='pemail'>"+esc(u.email)+"</div>"+
      "<div class='pwhen'>requested "+esc(u.created_at||'')+"</div></div>"+
      "<div class='pbtns'><button class='p-approve' data-email=\""+esc(u.email)+"\">Approve</button>"+
      "<button class='p-reject' data-email=\""+esc(u.email)+"\">Reject</button></div></div>").join('');
    root.innerHTML="<div class='admin-wrap'><div class='stitle'>Admin — approvals</div>"+
      "<div class='ssub'>Self-service signups awaiting your approval. Approve to let them sign in; reject to remove the request.</div>"+
      (rows||"<div class='admin-empty'>No pending signups.</div>")+"</div>";
    // Bind via addEventListener reading a data-attribute (NOT a string-built inline onclick) so a
    // hostile email string can never break out of an attribute and execute as JS in the admin session.
    root.querySelectorAll('.p-approve').forEach(function(b){ b.addEventListener('click',function(){ adminApprove(b.getAttribute('data-email')); }); });
    root.querySelectorAll('.p-reject').forEach(function(b){ b.addEventListener('click',function(){ adminReject(b.getAttribute('data-email')); }); });
  }).catch(()=>{ root.innerHTML="<div class='admin-wrap'><div class='admin-empty'>Only the owner of this site can see this page.</div></div>"; });
}
function adminApprove(email){
  fetch('/api/admin/approve',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email:email})})
    .then(r=>r.json()).then(()=>loadAdmin()).catch(()=>{});
}
function adminReject(email){
  if(!window.confirm('Reject and remove the signup for '+email+'?')) return;
  fetch('/api/admin/reject',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email:email})})
    .then(r=>r.json()).then(()=>loadAdmin()).catch(()=>{});
}

/* ===== Leaderboard (deployed multi-user) ===== */
let _deployed=false, _lbSort='score', _lbDir='desc', _lbMe={opted_in:false,handle:null,rank:null};
// the exact weighting, mirrored from leaderboard.WEIGHTING_TEXT, surfaced in the score tooltip
const LB_WEIGHTING="40% unassisted skill · 20% mastery · 20% XP · 10% streak · 10% achievements";
// column definitions: [sort-key, label, css-class, is-numeric]
const LB_COLS=[
  ['handle','Adventurer','lb-handle tl',false],
  ['level','Level','',true],
  ['xp','XP','',true],
  ['streak','Streak','',true],
  ['solved','Solved','',true],
  ['achievements','Badges','',true],
  ['mastery','Forest','',true],
  ['unassisted','Unassisted','lb-unassist',true],
  ['score','Eklavya Score','lb-score',true],
];
function lbSortBy(key){
  if(_lbSort===key){ _lbDir=(_lbDir==='desc')?'asc':'desc'; } else { _lbSort=key; _lbDir=(key==='handle')?'asc':'desc'; }
  loadLeaderboard();
}
const PR_LABEL={now:'Now',next:'Next',later:'Later',paused:'Paused'};
const PR_HINT={now:'working on these in parallel',next:'short list for after',later:'long term',paused:'on hold for now'};
let _prPillars=[], _prGoals=[];
// Priorities follow the goals: the tutor proposes them from the learner's goals and profile.
function prSuggest(){
  showView('practice'); pickMode('chat');
  setTimeout(()=>{ const i=document.getElementById('chatin');
    i.value="Please suggest my priorities (Now / Next / Later) from my vision, goals and profile."; sendChat(); }, 300);
}
/* ===== Feed + Path =====
   Feed: one idea per screen from the top of the Path; swipe up for the next. "Test me" asks the
   card's quick check; a right answer is recorded like any drill, so the Forest grows. After the
   day's set, a closing card says what was learned. Path: the order behind the feed, why each
   item is there, your projects and the sources you follow. */
const FD_ICON={
  play:'<svg width="26" height="26" viewBox="0 0 24 24" fill="none"><path d="M8 5.5v13l11-6.5z" fill="currentColor"/></svg>',
  save:'<svg width="17" height="17" viewBox="0 0 24 24" fill="none"><path d="M7 4h10v16l-5-3.5L7 20z" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/></svg>',
  skip:'<svg width="17" height="17" viewBox="0 0 24 24" fill="none"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>',
  open:'<svg width="17" height="17" viewBox="0 0 24 24" fill="none"><path d="M14 5h5v5M19 5l-8 8M17 14v5H5V7h5" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  test:'<svg width="17" height="17" viewBox="0 0 24 24" fill="none"><path d="M5 12.5l4.5 4.5L19 7.5" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>'};
const FD_MODES=[['need','Need first','What your projects need now and where you are weak come first. The rest waits further down.'],
  ['mixed','Mixed','Your needs first, while keeping series you started moving.'],
  ['course','Course order','Work through series and courses in order, part by part.']];
let _fd={tab:'feed',cards:[],proved:0,answered:0,polls:0,first:0};
function fdClock(s){ s=Math.max(0,s|0); return Math.floor(s/60)+':'+String(s%60).padStart(2,'0'); }
function loadFeed(){
  const root=document.getElementById('feed');
  const go=(to,name)=>' <a href="/'+to+'" class="fd-forest" data-go="'+to+'">'+name+'</a>', forest='<a href="/forest" class="fd-forest">Forest Map</a>.';
  root.innerHTML='<div class="fd-head"><h2>'+{feed:'Feed',path:'Your Path',learned:'What you’ve learned from',oss:'Open source'}[_fd.tab]+'</h2><p>'+{
      path:'Everything you follow, in the order the Feed serves it: your Now topics and projects first, then the weak spots in your '+forest+go('feed','Open the Feed')+' ·'+go('learned','What you’ve learned from'),
      learned:'What you watched or read, and what you got out of it. What was unclear shapes what comes next.'+go('feed','Open the Feed')+' ·'+go('path','See your Path'),
      oss:'Real issues in projects that teach your topics. You write the fix, Ekalavya guides you, and merged work grows your '+forest,
      feed:'<span class="fd-lead">Short cards from what you follow. Prove one and its topic grows in your '+forest+'</span>'+go('path','See your Path')+' ·'+go('learned','What you’ve learned from')}[_fd.tab]+'</p></div>'+
    '<div id="fdbody" style="flex:1;min-height:0;display:flex;flex-direction:column"></div>';
  root.querySelectorAll('.fd-forest').forEach(a=>a.onclick=e=>{ e.preventDefault(); railGo(a.dataset.go||'tree'); });
  fdTab();
}
function fdTab(){
  ({feed:fdLoadCards, path:fdLoadPath, learned:lnLoad, oss:osLoad})[_fd.tab]();
}
function fdLoadCards(){
  const body=document.getElementById('fdbody');
  if(!_fd.cards.length) body.innerHTML='<div class="fd-empty">Gathering your cards…</div>';
  fetch('/api/feed?n=10'+(_fd.first?'&first='+_fd.first:'')).then(r=>{ if(!r.ok) throw 0; return r.json(); }).then(d=>{ _fd.first=0;
    _fd.cards=d.cards||[]; _fd.reviews=d.reviews||0;
    if(!_fd.cards.length){
      body.innerHTML='<div class="fd-empty">'+(d.preparing
        ? 'Ekalavya is reading the top of your Path and making your first cards. This takes a minute or two; this page fills in by itself.'
        : d.following ? 'No cards yet. Ekalavya reads what you follow once a day and makes cards from the best of it; the first ones take a few minutes. See what it has read in <a href="/path" onclick="event.preventDefault();railGo(\'path\')">Your Path</a>.'
        : 'Nothing here yet. Follow the playlists, channels or accounts you learn from in <a href="/path" onclick="event.preventDefault();railGo(\'path\')">Your Path</a>, or ask Ekalavya to suggest some for your goals, and cards will appear here.')+'</div>';
      if(d.preparing && _fd.polls++<12) setTimeout(()=>{ if(_fd.tab==='feed' && document.body.dataset.view==='feed') fdLoadCards(); }, 15000);
      return;
    }
    _fd.polls=0;
    body.innerHTML='<div class="feedlist" id="feedlist">'+_fd.cards.map(fdCard).join('')+fdEndCard()+'</div>';
    fdWire(); fdEndText();
  }).catch(()=>{ body.innerHTML='<div class="fd-empty">The feed could not load. Check your connection and open it again.</div>'; });
}
function fdThumb(c){ return c.kind==='video' && /^[\w-]{11}$/.test(c.external_id) ? 'https://i.ytimg.com/vi/'+c.external_id+'/hqdefault.jpg' : ''; }
function fdCard(c,i){
  const k=c.card||{}, thumb=fdThumb(c), clip=k.clip;
  const media=thumb ? '<div class="fc-media"><img src="'+thumb+'" alt="" loading="'+(i<2?'eager':'lazy')+'">'+
      '<button class="fc-play" data-play="'+c.id+'" aria-label="Play '+(clip?'the key minute':'the video')+'"><span>'+FD_ICON.play+'</span></button>'+
      (clip?'<span class="fc-clip">'+fdClock(clip.start)+'–'+fdClock(clip.end)+'</span>':'')+'</div>' : '';
  const named=(c.why||[]).join(' ');
  const why=(c.why||[]).map(w=>'<span class="fc-chip">'+esc(w)+'</span>').join('')+
    (c.pillars||[]).filter(p=>named.indexOf(p)<0).slice(0,1).map(p=>'<span class="fc-chip skill">'+esc(p)+'</span>').join('');
  const meta=[c.author, c.minutes?c.minutes+' min':''].filter(Boolean).map(esc).join(' · ');
  return '<section class="fcard" data-id="'+c.id+'"><div class="fc-in">'+media+
    (why?'<div class="fc-why">'+why+'</div>':'')+
    '<h3 class="fc-hook">'+esc(k.hook||c.title)+'</h3>'+
    (k.idea?'<p class="fc-idea clamp">'+esc(k.idea)+'</p>'+(k.idea.length>220?'<button class="fc-more" data-more="1">Read more</button>':''):'')+
    '<div class="fc-meta">'+esc(c.title)+(meta?' · '+meta:'')+'</div>'+
    '<div class="fc-check" hidden></div>'+
    '<div class="fc-actions">'+
      (k.check?'<button class="fd-btn primary" data-test="'+c.id+'">'+FD_ICON.test+'Test me</button>':'')+
      '<button class="fd-btn'+(c.status==='queued'?' on':'')+'" data-save="'+c.id+'" aria-pressed="'+(c.status==='queued')+'">'+FD_ICON.save+(c.status==='queued'?'Saved':'Save')+'</button>'+
      '<button class="fd-btn" data-skip="'+c.id+'">'+FD_ICON.skip+'Not for me</button>'+
      '<button class="fd-btn" data-ln="'+c.id+'" data-kind="'+c.kind+'" data-title="'+esc(c.title)+'">'+lnVerb(c.kind)+'</button>'+
      (c.url?'<a class="fd-btn" href="'+esc(c.url)+'" target="_blank" rel="noopener">'+FD_ICON.open+'Open</a>':'')+
    '</div></div></section>';
}
function fdEndCard(){
  return '<section class="fcard"><div class="fc-in fc-end" id="fdend"><h3 class="fc-hook">That is today’s set</h3>'+
    '<p class="fc-idea" id="fdendtxt"></p><div class="fc-actions" style="justify-content:center">'+
    (_fd.reviews?'<button class="fd-btn primary" onclick="startReviews()">'+FD_ICON.test+'Start reviews ('+_fd.reviews+' due)</button>':'')+
    '<button class="fd-btn" onclick="railGo(\'path\')">See your Path</button></div></div></section>';
}
function fdEndText(){
  const t=document.getElementById('fdendtxt'); if(!t) return;
  t.textContent=_fd.answered
    ? 'You proved '+_fd.proved+' of '+_fd.answered+' idea'+(_fd.answered>1?'s':'')+' today.'+(_fd.proved?' Each one you proved grew its topic in your Forest.':' The ones you missed come back later.')
    : 'Ten good ideas is a good day. Come back tomorrow for fresh ones from the people you follow.';
}
function fdById(id){ return _fd.cards.find(c=>String(c.id)===String(id)); }
function fdWire(){
  const list=document.getElementById('feedlist');
  list.onclick=e=>{
    const b=e.target.closest('button'); if(!b) return;
    if(b.dataset.play){ const c=fdById(b.dataset.play), m=b.closest('.fc-media'), clip=(c.card||{}).clip;
      const q='?autoplay=1&rel=0&modestbranding=1'+(clip?'&start='+clip.start+'&end='+clip.end:'');
      m.innerHTML='<iframe src="https://www.youtube-nocookie.com/embed/'+c.external_id+q+'" title="'+esc(c.title)+'" allow="autoplay; encrypted-media; picture-in-picture" allowfullscreen></iframe>';
      if(!(c.card||{}).check && c.status!=='queued') fetch('/api/feed/'+c.id+'/status',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"status":"seen"}'}); }   // a card with a check is done when you answer it
    else if(b.dataset.test) fdAsk(b.dataset.test, b);
    else if(b.dataset.save){ const c=fdById(b.dataset.save), on=b.getAttribute('aria-pressed')!=='true';
      fetch('/api/feed/'+c.id+'/status',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({status:on?'queued':'new'})});
      c.status=on?'queued':'new'; b.classList.toggle('on',on); b.setAttribute('aria-pressed',on); b.lastChild.textContent=on?'Saved':'Save'; }
    else if(b.dataset.skip){ const sec=b.closest('.fcard');
      fetch('/api/feed/'+b.dataset.skip+'/status',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({status:'skipped'})});
      const next=sec.nextElementSibling; sec.style.transition='opacity .16s'; sec.style.opacity='0';
      setTimeout(()=>{ sec.remove(); if(next){ next.scrollIntoView(); arrive(next.firstElementChild,16); } },160); }
    else if(b.dataset.choice!==undefined) fdAnswer(b);
    else if(b.dataset.more){ const t=b.previousElementSibling; t.classList.toggle('clamp'); b.textContent=t.classList.contains('clamp')?'Read more':'Show less'; }
  };
}
function fdAsk(id, btn){
  const c=fdById(id), k=c.card.check, box=btn.closest('.fc-in').querySelector('.fc-check');
  box.hidden=false; btn.remove();
  box.innerHTML='<div class="fc-q">'+esc(k.q)+'</div>'+k.options.map((o,i)=>'<button class="fd-opt" data-id="'+id+'" data-choice="'+i+'">'+esc(o)+'</button>').join('');
  box.querySelector('.fd-opt').focus({preventScroll:true}); arrive(box);
  box.scrollIntoView({block:'nearest',behavior:_smooth()});
}
function fdAnswer(b){
  const id=b.dataset.id, box=b.closest('.fc-check'), opts=box.querySelectorAll('.fd-opt');
  opts.forEach(o=>o.disabled=true);
  fetch('/api/feed/'+id+'/answer',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({choice:+b.dataset.choice})})
   .then(r=>r.json()).then(d=>{
    box.classList.add('done'); opts[d.answer] && opts[d.answer].classList.add('right'); if(!d.correct) b.classList.add('wrong');
    _fd.answered++; if(d.correct) _fd.proved++; fdEndText();
    box.insertAdjacentHTML('beforeend','<div class="fc-explain">'+(d.correct?'<b>Proved.</b> ':'<b class="no">Not quite.</b> ')+esc(d.explain||'')+
      (d.correct?'':' It stays on your Path so you can come back to it.')+'</div>');
    arrive(box.lastElementChild,4); box.lastElementChild.scrollIntoView({block:'nearest',behavior:_smooth()});
    if(d.correct && typeof refreshHud==='function') refreshHud();
   }).catch(()=>{ opts.forEach(o=>o.disabled=false); });
}
// Forest grove → "Learn it from what you follow": the best Path items for that skill area.
function loadGroveLearn(pillar){
  fetch('/api/path/pillar?n=4&name='+encodeURIComponent(pillar)).then(r=>r.json()).then(d=>{
    const box=document.getElementById('apLearn'); const panel=document.getElementById('atlasPanel');
    if(!box || !panel || panel.dataset.pillar!==pillar) return;          // the learner moved on
    if(!d.items.length){ box.innerHTML='<p class="ap-p">Nothing from what you follow teaches this yet. Follow a channel, playlist or paper topic for it in <a href="/path" onclick="event.preventDefault();railGo(\'path\')">Your Path</a>.</p>'; return; }
    box.innerHTML=d.items.map(x=>'<div class="ap-li">'+
        (x.url && !x.url.startsWith('file:')?'<a href="'+esc(x.url)+'" target="_blank" rel="noopener">'+esc(x.title)+'</a>':'<span class="ap-p" style="margin:0">'+esc(x.title)+'</span>')+
        (x.has_card?'<button class="ap-lt" data-act="feedcard" data-id="'+x.id+'">Test me</button>':'')+
        '<span class="ap-lm">'+esc([x.author, x.minutes?x.minutes+' min':'', x.kind==='paper'?'paper':''].concat(x.why).filter(Boolean).join(' · '))+'</span></div>').join('')+
      '<p class="ap-lc">'+d.total+' item'+(d.total===1?'':'s')+' you follow teach this'+(d.proved?'; you have proved '+d.proved:'')+'.</p>';
  }).catch(()=>{ const box=document.getElementById('apLearn'); if(box) box.innerHTML=''; });
}
const FD_KINDS={   // [name in the list, name in the picker, what to type]
  youtube_channel:['YouTube channels','YouTube channel','@handle, or the channel’s link'],
  youtube_playlist:['YouTube playlists','YouTube playlist','The playlist’s link'],
  rss:['Blogs and newsletters','Blog or newsletter','Its address, such as simonwillison.net'],
  reddit:['Subreddits','Subreddit','r/name, or its link'],
  x:['X accounts','X account','@handle, or the account’s link'],
  arxiv_query:['Paper topics','Paper topic','A topic, such as speculative decoding'],
  link:['Single pages and videos','One page or video','Its full link'],
  papers_trending:['Trending papers'], course:['Courses','Course (a YouTube playlist, in order)','The playlist’s link'], local_folder:['Folders on your computer'], instagram:['Instagram (cannot be read yet)']};
const FD_DAILY=['course','youtube_channel','youtube_playlist','rss','substack','reddit','x','arxiv_query','papers_trending'];   // read again every day
function fdSourceNote(x){
  if(x.last_error) return '<span class="pv-warn">Could not be read last time. Ekalavya tries again every day.</span>';
  if(x.kind==='youtube_channel' && !/^(@|UC)/.test(x.ref)) return '<span class="pv-warn">Known by name only. Follow it again by its @handle to get new videos.</span>';
  if(FD_DAILY.includes(x.kind) && x.kind!=='substack' && x.kind!=='rss' && _fd.kinds && !_fd.kinds.includes('reddit')) return '<span class="pv-warn">Cannot be read here yet: this needs a web-search connection. Blogs and newsletters work without one.</span>';
  if(FD_DAILY.includes(x.kind) && !x.last_checked) return 'Not read yet. New items arrive within a few minutes, or with the daily refresh.';
  return x.label && x.label!==x.ref && !/^https?:/.test(x.ref) && x.kind!=='youtube_playlist' ? esc(x.ref) : '';
}
function fdSources(list){
  const groups={}; list.forEach(x=>{ const k=x.kind==='substack'?'rss':x.kind; (groups[k]=groups[k]||[]).push(x); });
  const order=Object.keys(FD_KINDS).filter(k=>groups[k]);
  return order.map(k=>{ const g=groups[k], bad=g.filter(x=>x.last_error).length;
    return '<details class="pv-group" data-kind="'+k+'"'+(_fd.open&&_fd.open.has(k)?' open':'')+'><summary>'+FD_KINDS[k][0]+' <span class="pv-side">'+g.length+(bad?', '+bad+' could not be read':'')+'</span></summary>'+
      g.map(x=>{ const name=esc(x.label||x.ref), note=fdSourceNote(x);
        return '<div class="pv-row"><div class="pv-main"><div class="pv-name">'+(x.flagged?'<svg width="14" height="14" viewBox="0 0 24 24" role="img" aria-label="A favourite"><path d="M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z" fill="var(--gold)"/></svg> ':'')+name+'</div>'+
          (note?'<div class="pv-why">'+note+'</div>':'')+'</div><span class="pv-side">'+x.items+(x.items===1?' item':' items')+'</span>'+
          '<button class="pv-stop" data-stop="'+x.id+'" data-name="'+name+'" aria-label="Stop following '+name+'">Stop following</button></div>'; }).join('')+'</details>'; }).join('');
}
function fdLoadPath(said){
  const body=document.getElementById('fdbody'), before=body.querySelector('.pathv'), at=before?before.scrollTop:0;
  if(!before) body.innerHTML='<div class="pathv"><div class="fd-empty">Loading your Path…</div></div>';
  Promise.all([fetch('/api/path').then(r=>r.json()), fetch('/api/path/next?n=25').then(r=>r.json())]).then(([p,nx])=>{
    const mode=p.mode; _fd.kinds=p.source_kinds;
    const modes='<div class="pv-modes">'+FD_MODES.map(m=>'<button class="pv-mode" data-mode="'+m[0]+'" aria-pressed="'+(m[0]===mode)+'"><b>'+m[1]+'</b>'+m[2]+'</button>').join('')+'</div>';
    const nt=p.daily_topics;
    const topics='<div class="pv-topics"><span class="pv-tl">Now topics each day</span>'+
      [[0,'All mixed'],[1,'1'],[2,'2'],[3,'3']].map(o=>'<button class="pv-topic" data-n="'+o[0]+'" aria-pressed="'+(o[0]===nt)+'">'+o[1]+'</button>').join('')+'</div>'+
      '<p class="pv-sub">'+((p.today||[]).length ? 'Today: <b>'+p.today.map(esc).join('</b> and <b>')+'</b>. Tomorrow the next ones take over, so every Now topic gets its days.'
        : (nt ? 'Your Now list is short enough that every topic leads every day.' : 'Every Now topic leads every day.'))+'</p>';
    const pjRow=x=>'<div class="pv-row"><span class="pv-rank">'+(x.rank||'·')+'</span><div class="pv-main"><div class="pv-name">'+esc(x.name)+'</div>'+
        (x.why?'<div class="pv-why">'+esc(x.why)+'</div>':'')+'</div><span class="pv-side">'+esc(x.horizon[0].toUpperCase()+x.horizon.slice(1))+(x.sessions_30d?' · '+x.sessions_30d+(x.sessions_30d===1?' session':' sessions')+' this month':'')+'</span>'+
        '<button class="pv-note" data-pj="'+esc(x.name)+'" aria-label="Practise '+esc(x.name)+'">Practise</button></div>';
    const proj=(p.projects||[]).filter(x=>x.horizon!=='later'&&x.horizon!=='paused'), rest=(p.projects||[]).filter(x=>!proj.includes(x));
    _pj.all=p.projects||[]; _pj.rules=p.code_rules;
    const projects=(proj.length ? proj.map(pjRow).join('') : '<p class="pv-sub">No projects '+(rest.length?'in Now or Next':'yet')+'. Add one here, or tell Ekalavya in the chat what you are building.</p>')+
      (rest.length ? '<details class="pv-group" data-kind="pj"'+(_fd.open&&_fd.open.has('pj')?' open':'')+'><summary>Later and paused <span class="pv-side">'+rest.length+'</span></summary>'+rest.map(pjRow).join('')+'</details>' : '')+
      '<form class="pv-add" id="pjadd"><input name="name" placeholder="A project of yours, such as price-alerts" aria-label="The project’s name" autocomplete="off" maxlength="80" required><button class="fd-btn" type="submit">Add project</button></form>';
    const next=(nx.items||[]).length ? nx.items.map((x,i)=>'<div class="pv-row"><span class="pv-rank">'+(i+1)+'</span><div class="pv-main"><div class="pv-name">'+(/^https?:/.test(x.url||'')?'<a href="'+esc(x.url)+'" target="_blank" rel="noopener">'+esc(x.title)+'</a>':esc(x.title))+'</div>'+
        '<div class="pv-why">'+esc([x.author, x.minutes?x.minutes+' min':''].filter(Boolean).join(' · '))+(x.why.length?' — '+esc(x.why.join(', ')):'')+'</div></div>'+lnButton(x)+'</div>').join('')
      : '<p class="pv-sub">'+(!(p.items.total)
          ? 'Nothing to rank yet. Follow a playlist, channel, subreddit or account below, or ask Ekalavya in the chat to suggest sources for your goals.'
          : (p.items.unclassified ? 'Nothing ranked yet: new items are being sorted into your skill map.'
          : 'Nothing ranked right now: what you follow does not match your Now or Next topics yet. Follow something for them below.'))+'</p>';
    const kinds=(p.source_kinds||[]).map(k=>'<option value="'+k+'">'+FD_KINDS[k][1]+'</option>').join('');
    body.innerHTML='<div class="pathv">'+
      '<section><h3>How your Path is ordered</h3>'+modes+topics+'</section>'+
      '<section><h3>Your projects</h3><p class="pv-sub">The Path serves these first, in this order. Press Practise to be tested on your own code: explain it, fix it, rebuild it, defend it.</p>'+projects+'</section>'+
      '<section><h3>Next up</h3><p class="pv-sub">'+(p.items.total||0).toLocaleString()+' item'+(p.items.total===1?'':'s')+' in all; '+(p.items.unclassified||0).toLocaleString()+' still being sorted.</p>'+
        '<input type="search" id="pvfind" class="exl-search" placeholder="Search everything you follow: a title, a person, a topic" aria-label="Search everything you follow" autocomplete="off"><div id="pvfound" aria-live="polite"></div><div id="pvnext">'+next+'</div></section>'+
      '<section><h3>What you follow</h3><p class="pv-sub">Ekalavya reads these every day, sorts what is new into your topics, and turns the best of it into Feed cards.</p>'+
        '<form class="pv-add" id="pvadd"><select name="kind" aria-label="What to follow">'+kinds+'</select>'+
        '<input name="ref" aria-label="Its handle, link or topic" autocapitalize="off" autocomplete="off" spellcheck="false" required>'+
        '<input name="label" placeholder="Name (optional)" aria-label="Name, optional"><button class="fd-btn" type="submit">Follow</button></form>'+
        '<div class="pv-err" id="pverr" role="alert"></div><div class="pv-said" role="status">'+esc(said||'')+'</div>'+fdSources(p.sources||[])+'</section>'+
      '</div>';
    body.firstChild.scrollTop=at;
    _fd.open=_fd.open||new Set();
    body.querySelectorAll('.pv-group').forEach(g=>g.ontoggle=()=>{ _fd.open[g.open?'add':'delete'](g.dataset.kind); });
    body.querySelectorAll('[data-stop]').forEach(b=>b.onclick=()=>{
      if(!confirm('Stop following '+b.dataset.name+'? No new items will come from it. What you already have stays.')) return;
      b.disabled=true;
      fetch('/api/path/sources/'+b.dataset.stop+'/active',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"active":false}'})
        .then(r=>{ if(!r.ok) throw 0; fdLoadPath('Stopped following '+b.dataset.name+'.'); }).catch(()=>{ b.disabled=false; }); });
    let findT=0; const find=document.getElementById('pvfind'), found=document.getElementById('pvfound'), list=document.getElementById('pvnext');
    find.oninput=()=>{ clearTimeout(findT); const q=find.value.trim();
      if(q.length<2){ found.innerHTML=''; list.hidden=false; return; }
      findT=setTimeout(()=>fetch('/api/path/search?q='+encodeURIComponent(q)).then(r=>r.json()).then(d=>{ if(find.value.trim()!==q) return;
        list.hidden=true;
        found.innerHTML=d.items.length ? d.items.map(x=>'<div class="pv-row"><div class="pv-main"><div class="pv-name">'+(/^https?:/.test(x.url||'')?'<a href="'+esc(x.url)+'" target="_blank" rel="noopener">'+esc(x.title)+'</a>':esc(x.title))+'</div><div class="pv-why">'+esc([x.author, x.minutes?x.minutes+' min':'', x.series, {proved:'proved',seen:lnDone(x.kind)}[x.status]].filter(Boolean).join(' · '))+'</div></div>'+lnButton(x)+'</div>').join('')
          : '<p class="pv-sub">Nothing you follow matches. Try fewer words.</p>'; }).catch(()=>{}),250); };
    body.querySelectorAll('[data-pj]').forEach(b=>b.onclick=()=>pjOpen(b.dataset.pj));
    document.getElementById('pjadd').onsubmit=e=>{ e.preventDefault(); const name=e.target.name.value.trim(); if(!name) return;
      const btn=e.target.querySelector('button'); btn.disabled=true;
      lnSend('/api/path/projects',{projects:[{name}]}).then(d=>{ _pj.all=d.projects; fdLoadPath(); pjOpen(name); }).catch(x=>{ btn.disabled=false; alert(x.message); }); };
    const add=document.getElementById('pvadd'), hint=()=>{ add.ref.placeholder=FD_KINDS[add.kind.value][2]; };
    add.kind.onchange=hint; hint();
    body.querySelectorAll('.pv-mode').forEach(b=>b.onclick=()=>saveSetting({learning_mode:b.dataset.mode}).then(()=>{ _fd.cards=[]; fdLoadPath(); }));
    body.querySelectorAll('.pv-topic').forEach(b=>b.onclick=()=>saveSetting({daily_topics:+b.dataset.n}).then(()=>{ _fd.cards=[]; fdLoadPath(); }));
    add.onsubmit=e=>{ e.preventDefault(); const err=document.getElementById('pverr'); err.textContent='';
      const btn=add.querySelector('button'); btn.disabled=true;
      fetch('/api/path/sources',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(new FormData(add)))})
       .then(r=>r.ok?r.json():r.json().then(x=>{ throw new Error(x.detail||'Could not follow that.'); }))
       .then(x=>{ _fd.open.add(x.kind==='substack'?'rss':x.kind); const name=x.label||x.ref, here=()=>_fd.tab==='path' && document.body.dataset.view==='feed';
         fdLoadPath(x.kind==='link' ? 'Added '+name+' to your Path.' : 'Following '+name+'. Reading its newest items now; this takes a minute or two.');
         [20000,60000,120000].forEach(t=>setTimeout(()=>{ if(here() && !(document.activeElement||{}).form && !document.getElementById('pvfind').value) fdLoadPath(); }, t)); })   // never under someone typing or searching
       .catch(e2=>{ err.textContent=e2.message; btn.disabled=false; }); };
  }).catch(()=>{ body.innerHTML='<div class="fd-empty">Your Path could not load. Check your connection and open it again.</div>'; });
}
/* ===== Practise my project =====
   Bring in a copy of a project's code (a folder chosen here, a link, or a path on this computer), then
   choose how to be tested on it. The practice itself is a chat with Ekalavya. */
let _pj={all:[], rules:null, name:''};
const PJ_WAYS=[
  ['how','Explain how it works','Questions about your real code, one at a time, answered from memory.','quiz me on how it works and why it was built that way, one question at a time'],
  ['bug','Find a planted bug','Something breaks in a copy of it. You track it down with the tests.','plant a bug in a copy of it and open that as a lab for me'],
  ['build','Rebuild a missing part','One important part is taken out of a copy. You write it again.','take one important part out of a copy of it and open that as a lab for me to rebuild'],
  ['defend','Defend it in an interview','An interviewer presses you on the choices you made.','interview me about it: be the interviewer, and press me on its design choices']];
function pjOpen(name,said){
  const p=_pj.all.find(x=>x.name===name); if(!p) return; _pj.name=name; _ln.note=null;
  if(p.code_files && !_pj.change){
    lnShow('Practise '+name,'<div class="pj-ways">'+PJ_WAYS.map(w=>'<button data-do="pjgo" data-way="'+w[0]+'"><b>'+w[1]+'</b><span>'+w[2]+'</span></button>').join('')+'</div>'+
      '<p class="pv-sub" role="status">'+esc(said||'')+(said?' ':'')+'Ekalavya has a copy of '+p.code_files+' file'+(p.code_files===1?'':'s')+'. Your own files are never changed.</p>',
      lnBtn('pjchange','Update the code')+lnBtn('pjremove','Remove the copy'));
    return;
  }
  _pj.change=false;
  lnShow('Practise '+name,'<p>First, Ekalavya needs to see the code. It keeps a copy and practises on that; your own files are never changed.</p>'+
    '<input type="file" id="pjfiles" webkitdirectory multiple hidden><p>'+lnBtn('pjpick','Choose its folder','go')+'</p>'+
    '<form class="pv-add" id="pjsrc"><input name="source" aria-label="A link or folder" placeholder="'+(_deployed?'Or a public GitHub link':'Or a public GitHub link, or a folder path')+'" autocapitalize="off" autocomplete="off" spellcheck="false" required><button class="fd-btn" type="submit">Use this</button></form>'+
    '<p class="pv-sub">Keys, hidden files such as .env, installed libraries and anything that is not code or text are left out. The model you chose in Settings reads the code during practice.</p>','');
  document.getElementById('pjfiles').onchange=e=>pjFiles(e.target.files);
  document.getElementById('pjsrc').onsubmit=e=>{ e.preventDefault(); pjSend({source:e.target.source.value.trim()}); };
}
function pjSend(body){
  document.querySelectorAll('#lndlg button,#lndlg input').forEach(b=>b.disabled=true); lnErr('Copying the code…');
  const name=_pj.name;
  return lnSend('/api/path/projects/code',Object.assign({name},body)).then(d=>{ _pj.all.find(x=>x.name===name).code_files=d.files; pjOpen(name,'The code is in.'); })
    .catch(x=>{ document.querySelectorAll('#lndlg button,#lndlg input').forEach(b=>b.disabled=false); lnErr(x.message); });
}
async function pjFiles(list){
  const r=_pj.rules, all=[...list], good=all.filter(f=>{ const parts=f.webkitRelativePath.split('/').slice(1), n=parts[parts.length-1].toLowerCase(), dot=n.lastIndexOf('.');
    return f.size<=r.max_file && !parts.some(x=>x.startsWith('.')) && !parts.slice(0,-1).some(x=>r.skip.includes(x.toLowerCase())) && (r.names.includes(n) || dot>0 && r.keep.includes(n.slice(dot))); });
  if(!all.length) return; if(!good.length) return lnErr('There are no code files in that folder.');
  if(good.length>1000) return lnErr('That folder has '+good.length+' code files; the most is 1,000. Choose the folder with the main code.');
  pjSend({files:await Promise.all(good.map(async f=>({path:f.webkitRelativePath,text:await f.text()})))});
}
function pjClick(act,b){
  if(act==='pjpick') document.getElementById('pjfiles').click();
  else if(act==='pjchange'){ _pj.change=true; pjOpen(_pj.name); }
  else if(act==='pjremove'){ if(confirm('Remove Ekalavya’s copy of the code? Your own files and your practice history stay.'))
    lnSend('/api/path/projects/code?name='+encodeURIComponent(_pj.name),null,'DELETE').then(()=>{ _pj.all.find(x=>x.name===_pj.name).code_files=0; pjOpen(_pj.name); }).catch(x=>lnErr(x.message)); }
  else { const w=PJ_WAYS.find(x=>x[0]===b.dataset.way); lnChat('Let’s practise my project '+_pj.name+'. Please '+w[3]+'.'); }
}
/* ===== What you've learned from =====
   One dialog does it all: say what you got from a video or article, see how that compares with the thing
   itself, and take its short test. It opens from Feed cards, Your Path and the list at /learned. */
const LN_SAYS={got:'Got it',partly:'Partly',lost:'Lost me'};
let _ln={note:null, item:null, poll:0, sure:{}, drafts:{}};
function lnDone(kind){ return kind==='video'?'watched':'read'; }
function lnVerb(kind){ return 'I’ve '+lnDone(kind)+' this'; }
function lnButton(x){ return '<button class="pv-note" data-ln="'+x.id+'" data-kind="'+x.kind+'" data-title="'+esc(x.title)+'" aria-label="'+lnVerb(x.kind)+': '+esc(x.title)+'">'+lnVerb(x.kind)+'</button>'; }
function lnSend(url,body,method){
  return fetch(url,{method:method||'POST',headers:{'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined})
    .then(r=>r.json().catch(()=>({})).then(d=>{ if(!r.ok) throw new Error(d.detail||'That did not work. Check your connection and try again.'); return d; }),
          ()=>{ throw new Error('That did not work. Check your connection and try again.'); });
}
function lnDialog(){
  let d=document.getElementById('lndlg'); if(d) return d;
  d=document.createElement('dialog'); d.id='lndlg'; d.setAttribute('aria-labelledby','lntitle');
  document.body.appendChild(d);
  d.addEventListener('cancel',e=>{ e.preventDefault(); lnClose(); });
  d.addEventListener('click',lnClick);
  return d;
}
function lnTyped(){ return [...document.querySelectorAll('#lndlg textarea')].some(t=>t.value.trim()!==(t.defaultValue||'').trim()); }
function lnClose(){
  if(lnTyped() && !confirm('What you typed is not saved. Close anyway?')) return;
  clearTimeout(_ln.poll); lnDialog().close(); _ln.note=null; _ln.drafts={}; _ln.sure={};
  if(document.body.dataset.rail==='learned') lnLoad(); else if(document.body.dataset.rail==='path' && _ln.saved && !document.getElementById('pvfind').value) fdLoadPath();
  _ln.saved=false;
}
function lnShow(title,body,foot){
  const d=lnDialog(), old=d.querySelector('.ln-body'), at=old?old.scrollTop:0;
  d.innerHTML='<div class="ln-top"><h3 id="lntitle">'+esc(title)+'</h3><button class="ln-x" data-do="close" aria-label="Close">×</button></div><div class="ln-body">'+body+'</div><div class="ln-foot">'+foot+'<div class="pv-err" role="alert"></div></div>';
  if(!d.open) d.showModal(); else d.querySelector('.ln-body').scrollTop=at;
}
function lnErr(t){ const e=document.querySelector('#lndlg .pv-err'); if(e) e.textContent=t; }
function lnBtn(act,label,cls){ return '<button class="fd-btn '+(cls||'')+'" data-do="'+act+'">'+label+'</button>'; }
// the form: item = {id} or {what}, with title and kind
function lnForm(item,n){
  _ln.item=item; n=n||{understood:'',takeaway:'',unclear:''};
  lnShow(item.title,
    '<p>All three are optional.</p><label id="lnlv">How well did you get it?</label><div class="ln-lv" role="group" aria-labelledby="lnlv">'+
      Object.keys(LN_SAYS).map(k=>'<button data-lv="'+k+'" aria-pressed="'+(n.understood===k)+'">'+LN_SAYS[k]+'</button>').join('')+'</div>'+
    '<label for="lntake">What did you take from it?</label><textarea id="lntake" placeholder="In your own words. A line or two is enough.">'+esc(n.takeaway)+'</textarea>'+
    '<label for="lnunc">What didn’t make sense?</label><textarea id="lnunc" placeholder="A part, a word, a step you could not follow">'+esc(n.unclear)+'</textarea>'+
    '<p style="margin-top:12px">Your note shapes what comes next. Only the test raises your level.</p>',
    lnBtn('save','Save','primary')+lnBtn('savetest','Save and test me'));
}
function lnOpen(item){
  lnShow(item.title,'<p>Opening…</p>','');
  lnSend('/api/learned/item/'+item.id,null,'GET').then(d=>{ if(d.note) lnNote(d.note); else lnForm(item); }).catch(e=>lnErr(e.message));
}
function lnSave(test){
  const v=document.querySelector('#lndlg [data-lv][aria-pressed=true]'), it=_ln.item;
  const body={item_id:it.id||0, what:it.what||'', understood:v?v.dataset.lv:'', takeaway:document.getElementById('lntake').value, unclear:document.getElementById('lnunc').value, test:!!test};
  document.querySelectorAll('#lndlg .ln-foot button').forEach(b=>b.disabled=true); lnErr('');
  lnSend('/api/learned',body).then(n=>{ _ln.saved=true; _fd.cards=_fd.cards.filter(c=>c.id!==n.item_id);
      document.querySelectorAll('.fcard [data-ln="'+n.item_id+'"]').forEach(b=>{ b.textContent='Your note'; }); lnNote(n); })
    .catch(e=>{ document.querySelectorAll('#lndlg .ln-foot button').forEach(b=>b.disabled=false); lnErr(e.message); });
}
function lnList(title,items){ return items.length?'<h4>'+title+'</h4><ul>'+items.map(x=>'<li>'+x+'</li>').join('')+'</ul>':''; }
function lnQuestion(q,i){
  const d=q.done, sure=_ln.sure[i]||2;
  let h='<div class="ln-q'+(d?' fc-check done':'')+'" data-q="'+i+'"><div class="fc-q">'+(i+1)+'. '+esc(q.q)+'</div>';
  if(!d) h+='<div class="ln-sure" role="group" aria-label="How sure are you?">How sure are you? '+[[1,'Guessing'],[2,'Fairly'],[3,'Certain']].map(s=>'<button data-sure="'+s[0]+'" aria-pressed="'+(s[0]===sure)+'">'+s[1]+'</button>').join('')+'</div>';
  if(q.kind==='choice') h+=q.options.map((o,j)=>'<button class="fd-opt'+(d&&j===d.answer?' right':d&&j===d.value?' wrong':'')+'" data-pick="'+j+'"'+(d?' disabled':'')+'>'+esc(o)+'</button>').join('');
  else h+=d ? '<p>'+esc(d.value)+'</p>' : '<textarea data-open="'+i+'" aria-label="Your answer" placeholder="Answer in your own words"></textarea><div><button class="fd-btn" data-mark="'+i+'">Check my answer</button></div>';
  if(d) h+='<div class="fc-explain">'+(d.score>=0.99?'<b>Right.</b> ':d.score>=0.5?'<b>Partly right.</b> ':'<b class="no">Not quite.</b> ')+(q.kind==='open'?'A good answer: ':'')+esc(d.explain)+'</div>'+
    (d.points.length?'<ul>'+d.points.map(p=>'<li>'+(p.met>=1?'You said this: ':p.met?'You said part of this: ':'Missing: ')+esc(p.point)+'</li>').join('')+'</ul>':'');
  return h+'</div>';
}
function lnNote(n){
  _ln.note=n; clearTimeout(_ln.poll);
  const f=n.feedback, left=n.questions.filter(q=>!q.done).length, r=n.result, busy=n.state==='pending';
  let h='<p>'+[n.author?esc(n.author):'', /^https?:/.test(n.url||'')?'<a href="'+esc(n.url)+'" target="_blank" rel="noopener">Open it</a>':''].filter(Boolean).join(' · ')+'</p>';
  if(n.understood) h+='<p><span class="ln-tag '+n.understood+'">'+LN_SAYS[n.understood]+'</span></p>';
  if(n.takeaway) h+='<h4>What you took from it</h4><p style="white-space:pre-line">'+esc(n.takeaway)+'</p>';
  if(n.unclear) h+='<h4>What didn’t make sense</h4><p style="white-space:pre-line">'+esc(n.unclear)+'</p>';
  if(busy) h+='<p role="status"><span class="thinking">Ekalavya is reading it'+(n.takeaway?' and comparing your note with it':'')+'<i>.</i><i>.</i><i>.</i></span> This can take a minute or two. You can close this; it carries on.</p>';
  if(n.state==='waiting') h+='<p class="pv-warn" role="status">'+esc(n.reason)+' Your note is saved, and Ekalavya tries again every day.</p>';
  if(n.state==='unread') h+='<p class="pv-warn" role="status">'+esc(n.reason)+' Talk it through instead, and Ekalavya can ask you about it in the chat.</p>';
  if(f) h+=lnList('What you got right',f.right.map(esc))+lnList('What it says differently',f.misread.map(m=>'You wrote: '+esc(m.said)+'<br>It says: '+esc(m.actually)))+lnList('Also worth taking from it',f.missed.map(esc));
  if(n.gap && n.status!=='proved') h+='<h4>To work on</h4><p>'+esc(n.gap.name)+(n.gap.review?'. It is in your reviews.':'. Ekalavya will bring it up in your next session.')+'</p>';
  if(!busy && n.status!=='proved' && (n.understood==='lost'||n.understood==='partly')) h+= n.helps.length
    ? lnList(n.understood==='lost'?'Easier ways in, now at the top of your Path':'These may help, and moved up your Path',n.helps.map(x=>/^https?:/.test(x.url||'')?'<a href="'+esc(x.url)+'" target="_blank" rel="noopener">'+esc(x.title)+'</a>':esc(x.title)))
    : '<p>Nothing you follow explains this more simply. <a href="#" data-do="find">Ask Ekalavya to find something</a></p>';
  if(n.holds_series) h+='<p>The next part of '+esc(n.series)+' waits until this is clearer. <a href="#" data-do="carryon">Carry on with it anyway</a></p>';
  if(n.questions.length) h+='<h4>Test</h4>'+n.questions.map(lnQuestion).join('');
  else if(n.state==='ready') h+='<p>There was nothing in it to test you on.</p>';
  if(r && !left) h+='<p role="status"><b>'+(r.passed?'Passed: '+r.right+' of '+r.total+'.':r.right+' of '+r.total+'. Not passed yet.')+'</b> '+(r.passed?(n.pillars.length?'This counts towards '+esc(n.pillars[0])+' on your Forest Map.':'This one has no topic on your Forest Map, so your level stays the same.'):'What you missed comes back in your reviews.')+'</p>';
  lnShow(n.title,h,
    (!busy && !left && n.state!=='unread' ? lnBtn('test',r||n.questions.length?'New test':'Test me','primary') : '')+
    lnBtn('talk','Talk it through')+lnBtn('edit','Edit')+lnBtn('delete','Delete'));
  Object.keys(_ln.drafts).forEach(i=>{ const t=document.querySelector('#lndlg [data-open="'+i+'"]'); if(t) t.value=_ln.drafts[i]; });
  if(busy) _ln.poll=setTimeout(()=>lnSend('/api/learned/'+n.id,null,'GET').then(x=>{ if(_ln.note && _ln.note.id===n.id && _ln.note.state==='pending') lnNote(x); }).catch(()=>{ if(_ln.note===n) lnNote(n); }),3000);
}
function lnAnswer(i,value){
  const n=_ln.note, box=document.querySelector('#lndlg [data-q="'+i+'"]'); box.querySelectorAll('button,textarea').forEach(b=>b.disabled=true); lnErr('');
  const mark=box.querySelector('[data-mark]'); if(mark) mark.textContent='Checking…';
  lnSend('/api/learned/'+n.id+'/answer',{question:i,answer:value,confidence:_ln.sure[i]||2}).then(d=>{
    delete _ln.drafts[i]; if(!_ln.note||_ln.note.id!==n.id) return;
    document.querySelectorAll('#lndlg [data-open]').forEach(t=>{ if(+t.dataset.open!==i) _ln.drafts[t.dataset.open]=t.value; });
    lnNote(d.note); if(typeof refreshHud==='function') refreshHud();
  }).catch(e=>{ if(mark) mark.textContent='Check my answer'; box.querySelectorAll('button,textarea').forEach(b=>b.disabled=false); lnErr(e.message); });
}
function lnChat(text){
  document.querySelectorAll('#lndlg textarea').forEach(t=>t.value=t.defaultValue); lnClose();
  showView('practice'); pickMode('chat');
  setTimeout(()=>{ document.getElementById('chatin').value=text; sendChat(); },300);
}
function lnClick(e){
  const b=e.target.closest('button,a[data-do]'); if(!b) return; const n=_ln.note, act=b.dataset.do;
  if(b.dataset.lv!==undefined){ const on=b.getAttribute('aria-pressed')==='true'; b.parentNode.querySelectorAll('button').forEach(x=>x.setAttribute('aria-pressed',x===b&&!on)); return; }
  if(b.dataset.sure){ _ln.sure[b.closest('[data-q]').dataset.q]=+b.dataset.sure; b.parentNode.querySelectorAll('button').forEach(x=>x.setAttribute('aria-pressed',x===b)); return; }
  if(b.dataset.pick!==undefined) return lnAnswer(+b.closest('[data-q]').dataset.q,+b.dataset.pick);
  if(b.dataset.mark!==undefined) return lnAnswer(+b.dataset.mark,b.closest('.ln-q').querySelector('textarea').value);
  if(!act) return; e.preventDefault();
  if(act.startsWith('pj')) return pjClick(act,b);
  if(act==='close') return lnClose();
  if(act==='save'||act==='savetest') return lnSave(act==='savetest');
  const again=x=>lnSend('/api/learned',Object.assign({item_id:n.item_id,understood:n.understood,takeaway:n.takeaway,unclear:n.unclear},x)).then(m=>{ _ln.sure={}; _ln.drafts={}; _ln.saved=true; lnNote(m); }).catch(x2=>lnErr(x2.message));
  if(act==='test') again({test:true});
  else if(act==='carryon') again({understood:'partly'});
  else if(act==='edit') lnForm({id:n.item_id,title:n.title,kind:n.kind},n);
  else if(act==='talk') lnChat('I '+lnDone(n.kind)+' “'+n.title+'”.'+(n.takeaway?' What I took from it: '+n.takeaway:'')+(n.unclear?' What I did not get: '+n.unclear:'')+' Let’s talk it through.');
  else if(act==='find') lnChat('“'+n.title+'” '+(n.understood==='lost'?'lost me':'was only partly clear')+(n.gap?', mostly on '+n.gap.name:'')+'. Please find something that explains it more simply and add it to my Path.');
  else if(act==='delete' && confirm('Delete your note on “'+n.title+'”? Answers you already gave stay in your history.'))
    lnSend('/api/learned/'+n.id,null,'DELETE').then(()=>{ _ln.saved=true; lnClose(); }).catch(x=>lnErr(x.message));
}
document.addEventListener('click',e=>{ const b=e.target.closest && e.target.closest('[data-ln]'); if(b) lnOpen({id:+b.dataset.ln,title:b.dataset.title,kind:b.dataset.kind}); });
function lnLoad(){
  const body=document.getElementById('fdbody');
  if(!document.getElementById('lnadd')) body.innerHTML='<div class="pathv"><section><h3>Add something you watched or read</h3><form class="pv-add" id="lnadd"><input name="what" aria-label="Its link, or its name" placeholder="Paste its link, or write the name of a book or talk" autocomplete="off" required><button class="fd-btn" type="submit">Add</button></form></section>'+
    '<section><h3>Your list so far</h3><div id="lnlist"><p class="pv-sub">Loading…</p></div></section></div>';
  document.getElementById('lnadd').onsubmit=e=>{ e.preventDefault(); const f=e.target, w=f.what.value.trim(); if(!w) return; f.reset(); lnForm({what:w,title:w,kind:/youtu\.?be/.test(w)?'video':'article'}); };
  lnSend('/api/learned',null,'GET').then(d=>{ const list=document.getElementById('lnlist'); if(!list) return;
    list.innerHTML=d.notes.length ? d.notes.map(n=>'<button class="ln-row" data-ln="'+n.item_id+'" data-kind="'+n.kind+'" data-title="'+esc(n.title)+'"><b>'+esc(n.title)+'</b><span>'+
        (n.understood?'<i class="ln-tag '+n.understood+'">'+LN_SAYS[n.understood]+'</i>':'')+
        esc([n.result?(n.result.passed?'Test passed, ':'Test not passed yet, ')+n.result.right+' of '+n.result.total:'', {pending:'Being checked',waiting:'Waiting to be read',unread:'Could not be read'}[n.state], n.author, n.updated_at.slice(0,10)].filter(Boolean).join(' · '))+'</span>'+
        (n.unclear?'<span>Unclear: '+esc(n.unclear.length>160?n.unclear.slice(0,160)+'…':n.unclear)+'</span>':n.takeaway?'<span>'+esc(n.takeaway.length>160?n.takeaway.slice(0,160)+'…':n.takeaway)+'</span>':'')+'</button>').join('')
      : '<p class="pv-sub">Nothing here yet. Press “I’ve watched this” or “I’ve read this” on a card in your Feed or an item in Your Path, or add something above.</p>'; })
   .catch(e=>{ const list=document.getElementById('lnlist'); if(list) list.innerHTML='<p class="pv-err">'+esc(e.message)+'</p>'; });
}
/* ===== Open source =====
   Issues in other people's projects that suit this learner: take one up with Ekalavya, add the pull
   request, and show what was merged. Shares the Feed's container and the note dialog's frame. */
let _os={poll:0, open:new Set(), data:null};
const OS_GPU={no:'No GPU needed',helps:'A GPU helps',yes:'Needs a GPU'}, OS_SIZE={small:'Small',medium:'Medium',large:'Large'};
function osHere(){ return _fd.tab==='oss' && document.body.dataset.view==='feed'; }
function osLink(url,text){ return '<a href="'+esc(url)+'" target="_blank" rel="noopener">'+text+'</a>'; }
function osBtn(act,id,label,cls){ return '<button class="fd-btn '+(cls||'')+'" data-os="'+act+'" data-id="'+id+'">'+label+'</button>'; }
function osCount(n,one,many){ return n+' '+(n===1?one:many); }
function osIssue(w,steps){
  const b=w.brief||{}, going=w.state==='working', at=steps.findIndex(s=>s.key===w.step);
  return '<article class="os-item"><p class="pv-why">'+esc([w.repo,w.pillar,OS_SIZE[b.size],OS_GPU[b.gpu]].filter(Boolean).join(' · '))+'</p>'+
    '<h4>'+osLink(w.url,esc(w.title))+'</h4>'+(b.what?'<p>'+esc(b.what)+'</p>':'')+
    (!going&&b.why?'<p>'+esc(b.why)+'</p>':'')+(!going&&(b.learn||[]).length?'<p class="pv-why">You would learn: '+esc(b.learn.join(', '))+'.</p>':'')+
    (w.notice?'<p class="pv-warn">'+esc(w.notice)+'</p>':'')+(b.ask_first?'<p class="pv-warn">Ask on the issue first: '+esc(b.ask_first)+'</p>':'')+
    (going?'<ol class="os-steps">'+steps.map((s,i)=>'<li class="'+(w.steps[s.key]?'done':i===at?'now':'')+'">'+esc(s.name)+(w.steps[s.key]?' ✓':'')+'</li>').join('')+'</ol>':'')+
    '<div class="os-acts">'+(going
      ? osBtn('talk',w.id,at<0?'Talk to Ekalavya':'Continue with Ekalavya','primary')+osBtn('pr',w.id,'I opened a pull request')+osBtn('skip',w.id,'Stop')
      : osBtn('start',w.id,'Start with Ekalavya','primary')+osBtn('skip',w.id,'Not for me'))+'</div></article>';
}
function osSent(w){
  const closed=w.state==='closed';
  return '<article class="os-item"><p class="pv-why">'+esc(w.repo)+' · pull request #'+w.pr+'</p><h4>'+osLink(w.pr_url,esc(w.pr_title||w.title))+'</h4>'+
    '<p>'+(closed?'It was closed without being merged. Talk it through to see what to take from it.':'Waiting for the project to review it. Ekalavya looks every day.')+'</p>'+
    '<div class="os-acts">'+osBtn('check',w.id,'Check now')+osBtn('review',w.id,'Talk to Ekalavya')+'</div></article>';
}
function osMerged(w){
  return '<article class="os-item"><p class="pv-why">'+esc(w.repo)+' · merged '+esc(w.merged_at)+(w.counted?' · counts towards '+esc(w.pillar):'')+'</p><h4>'+osLink(w.pr_url,esc(w.pr_title))+'</h4>'+
    (w.summary?'<p style="white-space:pre-line">'+esc(w.summary)+'</p>':'<p class="pv-why">Say in a line or two what was broken and what you changed.</p>')+
    '<div class="os-acts">'+osBtn('edit',w.id,w.summary?'Edit what it says':'Write what you did')+
    '<button class="fd-btn'+(w.shown?' on':'')+'" data-os="show" data-id="'+w.id+'" aria-pressed="'+w.shown+'">'+(w.shown?'On your page':'Not on your page')+'</button></div></article>';
}
function osProjects(d){
  const areas={}; d.repos.forEach(r=>(areas[r.area]=areas[r.area]||[]).push(r));
  return Object.keys(areas).map(a=>{ const g=areas[a], on=g.filter(r=>r.active).length;
    return '<details class="pv-group" data-area="'+esc(a)+'"'+(_os.open.has(a)?' open':'')+'><summary>'+esc(a)+' <span class="pv-side">'+on+' of '+g.length+' on</span></summary>'+
      g.map(r=>'<div class="pv-row os-repo"><div class="pv-main"><div class="pv-name">'+osLink('https://github.com/'+r.repo,esc(r.repo))+'</div>'+
        '<div class="pv-why">'+esc(r.why||r.about)+'</div><div class="pv-why">'+esc([r.pillars.join(', '), r.lang, {some:'some work needs a GPU',most:'most work needs a GPU'}[r.gpu],
          r.outside?osCount(r.outside,'newcomer','newcomers')+' merged lately, usually within '+osCount(Math.max(1,r.days),'day','days'):''].filter(Boolean).join(' · '))+'</div></div>'+
        '<button class="pv-topic" data-os="repo" data-repo="'+esc(r.repo)+'" aria-pressed="'+r.active+'" aria-label="Look for issues in '+esc(r.repo)+'">'+(r.active?'On':'Off')+'</button></div>').join('')+'</details>'; }).join('');
}
function osPage(d){
  const s=d.settings, url=location.origin+'/made/'+s.slug;
  return '<section><h3>Your page</h3><p class="pv-sub">'+(s.page
      ? 'Anyone with the link can see it: '+osLink(url,esc(url.replace(/^https?:\/\//,'')))
      : 'A public page with your merged work, to send to people or put on your CV. It is off until you turn it on.')+'</p>'+
    '<form class="pv-add" id="osme"><input name="github" value="'+esc(s.github)+'" placeholder="Your GitHub user name" aria-label="Your GitHub user name" autocapitalize="off" autocomplete="off" spellcheck="false" required>'+
      '<input name="name" value="'+esc(s.name)+'" placeholder="Name to show on the page" aria-label="Name to show on the page" autocomplete="name"><button class="fd-btn" type="submit">Save</button></form>'+
    '<div class="pv-err" id="osmeerr" role="alert"></div>'+
    '<div class="os-acts"><a class="fd-btn" href="/open-source/preview" target="_blank" rel="noopener">See it first</a>'+(s.page?osBtn('copy',0,'Copy link'):'')+osBtn('page',0,s.page?'Turn it off':'Turn it on')+'</div></section>';
}
function osRender(d){
  _os.data=d;
  const body=document.getElementById('fdbody'), before=body.querySelector('.pathv'), at=before?before.scrollTop:0, by=(...st)=>d.work.filter(w=>st.includes(w.state));
  const going=by('working'), sent=by('sent','closed'), ideas=by('suggested'), merged=by('merged'), busy=d.busy;
  const wait=busy?'<p role="status"><span class="thinking">'+(busy==='projects'?'Matching projects to your topics, then looking for issues':busy==='project'?'Matching the project you turned on to your topics':'Looking through the projects and reading the issues')+'<i>.</i><i>.</i><i>.</i></span> This usually takes a few minutes. You can leave this page; it carries on.</p>':'';
  const err='<div class="pv-err" id="oserr" role="alert">'+esc(d.error)+'</div>';
  const own='<form class="pv-add" id="osown"><input name="issue" placeholder="Or paste an issue’s link" aria-label="The link of an issue you found yourself" autocomplete="off" required><button class="fd-btn" type="submit">Start</button></form>';
  let h='<div class="pathv">';
  if(!d.repos.length && !d.work.length){
    h+='<section><h3>Fix something real</h3><p>Ekalavya matches well-known open-source projects to your topics, goals and own projects, and looks each week for a few issues nobody else has taken. You write the fix; Ekalavya guides you from reading the code to a pull request you send yourself. Nothing is ever posted for you.</p>'+
      (busy?wait:'<div class="os-acts">'+osBtn('setup',0,'Find my projects','primary')+'</div>')+err+own+'</section>'+osPage(d);
  } else {
    if(going.length) h+='<section><h3>You are working on</h3>'+going.map(w=>osIssue(w,d.steps)).join('')+'</section>';
    if(sent.length) h+='<section><h3>Sent</h3>'+sent.map(osSent).join('')+'</section>';
    h+='<section><h3>Issues for you</h3><p class="pv-sub">Ekalavya looks each week in the projects you have on. Popular ones go fast, so some weeks bring only one or two. Nobody had taken these when Ekalavya last looked.</p>'+wait+
      (ideas.map(w=>osIssue(w,d.steps)).join('')||(busy?'':'<p>Nothing waiting. '+(d.settings.found?'Last looked on '+esc(d.settings.found)+'.':'')+'</p>'))+
      err+(busy?'':'<div class="os-acts">'+osBtn(d.repos.length?'find':'setup',0,d.repos.length?'Look for more now':'Find my projects')+'</div>')+own+'</section>';
    h+='<section><h3>Merged</h3>'+(merged.map(osMerged).join('')||'<p class="pv-sub">When a project accepts your work it appears here, counts on your Forest Map and can go on your page.</p>')+
      '<div class="os-acts">'+osBtn('pr',0,'Add a pull request')+'</div></section>'+osPage(d);
    if(d.repos.length) h+='<section><h3>Projects</h3><p class="pv-sub">'+osCount(d.repos.filter(r=>r.active).length,'project','projects')+' on. Turn any on or off.'+
      (d.uncovered.length?' No project is on for: '+esc(d.uncovered.join(', '))+'.':'')+'</p>'+osProjects(d)+
      '<form class="pv-add" id="osadd"><input name="repo" placeholder="Add a project: its GitHub link" aria-label="Add a project by its GitHub link" autocapitalize="off" autocomplete="off" spellcheck="false" required><button class="fd-btn" type="submit">Add</button></form><div class="pv-err" id="osadderr" role="alert"></div>'+
      (busy?'':'<div class="os-acts">'+osBtn('match',0,'Match again to my topics')+'</div>')+'</section>';
  }
  body.innerHTML=h+'</div>'; body.firstChild.scrollTop=at;
  body.querySelectorAll('.pv-group').forEach(g=>g.ontoggle=()=>{ _os.open[g.open?'add':'delete'](g.dataset.area); });
  const form=(id,errId,send)=>{ const f=document.getElementById(id); if(f) f.onsubmit=e=>{ e.preventDefault(); const b=f.querySelector('button'), was=b.textContent;
    b.disabled=true; b.textContent='One moment…'; document.getElementById(errId).textContent='';
    send(f).catch(x=>{ b.disabled=false; b.textContent=was; document.getElementById(errId).textContent=x.message; }); }; };
  form('osown','oserr',f=>osStart(f.issue.value));
  form('osadd','osadderr',f=>lnSend('/api/open-source/repo',{add:f.repo.value}).then(x=>{ const r=x.repos.find(r=>r.repo===x.added); if(r) _os.open.add(r.area); osRender(x); }));
  form('osme','osmeerr',f=>lnSend('/api/open-source/me',{github:f.github.value,name:f.name.value}).then(osRender));
  clearTimeout(_os.poll);
  if(busy) _os.poll=setTimeout(()=>{ if(osHere()) osLoad(); },4000);
}
function osTyping(){ return [...document.querySelectorAll('#fdbody form input')].some(i=>i.value!==i.defaultValue); }
function osLoad(){
  if(!document.querySelector('#fdbody .pathv')) document.getElementById('fdbody').innerHTML='<div class="fd-empty">Opening…</div>';
  lnSend('/api/open-source',null,'GET').then(d=>{ if(!osHere()) return;
      if(osTyping()){ clearTimeout(_os.poll); _os.poll=setTimeout(()=>{ if(osHere()) osLoad(); },4000); return; }   // never under someone typing
      osRender(d); })
    .catch(e=>{ if(osHere()) document.getElementById('fdbody').innerHTML='<div class="fd-empty">'+esc(e.message)+'</div>'; });
}
function osStart(issue){ return lnSend('/api/open-source/start',{issue}).then(w=>lnChat('Let’s work on this issue together: '+w.url+' ('+w.title+')')); }
function osPr(id){
  lnShow('Your pull request','<p>You open it on GitHub yourself. Ekalavya checks that it is yours and counts it once the project merges it.</p>'+
    (_os.data.settings.github?'':'<label for="osgh">Your GitHub user name</label><input id="osgh" autocapitalize="off" autocomplete="off" spellcheck="false">')+
    '<label for="osprurl">Its link</label><input id="osprurl" type="url" placeholder="https://github.com/owner/project/pull/123" autocomplete="off">'+
    '<label id="oswho">Who wrote the fix?</label><div class="ln-lv" role="group" aria-labelledby="oswho"><button data-lv="1" aria-pressed="false">I wrote it</button><button data-lv="0" aria-pressed="false">AI helped write it</button></div>'+
    '<p style="margin-top:12px">Both can go on your page. Only work you wrote yourself raises a level on your Forest Map.</p>',
    '<button class="fd-btn primary" data-os="sendpr" data-id="'+id+'">Save</button>');
}
function osEdit(w){
  lnShow(w.pr_title,'<label for="ossum">What was broken, what you changed, what you learned</label><textarea id="ossum" placeholder="Two or three sentences in your own words. This shows on your page.">'+esc(w.summary)+'</textarea>',
    '<button class="fd-btn primary" data-os="savesum" data-id="'+w.id+'">Save</button>');
}
function osAct(b){
  const act=b.dataset.os, id=+b.dataset.id||0, w=((_os.data||{}).work||[]).find(x=>x.id===id), inDlg=!!b.closest('#lndlg');
  const send=(url,data)=>{ b.disabled=true; return lnSend('/api/open-source/'+url,data||{}).then(d=>{ if(inDlg){ lnDialog().close(); } osRender(d); })
    .catch(e=>{ b.disabled=false; if(inDlg) lnErr(e.message); else { const at=document.getElementById('oserr'); if(at){ at.textContent=e.message; at.scrollIntoView({block:'center'}); } } }); };
  if(act==='setup'||act==='match'||act==='find') return send('look',{job:act});
  if(act==='start'){ b.disabled=true; b.textContent='One moment…'; return osStart(w.url).catch(e=>{ b.disabled=false; b.textContent='Start with Ekalavya'; document.getElementById('oserr').textContent=e.message; }); }
  if(act==='talk') return lnChat('Let’s carry on with this issue: '+w.url+' ('+w.title+')');
  if(act==='review') return lnChat('Let’s talk about my pull request '+w.pr_url+' ('+(w.pr_title||w.title)+').'+(w.state==='closed'?' It was closed without being merged. What should I take from it?':' I would like help with the review.'));
  if(act==='skip'){ if(w.state==='working' && !confirm('Stop working on this one? Your notes on its steps go with it.')) return; return send(id+'/skip'); }
  if(act==='check') return send(id+'/check');
  if(act==='show') return send(id+'/edit',{shown:!w.shown});
  if(act==='repo') return send('repo',{repo:b.dataset.repo,active:b.getAttribute('aria-pressed')!=='true'});
  if(act==='page') return send('me',{page:!_os.data.settings.page});
  if(act==='copy') return navigator.clipboard.writeText(location.origin+'/made/'+_os.data.settings.slug).then(()=>{ b.textContent='Copied'; },()=>{ b.textContent='Copy did not work'; });
  if(act==='pr') return osPr(id);
  if(act==='edit') return osEdit(w);
  if(act==='savesum') return send(id+'/edit',{summary:document.getElementById('ossum').value});
  if(act==='sendpr'){ const who=document.querySelector('#lndlg [data-lv][aria-pressed=true]'), gh=document.getElementById('osgh');
    if(!who) return lnErr('Say who wrote the fix.');
    return send('pr',{url:document.getElementById('osprurl').value,unaided:who.dataset.lv==='1',id,github:gh?gh.value:''}); }
}
document.addEventListener('click',e=>{ const b=e.target.closest && e.target.closest('button[data-os]'); if(b) osAct(b); });
function loadPriorities(){
  const root=document.getElementById('priorities');
  fetch('/api/priorities').then(r=>{ if(!r.ok) throw 0; return r.json(); }).then(d=>{ _prPillars=d.pillars||[]; _prGoals=d.goals||[]; root.innerHTML=renderPriorities(); })
    .catch(()=>{ root.innerHTML="<div class='pr-wrap'><div class='lb-empty'>Could not load your priorities.</div></div>"; });
}
function _prCard(p,i,col){
  const n=esc(p.name), btn=(act,arg,label,name,off)=>"<button data-pr='"+act+"' data-name='"+n+"' data-arg='"+arg+"' aria-label='"+name+"' title='"+name+"'"+(off?" disabled":"")+">"+label+"</button>";
  const menu="<button class='pr-to' data-pr='menu' data-name='"+n+"' aria-haspopup='menu' aria-expanded='false' aria-label='Move "+n+" to'>Move to <span aria-hidden='true'>▾</span></button>";
  const order=p.horizon?btn('move','-1','↑','Move '+n+' up',i===0)+btn('move','1','↓','Move '+n+' down',i===col.length-1):'';
  const warn=(p.warnings||[]).map(w=>"<div class='pr-warn'>"+esc(w)+" — ask the tutor for a short primer first, or go ahead.</div>").join('');
  return "<div class='pr-item'><div class='pr-name'>"+n+"</div><div class='pr-sub'>"+esc(p.subject)+(p.practised?' · practised':'')+"</div>"+
    (p.note?"<div class='pr-note'>"+esc(p.note)+"</div>":'')+warn+"<div class='pr-acts'>"+menu+order+"</div></div>";
}
// The "Move to" menu: one at a time, built inside the card that opened it.
function prMenuClose(){
  const m=document.querySelector('#priorities .pr-menu'); if(!m) return null;
  const b=m.parentNode.querySelector('.pr-to'); b.setAttribute('aria-expanded','false'); m.remove(); return b;
}
function prMenuOpen(b){
  const p=_prPillars.find(x=>x.name===b.dataset.name), m=document.createElement('div');
  m.className='pr-menu'; m.setAttribute('role','menu'); m.setAttribute('aria-label','Move '+p.name+' to');
  m.innerHTML=Object.entries({...PR_LABEL,none:'Not prioritised'}).map(([h,l])=>"<button role='menuitemradio' tabindex='-1' aria-checked='"+(h===(p.horizon||'none'))+
    "' data-pr='set' data-name='"+esc(p.name)+"' data-arg='"+h+"'>"+l+"</button>").join('');
  b.parentNode.appendChild(m); b.setAttribute('aria-expanded','true');
  m.classList.toggle('up',m.getBoundingClientRect().bottom>document.getElementById('priorities').getBoundingClientRect().bottom);
  m.firstChild.focus({preventScroll:true});
}
document.addEventListener('click',function(e){
  const b=e.target.closest && e.target.closest('#priorities button[data-pr]'), was=prMenuClose(); if(!b) return;
  if(b.dataset.pr==='menu'){ if(b!==was) prMenuOpen(b); return; }
  const done=()=>prFocus(b.dataset.name,b.dataset.pr==='move'?b.dataset.arg:'',e.detail>0);
  if(b.getAttribute('aria-checked')==='true') return done();   // it is there already
  (b.dataset.pr==='set'?prSet(b.dataset.name,b.dataset.arg):prMove(b.dataset.name,+b.dataset.arg)).then(done);
});
document.addEventListener('keydown',function(e){
  const m=document.querySelector('#priorities .pr-menu'); if(!m) return;
  const items=[...m.children], i=items.indexOf(document.activeElement);
  const to={ArrowDown:i+1,ArrowUp:i-1,Home:0,End:items.length-1}[e.key];
  if(e.key==='Escape'){ e.preventDefault(); prMenuClose().focus(); }
  else if(e.key==='Tab') prMenuClose().focus();   // Tab then goes on from the card
  else if(to!==undefined){ e.preventDefault(); items[(to+items.length)%items.length].focus(); }
});
// The page is drawn again after a move: keep the keyboard on the same card.
function prFocus(name,arg,still){
  const mine=[...document.querySelectorAll('#priorities .pr-acts button')].filter(b=>b.dataset.name===name && !b.disabled);
  let b=mine.find(b=>arg && b.dataset.arg===arg) || mine[0]; if(!b) return;
  const shut=b.closest('details:not([open])'); if(shut) b=shut.querySelector('summary');
  b.focus({preventScroll:still});
}
function renderPriorities(){
  const cols=['now','next','later','paused'].map(h=>{
    const items=_prPillars.filter(p=>p.horizon===h).sort((a,b)=>a.rank-b.rank);
    return "<div class='pr-col'><h3>"+PR_LABEL[h]+"<small>"+PR_HINT[h]+"</small></h3>"+
      (items.map(_prCard).join('')||"<div class='pr-empty'>Nothing here yet.</div>")+"</div>";
  }).join('');
  // practised tracks first, then the rest alphabetically
  const unset=_prPillars.filter(p=>!p.horizon).sort((a,b)=>(b.practised-a.practised)||a.name.localeCompare(b.name));
  const open=!_prPillars.some(p=>p.horizon) || !!document.querySelector('.pr-unset[open]');
  return "<div class='pr-wrap'><div class='lb-head'><div><div class='lb-title'>Priorities</div>"+
    "<div class='lb-sub'>What you are working on now, next and later. Several tracks can run in parallel. "+
    "They follow from your vision and goals below.</div><div class='pr-msg' role='status'></div></div>"+
    "<button class='pr-suggest' onclick='prSuggest()'>✦ Suggest from my vision and goals</button></div>"+
    (_prGoals.length?"<div class='pr-goals'>"+_prGoals.map(g=>"<div class='pr-goal "+(g.horizon==='vision'?'vision':'')+"'><span class='pr-h'>"+esc(g.horizon)+
      "</span><span class='pr-gt'>"+esc(g.text)+"</span>"+(g.deadline?"<span class='pr-gd'>"+esc(g.deadline)+"</span>":"")+"</div>").join('')+"</div>":'')+
    "<div class='pr-cols'>"+cols+"</div>"+
    (unset.length?"<details class='pr-unset'"+(open?' open':'')+"><summary>Not prioritised ("+unset.length+")</summary>"+
      "<div class='pr-cols'>"+unset.map(_prCard).join('')+"</div></details>":'')+"</div>";
}
function lbTip(el){ const b=el.querySelector('.lb-tip-body'), r=el.getBoundingClientRect();
  const w=Math.min(260, window.innerWidth-16);
  b.style.left=Math.max(8, Math.min(r.right-w, window.innerWidth-w-8))+'px'; b.style.top=(r.bottom+8)+'px'; }
function _prSave(items){
  return fetch('/api/priorities',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({items})})
    .then(r=>r.json()).then(d=>{ if(!d.pillars) throw 0; _prPillars=d.pillars; document.getElementById('priorities').innerHTML=renderPriorities(); })
    .catch(()=>{ document.querySelector('#priorities .pr-msg').textContent='That move was not saved. Check your connection and try again.'; });
}
function prSet(name,h){
  return _prSave([{pillar:name,horizon:h}]);   // it goes to the end of that list
}
function prMove(name,delta){
  const p=_prPillars.find(x=>x.name===name); if(!p||!p.horizon) return;
  const col=_prPillars.filter(x=>x.horizon===p.horizon).sort((a,b)=>a.rank-b.rank);
  const i=col.indexOf(p), j=i+delta; if(j<0||j>=col.length) return;
  [col[i],col[j]]=[col[j],col[i]];
  return _prSave(col.map((x,k)=>({pillar:x.name,horizon:x.horizon,rank:k,note:x.note})));
}
function loadLeaderboard(){
  const root=document.getElementById('leaderboard');
  fetch('/api/leaderboard?sort='+encodeURIComponent(_lbSort)+'&dir='+encodeURIComponent(_lbDir))
    .then(r=>r.json()).then(d=>{ _lbMe=d.me||_lbMe; root.innerHTML=renderLeaderboard(d); })
    .catch(()=>{ root.innerHTML="<div class='lb-wrap'><div class='lb-empty'>Could not load the leaderboard.</div></div>"; });
}
function lbCell(v,key){
  if(key==='mastery') return (v==null?'—':v+'%');
  if(key==='unassisted') return (v==null?'—':v);
  return (v==null?'—':v);
}
function renderLeaderboard(d){
  const me=d.me||{}, rows=d.rows||[], total=d.total||0;
  let banner;
  if(me.opted_in && me.rank){
    banner="<div class='lb-banner'><span class='lb-rank-n'>#"+me.rank+"</span>"+
      "<span>You are ranked <b>#"+me.rank+"</b> of <b>"+total+"</b> — "+esc(me.handle||'')+".</span></div>";
  } else {
    banner="<div class='lb-banner cta' onclick=\"railGo('settings');setTimeout(()=>{const x=document.getElementById('sr-lb'); if(x) x.scrollIntoView({block:'center'});},700)\">"+
      "<span>You're not on the board yet — opt in from Settings to compete.</span>"+
      "<span class='lb-cta-link'>Open Settings →</span></div>";
  }
  const head=LB_COLS.map(c=>{
    const [key,label,cls]=c;
    const active=(_lbSort===key);
    const arrow=active?("<span class='arrow'>"+(_lbDir==='desc'?'▼':'▲')+"</span>"):'';
    const thcls=(cls?cls.replace('lb-handle ',''):'')+(key==='handle'?' tl':'');
    if(key==='score'){
      return "<th class='"+thcls+"' onclick=\"lbSortBy('score')\"><span class='lb-tip' tabindex='0' onmouseenter='lbTip(this)' onfocus='lbTip(this)'>"+
        label+" <span class='lb-tip-mark'>i</span>"+
        "<span class='lb-tip-body'><b>Eklavya Score</b> — a transparent composite: "+LB_WEIGHTING+
        ". Each part is scaled 0–1000, then weighted.</span></span> "+arrow+"</th>";
    }
    return "<th class='"+thcls+"' onclick=\"lbSortBy('"+key+"')\">"+label+" "+arrow+"</th>";
  }).join('');
  let body;
  if(!rows.length){
    body="<tr><td colspan='"+(LB_COLS.length+1)+"' class='lb-empty'>No adventurers on the board yet — be the first to opt in.</td></tr>";
  } else {
    body=rows.map((r,i)=>{
      const mine=(me.opted_in && me.handle && r.handle===me.handle);
      const cells=LB_COLS.map(c=>{
        const [key,,cls]=c;
        if(key==='handle') return "<td class='lb-handle tl'>"+esc(r.handle)+"</td>";
        const rk={mastery:'mastery_pct',unassisted:'unassisted'}[key]||key;
        return "<td class='"+(cls||'')+"'>"+lbCell(r[rk],key)+"</td>";
      }).join('');
      return "<tr class='"+(mine?'me':'')+"'><td class='lb-rank'>"+(i+1)+"</td>"+cells+"</tr>";
    }).join('');
  }
  const headRank="<th class='lb-rank tl' onclick=\"lbSortBy('score')\">#</th>";
  return "<div class='lb-wrap'>"+
    "<div class='lb-head'><span class='lb-title'>The Leaderboard</span>"+
    "<span class='lb-sub'>opted-in adventurers, ranked · Unassisted skill is the honest flex</span></div>"+
    banner+
    "<div class='lb-tablewrap'><table class='lb'><thead><tr>"+headRank+head+"</tr></thead><tbody>"+body+"</tbody></table></div>"+
    "</div>";
}
function lbSettingsSection(){
  const on=_lbMe.opted_in, h=_lbMe.handle||'';
  return "<div class='lb-set' id='sr-lb'><div class='lb-set-top'><div class='si'>"+
    "<div class='st'>Leaderboard</div><div class='sd'>Compete on the public board with a handle. "+
    (on?"You're currently <b>on the board</b> as “"+esc(h)+"”.":"You're <b>not on the board</b> yet.")+"</div></div></div>"+
    "<div class='lb-set-controls'>"+
    "<input id='lbhandle' maxlength='24' placeholder='pick a handle (3–24 chars)' value='"+esc(h)+"'>"+
    "<button class='lb-btn' id='lbjoinbtn' onclick='lbJoin()'>"+(on?'Update handle':'Join the board')+"</button>"+
    (on?"<button class='lb-btn leave' onclick='lbLeave()'>Leave</button>":"")+
    "</div>"+
    "<div class='lb-err' id='lberr'></div>"+
    "<div class='lb-note'>Only your handle and stats are shown — never your email or real name.</div>"+
    "</div>";
}
function wireLbSettings(){
  const inp=document.getElementById('lbhandle');
  if(inp) inp.addEventListener('keydown',e=>{ if(e.key==='Enter'){ e.preventDefault(); lbJoin(); }});
}
function lbErr(msg,ok){ const e=document.getElementById('lberr'); if(e){ e.textContent=msg||''; e.classList.toggle('lb-ok',!!ok); } }
function lbJoin(){
  const handle=(document.getElementById('lbhandle').value||'').trim();
  if(!/^[A-Za-z0-9_-]{3,24}$/.test(handle)){ lbErr('Handle must be 3–24 characters: letters, numbers, _ or -.'); return; }
  fetch('/api/leaderboard/opt-in',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({handle:handle})})
    .then(r=>r.json().then(j=>({ok:r.ok,j})))
    .then(({ok,j})=>{ if(!ok){ lbErr(j.error||'Could not join.'); return; } _lbMe=j.me||_lbMe; lbErr('You are on the board.',true); loadSettings(); })
    .catch(()=>lbErr('Could not join — please try again.'));
}
function lbLeave(){
  fetch('/api/leaderboard/opt-out',{method:'POST'}).then(r=>r.json())
    .then(j=>{ _lbMe=j.me||_lbMe; loadSettings(); })
    .catch(()=>lbErr('Could not leave — please try again.'));
}
/* ===== Artifacts Library — the Scriptorium (template F) ===== */
let _libFilter='', _libQuery='', _libGroup='pillar', _libSort='newest', _libDim='';  // group by 'pillar' or 'chat'
const KIND_GLYPH={markdown:'◆',code:'▶',viz:'◈',html:'□',scene:'◉'};
const KIND_LABEL={markdown:'lesson',code:'code',viz:'visual',html:'html',scene:'scene'};
function libCard(a, feat){
  const glyph=KIND_GLYPH[a.kind]||'◆', klabel=KIND_LABEL[a.kind]||a.kind;
  let preview=_artPreviewText(a.content||'');
  if(a.kind==='scene'){  // a scene's content is JSON: show what it is, not the raw spec
    try{ const sp=JSON.parse(a.content), st=sp.steps||[], cap=(st.find(x=>x.caption)||{}).caption||'';
      preview=(a.dimension||'2D')+' interactive scene · '+st.length+' steps'+(cap?' · '+cap:''); }catch(e){ preview='Interactive scene'; }
  }
  const when=rel(a.updated_at);
  return "<div class='artcard"+(feat?' feat':'')+"' role='button' tabindex='0' aria-label='"+esc(a.title)+"' onclick='openArtifact("+a.id+")'>"+
    "<button class='apin"+(a.pinned?' on':'')+"' title='"+(a.pinned?'Unpin':'Pin')+"' onclick='event.stopPropagation();togglePin("+a.id+","+(a.pinned?0:1)+")'>"+(a.pinned?'★':'☆')+"</button>"+
    "<div class='atype "+a.kind+"'>"+glyph+" "+klabel+(a.pinned?' · pinned':'')+"</div>"+
    "<h4>"+esc(a.title)+"</h4><p>"+esc(preview||'—')+"</p>"+
    "<div class='ameta'><span>"+klabel+(a.dimension?" · "+a.dimension:'')+"</span><span>updated "+esc(when)+"</span></div></div>";
}
// Card preview: readable text, never raw markup. HTML is parsed (title, styles and scripts
// dropped) so a page shows its words, not "<!doctype html …"; markdown loses its symbols.
function _artPreviewText(c){
  let t=c;
  if(/^\s*</.test(c)){
    try{ const d=new DOMParser().parseFromString(c,'text/html');
      d.querySelectorAll('style,script,title,head').forEach(n=>n.remove());
      t=(d.body&&d.body.textContent)||''; }catch(e){ t=c.replace(/<[^>]*>/g,' '); }
  } else { t=c.replace(/<[^>]*>/g,' ').replace(/[#*`>_]/g,''); }
  return t.replace(/\s+/g,' ').trim().slice(0,160);
}
// Import a file of their own (an HTML lesson, Markdown notes, an SVG, a code file) into the Library.
const _LIB_KIND={html:'html',htm:'html',svg:'viz',md:'markdown',markdown:'markdown',txt:'markdown'};
function libImport(){
  const inp=document.createElement('input'); inp.type='file';
  inp.accept='.html,.htm,.md,.markdown,.txt,.svg,.py,.js,.ts,.sql,.sh,.json,.yaml,.yml,.ipynb';
  inp.onchange=()=>{ const f=inp.files&&inp.files[0]; if(!f) return;
    if(f.size>2000000){ alert('That file is over 2 MB. Import something smaller.'); return; }
    const ext=(f.name.split('.').pop()||'').toLowerCase();
    f.text().then(content=>{
      let title=f.name.replace(/\.[^.]+$/,'').replace(/[-_]+/g,' ');
      const m=/<title[^>]*>([\s\S]*?)<\/title>/i.exec(content);
      if(m&&m[1].trim()){ const t=document.createElement('textarea'); t.innerHTML=m[1].trim(); title=t.value; }
      return fetch('/api/artifacts',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({title, kind:_LIB_KIND[ext]||'code', content})});
    }).then(r=>{ if(!r.ok) throw new Error(); return r.json(); }).then(a=>{ loadLibrary(); if(a&&a.id) openArtifact(a.id); })
      .catch(()=>alert('Could not import that file.'));
  };
  inp.click();
}
function loadLibrary(){
  const url='/api/artifacts?'+(_libFilter?'kind='+encodeURIComponent(_libFilter)+'&':'')+'sort='+_libSort+(_libFilter==='scene'&&_libDim?'&dimension='+_libDim:'')+(_libQuery?'&q='+encodeURIComponent(_libQuery):'');
  fetch(url).then(r=>{ if(!r.ok) throw 0; return r.json(); }).then(list=>{
    const filters=['','markdown','code','viz','html','scene'];
    const flabels={'':'All',markdown:'Lessons',code:'Code',viz:'Visuals',html:'HTML',scene:'Scenes'};
    const pills=filters.map(f=>"<span class='lib-pill"+(f===_libFilter?' on':'')+"' role='button' tabindex='0' aria-current='"+(f===_libFilter?'true':'false')+"' onclick=\"setLibFilter('"+f+"')\">"+flabels[f]+"</span>").join('');
    const dimPills=_libFilter!=='scene'?'':['','2D','3D'].map(d=>"<span class='lib-pill"+(d===_libDim?' on':'')+"' role='button' tabindex='0' aria-current='"+(d===_libDim?'true':'false')+"' onclick=\"setLibDim('"+d+"')\">"+(d||'Any')+"</span>").join('');
    const sortPills=[['newest','Newest'],['oldest','Oldest'],['title','A-Z']].map(x=>"<span class='lib-pill"+(x[0]===_libSort?' on':'')+"' role='button' tabindex='0' aria-current='"+(x[0]===_libSort?'true':'false')+"' onclick=\"setLibSort('"+x[0]+"')\">"+x[1]+"</span>").join('');
    let body;
    if(!list.length && (_libFilter||_libQuery)){ body="<div class='lib-grid'><div class='lib-empty'>Nothing in your Library matches. Try fewer words or another filter.</div></div>"; }
    else if(!list.length){ body="<div class='lib-grid'><div class='lib-empty'>Your Library is empty — Ekalavya hasn't saved anything here yet. Ask for a lesson and it'll appear here."+
      "<div class='empty-cta-wrap'><button class='empty-cta' onclick=\"showView('practice')\">Ask Ekalavya for your first lesson</button></div></div></div>"; }
    else {
      // group by PILLAR or by CHAT (toggle). Unfiled → 'General'/'Unfiled', sorted last.
      const byChat=_libGroup==='chat';
      const other=byChat?'Unfiled':'General';
      const groups={};
      list.forEach(a=>{ const k=(byChat?(a.chat||''):(a.pillar||'')).trim()||other; (groups[k]=groups[k]||[]).push(a); });
      const names=Object.keys(groups).sort((x,y)=> x===other?1 : (y===other?-1 : x.localeCompare(y)));
      body="<div class='lib-groups'>"+names.map(p=>
        "<div class='lib-pgroup'><div class='lib-phead'><span class='lp-name'>"+esc(p)+"</span><span class='lp-n'>"+groups[p].length+"</span></div>"+
        "<div class='lib-grid'>"+groups[p].map(a=>libCard(a,false)).join('')+"</div></div>").join('')+"</div>";
    }
    const groupToggle="<div class='lib-group-toggle'>"+
      "<span class='lib-pill"+(_libGroup==='pillar'?' on':'')+"' role='button' tabindex='0' aria-current='"+(_libGroup==='pillar'?'true':'false')+"' onclick=\"setLibGroup('pillar')\">By topic</span>"+
      "<span class='lib-pill"+(_libGroup==='chat'?' on':'')+"' role='button' tabindex='0' aria-current='"+(_libGroup==='chat'?'true':'false')+"' onclick=\"setLibGroup('chat')\">By chat</span></div>";
    const typing=(document.activeElement||{}).id==='libsearch';
    document.getElementById('library').innerHTML=
     "<div class='lib'><div class='lib-top'>"+
     "<div><div class='lt-title'>Library</div><div class='lt-sub'>Everything you and Ekalavya have written, grouped by "+(_libGroup==='chat'?'chat':'topic')+", kept for revision.</div></div>"+
     "<span class='lib-gap'></span>"+
     "<button type='button' class='lib-import' onclick=\"libImport()\" title='Add your own lesson, notes, page or code (HTML, Markdown, SVG or a code file)'>Import a file</button>"+
     "<div class='lib-search'><input id='libsearch' placeholder='Search artifacts — recursion, SQL…'>"+
     "<span class='ls-ic'><svg width='16' height='16' viewBox='0 0 24 24' fill='none'><circle cx='11' cy='11' r='7' stroke='#e7b64b' stroke-width='1.8'/><line x1='16' y1='16' x2='21' y2='21' stroke='#e7b64b' stroke-width='1.8'/></svg></span></div></div>"+
     "<div class='lib-docs' id='libdocs'></div>"+
     "<div class='lib-filters'>"+pills+(dimPills?"<span class='lib-sep'></span>"+dimPills:'')+"<span class='lib-gap'></span>"+sortPills+"<span class='lib-sep'></span>"+groupToggle+"</div>"+body+"</div>";
    loadDocs();
    const si=document.getElementById('libsearch');
    si.value=_libQuery;  // set via property (not an interpolated attribute) so quotes/apostrophes survive
    si.oninput=()=>{ _libQuery=si.value; clearTimeout(si._t); si._t=setTimeout(loadLibrary,220); };
    if(typing || !matchMedia('(pointer:coarse)').matches){ si.focus(); si.setSelectionRange(si.value.length, si.value.length); }   // on a phone focus opens the keyboard
  }).catch(()=>{ document.getElementById('library').innerHTML="<div class='lib'><div class='lib-empty'>Your Library could not load. Check your connection and open it again.</div></div>"; });
}
// Documents: the learner's PDFs. Notes are kept per page in workspace/notes/<pdf>.md.
let _pdf=null;
function loadDocs(){
  fetch('/api/pdfs').then(r=>r.json()).then(list=>{
    const el=document.getElementById('libdocs'); if(!el) return;
    const cards=list.map(d=>"<button class='ld-card' data-path=\""+esc(d.path)+"\" onclick='openPdf(this.dataset.path)'><span class='ld-ic'>PDF</span>"+
      "<span style='min-width:0'><div class='ld-name' title='"+esc(d.name)+"'>"+esc(d.name)+"</div><div class='ld-meta'>"+
      (d.notes?d.notes+(d.notes===1?' note':' notes'):'no notes yet')+" · "+Math.max(1,Math.round(d.size/1024))+" KB</div></span></button>").join('');
    el.innerHTML="<div class='lib-phead'><span class='lp-name'>Documents</span><span class='lp-n'>"+list.length+"</span></div>"+
      "<div class='ld-row'>"+cards+"<button class='ld-card ld-add' onclick=\"document.getElementById('pdfupload').click()\">+ Add a PDF</button></div>";
  }).catch(()=>{});
}
function uploadPdf(){
  const inp=document.getElementById('pdfupload'); const f=inp.files&&inp.files[0]; if(!f) return;
  const fd=new FormData(); fd.append('file', f);
  fetch('/api/upload',{method:'POST',body:fd}).then(r=>r.json()).then(d=>{
    inp.value=''; if(!d.ok){ alert(d.error||'Could not add that PDF.'); return; }
    loadDocs(); openPdf(d.path.replace(/^\/workspace\//,''));
  }).catch(()=>{ inp.value=''; alert('Could not add that PDF.'); });
}
function _pdfUrl(page){ return '/api/pdfs/file?path='+encodeURIComponent(_pdf)+(page?'#page='+page:''); }
function openPdf(path){
  _pdf=path;
  document.getElementById('prtitle').textContent=path.split('/').pop();
  document.getElementById('prframe').src=_pdfUrl(1);
  document.getElementById('propen').href=_pdfUrl(0);
  document.getElementById('prpage').value=1;
  document.getElementById('pdfreader').classList.add('on');
  pdfLoadNotes();
  setTimeout(()=>document.getElementById('prtext').focus(),50);
}
function closePdf(){ document.getElementById('pdfreader').classList.remove('on'); document.getElementById('prframe').src='about:blank'; _pdf=null; loadDocs(); }
function pdfGo(page){
  document.getElementById('prpage').value=page;
  const fr=document.getElementById('prframe'); fr.src='about:blank'; setTimeout(()=>{ fr.src=_pdfUrl(page); },30);
}
function pdfRenderNotes(list){
  const el=document.getElementById('prlist');
  if(!list.length){ el.innerHTML="<div class='pr-empty'>No notes yet. Pick the page you're on, write, and save.</div>"; return; }
  el.innerHTML=list.map((n,i)=>"<div class='pr-note'><div class='pn-top'><button class='pn-page' onclick='pdfGo("+n.page+")' aria-label='Go to page "+n.page+"'>p. "+n.page+"</button>"+
    "<span>"+esc(n.at)+"</span><button class='pn-del' onclick='pdfDelNote("+i+")' aria-label='Delete this note'>×</button></div>"+
    "<div class='pn-text'>"+esc(n.text)+"</div></div>").join('');
}
function pdfLoadNotes(){ fetch('/api/pdfs/notes?path='+encodeURIComponent(_pdf)).then(r=>r.json()).then(pdfRenderNotes).catch(()=>{}); }
function pdfSaveNote(){
  const t=document.getElementById('prtext'); const page=parseInt(document.getElementById('prpage').value,10)||1;
  if(!t.value.trim()){ t.focus(); return; }
  fetch('/api/pdfs/notes',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({path:_pdf,page:page,text:t.value})})
    .then(r=>r.json()).then(d=>{ if(d.error){ alert(d.error); return; } t.value=''; pdfRenderNotes(d); }).catch(()=>{});
}
function pdfDelNote(i){
  if(!confirm('Delete this note?')) return;
  fetch('/api/pdfs/notes?path='+encodeURIComponent(_pdf)+'&i='+i,{method:'DELETE'}).then(r=>r.json()).then(d=>{ if(!d.error) pdfRenderNotes(d); }).catch(()=>{});
}
document.addEventListener('keydown',e=>{ if(e.key==='Escape' && _pdf && document.getElementById('pdfreader').classList.contains('on')) closePdf(); });
document.addEventListener('keydown',e=>{ if((e.metaKey||e.ctrlKey) && e.key==='Enter' && document.activeElement && document.activeElement.id==='prtext') pdfSaveNote(); });
function setLibFilter(f){ _libFilter=f; if(f!=='scene') _libDim=''; loadLibrary(); }
function setLibDim(d){ _libDim=d; loadLibrary(); }
function setLibSort(s){ _libSort=s; loadLibrary(); }
function setLibGroup(g){ _libGroup=g; loadLibrary(); }
function togglePin(id, on){ fetch('/api/artifacts/'+id,{method:'PATCH',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({pinned:!!on})}).then(()=>loadLibrary()).catch(()=>{}); }
// openArtifact(id) — opens the artifact in the arena's Canvas tab.
// Library → read an artifact on its own: the Canvas fills the page (no chat beside it), with a
// way back, a jump into the chat it was made in (when known), or "Ask about it" to bring the
// chat back alongside.
let _readerThread=null;
function openArtifact(id){
  showView('practice'); document.body.classList.add('art-reader');
  if(ekMobile()) document.body.classList.add('ed-open');  // phones: the canvas is a slide-over
  document.getElementById('readerbar').hidden=false;
  _curArt=id; showPane('canvas');
  loadCanvas(id).then(()=>{
    const a=_artifacts.find(x=>x.id===id)||{};
    document.getElementById('rbtitle').textContent=a.title||'';
    _readerThread=a.thread_id||null;
    document.getElementById('rbchat').hidden=!_readerThread;
  });
}
function closeReader(){
  document.body.classList.remove('art-reader');
  if(ekMobile()) document.body.classList.remove('ed-open');
  document.getElementById('readerbar').hidden=true;
}
function readerOpenChat(){ const t=_readerThread; closeReader(); if(t) openChat(t); }

/* ===== Canvas — the Editor↔Canvas tab (template E) ===== */
let _artifacts=[], _curArt=null, _selText='', _maxArtId=0;
// When the guru saves a NEW artifact during a turn, surface it: swap the right pane from the
// editor to the Canvas and open it. The learner can toggle back to the editor any time (the
// ▤ Editor / ✦ Canvas control is unchanged). Baseline _maxArtId at load so pre-existing
// artifacts don't trigger a switch; only something created after this point does.
function pingCanvas(){
  fetch('/api/artifacts').then(r=>r.json()).then(list=>{
    const top=list.length?Math.max.apply(null,list.map(a=>a.id)):0;
    if(top>_maxArtId){
      // Lessons always open here. A scene does too, unless the learner has code of their own in the
      // editor: then it stays in the chat with an "Open in Canvas" link, so their work isn't pushed aside.
      const fresh=list.filter(a=>a.id>_maxArtId);
      _maxArtId=top; _artifacts=list;
      const show=fresh.filter(a=>a.kind!=='scene' || !editorCode());
      if(show.length){ _curArt=Math.max.apply(null,show.map(a=>a.id)); revealRightPane(); showPane('canvas'); }
    }
    markSavedScenes(document.getElementById('log'));
  }).catch(()=>{});
}
// Under each chat scene that is in the library: "Saved to your library · Open in Canvas".
// A scene is saved when its turn ends, so this runs after the reply and again when a chat is reopened.
function markSavedScenes(root){
  root.querySelectorAll('.ek-scene-host[data-raw]').forEach(h=>{
    if(!h.closest('#log')) return;   // a scene inside a Canvas lesson is already in the Canvas
    if(h.nextElementSibling && h.nextElementSibling.classList.contains('ek-saved')) return;
    fetch('/api/scenes/saved?thread='+encodeURIComponent(thread||''),{method:'POST',headers:{'Content-Type':'text/plain'},body:h.dataset.raw})
      .then(r=>r.json()).then(d=>{
        if(!d.id || (h.nextElementSibling && h.nextElementSibling.classList.contains('ek-saved'))) return;
        const n=el('ek-saved'); n.innerHTML="✓ Saved to your library · <button type='button' onclick='openInCanvas("+d.id+")'>Open in Canvas</button>";
        h.after(n);
      }).catch(()=>{});
  });
}
// Show an artifact in the Canvas beside the chat (the editor is one click away on the ▤ Editor tab).
function openInCanvas(id){
  if(ekMobile()) document.body.classList.add('ed-open');  // phones: the canvas is a slide-over
  revealRightPane(); _curArt=id; showPane('canvas');
}
fetch('/api/artifacts').then(r=>r.json()).then(l=>{ _maxArtId=l.length?Math.max.apply(null,l.map(a=>a.id)):0; }).catch(()=>{});
function showPane(p){
  const col=document.querySelector('#practice .col:not(.chat)');
  const isCanvas=(p==='canvas'); col.classList.toggle('canvasmode', isCanvas);
  document.querySelectorAll('#rightseg span').forEach(s=>{const on=s.dataset.pane===p; s.classList.toggle('on',on); s.setAttribute('aria-selected',on?'true':'false');});
  if(isCanvas){ loadCanvas(); }
  else if(editor){ setTimeout(()=>editor.layout(),60); }
}
function artGlyph(k){ return KIND_GLYPH[k]||'◆'; }
function loadCanvas(select){
  return fetch('/api/artifacts').then(r=>{ if(!r.ok) throw 0; return r.json(); }).then(list=>{
    _artifacts=list;
    const tabs=document.getElementById('canvastabs');
    if(!list.length){ tabs.innerHTML=''; document.getElementById('canvasbody').innerHTML=
      "<div class='canvas-empty'>Nothing here yet. Ask Ekalavya for a lesson and save it to your Canvas: it shows here.</div>"; _curArt=null; return; }
    if(select!=null) _curArt=select;
    if(_curArt==null || !list.find(a=>a.id===_curArt)) _curArt=list[0].id;
    tabs.innerHTML=list.map(a=>"<span class='artpill"+(a.id===_curArt?' on':'')+"' role='tab' tabindex='0' aria-selected='"+(a.id===_curArt?'true':'false')+"' onclick='selectArtifact("+a.id+")'><span class='k'>"+
      artGlyph(a.kind)+"</span> "+esc(a.title)+"</span>").join('');
    renderArtifact(list.find(a=>a.id===_curArt));
  }).catch(()=>{ document.getElementById('canvasbody').innerHTML="<div class='canvas-empty'>Your Canvas could not load. Check your connection and open it again.</div>"; });
}
function selectArtifact(id){ _curArt=id;
  document.querySelectorAll('#canvastabs .artpill').forEach((p,i)=>{const on=!!(_artifacts[i]&&_artifacts[i].id===id); p.classList.toggle('on',on); p.setAttribute('aria-selected',on?'true':'false');});
  const a=_artifacts.find(x=>x.id===id); if(a) renderArtifact(a);
}
// vizShell — wrap a bare viz fragment in a self-contained doc that preloads Chart.js (from
// our OWN /static, so it works offline and inside the opaque-origin sandbox — a same-origin
// subresource load is allowed even without allow-same-origin) and themes it to the Canvas.
function vizShell(bodyHtml){
  var origin=location.origin;
  return "<!doctype html><html><head><meta charset='utf-8'>"
   +"<meta name='viewport' content='width=device-width,initial-scale=1'>"
   +"<link rel='stylesheet' href='"+origin+"/static/katex/katex.min.css'>"
   +"<script src='"+origin+"/static/chart.umd.min.js'><\/script>"
   +"<script defer src='"+origin+"/static/katex/katex.min.js'><\/script>"
   +"<script defer src='"+origin+"/static/katex/contrib/auto-render.min.js'><\/script>"
   +"<script>try{Chart.defaults.color='#cfc9ba';Chart.defaults.borderColor='rgba(255,255,255,.09)';"
   +"Chart.defaults.maintainAspectRatio=false;Chart.defaults.animation=false;}catch(e){}<\/script>"
   +"<style>:root{color-scheme:dark}*{box-sizing:border-box}.katex{color:#f2ede0}"
   +"body{margin:0;padding:16px 18px;background:#0b0f17;color:#e8e6df;"
   +"font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;font-size:14px;line-height:1.5}"
   +"h1,h2,h3{font-weight:700;color:#f2ede0;margin:.1em 0 .5em;letter-spacing:-.01em}"
   +"p{color:#b9b3a3;margin:6px 0 14px;line-height:1.6}p em,p b{color:#e8e6df}"
   +"label{color:#e7b64b;font-size:12px;letter-spacing:.03em;margin-right:8px}"
   +"input[type=range]{accent-color:#e7b64b;max-width:340px;height:20px;vertical-align:middle}"
   +"button{background:rgba(231,182,75,.14);color:#f2ede0;border:1px solid rgba(231,182,75,.4);"
   +"border-radius:7px;padding:6px 14px;font-size:13px;cursor:pointer;font-family:inherit;margin:4px 6px 4px 0}"
   +"button:hover{background:rgba(231,182,75,.24)}a{color:#7fd7c4}"
   +"</style></head><body>"+bodyHtml
   +"<script>window.addEventListener('load',function(){try{renderMathInElement(document.body,"
   +"{delimiters:[{left:'$$',right:'$$',display:true},{left:'\\\\(',right:'\\\\)',display:false}],throwOnError:false});}catch(e){}});<\/script>"
   +"</body></html>";
}

// The artifact kit (design tokens, fonts, deck and quiz behaviour) goes FIRST into every HTML
// artifact, so the artifact's own CSS still wins. Same-origin /static loads are allowed from
// the opaque-origin sandbox, and /static sends CORS headers for the fonts.
function withKit(doc){
  var o=location.origin;
  var tags="<link rel='stylesheet' href='"+o+"/static/fonts.css'><link rel='stylesheet' href='"+o+"/static/ek-kit/kit.css'>"
   +"<script src='"+o+"/static/highlight.min.js'><\/script><script src='"+o+"/static/ek-kit/kit.js'><\/script>";
  // Chart.js and KaTeX are promised to every widget, not only to bare visual fragments
  if(/new\s+Chart\s*\(/.test(doc) && !/chart\.umd/.test(doc))
    tags+="<script src='"+o+"/static/chart.umd.min.js'><\/script><script>try{Chart.defaults.color='#cfc0a0';"
      +"Chart.defaults.borderColor='rgba(231,182,75,.12)';Chart.defaults.font.family=\"'Spectral',serif\";Chart.defaults.maintainAspectRatio=false;}catch(e){}<\/script>";
  if(/\\\(|\$\$/.test(doc) && !/katex/.test(doc))
    tags+="<link rel='stylesheet' href='"+o+"/static/katex/katex.min.css'><script defer src='"+o+"/static/katex/katex.min.js'><\/script>"
      +"<script defer src='"+o+"/static/katex/contrib/auto-render.min.js'><\/script>"
      +"<script>addEventListener('load',function(){try{renderMathInElement(document.body,{delimiters:[{left:'$$',right:'$$',display:true},{left:'\\\\(',right:'\\\\)',display:false}],throwOnError:false});}catch(e){}});<\/script>";
  if(/<head[^>]*>/i.test(doc)) return doc.replace(/<head[^>]*>/i, function(m){ return m+tags; });
  if(/<html[^>]*>/i.test(doc)) return doc.replace(/<html[^>]*>/i, function(m){ return m+"<head>"+tags+"</head>"; });
  return "<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"+tags+"</head><body>"+doc+"</body></html>";
}
const CODE_LANG={py:'python',js:'javascript',mjs:'javascript',ts:'typescript',sh:'bash',bash:'bash',zsh:'bash',sql:'sql',
  json:'json',md:'markdown',html:'xml',xml:'xml',css:'css',yaml:'yaml',yml:'yaml',toml:'ini',rs:'rust',go:'go',java:'java',
  c:'c',h:'c',cpp:'cpp',cc:'cpp',rb:'ruby',r:'r',jl:'julia',kt:'kotlin',swift:'swift'};
function codeArtifactHtml(a){
  const ext=((a.rel_path||a.title||'').split('.').pop()||'').toLowerCase();
  const lang=CODE_LANG[ext]&&hljs.getLanguage(CODE_LANG[ext])?CODE_LANG[ext]:'';
  const src=(a.content||'').replace(/\n$/,'');
  const n=src.split('\n').length;
  let nums=''; for(let i=1;i<=n;i++) nums+=i+(i<n?'\n':'');
  return "<div class='art-codehead'><span class='lang'>"+esc(lang||'code')+"</span><span>"+n+" line"+(n===1?'':'s')+"</span></div>"
    +"<div class='art-codewrap' data-selectable='1'><div class='art-gutter' aria-hidden='true'>"+nums+"</div>"
    +"<pre class='art-codeblock'><code"+(lang?" class='language-"+lang+"'":"")+">"+esc(src)+"</code></pre></div>";
}
// Messages from the kit inside a sandboxed artifact. Only frames this page made are listened to.
window.addEventListener('message',function(e){
  const d=e.data||{}; if(d.source!=='ek-kit') return;
  const f=[...document.querySelectorAll('iframe.art-vizframe')].find(x=>x.contentWindow===e.source); if(!f) return;
  if(d.type==='result'){
    fetch('/api/deck/result',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({concept:String(d.concept||'').slice(0,300),correct:!!d.correct,prompt:String(d.prompt||'').slice(0,300)})})
      .then(r=>r.json()).then(j=>{ if(j&&j.note) e.source.postMessage({source:'ekalavya',type:'result-ack',note:j.note},'*'); }).catch(()=>{});
  } else if(d.type==='select'){
    if(!d.text){ if(_ask&&_ask.from==='frame') hideAskPop(); return; }
    const r=f.getBoundingClientRect(), q=d.rect||{left:0,top:0};
    showAskPop(d.text,{left:r.left+q.left,top:r.top+q.top},'the canvas artifact "'+(f.dataset.title||'')+'"','frame');
  }
});
// Highlight-to-ask anywhere: a chat reply, the editor, or inside an artifact.
let _ask=null;
function showAskPop(text, at, where, from){
  _ask={text,where,from};
  const p=document.getElementById('askpop'); if(!p) return;
  if(p.parentNode!==document.body) document.body.appendChild(p);  // never inside a hidden pane
  p.style.left=Math.max(8,Math.min(window.innerWidth-180,at.left))+'px';
  p.style.top=Math.max(8,at.top-44)+'px'; p.classList.add('on');
}
function hideAskPop(){ _ask=null; const p=document.getElementById('askpop'); if(p) p.classList.remove('on'); }
function askPopGo(){ if(!_ask) return; const a=_ask; hideAskPop(); askAbout(a.text,a.where); }
function askAbout(text, where){
  if(streaming) return;
  clearWelcome();
  const echo=el('art-echo');
  echo.innerHTML="<div><div class='lbl'>◆ asking about "+esc(where)+"</div><div class='q'>"+esc(text.slice(0,180))+"</div></div>";
  document.getElementById('log').appendChild(echo); scroll(); arrive(echo);
  const sel=window.getSelection(); if(sel) sel.removeAllRanges();
  stream("About "+where+", I'm asking about this part:\n\n> "+text.slice(0,600).replace(/\n/g,'\n> ')+"\n\nCan you explain it?");
}
document.addEventListener('selectionchange',()=>{
  const sel=window.getSelection(); const log=document.getElementById('log');
  const inLog=sel&&sel.anchorNode&&log&&log.contains(sel.anchorNode);
  const txt=(sel&&sel.toString()||'').trim();
  if(!inLog||txt.length<2){ if(_ask&&_ask.from==='chat') hideAskPop(); return; }
  if(!sel.anchorNode.parentElement||!sel.anchorNode.parentElement.closest('.reply')) return;  // the tutor's words only
  const r=sel.getRangeAt(0).getBoundingClientRect();
  showAskPop(txt.slice(0,1200),{left:r.left,top:r.top},'your last explanation','chat');
});
// Tutor-proposed edits: the learner sees before/after and applies it (or not) themselves.
let _editNotes=[];
function _editNote(){ if(!_editNotes.length) return ''; const n='\n\n('+_editNotes.join(' ')+')'; _editNotes=[]; return n; }
function addEditProposal(ui, p){
  if(!ui.edits){ ui.edits=el('edprops'); ui.m.appendChild(ui.edits); }
  const card=el('edprop');
  // a line diff: lines the change keeps show as context; only what differs is red / green
  const a=(p.find||'').replace(/\n$/,'').split('\n'), b=(p.replace||'').replace(/\n$/,'').split('\n');
  if(!p.find) a.length=0;
  let pre=0; while(pre<a.length && pre<b.length && a[pre]===b[pre]) pre++;
  let suf=0; while(suf<a.length-pre && suf<b.length-pre && a[a.length-1-suf]===b[b.length-1-suf]) suf++;
  const row=(l,c)=>"<div class='"+c+"'>"+esc(l)+"</div>";
  const diff=a.slice(0,pre).map(l=>row(l,'ctx')).join('')
    +a.slice(pre,a.length-suf).map(l=>row(l,'del')).join('')
    +b.slice(pre,b.length-suf).map(l=>row(l,'add')).join('')
    +a.slice(a.length-suf).map(l=>row(l,'ctx')).join('');
  card.innerHTML="<div class='edp-why'><b>Suggested change</b>"+esc(p.why||'')+(p.path?"<span class='edp-file'>"+esc(p.path)+"</span>":'')+"</div>"
    +"<div class='edp-diff'>"+diff+"</div>"
    +"<div class='edp-btns'><button type='button' class='yes'>"+(p.find?'Apply to my editor':'Insert at my cursor')+"</button>"
    +"<button type='button' class='no'>Not now</button><span class='edp-state' role='status'></span></div>";
  const state=card.querySelector('.edp-state'), yes=card.querySelector('.yes'), no=card.querySelector('.no');
  yes.onclick=async()=>{ const r=await applyProposal(p); state.textContent=r.msg; if(r.ok){ yes.disabled=no.disabled=true; } };
  no.onclick=()=>{ yes.disabled=no.disabled=true; state.textContent='Left as it is.'; };
  ui.edits.appendChild(card); scroll();
}
async function applyProposal(p){
  if(!editor) return {ok:false,msg:'The editor is not open yet.'};
  if(ex && ex.round) return {ok:false,msg:'You are in a timed round, so this has to wait.'};
  if(p.slug){   // a change to one file of a lab: bring that file up first
    try{
      if(!ex || ex.slug!==p.slug) await exOpenBySlug(p.slug);
      await exOpenFile(p.path);
    }catch(e){ return {ok:false,msg:e.message}; }
    if(!ex || ex.active!==p.path) return {ok:false,msg:'That file could not be opened.'};
  } else if(ex){ return {ok:false,msg:'This one is for the scratch editor. Close the lab first (More, then Close the lab).'}; }
  const model=editor.getModel(); let range;
  if(p.find){
    const m=model.findMatches(p.find,false,false,true,null,false,2);
    if(!m.length) return {ok:false,msg:'Your code has changed since, so this no longer fits. Ask for a fresh suggestion.'};
    range=m[0].range;
  } else { range=editor.getSelection(); }
  revealRightPane(); showPane('editor'); if(ekMobile()) document.body.classList.add('ed-open');
  editor.pushUndoStop();
  editor.executeEdits('ekalavya',[{range:range,text:p.replace,forceMoveMarkers:true}]);
  editor.pushUndoStop();
  const end=model.getPositionAt(model.getOffsetAt(range.getStartPosition())+p.replace.length);
  const done=new monaco.Range(range.startLineNumber,1,end.lineNumber,model.getLineMaxColumn(end.lineNumber));
  const deco=editor.deltaDecorations([],[{range:done,options:{isWholeLine:true,className:'ek-applied'}}]);
  setTimeout(()=>editor.deltaDecorations(deco,[]),2400);
  editor.revealRangeInCenter(done);
  _editNotes.push('I applied your suggested change: '+(p.why||'').slice(0,160));
  return {ok:true,msg:'Applied. Undo with Cmd/Ctrl+Z.'};
}
function renderArtifact(a){
  const body=document.getElementById('canvasbody');
  if(!a){ body.innerHTML="<div class='canvas-empty'>—</div>"; return; }
  if(a.kind==='code'){
    body.innerHTML=codeArtifactHtml(a);
    const c=body.querySelector('code');
    try{ if(c.className) hljs.highlightElement(c); else { const r=hljs.highlightAuto(a.content||''); c.innerHTML=r.value; c.classList.add('hljs'); } }catch(e){}
  } else if(a.kind==='scene'){
    // interactive scene-engine JSON: the server normalises it, the engine plays it
    body.innerHTML=''; const host=document.createElement('div'); host.className='ek-scene-host'; body.appendChild(host);
    const run=()=>window.EkScene.mountRaw(host, a.content||'');
    if(window.EkScene) run(); else window.addEventListener('ekscene:loaded',run,{once:true});
  } else if(a.kind==='viz' || a.kind==='html'){
    // Render in a LOCKED sandbox iframe: scripts run (Chart.js sliders, an HTML page's own JS)
    // but 'allow-scripts' WITHOUT 'allow-same-origin' means an opaque origin, so the content's
    // JS can't touch the app's cookies, storage, or same-origin API. A full HTML doc is used
    // as-is (so 'html' artifacts are real, self-contained HTML files/pages); a bare 'viz'
    // fragment is wrapped in the Chart.js shell.
    var raw=a.content||'';
    var full=/<!doctype|<html[\\s>]/i.test(raw);
    var doc=withKit((a.kind==='viz' && !full) ? vizShell(raw) : raw);
    var f=document.createElement('iframe');
    f.className='art-vizframe'; f.setAttribute('sandbox','allow-scripts');
    f.dataset.art=a.id; f.dataset.title=a.title||'';
    f.setAttribute('referrerpolicy','no-referrer'); f.setAttribute('loading','lazy');
    body.innerHTML=''; body.appendChild(f); f.srcdoc=doc;
    return;  // highlight-to-ask inside the frame goes through the kit's postMessage (see the bridge)
  } else {  // markdown lesson
    body.innerHTML="<div class='art-md' data-selectable='1'>"+safeMd(a.content||'')+"</div>";
    body.querySelectorAll('pre code').forEach(c=>{try{hljs.highlightElement(c);}catch(e){}});
    typesetMath(body);  // render LaTeX in a saved lesson
    hydrateScenes(body);
  }
  body.appendChild(SELPOP);  // keep the popover inside the scroll box
}
const SELPOP=document.getElementById('selpop');   // held here: showing another page empties the box it sits in
function openCanvas(id){ showPane('canvas'); loadCanvas(id); }
// highlight-to-ask: selecting text in a renderable artifact raises the "Ask about this ✦"
// popover; clicking it sends the selection to the guru as labelled context.
function onCanvasSelect(){
  const pop=SELPOP, sel=window.getSelection();
  const body=document.getElementById('canvasbody');
  const txt=(sel&&sel.toString()||'').trim();
  const inCanvas=sel && sel.anchorNode && body.contains(sel.anchorNode);
  if(!txt || !inCanvas || txt.length<2){ pop.classList.remove('on'); _selText=''; return; }
  _selText=txt;
  const rect=sel.getRangeAt(0).getBoundingClientRect(), br=body.getBoundingClientRect();
  pop.style.left=Math.max(6,(rect.left-br.left+body.scrollLeft))+'px';
  pop.style.top=Math.max(6,(rect.top-br.top+body.scrollTop-40))+'px';
  pop.classList.add('on');
}
document.addEventListener('selectionchange',()=>{ if(document.querySelector('#practice .col.canvasmode')) onCanvasSelect(); });
function askSelection(){
  if(!_selText) return;
  const art=_artifacts.find(a=>a.id===_curArt);
  SELPOP.classList.remove('on');
  // echo the asked-about selection in chat (template's .art-echo), then ask the guru
  clearWelcome();
  const echo=el('art-echo');
  echo.innerHTML="<div><div class='lbl'>◆ asking about a selection in the canvas</div><div class='q'>"+esc(_selText.slice(0,180))+"</div></div>";
  document.getElementById('log').appendChild(echo); scroll(); arrive(echo);
  const q="About the canvas"+(art?" artifact \""+art.title+"\"":"")+", I'm asking about this part:\n\n> "+_selText.slice(0,600)+"\n\nCan you explain it?";
  const sel=window.getSelection(); if(sel) sel.removeAllRanges(); _selText='';
  stream(q);
}
// editor show/hide toggle (canvas-style) — persisted; Submit never hides it
/* ek-mobile gate: phones (≤900px OR coarse pointer) get the chat-first slide-over behaviour;
   desktop keeps the untouched split-pane toggle. */
function ekMobile(){ return window.matchMedia('(max-width:900px)').matches; }
function toggleEditor(){
  document.getElementById('edtoggle').classList.remove('pulse');
  setTimeout(()=>{ const b=document.getElementById('edtoggle'); b.setAttribute('aria-pressed', b.classList.contains('on')?'true':'false'); });
  if(ekMobile()){
    // slide-over: reveal the near-fullscreen editor/canvas over the conversation
    const open=document.body.classList.toggle('ed-open');
    document.getElementById('edtoggle').classList.toggle('on', open);
    document.body.classList.remove('hdrmenu');
    if(editor && open) setTimeout(()=>editor.layout(),300);
    return;
  }
  const hidden=document.getElementById('practice').classList.toggle('nocode');
  document.getElementById('edtoggle').classList.toggle('on', !hidden);
  localStorage.setItem('ek_nocode', hidden?'1':'0');
  if(!hidden) document.querySelector('#practice > .col:not(.chat)').animate(
    [{opacity:0,transform:'translateX('+(_reducedMotion()?0:24)+'px)'},{opacity:1,transform:'none'}],{duration:200,easing:'cubic-bezier(.22,.7,.25,1)'});
  if(editor && !hidden) setTimeout(()=>editor.layout(),60);  // Monaco needs a relayout when reshown
}
function closeEditorMobile(){
  document.body.classList.remove('ed-open');
  document.getElementById('edtoggle').classList.remove('on');
}
function toggleHdrMenu(e){ if(e){e.stopPropagation();} document.body.classList.toggle('hdrmenu'); }
document.addEventListener('click',function(e){
  // dismiss the header ⋯ tray on any outside tap
  if(!document.body.classList.contains('hdrmenu')) return;
  if(e.target.closest('.hdr-tray')||e.target.closest('.hdr-more')) return;
  document.body.classList.remove('hdrmenu');
});
/* Keep the composer glued to the on-screen keyboard (Claude/ChatGPT behaviour). The geometry is
   the browser's job now: interactive-widget=resizes-content shrinks 100dvh to the band above the
   keyboard, so the fixed-height arena already ends exactly at the keyboard — no --kb math (that
   double-counted and left a void). All we add is a `kbtyping` flag on focus so the bottom nav
   slides out (composer sits right on the keyboard), plus keeping the thread pinned to the latest
   turn as the keyboard opens/closes. Phones only. */
(function(){
  const ta=document.getElementById('chatin'); if(!ta) return;
  const scrollLatest=()=>{ const l=document.getElementById('log'); if(l) l.scrollTop=l.scrollHeight; };
  ta.addEventListener('focus',()=>{ if(!ekMobile()) return;
    document.body.classList.add('kbtyping'); setTimeout(scrollLatest,60); setTimeout(scrollLatest,320); });
  ta.addEventListener('blur',()=>{ document.body.classList.remove('kbtyping'); });
  if(window.visualViewport){ window.visualViewport.addEventListener('resize',()=>{
    if(document.body.classList.contains('kbtyping')) scrollLatest(); }); }
  /* iOS Safari ignores interactive-widget=resizes-content: the keyboard overlays the page and 100dvh
     does not shrink, so the composer would sit behind it. Publish the visible height as --vvh (the
     phone CSS sizes the arena from it) and undo the page scroll iOS adds when an input is focused.
     On Android Chrome --vvh equals 100dvh, so nothing changes there. Phones only; skipped while the
     page is pinch-zoomed so zooming does not resize the layout. */
  const vv=window.visualViewport; if(!vv) return;
  const syncVV=()=>{
    if(!ekMobile()){ document.body.style.removeProperty('--vvh'); return; }
    if(Math.abs(vv.scale-1)>0.01) return;
    document.body.style.setProperty('--vvh', Math.round(vv.height)+'px');
    if(document.body.classList.contains('kbtyping') && (window.scrollY||vv.offsetTop)) window.scrollTo(0,0);
  };
  vv.addEventListener('resize',syncVV); vv.addEventListener('scroll',syncVV); syncVV();
})();
/* Mobile chat-first Practice setup — IDEMPOTENT so it can run at boot AND every time Practice
   becomes the active view (via showView). It was previously a run-once IIFE, which broke the
   re-navigation flow: an onboarded user lands on the Forest, and when they later tap Practice
   the chat-first layout wasn't (re-)applied — the composer floated mid-screen with a void below
   and the placeholder stayed long/clipped. Re-running this on every Practice visit fixes that,
   and it's a no-op difference on desktop (the mobile branches are gated by ekMobile()). */
const _DESK_CHAT_PH = (function(){ const ta=document.getElementById('chatin');
  return ta ? ta.getAttribute('placeholder') : ''; })();   // keep the desktop placeholder verbatim
function syncMobilePractice(){
  const ta=document.getElementById('chatin');
  const h=document.querySelector('header'), n=document.getElementById('mnav');
  if(h) document.body.style.setProperty('--ek-hdr', h.offsetHeight+'px');
  if(n && getComputedStyle(n).display!=='none') document.body.style.setProperty('--ek-nav', n.offsetHeight+'px');
  // phones: the desktop placeholder ("type your answer…  (Shift+Enter for a new line)") wraps to
  // two lines and clips in the compact input, so use a short one that fits a single line. Desktop
  // keeps the full hint.
  // touch tablets in the desktop layout (901-1024px) have no Shift key either and the same clipping
  const shortPh = ekMobile() || window.matchMedia('(max-width:1024px) and (pointer:coarse)').matches;
  if(ta) ta.setAttribute('placeholder', shortPh ? 'Ask Ekalavya…' : _DESK_CHAT_PH);
  // showView() sets #practice's inline display to 'grid' (the desktop split-pane). On phones the
  // chat-first arena wants a flex COLUMN (log grows, composer pinned to the bottom via margin-top:
  // auto). An inline style beats the stylesheet's mobile `display:flex`, so when Practice is
  // reached via showView the arena rendered as a two-row grid (chat squeezed to the top half, a
  // void below). Re-assert the correct display for the current form factor here. When Practice is
  // the FIRST screen, showView isn't called for it, so this branch just confirms the CSS default.
  const pr=document.getElementById('practice');
  if(pr && document.body.dataset.view==='practice'){
    pr.style.display = ekMobile() ? 'flex' : 'grid';
  }
  // keep the empty-state hero centred / the thread scrolled to the latest turn on (re)entry
  const l=document.getElementById('log'); if(l) l.scrollTop=l.scrollHeight;
}
window.addEventListener('load',syncMobilePractice); window.addEventListener('resize',syncMobilePractice);
syncMobilePractice(); setTimeout(syncMobilePractice,300);
// The editor starts collapsed (Ekalavya is not only for coding). Desktop-only: reopen it if the
// learner left it open last time. On phones the editor is a slide-over, closed by default.
if(!ekMobile() && localStorage.getItem('ek_nocode')==='0'){
  document.getElementById('practice').classList.remove('nocode');
  document.getElementById('edtoggle').classList.add('on');
}
function editorPaneOpen(){
  return ekMobile() ? document.body.classList.contains('ed-open')
                    : !document.getElementById('practice').classList.contains('nocode');
}
// Desktop: open the right pane for something the tutor just made (Canvas), without changing the
// learner's saved open/closed choice.
function revealRightPane(){
  if(ekMobile() || editorPaneOpen()) return;
  document.getElementById('practice').classList.remove('nocode');
  document.getElementById('edtoggle').classList.add('on');
}
// After a reply that mentions the editor while it is closed, make ▤ Editor pulse until it is used.
function nudgeEditor(text){
  if(!editorPaneOpen() && /\beditor\b/i.test(text||'')) document.getElementById('edtoggle').classList.add('pulse');
}

/* ===== Forest Map: the Forest Atlas is the one map view ===== */
function _reducedMotion(){ return document.body.classList.contains('calm-motion')
  || (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches); }
const _smooth=()=>_reducedMotion()?'auto':'smooth';
// Something new in the page (a message, a card): it fades in and rises a few pixels, once.
function arrive(node, y){
  node.animate([{opacity:0,transform:'translateY('+(_reducedMotion()?0:(y||8))+'px)'},{opacity:1,transform:'none'}],{duration:220,easing:'cubic-bezier(.22,.7,.25,1)'});
}
const _mapMode='atlas';   // the Atlas is the only map view (mountAtlas checks this)
function showMap(){
  document.getElementById('tree').classList.add('atlas-on');
  const sub=document.getElementById('treesub');
  if(sub) sub.textContent='every track by stage · same stage = can run in parallel';
  mountAtlas();
}

/* ===== Forest Atlas (static/forest_atlas.js): tracks by stage, a side panel, a summary strip ===== */
let _atlas=null, _atlasSel=null, _atlasList=null, _atlasPending=null, _atlasLoading=false, _atlasWarn={};
const _HZ=['now','next','later','paused'], _HZL={now:'Now',next:'Next',later:'Later',paused:'Paused'};
function _atlPhone(){ return window.matchMedia('(max-width:820px)').matches; }
function _atlIcon(d){ return '<svg viewBox="0 0 24 24" aria-hidden="true">'+d+'</svg>'; }
async function mountAtlas(){
  const host=document.getElementById('forestatlas'); if(!host||!window.ForestAtlas) return;
  _atlasLoading=true;
  let d=null;
  try{ d=await fetch('/api/forest').then(r=>{ if(!r.ok) throw new Error(r.status); return r.json(); }); }
  catch(e){ _atlasLoading=false;
    host.innerHTML='<div class="road-empty">Could not load the map. <button class="atl-retry" onclick="mountAtlas()">Try again</button></div>'; return; }
  _atlasLoading=false;
  if(_mapMode!=='atlas') return;
  if(d.empty || !(d.groves||[]).length){
    ForestAtlas.destroy(); _atlas=null; document.getElementById('atlasSum').innerHTML='';
    host.innerHTML='<div class="road-empty">No forest yet. Finish onboarding and Ekalavya will plant your tracks here.</div>'; return; }
  _atlas=d;
  ForestAtlas.mount(host, d, {reduced:_reducedMotion(), onSelect:openAtlasGrove,
    panelInset:()=>{ const p=document.getElementById('atlasPanel'); return (!p.hidden && !_atlPhone())? p.offsetWidth+24 : 0; },
    bottomInset:()=>{ const p=document.getElementById('atlasPanel'); return (!p.hidden && _atlPhone())? p.offsetHeight : 0; }});
  renderAtlasSum();
  loadAtlasWarnings();
  const want=_atlasPending; _atlasPending=null;
  if(want) openAtlasGrove(want); else closeAtlasPanel();
}
function loadAtlasWarnings(){
  fetch('/api/priorities').then(r=>r.json()).then(d=>{ _atlasWarn={};
    (d.pillars||[]).forEach(p=>{ if(p.warnings&&p.warnings.length) _atlasWarn[p.name]=p.warnings; });
    if(_atlasSel) renderAtlasPanel(); }).catch(()=>{});
}
function _atlAll(){ if(!_atlas) return [];
  return (_atlas.groves||[]).concat((_atlas.practised_only||[]).map(p=>({pillar:p.pillar, loose:true, total:0, done:0,
    concepts:[], priority:p.priority, practice:p, last_practiced:p.last_practiced, status:'loose'}))); }
function _atlGrove(p){ return _atlAll().find(g=>g.pillar===p); }
function _atlOpen(g){ const st=ForestAtlas.stateOf(g); return (st==='open'||st==='progress') && g.priority!=='paused' && !g.loose; }
function _atlNextStep(){
  const all=_atlas?_atlas.groves:[];
  const recent=all.filter(g=>g.last_practiced && g.priority!=='paused').sort((a,b)=>a.last_practiced<b.last_practiced?1:-1);
  const cands=all.filter(g=>g.priority==='now').concat(all.filter(g=>g.pillar===_atlas.active), recent, all.filter(_atlOpen));
  const g=cands.find(x=>x.next); return g? {pillar:g.pillar, concept:g.next} : null;
}
function _atlShort(p){ const n=ForestAtlas.splitName(p); return n.tag? n.tag : p; }
function _atlDate(ts){ if(!ts) return ''; const d=new Date(ts.replace(' ','T')); if(isNaN(d)) return '';
  return d.toLocaleDateString(undefined,{day:'numeric',month:'short',year:'numeric'}); }
function renderAtlasSum(){
  const box=document.getElementById('atlasSum'); if(!box||!_atlas) return;
  const all=_atlas.groves||[], t=_atlas.totals||{done:0,total:0,left:0};
  const now=_atlAll().filter(g=>g.priority==='now'), open=all.filter(_atlOpen), nx=_atlNextStep();
  const pct=t.total? Math.round(100*t.done/t.total):0;
  const here=_atlas.active;
  box.innerHTML=
    (here? '<button class="as-chip as-here" onclick="ForestAtlas.locate()" title="Go to where I am">'+_atlIcon('<circle cx="12" cy="12" r="5"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3"/>')+
      '<span>You are here: <b>'+_ekEsc(_atlShort(here))+'</b></span></button>' : '')+
    '<button class="as-chip" onclick="openAtlasList(\'now\')"><span>Now</span><b>'+now.length+'</b></button>'+
    '<button class="as-chip" onclick="openAtlasList(\'open\')"><span>Open in parallel</span><b>'+open.length+'</b></button>'+
    '<div class="as-prog" title="'+t.done+' of '+t.total+' concepts mastered"><span><b>'+t.done+'</b> / '+t.total+' concepts mastered · <b>'+t.left+'</b> left</span>'+
      '<span class="as-bar"><i style="width:'+pct+'%"></i></span></div>'+
    (nx? '<button class="as-chip as-next" data-p="'+_ekEsc(nx.pillar)+'" data-c="'+_ekEsc(nx.concept)+'" onclick="diveIntoConcept(this.dataset.c,this.dataset.p)" title="Start a session on this concept">'+
      '<span>Next step:</span><b>'+_ekEsc(nx.concept)+'</b>'+_atlIcon('<path d="M9 6l6 6-6 6"/>')+'</button>' : '');
}
function closeAtlasPanel(){
  const p=document.getElementById('atlasPanel'); if(p) p.hidden=true;
  _atlasSel=null; _atlasList=null;
  if(window.ForestAtlas && ForestAtlas.state()) ForestAtlas.select(null);
}
function openAtlasGrove(p){
  if(!_atlas || !_atlGrove(p)) return;
  _atlasSel=p; _atlasList=null;
  renderAtlasPanel();
  ForestAtlas.select(p);
}
function openAtlasList(kind){
  if(!_atlas) return;
  _atlasSel=null; _atlasList=kind; ForestAtlas.select(null);
  renderAtlasPanel();
}
function _atlRowHtml(g){
  const st=g.loose?'progress':ForestAtlas.stateOf(g);
  const meta=g.loose? 'practised · rating '+g.practice.rating : g.done+'/'+g.total+' · '+(g.total-g.done)+' left';
  return '<button class="ap-row st-'+st+'" data-act="go" data-p="'+_ekEsc(g.pillar)+'"><span class="ap-dot"></span>'+
    '<span class="ap-rn">'+_ekEsc(g.pillar)+'</span><span class="ap-rm">'+meta+'</span>'+
    (g.priority? '<span class="ap-pz pz-'+g.priority+'">'+_HZL[g.priority]+'</span>':'')+'</button>';
}
function renderAtlasPanel(){
  const box=document.getElementById('atlasPanel'); if(!box||!_atlas) return;
  const close='<button class="ap-x" data-act="close" aria-label="Close panel">'+_atlIcon('<path d="M6 6l12 12M18 6L6 18"/>')+'</button>';
  if(_atlasList){
    const all=_atlAll();
    const list=_atlasList==='now'? all.filter(g=>g.priority==='now') : (_atlas.groves||[]).filter(_atlOpen);
    const title=_atlasList==='now'? 'Your Now tracks' : 'Open in parallel';
    const help=_atlasList==='now'
      ? (list.length? 'The tracks you have chosen to work on now.' : 'None yet. Open a topic on the map and set its priority to Now: it will show here, and first when you start a session.')
      : 'Every track whose prerequisites are met. You can work on any of them side by side.';
    box.innerHTML=close+'<h3 class="ap-h">'+title+'</h3><p class="ap-p">'+help+'</p><div class="ap-list">'+list.map(_atlRowHtml).join('')+'</div>';
    box.hidden=false; box.scrollTop=0; return;
  }
  const g=_atlGrove(_atlasSel); if(!g){ closeAtlasPanel(); return; }
  const st=g.loose?'progress':ForestAtlas.stateOf(g), nm=ForestAtlas.splitName(g.pillar);
  const TX=ForestAtlas.STRINGS, word=TX.state[st];
  const links=(_atlas.atlas&&_atlas.atlas.links)||[], mutual=(_atlas.atlas&&_atlas.atlas.mutual)||[];
  const before=links.filter(l=>l.to===g.pillar).map(l=>l.from), after=links.filter(l=>l.from===g.pillar).map(l=>l.to);
  const both=mutual.filter(l=>l.to===g.pillar||l.from===g.pillar).map(l=>l.to===g.pillar?l.from:l.to)
    .filter(x=>!before.includes(x) && !after.includes(x));
  const bridges=(_atlas.bridges||[]).filter(b=>b.from_pillar===g.pillar||b.to_pillar===g.pillar);
  const ready=g.concepts.filter(c=>c.status==='avail').length, left=g.total-g.done;
  const chip=p=>{ const o=_atlGrove(p); const s=o?ForestAtlas.stateOf(o):'open';
    return '<button class="ap-chip st-'+s+'" data-act="go" data-p="'+_ekEsc(p)+'"><span class="ap-dot"></span>'+_ekEsc(p)+(o&&o.total?' <i>'+o.done+'/'+o.total+'</i>':'')+'</button>'; };
  let h=close+'<div class="ap-tag st-'+st+'">'+word+(nm.tag?' · '+_ekEsc(nm.tag):'')+(g.pillar===_atlas.active?' · you are here':'')+'</div>'+
    '<h3 class="ap-h">'+_ekEsc(nm.title)+'</h3>';
  if(!g.loose){
    h+='<div class="ap-seg" aria-hidden="true">'+g.concepts.map(c=>'<i class="cs-'+c.status+'"></i>').join('')+'</div>'+
       '<p class="ap-stat">'+(typeof g.learned==='number'?'<b>'+g.learned+'</b> learned · ':'')+'<b>'+g.done+'</b> of '+g.total+' mastered · <b>'+left+'</b> left · <b>'+ready+'</b> ready now</p>';
  } else {
    h+='<p class="ap-p">You have practised this, but it has no concept map yet, so it sits outside the stages. Ask Ekalavya to map it into a track.</p>';
  }
  // priority
  h+='<div class="ap-sec">Priority</div><div class="ap-pri" role="group" aria-label="Priority">'+
     _HZ.map(z=>'<button data-act="pri" data-z="'+z+'" aria-pressed="'+(g.priority===z)+'">'+TX.priority[z]+'</button>').join('')+
     '<button data-act="pri" data-z="none" aria-pressed="'+(!g.priority)+'">'+TX.priority.none+'</button></div>';
  (_atlasWarn[g.pillar]||[]).forEach(w=>{ h+='<p class="ap-warn">This track '+_ekEsc(w)+'.</p>'; });
  // next step
  // what "Practise" starts: the next ready concept; for a locked grove, the concept that opens it
  const key=(st==='locked' && g.unlock_by.length)? g.unlock_by[0] : null;
  const nextC=key? key.concept : (g.next || (g.concepts.find(c=>c.status!=='done')||{}).name);
  const label=key? 'Practise what opens it: <b>'+_ekEsc(key.concept)+'</b>' : 'Practise this'+(g.next?': <b>'+_ekEsc(g.next)+'</b>':'');
  h+='<button class="ap-go" data-act="practise">'+_atlIcon('<path d="M5 12h12M13 7l5 5-5 5"/>')+'<span>'+label+'</span></button>';
  h+='<div class="ap-sec">Learn it from what you follow</div><div class="ap-learn" id="apLearn"><p class="ap-p">Looking through your Path…</p></div>';
  h+='<div class="ap-sec">To reach the next level</div>';
  if(st==='mastered'){ h+='<p class="ap-p">Every concept here is mastered.'+(after.length?' It feeds the tracks below.':'')+'</p>'; }
  else if(st==='locked' && g.unlock_by.length){
    h+='<p class="ap-p">This topic opens when you master '+(g.unlock_by.length>1?'these':'this')+' first:</p><ul class="ap-need">'+
      g.unlock_by.map(u=>'<li><span>'+_ekEsc(u.concept)+'</span>'+(u.pillar?'<button class="ap-link" data-act="go" data-p="'+_ekEsc(u.pillar)+'">in '+_ekEsc(_atlShort(u.pillar))+'</button>':'')+'</li>').join('')+'</ul>';
  } else if(!g.loose){
    h+='<p class="ap-p">'+(g.next?'Master <b>'+_ekEsc(g.next)+'</b> next. ':'')+left+' concept'+(left===1?'':'s')+' to go to finish this track'+
      (after.length?'; finishing it supports '+after.length+' track'+(after.length===1?'':'s')+' below.':'.')+'</p>';
  } else { h+='<p class="ap-p">Keep practising; your rating rises as you answer unaided.</p>'; }
  if(before.length) h+='<div class="ap-sec">Builds on</div><div class="ap-chips">'+before.map(chip).join('')+'</div>';
  if(after.length) h+='<div class="ap-sec">Leads to</div><div class="ap-chips">'+after.map(chip).join('')+'</div>';
  if(both.length) h+='<div class="ap-sec">Linked both ways</div><div class="ap-chips">'+both.map(chip).join('')+'</div>';
  if(bridges.length){
    h+='<div class="ap-sec">Bridges</div>'+bridges.map(b=>{ const other=b.from_pillar===g.pillar?b.to_pillar:b.from_pillar;
      return '<div class="ap-bridge"><div class="ap-bk">'+_ekEsc(b.from)+' <span>'+_ekEsc((b.kind||'links to').replace(/_/g,' '))+'</span> '+_ekEsc(b.to)+'</div>'+
        '<p>'+_ekEsc(b.exercise)+'</p><button class="ap-link" data-act="go" data-p="'+_ekEsc(other)+'">Go to '+_ekEsc(_atlShort(other))+'</button></div>'; }).join('');
  }
  if(g.practice){ const ev=g.practice;
    h+='<div class="ap-sec">Practice record</div><p class="ap-p ap-mono">rating '+ev.rating+' ('+_ekEsc(ev.level)+') · '+ev.reps+' rated answer'+(ev.reps===1?'':'s')+
       (ev.last_practiced?' · last '+_atlDate(ev.last_practiced):'')+'</p>'; }
  if(!g.loose){
    h+='<div class="ap-sec">Concepts in learning order</div><ol class="ap-cl">'+g.concepts.map(c=>{
      const lbl=TX.concept[c.status], badge=ForestAtlas.levelBadge(c);
      const need=(c.needs&&c.needs.length)? '<span class="ap-cn">needs '+_ekEsc(c.needs[0])+(c.needs.length>1?' +'+(c.needs.length-1):'')+'</span>':'';
      return '<li class="cs-'+c.status+'"><span class="ap-cdot" title="'+lbl+'"></span><span class="ap-ct"><span class="sr">'+lbl+': </span>'+_ekEsc(c.name)+need+badge+'</span>'+
        (c.status==='avail'?'<button class="ap-cgo" data-act="dive" data-c="'+_ekEsc(c.name)+'">Practise</button>':'')+'</li>'; }).join('')+'</ol>';
  }
  box.innerHTML=h; box.hidden=false; box.scrollTop=0;
  box.dataset.pillar=g.pillar;
  loadGroveLearn(g.pillar);
  box._next=nextC; box._nextPillar=key? (key.pillar||g.pillar) : g.pillar;
}
document.addEventListener('click', e=>{
  const b=e.target.closest && e.target.closest('#atlasPanel [data-act]'); if(!b) return;
  const act=b.dataset.act, box=document.getElementById('atlasPanel'), p=_atlasSel;
  if(act==='close') closeAtlasPanel();
  else if(act==='go') openAtlasGrove(b.dataset.p);
  else if(act==='dive') diveIntoConcept(b.dataset.c, p);
  else if(act==='practise'){ if(box._next) diveIntoConcept(box._next, box._nextPillar||p); else practisePillar(p); }
  else if(act==='pri') setAtlasPriority(p, b.dataset.z, b);
  else if(act==='feedcard'){ _fd.first=+b.dataset.id; _fd.cards=[]; _fd.tab='feed'; showView('feed'); }
});
async function setAtlasPriority(p, z, btn){
  const grp=btn.parentNode; grp.querySelectorAll('button').forEach(x=>x.disabled=true);
  try{
    const r=await fetch('/api/priorities',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({items:[{pillar:p,horizon:z}]})});
    if(!r.ok) throw new Error(r.status);
    const d=await fetch('/api/forest').then(r=>r.json());
    if(!d.empty){ _atlas=d; ForestAtlas.update(d); renderAtlasSum(); if(_atlasSel) ForestAtlas.select(_atlasSel,{noFly:true}); }
    renderAtlasPanel(); loadAtlasWarnings();
  }catch(e){
    grp.querySelectorAll('button').forEach(x=>x.disabled=false);
    const w=document.createElement('p'); w.className='ap-warn'; w.textContent='Could not save the priority. Check the connection and try again.';
    grp.after(w);
  }
}
function toggleAtlasLegend(){
  const l=document.getElementById('atlasLegend'), b=document.getElementById('atlLegendBtn');
  if(!l.childElementCount && window.ForestAtlas) l.innerHTML=ForestAtlas.legendHTML();
  l.hidden=!l.hidden; b.setAttribute('aria-expanded', !l.hidden);
}
function showGrove(pillar){
  if(!pillar) return;
  if(_atlasLoading || !_atlas) _atlasPending=pillar; else openAtlasGrove(pillar);
}

// Practise a whole track (used for tracks that have no concept map yet).
function practisePillar(pillar){
  showView('practice');
  newSession();
  const ask="Let's work on "+pillar+". Teach me first if it's new to me, then test me.";
  if(typeof stream==='function') stream(ask);
}
// Dive from a grove's concept node straight into the Practice arena, seeded on it.
function diveIntoConcept(concept,pillar){
  showView('practice');
  newSession();            // fresh chat for this topic, not the last-open one
  const ask="Let's work on “"+concept+"” from "+pillar+". Teach me first if it's new to me, then test me.";
  if(typeof stream==='function' && !window.__diving){ window.__diving=true;
    try{ stream(ask); } finally { setTimeout(()=>{window.__diving=false;},50); } }
}

// Monaco is vendored under /static/monaco/vs. Its web workers load same-origin via a tiny
// bootstrap proxy (the standard AMD-vendoring pattern).
function _monacoFail(){
  console.warn('Monaco failed to load — falling back to a plain <textarea> editor');
  const host=document.getElementById('editor'); if(!host||host.querySelector('textarea')) return;
  host.innerHTML="";
  const ta=document.createElement('textarea');
  ta.value="# write your solution here\n";
  ta.style.cssText="width:100%;height:100%;background:#0a1018;color:#dfe7f2;border:0;outline:0;"+
    "resize:none;font:14px 'JetBrains Mono',monospace;padding:8px;box-sizing:border-box";
  host.appendChild(ta);
  editor={getValue:()=>ta.value, setValue:v=>{ta.value=v;}, getModel:()=>null,
    onDidPaste:()=>{}, onDidChangeModelContent:cb=>{ta.addEventListener('input',cb);},
    updateOptions:()=>{}, layout:()=>{}, focus:()=>ta.focus()};
}
if(window.require){
  window.MonacoEnvironment={getWorkerUrl:function(){
    return URL.createObjectURL(new Blob([
      "self.MonacoEnvironment={baseUrl:'"+location.origin+"/static/monaco/'};"+
      "importScripts('"+location.origin+"/static/monaco/vs/base/worker/workerMain.js');"
    ],{type:'text/javascript'}));
  }};
  require.config({paths:{vs:'/static/monaco/vs'}});
  require(['vs/editor/editor.main'], function(){
    monaco.editor.defineTheme('ek',{base:'vs-dark',inherit:true,rules:[],colors:{'editor.background':'#0a1018'}});
    // fontSize is 16 on touch screens: iOS zooms the page into any field smaller than 16px
    editor = monaco.editor.create(document.getElementById('editor'),
      // the scratch model is created separately, not via `value`, so the editor does not own it and
      // keeps it alive while a lab file is shown (an editor disposes a model it created on setModel)
      {model:monaco.editor.createModel("# write your solution here\n",'python'),theme:'ek',fontSize:(window.matchMedia('(pointer:coarse)').matches?16:14),minimap:{enabled:false},
       scrollBeyondLastLine:false,automaticLayout:true,fontFamily:"'JetBrains Mono',monospace"});
    editor.onDidPaste(e=>{  // measure the paste; only a big one that dominates the solution counts
      try{ const n=editor.getModel().getValueLengthInRange(e.range);
        if(ex && ex.active){ ex.pastes[ex.active]=Math.max(n, ex.pastes[ex.active]||0); }
        else if(n>biggestPaste) biggestPaste=n; }catch(_){}
    });
    restoreScratch();
    editor.onDidChangeModelContent(()=>{ if(!ex){ clearTimeout(_scratchTimer); _scratchTimer=setTimeout(saveScratch,300); } });
    editor.onDidChangeModelContent(()=>{  // pasted block deleted → forget it (avoids false positives)
      const len=editor.getValue().length;
      if(ex && ex.active){ if(len < (ex.pastes[ex.active]||0)) ex.pastes[ex.active]=0; }
      else if(len < biggestPaste) biggestPaste = 0;
    });
    editor.onDidChangeCursorSelection(()=>{  // highlight-to-ask on code in the editor
      const sel=editor.getSelection(); const txt=sel?editor.getModel().getValueInRange(sel):'';
      if(!txt.trim() || txt.trim().length<2){ if(_ask&&_ask.from==='editor') hideAskPop(); return; }
      const pos=editor.getScrolledVisiblePosition(sel.getStartPosition()); const r=editor.getDomNode().getBoundingClientRect();
      if(pos) showAskPop(txt.slice(0,1200),{left:r.left+pos.left,top:r.top+pos.top},'the code in my editor','editor');
    });
    editor.onDidBlurEditorText(()=>{ setTimeout(()=>{ if(_ask&&_ask.from==='editor'&&!document.getElementById('askpop').matches(':hover')) hideAskPop(); },150); });
    exResumeRound();
  }, _monacoFail);
} else { _monacoFail(); }

// Ranks name EFFORT (XP = practice done + days shown up), never skill: that's the skill map's job.
function rank(l){const R=[[17,'Unwavering'],[12,'Tireless'],[8,'Devoted'],[5,'Committed'],[3,'Regular'],[1,'Seeker']];
  for(const [t,n] of R) if(l>=t) return n; return 'Seeker';}
// XP is a continuous rank-ring fill (template's headline: a ring, not an emoji/bar).
// C = 2πr for r=47 ≈ 295.3; the arc's dash-offset shrinks from C (empty) to (1-p)·C (p full).
const RING_C=295.3;
function rankRingSVG(level,pct){
  const off=(RING_C*(1-pct)).toFixed(1);
  return "<svg class='rank-ring' width='34' height='34' viewBox='0 0 104 104' aria-label='XP "+
    Math.round(pct*100)+"% to next rank'>"+
    "<circle cx='52' cy='52' r='47' fill='none' stroke='rgba(231,182,75,.16)' stroke-width='7'/>"+
    "<circle class='arc' cx='52' cy='52' r='47' fill='none' stroke='url(#ringGrad)' stroke-width='7' "+
    "stroke-linecap='round' stroke-dasharray='"+RING_C+"' stroke-dashoffset='"+off+"'/>"+
    "<circle cx='52' cy='52' r='32' fill='#101528' stroke='#f7d98a' stroke-width='2' transform='rotate(90 52 52)'/>"+
    "<text x='52' y='60' text-anchor='middle' font-family='Cinzel' font-weight='800' font-size='30' fill='#f7d98a' transform='rotate(90 52 52)'>"+level+"</text></svg>";
}
let _ringPct=null;
function setHud(s){const pct=(s.xp%100)/100, next=s.level+1;
  document.getElementById('hud').innerHTML =
   rankRingSVG(s.level, pct)+
   "<span class='flame' title='Streak: days in a row you have practised'><svg width='11' height='14' viewBox='0 0 46 58' style='vertical-align:-2px'><path d='M23 4 C31 18 40 22 38 36 C37 49 30 54 23 54 C16 54 8 48 8 36 C8 27 16 24 18 14 C22 20 20 26 24 30 C28 24 24 16 23 4Z' fill='#e7b64b'/></svg> <b>"+s.streak.toLocaleString()+"</b>-day streak</span>"+
   "<span class='rank' title='Your rank'>"+rank(s.level)+"</span>"+
   "<span class='prog' title='Practice earns points (XP); every 100 XP is a new level'>Level <b>"+s.level+"</b> · <b>"+Math.round(pct*100)+"%</b> to level "+next+"</span>";
  const was=_ringPct; _ringPct=pct; if(was===null || was===pct || _reducedMotion()) return;
  document.querySelector('#hud .arc').animate([{strokeDashoffset:RING_C*(1-(pct<was?0:was))},{strokeDashoffset:RING_C*(1-pct)}],{duration:900,easing:'cubic-bezier(.22,.7,.25,1)'});}
function refreshHud(){ fetch('/api/stats').then(r=>r.json()).then(s=>{ window._lastStats=s; setHud(s); celebrate(s);
  const rt=document.getElementById('railtitle'); if(rt && s.level) rt.textContent='Level '+s.level+' · '+rank(s.level); }).catch(()=>{}); }
// Runs after every turn: once onboarding has really completed, unlock what needs a known level.
function recheckFirstRun(){ if(!window._firstRun) return;
  fetch('/api/config').then(r=>r.json()).then(c=>{ if(!c.first_run){ window._firstRun=false;
    if(document.getElementById('arenawelcome')) showWelcome();
    addForestReadyCard(); addEmailAskCard(); } }).catch(()=>{}); }

/* ===== after setup: point at the Forest Map, then a one-time guided tour =====
   The card is added by the app the moment onboarding completes, so it never depends on the
   model remembering to mention the map. Opening the map from it (or from any /forest link in
   the chat) runs the tour once; the ? button replays it and opens the full guide. */
function addForestReadyCard(){
  try{ localStorage.setItem('ek_tour_pending','1'); }catch(e){}
  const d=el('forestready');
  d.innerHTML='<div class="fr-t">Your Forest Map is ready</div>'+
    '<div class="fr-d">Every topic from your setup is now a grove on the map, and it grows as you master each one. '+
    (ekMobile() ? 'You can always find it under <b>Forest</b> in the bar at the bottom of the screen.'
                : 'You can always find it under <b>Forest Map</b> in the left sidebar.')+'</div>'+
    '<button type="button">Open your Forest Map</button>';
  d.querySelector('button').onclick=()=>showView('tree');
  document.getElementById('log').appendChild(d); scroll(); arrive(d);
}
// Links the tutor writes to app pages (e.g. [your Forest Map](/forest)) switch views in place.
const _APP_LINKS={'/forest':'tree','/library':'library','/settings':'settings','/overview':'prog','/progress':'prog','/priorities':'priorities','/feed':'feed','/path':'path','/learned':'learned','/open-source':'oss','/papers':'papers'};
document.addEventListener('click',function(e){
  const a=e.target.closest && e.target.closest('#log a[href]'); if(!a) return;
  const v=_APP_LINKS[a.getAttribute('href')]; if(!v) return;
  e.preventDefault(); showView(v);
});
function _visible(sel){ return [...document.querySelectorAll(sel)].find(x=>x.offsetParent!==null); }
function tourPending(){ try{ return localStorage.getItem('ek_tour_pending')==='1'; }catch(e){ return false; } }
function maybeStartTour(){
  if(tourPending()) setTimeout(startTour, 600);   // let the map draw first
}
// The Ekalavya story (/story) in a full-screen frame: once per browser on first entry, any time from ? Help.
function playStory(){
  if(document.getElementById('storyov')) return;
  const ov=document.createElement('div'); ov.id='storyov';
  ov.innerHTML='<iframe src="/story?embed=1" aria-label="The story of Ekalavya"></iframe>';
  document.body.appendChild(ov);
  const f=ov.querySelector('iframe'); f.onload=()=>{ try{ f.contentWindow.focus(); }catch(_){} };
}
window.addEventListener('message',e=>{
  if(e.origin!==location.origin || !e.data || e.data.ek!=='story-done') return;
  try{ localStorage.setItem('ek_story_seen','1'); }catch(_){}
  const ov=document.getElementById('storyov'); if(!ov) return;
  ov.style.pointerEvents='none'; ov.animate({opacity:0},{duration:400,easing:'ease',fill:'forwards'}).onfinish=()=>ov.remove();
});
try{ if(localStorage.getItem('ek_story_seen')!=='1') playStory(); }catch(_){}
function startTour(){
  try{ localStorage.removeItem('ek_tour_pending'); localStorage.setItem('ek_tour_seen','1'); }catch(e){}
  document.querySelectorAll('.helpbtn').forEach(b=>b.classList.remove('pulse'));
  const nav=r=>'#prail [data-rail="'+r+'"], #mnav [data-rail="'+r+'"]';
  const S=[
    ['#tree','Your Forest Map','Each grove is one topic from your setup. Trees grow as you master the concepts in them. Tap a grove to see what is inside and to practise it.'],
    [nav('practice'),'Arena — practice','Where you train with Ekalavya: you chat, write code in the editor and answer drills. Every session happens here.'],
    [nav('feed'),'Feed','Short cards from the videos, papers and posts you follow. Press Test me to prove you got the idea.'],
    ['#prail [data-rail="path"]','Your Path','Choose what you follow, and see what comes next and why.'],
    ['#prail .rail-new','New session','Start fresh: pick a topic from your map, or a mode such as Daily practice, a mock interview or rapid recall.'],
    ['#prail .rail-chats','Chats','Your past sessions. Open one to carry on where you left off.'],
    [nav('library'),'Library','Lessons, code, diagrams and interactive scenes Ekalavya makes for you are saved here.'],
    ['#prail [data-rail="priorities"]','Priorities','Choose which topics to work on now, next and later. Ekalavya plans your practice around this.'],
    [nav('prog'),'Overview — progress','Your level, daily streak, goals, and how much you have actually improved.'],
  ];
  const steps=S.map(([sel,title,description])=>({sel,title,description})).filter(x=>_visible(x.sel))
    .map(x=>({element:_visible(x.sel),popover:{title:x.title,description:x.description}}));
  // The code editor. Desktop: open the Arena and point at it. Phones (editor is a slide-over): one card.
  const inArena=sel=>()=>{ if(document.body.dataset.view!=='practice') showView('practice');
    if(document.getElementById('practice').classList.contains('nocode')) toggleEditor(); return _visible(sel); };
  if(window.matchMedia('(min-width:901px)').matches){
    steps.push(
      {element:inArena('#editor'),popover:{title:'The code editor',description:'Write your code here, not in the chat. It starts closed: open or close it with ▤ Editor at the top, and Ekalavya tells you when you need it. It colours the code and keeps the indentation for you. Drag the line between the chat and the editor to make either side bigger.'}},
      {element:inArena('.edtoolbar .run'),popover:{title:'▶ Run — try it',description:'Runs your code and shows the output, or the error message, just below. Read the error, fix, Run again — that is how everyone codes.'}},
      {element:inArena('.edtoolbar .submit'),popover:{title:'✓ Submit code',description:'When it works, send it to Ekalavya to be graded. Short answers and questions still go in the chat.'}},
      {element:inArena('.edtoolbar .labs'),popover:{title:'Labs',description:'Small projects of a few files, like a real interview round: find a bug, build a feature, or do a timed take-home.'}},
      {element:inArena('.modelaunch'),popover:{title:'Choose a mode',description:'Daily practice, mock interviews, rapid recall and more. The ? guide explains each one.'}});
  } else {
    steps.push({popover:{title:'The code editor',description:'In Practice, tap ▤ Editor at the top to open the code editor. Write your code there, ▶ Run shows its output or the error, ✓ Submit code sends it for grading. Labs, there too, has small projects of a few files, like a real interview round.'}});
  }
  if(_visible('.helpbtn')) steps.push({element:_visible('.helpbtn'),popover:{title:'Help is always here',description:'Press ? any time to replay this tour or read the guide to every button and mode.'}});
  if(!steps.length) return;
  window.driver.js.driver({showProgress:true,steps,popoverClass:'ek-tour',
    nextBtnText:'Next',prevBtnText:'Back',doneBtnText:'Got it'}).drive();
}
// The full guide: every section, the Arena controls and the modes, in one panel.
function openGuide(){
  document.querySelectorAll('.helpbtn').forEach(b=>b.classList.remove('pulse'));
  try{ localStorage.setItem('ek_tour_seen','1'); }catch(e){}
  let ov=document.getElementById('guideov');
  if(!ov){
    const row=(t,d)=>'<div class="gd-row"><b>'+t+'</b><span>'+d+'</span></div>';
    ov=document.createElement('div'); ov.id='guideov'; ov.className='guide-ov';
    ov.onclick=e=>{ if(e.target===ov) closeGuide(); };
    ov.innerHTML='<div class="guide-card" role="dialog" aria-label="How to use Ekalavya">'+
      '<button class="gd-x" onclick="closeGuide()" aria-label="Close">×</button>'+
      '<h2>How to use Ekalavya</h2>'+
      '<p class="gd-lead">Ekalavya is your tutor. It teaches, then tests you, and remembers what you know. '+
      'You can also just ask it in the chat, for example “what does the Gauntlet do?”</p>'+
      '<button class="gd-tour" onclick="closeGuide();showView(\'tree\');setTimeout(startTour,400)">▶ Replay the tour</button> '+
      '<button class="gd-tour" onclick="closeGuide();playStory()">◈ The story of Ekalavya</button>'+
      '<h3>Sections</h3>'+
      row('Arena (Practice on phones)','Where you train: chat with Ekalavya, write code, answer drills.')+
      row('New session','Start fresh by picking a topic from your map or a mode.')+
      row('Chats','Your past sessions; open one to continue.')+
      row('Forest Map (Forest on phones)','Your skill map. Each grove is a topic; trees grow as you master it. Tap a grove to see what is inside.')+
      row('Feed','Short cards from the videos, papers and posts you follow. Press Test me to answer one question; get it right and the topic grows on your map.')+
      row('Your Path (under More on phones)','What you follow, your projects, and what comes next. Follow a YouTube channel or playlist, a course (its lectures stay in order), a blog, a subreddit, an X account or a paper topic here. Your Now topics come first. Press Practise beside a project to be tested on your own code: explain it, find a planted bug in a copy, rebuild a part, or defend it as in an interview.')+
      row('What you’ve learned from (linked from Feed and Your Path)','Say what you already watched or read, what you took from it and what lost you. Ekalavya reads it too, tells you what you missed or misread, and gives you a short test. What was unclear goes into your reviews and moves helpful things up your Path. Only the test raises your level.')+
      row('Papers (under More on phones)','New research on what you are learning, in any subject, each with a picture and why it is there. Older papers say whether to read or skip them. Open one to get a one-minute version, tap any underlined word for its meaning, or highlight anything and ask.')+
      row('Open source (under More on phones)','Real issues in well-known projects, matched to your topics. You write the fix and Ekalavya guides you: understand it, see it fail, write a test, fix it, prepare the pull request. You send it yourself. Merged work counts on your Forest Map and can go on a public page you turn on.')+
      row('Library','Lessons, code, diagrams and scenes Ekalavya saved for you.')+
      row('Priorities','Which topics to work on now, next and later.')+
      row('Overview (Progress on phones)','Level, streak, goals and how much you have improved.')+
      row('Profile','What Ekalavya knows about you. You can edit it.')+
      row('Settings','AI provider, reminders and other preferences.')+
      '<h3>In the Arena</h3>'+
      row('Mode button (◈ Daily practice ▾)','Choose what kind of session to run. The modes are listed below.')+
      row('Editor / Canvas','The Editor starts closed: open it with ▤ Editor at the top when you need to write code. Write code there, not in the chat: it colours the code and keeps the indentation. Drag the line between chat and editor to resize them. The Canvas shows diagrams and interactive scenes.')+
      row('▶ Run','Runs your code and shows the output or the error just below. Fix and Run again until it works.')+
      row('✓ Submit code','Sends your code to Ekalavya to be graded.')+
      row('↻ New','Starts a new session in the same mode.')+
      row('Timer','An optional focus timer. It never ends the session by itself.')+
      row('Cheat penalty','When on, pasting in a finished solution (in the chat, the editor or a timed lab) costs you XP and your streak.')+
      row('End session','Ends the session. Ekalavya sums up and saves your progress.')+
      row('↶ Rewind','Removes the last exchange so you can try again.')+
      row('📎 Attach','Give Ekalavya a PDF, notes, code, data or a picture to read.')+
      row('Questions before running a command','Ekalavya asks before it runs most commands or downloads anything. Nothing happens until you say yes.')+
      '<h3>Online tests</h3>'+
      '<p class="gd-lead">The timed test a company sends before an interview, as on HackerRank, CodeSignal, Codility, HackerEarth or Mettl. Open <a href="/test">Online test</a> here or from New session.</p>'+
      row('Choosing one','Pick the kind that matches your invitation, or enter its times and questions under “My invitation says…”. “Surprise me” hides the format until the clock starts.')+
      row('Languages','Python, Java, C++ or JavaScript, chosen for each question under the editor. Each language keeps its own draft. SQL questions stay SQL.')+
      row('During the test','Run tries the examples, Submit runs hidden cases. Ekalavya does not help until it is over.')+
      row('Afterwards','You see your score, where points were lost and a good solution. Then Ekalavya goes through it with you, and the topics come back in your reviews.')+
      row('New questions','Ekalavya writes more when you ask for them on that page, or when a kind runs low. Each is tried out first and solved by a second model. If one still seems wrong, say so under its result and it is never asked again.')+
      '<h3>Labs</h3>'+
      '<p class="gd-lead">Small projects of a few files, like a real interview round. Open them with <b>Labs</b> above the editor, or from New session. You can also ask in the chat, for example “give me a debugging lab”.</p>'+
      row('Finding one','Search by firm, topic or kind, or use the filters. Some labs say which firms were reported to ask rounds like them.')+
      row('Working on it','Read the brief, change the files, and press ▶ Run tests as often as you like. Your changes save as you type.')+
      row('Submit','Also runs hidden checks you cannot see beforehand, then Ekalavya reviews your work.')+
      row('Timed round','Starts from the untouched files with a clock, like the real thing. When the time is up, your work is submitted for you.')+
      row('More','Hints, what you changed, new or renamed files, and starting over.')+
      '<h3>Modes</h3>'+MODES.map(m=>row(m.t,m.d)).join('')+
      '<h3>Words you will see</h3>'+
      row('Grove / pillar','A topic area on your map, such as Python Fundamentals.')+
      row('XP, level and streak','You earn XP for real practice; the streak counts days in a row.')+
      row('Reviews due','Things you learned before that are due for a quick refresh, so you don\'t forget them.')+
      '</div>';
    document.body.appendChild(ov);
  }
  ov.classList.add('on'); ov.querySelector('.gd-x').focus({preventScroll:true});
}
function closeGuide(){ const ov=document.getElementById('guideov'); if(ov) ov.classList.remove('on'); }

/* ===== celebration moments (template §5): level-up ceremony + achievement toast =====
   The app exposes level + streak; we mirror the dashboard's achievement rules client-side
   and fire a moment the first time the level rises or a new achievement is earned. Prior
   state is remembered in localStorage so a moment fires once, not on every refresh. */
function rankTitle(l){const T=[[17,'Unwavering, like Ekalavya'],[12,'Tireless in the forest'],[8,'Devoted to the practice'],[5,'Committed to the bow'],[3,'A regular at the clearing'],[1,'Seeker at the forest\'s edge']];
  for(const [t,n] of T) if(l>=t) return n; return 'Seeker at the forest\'s edge';}
function earnedAchievements(s){
  const a=[];
  if(s.streak>=3) a.push(['On Fire','A 3-day streak — the string stays warm.']);
  if(s.streak>=7) a.push(['Week Warrior','Seven days unbroken.']);
  if(s.streak>=30) a.push(['Unbroken','A 30-day streak. The forest remembers.']);
  if(s.level>=5) a.push(['Committed','Reached level 5 through steady practice.']);
  if(s.level>=10) a.push(['Steadfast','Reached level 10. Showing up is the whole art.']);
  return a;
}
function showAchievement(name, desc){
  document.getElementById('achname').textContent=name;
  document.getElementById('achdesc').textContent=desc;
  const t=document.getElementById('achtoast'); t.classList.add('on');
  clearTimeout(t._off); t._off=setTimeout(()=>t.classList.remove('on'),4200);
}
function _ceremonyRays(){ const g=document.getElementById('ceremonyrays'); if(g.childElementCount) return;
  const SVGNS='http://www.w3.org/2000/svg';
  for(let i=0;i<40;i++){ const a=i*9*Math.PI/180, x2=100+96*Math.cos(a), y2=100+96*Math.sin(a);
    const l=document.createElementNS(SVGNS,'line'); l.setAttribute('x1',100);l.setAttribute('y1',100);
    l.setAttribute('x2',x2.toFixed(1));l.setAttribute('y2',y2.toFixed(1)); g.appendChild(l);} }
function showCeremony(level){
  _ceremonyRays();
  document.getElementById('cerlvl').textContent='RANK '+level;
  document.getElementById('certitle').innerHTML='You are now <b>'+rankTitle(level)+'</b>';
  const box=document.querySelector('#ceremony .ccontent'); box.classList.remove('bloom'); void box.offsetWidth; box.classList.add('bloom');
  document.getElementById('ceremony').classList.add('on');
}
function dismissCeremony(){ document.getElementById('ceremony').classList.remove('on'); }
const GRADED_MODES=['mock','takehome','aiinterview','gauntlet','blitz','boss'];   // the same list as _GRADED_MODES
let _celebReady=false;   // don't fire on the very first load (that's the returning state, not a change)
function celebrate(s){
  const prevLvl=parseInt(localStorage.getItem('ek_lvl')||'0',10);
  const prevAch=JSON.parse(localStorage.getItem('ek_ach')||'[]');
  const nowAch=earnedAchievements(s).map(a=>a[0]);
  const prevXp=parseInt(localStorage.getItem('ek_xp')||'0',10);
  if(_celebReady){   // one moment at a time: level-up > new achievement > an ordinary win
    if(s.level>prevLvl){   // never over the screen in the middle of a round
      if(GRADED_MODES.includes(document.getElementById('mode').value) && document.body.dataset.view==='practice') showAchievement('Level '+s.level,'You are now '+rankTitle(s.level)+'.');
      else showCeremony(s.level); }
    else { const fresh=earnedAchievements(s).find(a=>!prevAch.includes(a[0]));
      if(fresh) showAchievement(fresh[0], fresh[1]);
      else if(s.xp>prevXp) winPulse(s.xp-prevXp);   // a FELT moment for every real win
    }
  }
  localStorage.setItem('ek_lvl', s.level); localStorage.setItem('ek_ach', JSON.stringify(nowAch));
  localStorage.setItem('ek_xp', s.xp);
  _celebReady=true;
}
function winPulse(amt){
  const p=document.getElementById('winpulse'); if(!p) return;
  p.querySelector('.wp-n').textContent='+'+amt+' XP';
  p.classList.remove('on'); void p.offsetWidth; p.classList.add('on');
  clearTimeout(p._off); p._off=setTimeout(()=>p.classList.remove('on'),1400);
}
function showReclaim(amt){ const r=document.getElementById('reclaim');
  document.getElementById('reclaimn').textContent="+"+amt+" XP restored"; r.classList.add('on');
  clearTimeout(r._off); r._off=setTimeout(()=>r.classList.remove('on'),2800); }
function flagCheat(reason){
  // NEVER wipe the editor — the learner's work always stays. Only called when the penalty is on:
  // with it off, nothing is checked at all.
  fetch('/api/penalise',{method:'POST'}).then(r=>r.json()).then(d=>{
    document.getElementById('deathsub').innerHTML =
      reason+". Streak broken. <span class='dim'>Your code is untouched.</span>";
    document.getElementById('deathmerit').textContent = "−"+d.lost+" XP";
    setHud(d.stats); document.getElementById('death').classList.add('on');
  });
}
function dismissDeath(){ document.getElementById('death').classList.remove('on'); }
function updatePenaltyBtn(){ const b=document.getElementById('penaltybtn');
  b.textContent = deathOnCheat ? 'Cheat penalty: on' : 'Cheat penalty: off'; b.classList.toggle('armed', deathOnCheat); }
function togglePenalty(){ deathOnCheat=!deathOnCheat; updatePenaltyBtn();
  fetch('/api/settings',{method:'PUT',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({death_on_cheat:deathOnCheat})}).catch(()=>{}); }

function el(cls){const d=document.createElement('div');d.className=cls;return d;}
const WELCOME_HTML=document.getElementById('arenawelcome') ? document.getElementById('arenawelcome').outerHTML : '';
function clearWelcome(){ const w=document.getElementById('arenawelcome'); if(w) w.remove();
  const th=document.getElementById('onbthreshold'); if(th) th.remove(); }  // threshold recedes once teaching begins
function showWelcome(sub){ const l=document.getElementById('log'); if(!document.getElementById('arenawelcome')) l.insertAdjacentHTML('afterbegin', WELCOME_HTML);
  const st=window._lastStats;   // returning learner → a warm, personalised greeting
  if(st && (st.streak>0 || st.level>1)){
    const t=document.querySelector('#arenawelcome .aw-title'); if(t) t.textContent='Welcome back';
    const s2=document.getElementById('awsub');
    if(s2) s2.textContent=(st.streak>0?('Your '+st.streak.toLocaleString()+'-day streak is going. '):'')+'Type below to begin, or start a session.';
  }
  const bb=document.getElementById('awbegin'); if(bb) bb.textContent = mode==='onboard' ? 'Begin onboarding' : 'Start a session';
  // No ratings exist before onboarding, so "my weakest spot" means nothing yet: grey it out, say why.
  const pk=document.querySelector('#arenawelcome .aw-pick');
  if(pk){ pk.disabled=!!window._firstRun;
    pk.textContent='◎ Ekalavya picks my weakest spot'+(window._firstRun?' · after onboarding':'');
    pk.title=window._firstRun?'Unlocks once onboarding is done: Ekalavya has to learn where you stand first.':''; }
  const rv=document.querySelector('#arenawelcome .aw-review');
  if(rv){ const n=(window._reviews||{}).count||0; rv.hidden=!n || !!window._firstRun || mode==='onboard';
    rv.textContent='⟳ '+reviewsLine(); }
  if(mode==='onboard' && !sub){ const s=document.getElementById('awsub');
    if(s) s.textContent='Press Begin onboarding, or just say hello below.'; }
  if(sub){ const s=document.getElementById('awsub'); if(s) s.textContent=sub; } }
function addMsg(role, html, old){   // old: from a reopened chat, so it does not arrive
  clearWelcome();
  const m=el('msg '+role); const who=el('who'); who.textContent = role==='you'?'you':'Ekalavya';
  const body=el('body'); body.innerHTML=html; m.appendChild(who); m.appendChild(body);
  document.getElementById('log').appendChild(m); scroll(); if(!old) arrive(m); return body;
}
function scroll(){const l=document.getElementById('log'); l.scrollTop=l.scrollHeight;}
function scrollToLatest(){ const l=document.getElementById('log'); l.scrollTo({top:l.scrollHeight,behavior:_smooth()}); }
/* Show the scroll-to-latest FAB only when the learner has scrolled meaningfully up from the
   bottom (mobile chat pattern). Wired once; cheap scroll listener. */
(function(){
  const l=document.getElementById('log'), fab=document.getElementById('scrolllatest');
  if(!l || !fab) return;
  function upd(){
    const gap = l.scrollHeight - l.scrollTop - l.clientHeight;
    const away = gap > 120;
    fab.hidden = !away;
    fab.classList.toggle('show', away);
  }
  l.addEventListener('scroll', upd, {passive:true});
  window.addEventListener('resize', upd);
})();
// Typeset LaTeX math (\(…\) inline, $$…$$ / \[…\] display; single $ stays a dollar sign) with KaTeX — the tutor teaches
// math/stats/ML, so equations must render, not show as raw source. Skips code/pre so a '$'
// in code isn't mangled. Works on a detached element (KaTeX walks text nodes).
function typesetMath(el){
  if(!el || !window.renderMathInElement) return;
  try{ renderMathInElement(el, {delimiters:[
    {left:'$$',right:'$$',display:true}, {left:'\\[',right:'\\]',display:true},
    {left:'\\(',right:'\\)',display:false}
  ], throwOnError:false, ignoredTags:['script','noscript','style','textarea','pre','code']}); }catch(e){}
}
// Sanitize + parse markdown, degrading gracefully if a vendored lib failed to load
// (offline / blocked): fall back to escaped plain text rather than throwing and blanking the
// message. marked+DOMPurify are required; hljs/mermaid/katex already degrade via try/catch.
function safeMd(text){
  if(typeof marked==='undefined' || typeof DOMPurify==='undefined'){
    return '<pre class="md-fallback">'+esc(text||'')+'</pre>';
  }
  try{
    // Set LaTeX aside before markdown runs: marked would eat the backslash in \( \) and \[ \]
    // and read _ and * inside an equation as emphasis. Code spans and fences are left alone.
    const math=[];
    const kept=String(text||'').split(/(```[\s\S]*?```|`[^`\n]*`)/g).map((part,i)=> i%2 ? part :
      part.replace(/\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)/g, m=>'EKMATH'+(math.push(m)-1)+'X')).join('');
    const html=marked.parse(kept).replace(/EKMATH(\d+)X/g, (_,n)=>esc(math[+n]));
    return DOMPurify.sanitize(html);
  }
  catch(e){ return '<pre class="md-fallback">'+esc(text||'')+'</pre>'; }
}
// ```scene fenced JSON blocks become live interactive scenes (engine loads as a module, so wait for it).
function hydrateScenes(root){
  if(!root.querySelector('code.language-scene')) return;
  const run=()=>window.EkScene.hydrate(root).then(()=>markSavedScenes(root));
  if(window.EkScene) run(); else window.addEventListener('ekscene:loaded',run,{once:true});
}
// "✎ Change" on a scene step: compose an ordinary chat message (with the current spec) and send it like any typed turn.
function registerSceneEdit(){
  window.EkScene.onEditRequest=function(r){
    const n=r.stepIndex+1;
    const msg='Please change step '+n+(r.stepCaption?' ("'+r.stepCaption+'")':'')+' of the scene above: '+r.request+
      '. Reply with the full revised scene.\n\n```scene\n'+JSON.stringify(r.spec,null,1)+'\n```';
    document.getElementById('chatin').value=msg;
    sendChat();
  };
}
if(window.EkScene) registerSceneEdit(); else window.addEventListener('ekscene:loaded',registerSceneEdit,{once:true});
// A learner's own bubble shows a short note instead of the scene spec a change request carries
// (the tutor still receives the full spec); otherwise their message would render as a live player.
function renderYou(text){ return renderMd(text.replace(/```scene[\s\S]*?```/g,'*(scene attached)*')); }
function renderMd(text){
  const html = safeMd(text);  // never trust model output in the DOM; degrades to escaped text
  const tmp=document.createElement('div'); tmp.innerHTML=html;
  tmp.querySelectorAll('pre code').forEach(c=>{
    if(c.className.includes('mermaid')||c.className.includes('language-mermaid')){
      const d=el('mermaid'); d.textContent=c.textContent; c.closest('pre').replaceWith(d);
    } else if(!c.className.includes('language-scene')){ try{hljs.highlightElement(c);}catch(e){} }
  });
  typesetMath(tmp);  // render any LaTeX before returning the HTML
  // [[show:editor]] etc. → a "Show me" button that highlights that part of the screen (outside code only)
  return tmp.innerHTML.split(/(<code[\s\S]*?<\/code>)/).map((part,i)=> i%2 ? part :
    part.replace(/\[\[end:session\]\]/g,'').replace(/\[\[show:([a-z]+)\]\]/g,(m,k)=> SHOW_ME[k]
      ? "<button type='button' class='showme' onclick=\"showMe('"+k+"')\">☞ Show me: "+SHOW_ME[k][1]+"</button>" : '')).join('');
}
// Parts of the screen the tutor can point at with [[show:name]]: [selector, label, what it is for].
const _NAV=r=>'#prail [data-rail="'+r+'"], #mnav [data-rail="'+r+'"]';
const SHOW_ME={
  editor:['#editor','the code editor','Write your code here, not in the chat. It colours the code and keeps the indentation.'],
  run:['.edtoolbar .run, #exruntests','▶ Run','Runs your code and shows the output, or the error, just below. Fix and Run again.'],
  submit:['.edtoolbar .submit, #exsubmit','✓ Submit code','When your code works, this sends it to Ekalavya to be graded.'],
  mode:['.hdr-mode, .modelaunch','the mode picker','Choose the kind of session: daily practice, a mock interview, rapid recall and more.'],
  chat:['#chatin','the chat box','Type your answers and questions here.'],
  attach:['#attachbtn','📎 Attach','Attach a PDF, notes, code, data or a picture for Ekalavya to read.'],
  newsession:['#prail .rail-new','New session','Start a fresh session on a topic or in a mode.'],
  chats:['#prail .rail-chats, #chatsbtn','Chats','Your past sessions. Open one to carry on where you left off.'],
  map:[_NAV('tree'),'the Forest Map','Every topic from your setup. Trees grow as you master them.'],
  labs:['.edtoolbar .labs','Labs','Small projects of a few files, like a real interview round. Pick one and press Start.'],
  feed:[_NAV('feed'),'the Feed','Short cards from what you follow. Press Test me to prove one.'],
  path:[_NAV('path'),'your Path','What you follow, your projects, and what comes next. On a phone it is under More.'],
  library:[_NAV('library'),'the Library','Lessons, code, diagrams and scenes Ekalavya made for you are saved here.'],
  priorities:[_NAV('priorities'),'Priorities','Choose which topics to work on now, next and later.'],
  overview:[_NAV('prog'),'Overview','Your level, streak, goals and how much you have improved.'],
  settings:[_NAV('settings'),'Settings','AI provider, reminders and other preferences.'],
  help:['.helpbtn','? Help','Replay the tour or read the guide to every button and mode.'],
};
function showMe(k){
  const t=SHOW_ME[k]; if(!t) return;
  const inPane=['editor','run','submit','labs'].includes(k);
  if(inPane){
    if(ekMobile()){ document.body.classList.add('ed-open'); document.getElementById('edtoggle').classList.add('on'); }
    else if(document.getElementById('practice').classList.contains('nocode')) toggleEditor();
    document.getElementById('edtoggle').classList.remove('pulse'); showPane('editor');
  }
  setTimeout(()=>{   // after the pane has opened, highlight the element (or show a card if it is off-screen)
    const node=_visible(t[0]), pop={title:t[1].charAt(0).toUpperCase()+t[1].slice(1),description:t[2]};
    window.driver.js.driver({popoverClass:'ek-tour',showButtons:['close']})
      .highlight(node?{element:node,popover:pop}:{popover:pop});
  }, inPane?350:0);
}

function prettyTool(name){
  const M={save_baseline:'Saving your baseline',record_attempt:'Recording the attempt',
    suggest_focus:'Choosing what to practise',review_ai_usage:'Reviewing AI usage',
    run_bash:'Running a command',tavily_search:'Searching the web',tavily_extract:'Reading a page',
    'resolve-library-id':'Finding the docs','query-docs':'Reading the docs',read_file:'Reading a file',
    write_file:'Writing a file',edit_file:'Editing a file',ls:'Listing files',glob:'Finding files',
    grep:'Searching files',run_python:'Running the code',schedule_review:'Planning a review',follow_source:'Adding to your Path',read_source:'Reading what it says',open_source:'Looking at the issue',read_code:'Reading the code',log_learned:'Noting what you learned from',answer_learned:'Marking your answer',write_todos:'Planning',open_exercise:'Preparing the lab'};
  return M[name]||(name.charAt(0).toUpperCase()+name.slice(1)).replace(/[_-]+/g,' ');
}
function addAiMsg(){
  const m=el('msg ai'); const who=el('who'); who.textContent='Ekalavya';
  const trace=document.createElement('details'); trace.className='trace'; trace.style.display='none';
  const sum=document.createElement('summary'); sum.className='tsum'; sum.textContent='working…';
  const tb=el('tbody'); trace.appendChild(sum); trace.appendChild(tb);
  const reply=el('reply'); reply.classList.add('typing');
  reply.innerHTML='<span class="thinking">Ekalavya is thinking<i>.</i><i>.</i><i>.</i></span>';  // replaced by the first words
  m.appendChild(who); m.appendChild(trace); m.appendChild(reply);

  document.getElementById('log').appendChild(m); scroll(); arrive(m);
  return {m,trace,sum,tb,reply,buf:'',steps:0};
}
function traceLine(tb,cls,text){ const d=el('tline '+cls); d.textContent=text; tb.appendChild(d); }
function finalizeMsg(ui){
  ui.reply.classList.remove('typing');
  ui.reply.innerHTML=renderMd(ui.buf||'');  // renderMd already highlights code blocks
  try{ mermaid.run({nodes:ui.reply.querySelectorAll('.mermaid')}); }catch(e){}
  hydrateScenes(ui.reply);
  if(ui.steps>0){ ui.sum.textContent=ui.steps+' step'+(ui.steps>1?'s':'')+' · tap to view'; }
  else { ui.trace.style.display='none'; }
  attachFeedback(ui);
  scroll();
}
// Out-of-band self-check: the turn is already finished (composer free); a moment later we
// fetch the second-model review and, if it flagged anything, append the note to this reply.
// Mirrors the server's worth_checking gate so we don't fire a needless request every turn.
function maybeSelfcheck(ui){
  const reply = ui.buf||'';
  if(!(reply.indexOf('```')>=0 || reply.length>=240)) return;
  const t = thread;                                          // this turn's thread (append to its bubble)
  fetch('/api/selfcheck',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({thread:t})})
    .then(r=>r.json()).then(d=>{
      if(!d || !d.note) return;
      ui.buf += d.note;                                      // keep the bubble's buffer consistent
      // Append only the note: re-rendering the whole reply would wipe a live scene or diagram
      // (and the learner's rotation/slider state) that is already on screen.
      const note=document.createElement('div'); note.innerHTML=renderMd(d.note);
      ui.reply.append(...note.childNodes);
      scroll();
    }).catch(()=>{});                                        // fail-open: no note, never disturb the turn
}
function attachFeedback(ui){
  if(ui.m.querySelector('.fbrow')) return;                 // one prompt per reply
  const row=el('fbrow');
  row.innerHTML='<span class="fblbl">Did that land?</span>'+
    '<button data-r="5" title="yes, helpful" aria-label="helpful">\uD83D\uDC4D</button>'+
    '<button data-r="1" title="not really" aria-label="not helpful">\uD83D\uDC4E</button>';
  row.querySelectorAll('button').forEach(b=>{
    b.onclick=()=>{
      fetch('/api/feedback',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({kind:'drill',rating:+b.dataset.r,mode,thread})});
      row.innerHTML='<span class="fblbl">thanks \u2726</span>'; row.classList.add('done');
      setTimeout(()=>{ row.style.transition='opacity .2s'; row.style.opacity='0';
        setTimeout(()=>row.remove(), 200); }, 900);
    };
  });
  ui.m.appendChild(row); scroll(); arrive(row,4);
}
let _dropApproval=null;   // leaves an approval card unanswered, so its chat asks again when reopened
function askApproval(ui, req){
  return new Promise(resolve=>{
    _dropApproval=()=>{ _dropApproval=null; resolve(); };
    if(!ui.buf) ui.reply.innerHTML='';   // waiting on the learner, not thinking
    ui.trace.style.display='block';
    traceLine(ui.tb,'call','⏸ awaiting approval — '+req.command);
    const card=el('approve'), download=req.tool==='open_exercise';
    card.innerHTML=download ? '<div class="ah">DOWNLOAD THIS FOR THE LAB?</div><div class="acmd"></div><div class="awhy"></div>'+
      '<div class="abtns"><button class="ok">Download</button><button class="no">Not now</button></div>' :
      '<div class="ah">⏻ RUN THIS COMMAND?</div><div class="acmd"></div>'+
      '<div class="awhy"></div><div class="abtns">'+
      '<button class="ok">Approve &amp; run</button><button class="all" title="Run this and every later command in this chat without asking. Blocked commands stay blocked.">Allow all in this chat</button>'+
      '<button class="no">Reject</button></div>';
    card.querySelector('.acmd').textContent=req.command||'(no command)';
    card.querySelector('.awhy').textContent=req.explanation||'';
    ui.m.insertBefore(card, ui.reply); scroll(); arrive(card);
    const finish=async(decision)=>{
      _dropApproval=null; card.remove();
      traceLine(ui.tb,'res',(decision==='reject'?'✗ rejected: ':decision==='approve_all'?'✓ approved (and the rest of this chat): ':'✓ approved: ')+req.command);
      try{
        const res=await fetch('/api/resume',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({thread,mode,decision})});
        await consume(res, ui);
      }catch(e){}
      resolve();
    };
    card.querySelector('.ok').onclick=()=>finish('approve');
    if(!download) card.querySelector('.all').onclick=()=>finish('approve_all');
    card.querySelector('.no').onclick=()=>finish('reject');
  });
}
async function consume(res, ui){
  const reader=res.body.getReader(); const dec=new TextDecoder(); let partial='';
  while(true){
    const {value,done}=await reader.read(); if(done) break;
    partial += dec.decode(value,{stream:true}); const lines=partial.split('\n'); partial=lines.pop();
    for(const line of lines){ if(!line.trim())continue;
      let o; try{o=JSON.parse(line);}catch(e){continue;}
      if(o.t){ clearWelcome(); ui.m.style.display='';
        // text that resumes after a tool call is a new paragraph, not a continuation ("array.Here's…")
        if(ui.afterTool){ ui.afterTool=false; if(ui.buf && !/\s$/.test(ui.buf)) ui.buf+='\n\n'; }
        ui.buf+=o.t; const now=Date.now();
        if(now-(ui._lr||0)>100){ ui._lr=now; ui.reply.innerHTML=safeMd(ui.buf); }
        scroll(); }
      else if(o.tool){ ui.afterTool=true; clearWelcome(); ui.m.style.display=''; ui.steps++; ui.trace.style.display='block';
        traceLine(ui.tb,'call','→ '+prettyTool(o.tool)); ui.sum.textContent=prettyTool(o.tool)+'…'; scroll(); }
      else if(o.result){ traceLine(ui.tb,'res','✓ '+prettyTool(o.result.name)); }
      else if(o.edit){ addEditProposal(ui, o.edit); }
      else if(o.exercise){ if(o.exercise.made){ ui.buf=''; ui.reply.innerHTML=''; }   // what it said while writing the lab gives the bug away
        exOpenBySlug(o.exercise.slug, o.exercise.timed); }
      else if(o.autorun){ ui.afterTool=true; clearWelcome(); ui.m.style.display=''; ui.steps++; ui.trace.style.display='block';
        traceLine(ui.tb,'call',(o.autorun.refused?'✗ not allowed · ':'⚡ ran (auto) · ')+((o.autorun.command||'command').slice(0,80))); ui.sum.textContent=o.autorun.refused?'working…':'ran a safe command…'; scroll(); }
      else if(o.approval){ await askApproval(ui, o.approval); }
    }
  }
}
let queued=null, queuedSubmit=false;
// While the guru is replying the Send button becomes Stop (Esc does the same); a message typed
// meanwhile is still queued with Enter.
function setBusy(on){ const b=document.querySelector('.inbar .send'); if(b){b.classList.toggle('stop',on);b.textContent=on?'■ Stop':'Send';
  b.setAttribute('aria-label',on?'Stop the reply':'Send');} renderTurnCtl(); }
function sendOrStop(){ if(streaming){ cancelStream(); } else { sendChat(); } }
// themed error card (template §5) — "The arrow found no wind" + Retry
function addErrorCard(desc, onRetry){
  clearWelcome();
  const d=el('errcard');
  d.innerHTML='<svg width="40" height="40" viewBox="0 0 24 24" fill="none"><path d="M12 3 L21 20 H3 Z" stroke="#ff5a3c" stroke-width="1.6"/>'+
    '<line x1="12" y1="10" x2="12" y2="14" stroke="#ff5a3c" stroke-width="2" stroke-linecap="round"/><circle cx="12" cy="17" r="1" fill="#ff5a3c"/></svg>'+
    '<div class="ek">◆ something went awry</div><div class="et">The arrow found no wind</div>'+
    '<div class="ed">'+desc+'</div><button>↻ Retry</button>';
  d.querySelector('button').onclick=()=>{ d.remove(); onRetry(); };
  document.getElementById('log').appendChild(d); scroll(); arrive(d); return d;
}
function leaveReply(){
  if(!_leaving) _leaving=new Promise(done=>{ const t=setInterval(()=>{ if(!streaming){ clearInterval(t); _leaving=null; done(); } },30); });
  if(_dropApproval) _dropApproval(); cancelStream(); return _leaving;
}
async function stream(text, code){
  if(streaming){ if(!_leaving) return; const to=thread; await _leaving; if(streaming || thread!==to) return; }
  streaming=true; setBusy(true);
  clearWelcome();   // the reply bubble (with "thinking…") shows at once, even for an opener the guru sends
  const ui=addAiMsg();
  if(document.body.dataset.view==='practice') noteAddress('practice');
  if(turns.length && !turns[turns.length-1].ai) turns[turns.length-1].ai=ui.m;  // pair with its user turn
  let failed=false, aborted=false;
  streamAbort=new AbortController();          // Esc → abort this fetch (server stops on disconnect)
  const lab=await exForChat();                // an open lab: saved first, so the tutor reads what is on screen
  try{
    const res=await fetch('/api/stream',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({thread,mode,text,code:code||undefined,lab:lab||undefined}),signal:streamAbort.signal});
    await consume(res, ui);
  }catch(e){ if(e&&e.name==='AbortError'){ aborted=true; } else { failed=true; } }
  streamAbort=null; streaming=false; setBusy(false);
  if(aborted){                                               // learner pressed Esc — stop cleanly
    if(ui.buf.trim() || ui.steps>0){ ui.m.style.display=''; finalizeMsg(ui);
      const n=el('cancelnote'); n.textContent='◦ stopped'; ui.reply.appendChild(n); }
    else { ui.m.remove(); if(!document.querySelector('#log .msg')) showWelcome(); }
    if(queued && queued.you){ queued.you.remove(); }         // drop the message typed mid-stream, unsent
    queued=null; queuedSubmit=false; renderTurnCtl(); refreshHud(); return;
  }
  if(failed && !ui.buf.trim() && ui.steps===0){             // couldn't reach the guru at all
    ui.m.remove();
    addErrorCard("Couldn't reach Ekalavya. Check your connection and try again.", ()=>stream(text, code));
    return;
  }
  if(!ui.buf.trim() && ui.steps===0){                       // the turn produced nothing (e.g. no provider key)
    ui.m.remove(); showWelcome('Nothing came back — check that a provider key is set, then hit ↻ New.');
  } else { ui.m.style.display=''; finalizeMsg(ui); maybeSelfcheck(ui); nudgeEditor(ui.buf); }
  refreshHud(); recheckFirstRun(); refreshWho();
  pingCanvas();  // if the guru saved a new artifact this turn, surface it in the Canvas
  if(_closeAfterTurn || /\[\[end:session\]\]/.test(ui.buf||'')){ _closeAfterTurn=false; closeSession(); }
  if(queued){ const q=queued; queued=null;                     // a message typed mid-stream
    turns.push(q); attachEdit(q); renderTurnCtl(); stream(q.text); }
  else if(queuedSubmit){ queuedSubmit=false; submitCode(); }   // a code submit clicked mid-stream
}
function cancelStream(){ if(streaming && streamAbort){ streamAbort.abort(); } }

// --- rewind + edit (conversation controls, #36) ---------------------------
// The visible transcript and the server's checkpointed thread are kept in lock-step:
// dropping/editing a turn removes it (and everything after) from both. `turns` records
// one entry per learner turn with handles to its "you" + "ai" bubbles.
function renderTurnCtl(){
  const b=document.getElementById('rewindbtn'); if(!b) return;
  b.hidden = turns.length===0;                       // nothing to rewind yet
  b.disabled = streaming;                            // never rewind mid-reply
}
function attachEdit(turn){
  if(!turn.you || turn.code || turn.you.querySelector('.editbtn')) return;   // code submits: no inline edit
  const btn=document.createElement('button'); btn.type='button'; btn.className='editbtn'; btn.textContent='edit';
  btn.onclick=()=>{ const i=turns.indexOf(turn); if(i>=0) startEdit(i); };   // index resolved live (shifts on rewind)
  turn.you.appendChild(btn);
}
async function truncateServer(keepUserTurns){
  try{ await fetch('/api/truncate',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({thread,mode,keep_user_turns:keepUserTurns})}); }catch(e){}
}
async function rewind(){
  if(streaming || !turns.length) return;
  const last=turns.pop();                            // drop the last exchange from the UI…
  if(last.you) last.you.remove(); if(last.ai) last.ai.remove();
  await truncateServer(turns.length);                // …and from the server thread
  renderTurnCtl();
  if(!last.code){                                    // restore the prior input for a quick redo
    const inp=document.getElementById('chatin');
    inp.value=last.text; inp.style.height='auto'; inp.style.height=Math.min(inp.scrollHeight,150)+'px'; inp.focus();
  }
  if(!turns.length) showWelcome();
}
function startEdit(idx){
  if(streaming) return; const turn=turns[idx]; if(!turn || turn.code) return;   // code submits aren't inline-editable
  const you=turn.you; if(!you || you.classList.contains('editing')) return;
  you.classList.add('editing');
  const body=you.querySelector('.body'); const orig=body.innerHTML;
  body.innerHTML='';
  const ta=document.createElement('textarea'); ta.className='editarea'; ta.setAttribute('aria-label','Edit your message'); ta.value=turn.text;
  const bar=el('editbtns');
  const save=document.createElement('button'); save.className='save'; save.textContent='Re-run';
  const cancel=document.createElement('button'); cancel.textContent='Cancel';
  bar.appendChild(save); bar.appendChild(cancel);
  body.appendChild(ta); body.appendChild(bar); ta.focus();
  cancel.onclick=()=>{ you.classList.remove('editing'); body.innerHTML=orig; };
  save.onclick=async()=>{
    const t=ta.value.trim(); if(!t){ cancel.onclick(); return; }
    // drop this turn and everything after it, on both sides, then re-run from the edit
    for(let i=turns.length-1;i>=idx;i--){ const tt=turns[i]; if(tt.you) tt.you.remove(); if(tt.ai) tt.ai.remove(); }
    turns.length=idx;
    await truncateServer(idx);
    const you=addMsg('you', renderYou(t)).closest('.msg');
    const turn={text:t, you, ai:null}; turns.push(turn); attachEdit(turn); renderTurnCtl();
    stream(t);
  };
}

let _attached=[];  // files uploaded for the next message: {name, path, text_path?}
function _renderAttached(){
  const row=document.getElementById('attachrow');
  row.hidden=!_attached.length;
  row.innerHTML=_attached.map((a,i)=>"<span class='chip"+(a.error?' bad':'')+"'>📎 "+esc(a.name)+(a.error?' — '+esc(a.error):(a.busy?' …':''))+
    "<button aria-label='Remove' onclick='_attached.splice("+i+",1);_renderAttached()'>×</button></span>").join('');
}
function attachFiles(){
  const inp=document.getElementById('attachfile');
  for(const f of Array.from(inp.files||[])){
    const a={name:f.name, busy:true}; _attached.push(a); _renderAttached();
    const fd=new FormData(); fd.append('file', f);
    fetch('/api/upload',{method:'POST',body:fd}).then(r=>r.json()).then(d=>{
      a.busy=false; if(d.ok){ a.path=d.path; a.text_path=d.text_path; } else a.error=d.error||'upload failed';
    }).catch(()=>{ a.busy=false; a.error='upload failed'; }).finally(_renderAttached);
  }
  inp.value='';
}
function _attachNote(){
  const ok=_attached.filter(a=>a.path); if(!ok.length) return '';
  return '\n\n(Attached: '+ok.map(a=>a.path+(a.text_path?' (text: '+a.text_path+')':'')).join(', ')+')';
}
function sendChat(){
  const inp=document.getElementById('chatin');
  if(_attached.some(a=>a.busy)) return;  // wait for uploads to finish
  const note=_attachNote()+_editNote(); const t=(inp.value.trim()||(note?'Please look at the attached file.':''))+note; if(!t.trim())return;
  if(deathOnCheat && CHAT_GUARDED.has(mode) && looksChatPasted(inp.value, biggestChatPaste)){
    flagCheat('A full solution was pasted into the chat'); return;   // the text stays in the box
  }
  biggestChatPaste = 0;
  _attached=[]; _renderAttached();
  inp.value=''; inp.style.height='auto'; const you=addMsg('you', renderYou(t)).closest('.msg');
  const turn={text:t, you, ai:null};
  if(streaming){ queued=turn; return; }   // queue it; it fires (and is tracked) when the current turn ends
  turns.push(turn); attachEdit(turn); renderTurnCtl();
  const code=editorCode();                                  // let the agent see the editor,
  const attach=(code && code!==lastSentCode)?code:null;     // but only when it changed
  if(attach) lastSentCode=code;
  stream(t, attach);
}

function esc(s){ return (s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;'); }
// Run output renders in the editor pane (#edrun, below the code) — it persists across chat
// messages and its body scrolls (max-height) instead of being clipped or lost in the log.
function showRunPane(headHtml){
  const box=document.getElementById('edrun');
  box.innerHTML='<div class="rohead">'+headHtml+'</div>'; box.hidden=false;
  document.getElementById('edtests').classList.remove('hidden');
}
function renderRunPane(r){
  const head = r.ok ? '<span class="ok">▶ ran</span>' : '<span class="bad">▶ exit '+r.exit_code+'</span>';
  let html='<div class="rohead">'+head+' · '+(r.seconds||'0')+'s</div>';
  if(r.stdout) html+='<pre class="rostd">'+esc(r.stdout)+'</pre>';
  if(r.stderr) html+='<pre class="roerr">'+esc(r.stderr)+'</pre>';
  if(/EOFError/.test(r.stderr||'')) html+='<div class="roempty">Your code asked for input(), and there is no one to type here. Put the value in the code instead, for example: name = "Asha"</div>';
  if(!r.stdout && !r.stderr) html+='<div class="roempty">(no output)</div>';
  const box=document.getElementById('edrun'); box.innerHTML=html; box.hidden=false;
  document.getElementById('edtests').classList.remove('hidden');
}
// Parse a run's output into "test arrows" for the .ed-tests panel. Recognises the common
// self-check shapes learners print: "✓/✗ name", "PASS/FAIL: name", "name ... ok",
// assertion lines. Falls back to a single pass/fail from the exit code so the panel is
// always meaningful after a Run.
const ET_PASS='<svg width="12" height="12" viewBox="0 0 24 24" fill="none"><path d="M5 13 l4 4 L19 7" stroke="currentColor" stroke-width="2.8" stroke-linecap="round"/></svg>';
const ET_FAIL='<svg width="12" height="12" viewBox="0 0 24 24" fill="none"><path d="M6 6 l12 12 M18 6 l-12 12" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"/></svg>';
function parseTests(r){
  const out=[]; const lines=((r.stdout||'')+'\n'+(r.stderr||'')).split('\n');
  for(let ln of lines){ const s=ln.trim(); if(!s) continue;
    let m;
    if((m=s.match(/^(?:✓|PASS(?:ED)?[:\s])\s*(.+)$/i))) out.push({pass:true, name:m[1].trim()});
    else if((m=s.match(/^(?:✗|✕|x|FAIL(?:ED)?[:\s])\s*(.+)$/i))) out.push({pass:false, name:m[1].trim()});
    else if((m=s.match(/^(.+?)\s*(?:\.\.\.|:)\s*(ok|pass(?:ed)?)$/i))) out.push({pass:true, name:m[1].trim()});
    else if((m=s.match(/^(.+?)\s*(?:\.\.\.|:)\s*(fail(?:ed)?|error)$/i))) out.push({pass:false, name:m[1].trim()});
    else if(/AssertionError|Traceback|Error:/.test(s) && out.length) out[out.length-1].pass=false;
  }
  if(!out.length) out.push({pass:r.ok, name:r.ok?'code ran without error':'run failed'});
  return out;
}
function renderTests(r){
  const tests=parseTests(r);
  const panel=document.getElementById('edtests'), list=document.getElementById('etlist');
  const passed=tests.filter(t=>t.pass).length;
  list.innerHTML=tests.map(t=>
    '<div class="ed-test '+(t.pass?'pass':'fail')+'"><span class="et-i">'+(t.pass?ET_PASS:ET_FAIL)+
    '</span><span class="et-n">'+esc(t.name)+'</span><span class="et-t">'+(t.pass?'pass':'fail')+'</span></div>').join('');
  document.getElementById('etcount').innerHTML='<b>'+passed+'</b> / '+tests.length+' pass';
  const miss=tests.find(t=>!t.pass);
  document.getElementById('ethint').innerHTML = miss
    ? 'One arrow fell short — <code>'+esc(miss.name)+'</code>. Fix it, then loose again.'
    : (passed>1 ? 'Every arrow struck. Submit when you are ready.' : 'The arrow flew — write a few checks to grade it truly.');
  panel.classList.remove('hidden');
}
async function runCode(){
  if(!editor) return; const code=editor.getValue(); if(!code.trim()) return;
  showRunPane('<span class="dim">▶ running…</span>');
  try{
    const r=await (await fetch('/api/run',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({code})})).json();
    renderRunPane(r); renderTests(r);
  }catch(e){ renderRunPane({ok:false, exit_code:'—', seconds:'0', stderr:"Couldn't reach the sandbox — try again."}); }
}

// ===== Labs: multi-file exercises =====
// One Monaco model per open file (monaco.editor.createModel with a file:///<slug>/<path> Uri),
// editor.setModel on tab switch, saveViewState/restoreViewState per tab. Files autosave to the
// learner's workspace; Run tests runs pytest in the sandbox and lists every test. The scratch
// buffer (its own model) is untouched and comes back with "Scratch editor".
let ex = null;          // the open lab: {slug, title, files, protected, round, hints, tabs:[{path, model, view, saved, mtime, readonly, timer, saving}], active, pastes, marks}
let scratchModel = null, scratchView = null, exBusy = false, exClockTimer = 0, exDiff = null;
const EX_LANG={py:'python',md:'markdown',json:'json',ini:'ini',cfg:'ini',toml:'ini',yaml:'yaml',yml:'yaml',sql:'sql'};
const EX_LOCK='<svg width="11" height="11" viewBox="0 0 24 24" fill="none" aria-label="read-only"><rect x="5" y="11" width="14" height="10" rx="2" stroke="currentColor" stroke-width="2"/><path d="M8 11V8a4 4 0 018 0v3" stroke="currentColor" stroke-width="2"/></svg>';
function exCol(){ return document.querySelector('#practice .col:not(.chat)'); }
function exView(v){ exCol().dataset.ed=v; document.getElementById('practice').classList.toggle('labwide', !!v); if(editor) setTimeout(()=>editor.layout(),60); }   // '' scratch, 'labs' the list, 'lab' one lab
async function exApi(url, opts){
  const r=await fetch(url, opts); const d=await r.json().catch(()=>({}));
  if(!r.ok) throw Object.assign(new Error(d.error||'Something went wrong. Try again.'), {status:r.status, data:d});
  return d;
}
function exJson(method, body, headers){ return {method, headers:Object.assign({'Content-Type':'application/json'}, headers||{}), body:JSON.stringify(body)}; }
function exShowPane(){
  revealRightPane(); showPane('editor');
  if(ekMobile()){ document.body.classList.add('ed-open'); document.getElementById('edtoggle').classList.add('on'); }
}
const EX_KIND={debug:'Find the bug', implementation:'Build it', dsa:'Algorithms', takehome:'Take-home'};
const exMinutes=ms=>{ const m=Math.max(0,Math.ceil(ms/60000)); return m+(m===1?' minute':' minutes'); };
let exFilter='all', exFirm='', exQuery='';
function openLabsFromChooser(){ closeChooser(); showView('practice'); if(ex && ex.round){ exShowPane(); exView('lab'); } else openLabs(); }
// Modes whose work happens in a lab open the labs view by themselves, on the kind that fits.
const LAB_MODES={takehome:'takehome', aiinterview:'all'};
function labsForMode(){
  if(LAB_MODES[mode]){ if(!ex && !ekMobile()){ exFilter=LAB_MODES[mode]; openLabs(); } }   // on a phone it would cover the chat
  else if(!ex) exView('');
}
async function openLabs(){
  exShowPane(); exView('labs');
  const box=document.getElementById('exlist');
  box.innerHTML='<h2 class="exl-h">Labs</h2><p class="exl-sub">Loading…</p>';
  try{ renderLabs(await exApi('/api/ex/catalog')); }
  catch(e){ box.innerHTML='<h2 class="exl-h">Labs</h2><p class="exl-err">'+esc(e.message)+'</p>'; }
}
function renderLabs(labs){
  const box=document.getElementById('exlist');
  const all=labs, firms=[...new Set(all.flatMap(l=>l.reported_at))].sort();
  if(!firms.includes(exFirm)) exFirm='';
  if(exFirm) labs=all.filter(l=>l.reported_at.includes(exFirm));
  const words=(exQuery.toLowerCase().match(/[\p{L}\p{N}_]+/gu)||[]);   // as exercises.search_labs
  labs=labs.filter(l=>{ const text=l.search.split(/[^\p{L}\p{N}_]+/u); return words.every(w=>text.some(t=>t.startsWith(w))); });
  const groups=[['all','All',()=>true]].concat(Object.keys(EX_KIND).map(k=>[k,EX_KIND[k],l=>l.kind===k]), [['mine','Made for you',l=>l.made_for_you]])
    .map(g=>[g[0],g[1],labs.filter(g[2])]).filter(g=>g[0]==='all'||g[2].length);
  if(!groups.some(g=>g[0]===exFilter)) exFilter='all';
  labs=labs.slice().sort((a,b)=>(!!b.round-!!a.round)||(!!b.started-!!a.started));   // what you have begun comes first
  groups.forEach(g=>g[2].sort((a,b)=>(!!b.round-!!a.round)||(!!b.started-!!a.started)));
  const card=l=>{
    const left=l.round ? l.round.deadline*1000-Date.now() : 0, last=l.last_result;
    return '<div class="exl-card'+(l.round?' running':'')+'"><h3>'+esc(l.title)+'</h3>'
      +'<div class="exl-meta">'+esc([EX_KIND[l.kind]||l.kind, 'level '+l.difficulty+' of 5', l.time_limit_min?'about '+l.time_limit_min+' min':'', l.made_for_you?'made for you':''].filter(Boolean).join(' · '))+'</div>'
      +'<p>'+esc(l.summary)+'</p>'
      +(l.concepts.length?'<div class="exl-meta">Practises: '+esc(l.concepts.map(c=>{ const name=c.split(':')[0]; return name.length<12 ? c : name; }).join('; '))+'</div>':'')
      +(l.reported_at.length?'<details class="exl-src"><summary>Like rounds reported at '+esc(l.reported_at.join(', '))+'</summary><p>'+exLinks(l.source)+'</p></details>':'')
      +(l.missing?'<div class="exl-meta exl-last">'+esc(l.missing)+'</div></div>':'')
      +(l.missing?'':(l.round?'<div class="exl-meta exl-last">Timed round: '+(left>0?exMinutes(left)+' left':'time is up, open it to submit')+'</div>'
        :last?'<div class="exl-meta exl-last'+(last.all_passed?' all':'')+'">Last submitted: '+last.passed+' of '+last.total+' checks pass'+(last.timed?', timed':'')+'</div>':''))
      +(l.missing?'':'<div class="exl-acts"><button class="submit" data-act="open" data-slug="'+esc(l.slug)+'">'+(l.started?'Continue':'Start')+'</button>'
      +(l.time_limit_min && !l.round?'<button class="ghost" data-act="timed" data-slug="'+esc(l.slug)+'">Timed round, '+l.time_limit_min+' min</button>':'')
      +(l.started && !l.round?'<button class="ghost" data-act="delete" data-slug="'+esc(l.slug)+'">'+(l.made_for_you?'Delete':'Delete my copy')+'</button>':'')+'</div></div>');
  };
  box.innerHTML='<h2 class="exl-h">Labs</h2>'
    +'<p class="exl-sub">Small projects of a few files each, like a real interview round. Read the code, run the tests, fix or build what fails. Your changes save as you type. '+(mode==='takehome'?'Ekalavya can choose a take-home with you in the chat, or start a timed round here yourself.':mode==='aiinterview'?'Ekalavya can choose one with you in the chat, or start a timed round here yourself. The AI assistant above can see the lab you have open.':'Ask Ekalavya for one on anything you want to practise.')+'</p>'
    +'<input type="search" id="exlsearch" class="exl-search" placeholder="Search labs: a firm, a topic, a kind" aria-label="Search labs" autocomplete="off" value="'+esc(exQuery)+'">'
    +'<div class="exl-filters" role="group" aria-label="Kind of lab">'+groups.map(g=>'<button data-f="'+g[0]+'" aria-pressed="'+(g[0]===exFilter)+'">'+g[1]+' '+g[2].length+'</button>').join('')
      +(firms.length?'<label class="exl-firm">Reported at <select id="exlfirm"><option value="">any firm</option>'+firms.map(f=>'<option'+(f===exFirm?' selected':'')+'>'+esc(f)+'</option>').join('')+'</select></label>':'')+'</div>'
    +'<p class="exl-err" id="exlerr" role="alert" hidden></p>'
    +(groups.find(g=>g[0]===exFilter)[2].map(card).join('') || '<p class="exl-sub" role="status">No lab matches. Try fewer words, or ask Ekalavya to write one for you.</p>')
    +'<button class="ghost" onclick="closeLabs()">'+(ex?'Back to the lab':'Back to the scratch editor')+'</button>';
  box.querySelectorAll('[data-f]').forEach(b=>b.onclick=()=>{ exFilter=b.dataset.f; renderLabs(all); });
  const find=document.getElementById('exlsearch');
  find.oninput=()=>{ exQuery=find.value; const at=find.selectionStart; renderLabs(all); const f=document.getElementById('exlsearch'); f.focus(); f.setSelectionRange(at,at); };
  const firm=document.getElementById('exlfirm'); if(firm) firm.onchange=()=>{ exFirm=firm.value; renderLabs(all); };
  box.querySelectorAll('[data-act]').forEach(b=>b.onclick=()=>labAction(labs.find(l=>l.slug===b.dataset.slug), b.dataset.act, b));
}
function exLinks(text){ return esc(text).replace(/https:\/\/[^\s;]+/g, u=>'<a href="'+u+'" target="_blank" rel="noopener noreferrer">'+u.replace(/^https:\/\/(www\.)?/,'').split('/')[0]+'</a>'); }
function closeLabs(){ exView(ex ? 'lab' : ''); if(editor) setTimeout(()=>editor.layout(),60); }
async function labAction(lab, act, btn){
  const err=document.getElementById('exlerr'), fail=m=>{ err.textContent=m; err.hidden=false; err.scrollIntoView({block:'nearest'}); };
  if(!window.monaco || !editor){ fail('The code editor is still loading. Try again in a moment.'); return; }
  if(act==='delete' && !confirm('Delete your copy of "'+lab.title+'"? Your changes to it will be gone.'+(lab.made_for_you?' It was made for you, so it cannot be started again.':''))) return;
  if(act==='timed' && lab.started && !confirm('A timed round starts from the untouched files, so your current changes to "'+lab.title+'" will be gone. Start the '+lab.time_limit_min+'-minute clock?')) return;
  btn.disabled=true;
  try{
    if(act==='delete'){
      if(ex && ex.slug===lab.slug) await closeExercise(true);
      await exApi('/api/ex/delete', exJson('POST', {slug:lab.slug})); exView('labs'); await openLabs();
    } else if(act==='timed') await startRound(lab.slug);
    else await exOpenBySlug(lab.slug);
  }catch(e){ fail(e.message); }
  finally{ btn.disabled=false; }
}
async function startRound(slug){
  if(ex && !(await closeExercise(ex.slug===slug))) return;   // the same lab: its files are about to be put back
  await openExercise(await exApi('/api/ex/start', exJson('POST', {slug, timed:true})));
}
// Open a lab by name (from the list, or because the tutor opened one). A round the tutor just started
// put the files back to the start, so an open copy of that lab is dropped rather than saved over them.
async function exOpenBySlug(slug, timed){
  if(ex && ex.slug===slug && (!timed || ex.round)){ exShowPane(); exView('lab'); return; }
  const same=ex && ex.slug===slug;
  if(same) await closeExercise(true);
  await openExercise(await exApi('/api/ex/start', exJson('POST', {slug})));
}
async function openExercise(m){
  if(ex && !(await closeExercise())) return;   // switching labs: the old one must save first
  if(!scratchModel) scratchModel=editor.getModel();
  scratchView=editor.saveViewState();
  const d=await exApi('/api/ex/tree?slug='+encodeURIComponent(m.slug));
  m=d.manifest;
  ex={slug:m.slug, title:m.title, files:d.files, minutes:m.time_limit_min, round:m.round, skew:m.now*1000-Date.now(),
      hints:[m.hints_used, m.hints_total], tabs:[], active:null, pastes:{}, marks:{}};
  exShowPane();
  const col=exCol(); exView('lab'); col.classList.toggle('treeopen', !ekMobile());   // phones: the file list is a drawer, closed until asked for
  document.getElementById('extitle').textContent=m.title;
  renderExTree();
  let open=m.open_files, active=m.open_files[0];
  try{ const s=JSON.parse(localStorage.getItem('ek_ex_tabs_'+m.slug)||'null'); if(s && s.open && s.open.length){ open=s.open; active=s.active; } }catch(_){}
  for(const p of open){ if(ex.files.some(f=>f.path===p)) await exOpenFile(p, 0, true); }
  exActivate(ex.tabs.some(t=>t.path===active) ? active : (ex.tabs[0]||{}).path);
  exTick();
}
// Back to the scratch editor. Returns false (and keeps the lab open) if a file could not be saved.
// `discard` drops the open copy without saving, for when the files on disk are being replaced.
async function closeExercise(discard){
  if(!ex){ exView(''); return true; }
  if(discard){ const t=ex.tabs; t.forEach(x=>{ clearTimeout(x.timer); x.readonly=true; }); await Promise.all(t.map(x=>x.saving)); }
  else if(!(await Promise.all(ex.tabs.map(t=>exSave(t)))).every(Boolean)) return false;
  exRemember(); exCloseDiff();
  editor.setModel(scratchModel); if(scratchView) editor.restoreViewState(scratchView);
  editor.updateOptions({readOnly:false, wordWrap:'off'});
  ex.tabs.forEach(t=>t.model.dispose());
  ex=null; exTick(); document.getElementById('exbrief').hidden=true;
  const col=exCol(); exView(''); col.classList.remove('treeopen');
  document.getElementById('exres').classList.add('hidden');
  document.getElementById('exconflict').hidden=true;
  document.getElementById('excmd').hidden=true;
  setTimeout(()=>editor.layout(),60);
  return true;
}
// The page was reloaded in the middle of a timed round: bring it back, the clock is still running.
async function exResumeRound(){
  try{
    const running=(await exApi('/api/ex/catalog')).find(l=>l.round);
    if(running && !ex) await exOpenBySlug(running.slug);
  }catch(_){}
}
async function exStopRound(){
  if(!confirm('Stop the timed round? Nothing is submitted or graded. Your files stay as they are.')) return;
  try{ await exApi('/api/ex/stop', exJson('POST', {slug:ex.slug})); ex.round=null; exTick(); exNote('The round is stopped. Nothing was graded, and your files are still here.'); }
  catch(e){ exNote(e.message); }
}
function exTick(){   // the round's clock, once a second; at zero the work is submitted
  clearTimeout(exClockTimer);
  const box=document.getElementById('exclock'), line=document.getElementById('chooserLabsLine');
  const on=!!(ex && ex.round); box.hidden=!on;
  if(!on){ if(line) line.textContent='Debugging, building, algorithms and take-homes, timed or not'; return; }
  const left=ex.round.deadline*1000-(Date.now()+ex.skew), sec=Math.max(0,Math.ceil(left/1000));
  box.textContent=Math.floor(sec/60)+':'+String(sec%60).padStart(2,'0');
  box.classList.toggle('low', sec<=300);
  if(line) line.textContent='Timed round running: '+ex.title+', '+exMinutes(left)+' left';
  if(left<=0){ if(!exBusy){ exSubmitNow(0); return; } }
  exClockTimer=setTimeout(exTick, 1000);
}
function exMenu(e){
  if(e) e.stopPropagation();
  const menu=document.getElementById('exmenu'), btn=document.getElementById('exmore');
  if(!menu.hidden || !ex){ exMenuClose(); return; }
  const f=ex.files.find(x=>x.path===ex.active), theirs=f && !f.readonly && !f.protected, left=ex.hints[1]-ex.hints[0];
  const items=[
    left>0 && ['Show a hint ('+left+' left)', exHint],
    f && !f.readonly && ['What did I change in this file?', exCompare],
    null,
    ['New file', exNewFile],
    theirs && ['Rename this file', exRenameFile],
    theirs && ['Delete this file', exDeleteFile],
    f && !f.readonly && ['Reset this file', ()=>exReset(ex.active)],
    ['Reset the whole lab', ()=>exReset('')],
    null,
    !ex.round && ex.minutes && ['Start a timed round, '+ex.minutes+' min', ()=>{ if(confirm('A timed round starts from the untouched files, so your current changes will be gone. Start the '+ex.minutes+'-minute clock?')) startRound(ex.slug).catch(x=>exNote(x.message)); }],
    ex.round && ['Stop the round without submitting', exStopRound],
    ['All labs', openLabs],
    ['Close the lab', ()=>closeExercise()],
  ].filter(x=>x!==false && x!==0 && x!==undefined);
  menu.innerHTML=''; 
  items.forEach(it=>{
    if(!it){ menu.appendChild(document.createElement('hr')); return; }
    const b=document.createElement('button'); b.type='button'; b.setAttribute('role','menuitem'); b.textContent=it[0];
    b.onclick=()=>{ exMenuClose(); it[1](); }; menu.appendChild(b);
  });
  menu.hidden=false; btn.setAttribute('aria-expanded','true'); menu.querySelector('button').focus();
}
function exCommand(){ const c=document.getElementById('excmd'); c.hidden=!c.hidden; if(!c.hidden) document.getElementById('excmdin').focus(); if(editor) setTimeout(()=>editor.layout(),60); }
function exMenuClose(){ document.getElementById('exmenu').hidden=true; document.getElementById('exmore').setAttribute('aria-expanded','false'); }
document.addEventListener('click',e=>{ if(!e.target.closest('.ex-morewrap')) exMenuClose(); });
document.getElementById('exmenu').addEventListener('keydown',e=>{
  const all=[...e.currentTarget.querySelectorAll('button')], i=all.indexOf(document.activeElement);
  if(e.key==='ArrowDown'||e.key==='ArrowUp'){ e.preventDefault(); all[(i+(e.key==='ArrowDown'?1:-1)+all.length)%all.length].focus(); }
  else if(e.key==='Escape'){ e.preventDefault(); e.stopPropagation(); exMenuClose(); document.getElementById('exmore').focus(); }
});
async function exHint(){
  try{
    const h=await exApi('/api/ex/hint', exJson('POST', {slug:ex.slug})); ex.hints[0]=h.used;
    exPanel('<div class="ed-tests-h"><span>Hint '+h.used+' of '+h.total+'</span>'+EX_HIDE+'</div><div class="ex-hint">'+esc(h.hint)+'</div>');
  }catch(e){ exNote(e.message); }
}
let exFindTimer=0;
function exFind(){   // the lines that contain the text, in place of the file list
  clearTimeout(exFindTimer);
  const q=document.getElementById('exfind').value.trim(), box=document.getElementById('exfound'), tree=document.getElementById('extree');
  if(q.length<2 || !ex){ box.hidden=true; tree.hidden=false; return; }
  exFindTimer=setTimeout(async()=>{
    try{
      await Promise.all(ex.tabs.map(t=>exSave(t)));
      const rows=await exApi('/api/ex/search?slug='+encodeURIComponent(ex.slug)+'&q='+encodeURIComponent(q));
      if(document.getElementById('exfind').value.trim()!==q) return;
      box.innerHTML=rows.length ? rows.map((r,i)=>'<button data-i="'+i+'"><b>'+esc(r.path)+':'+r.line+'</b>'+esc(r.text)+'</button>').join('') : '<p>Nothing found.</p>';
      box.querySelectorAll('button').forEach(b=>b.onclick=()=>{ const r=rows[+b.dataset.i]; exOpenFile(r.path, r.line).catch(e=>exNote(e.message)); if(ekMobile()) exCol().classList.remove('treeopen'); });
      box.hidden=false; tree.hidden=true;
    }catch(e){ exNote(e.message); }
  },200);
}
async function exReloadTree(){
  const d=await exApi('/api/ex/tree?slug='+encodeURIComponent(ex.slug)); ex.files=d.files; renderExTree();
  document.querySelectorAll('#extree .ext-f').forEach(b=>b.classList.toggle('on', b.dataset.path===ex.active));
}
async function exNewFile(){
  const dir=(ex.active||'').includes('/') && !ex.files.some(f=>f.path===ex.active && (f.protected||f.readonly)) ? ex.active.replace(/[^/]*$/,'') : 'src/';
  const path=(prompt('Name of the new file', dir+'new.py')||'').trim(); if(!path) return;
  if(ex.files.some(f=>f.path===path)){ exOpenFile(path); return; }
  try{ await exApi('/api/ex/file', exJson('PUT', {slug:ex.slug, path, text:''})); await exReloadTree(); await exOpenFile(path); }
  catch(e){ exNote(e.message); }
}
function exDropTab(path){   // the file is gone or replaced on disk: close its tab without saving
  const t=ex.tabs.find(x=>x.path===path); if(!t) return;
  clearTimeout(t.timer); t.saved=t.model.getAlternativeVersionId(); return exCloseTab(path);
}
async function exRenameFile(){
  const from=ex.active, to=(prompt('New name', from)||'').trim(); if(!to || to===from) return;
  const tab=ex.tabs.find(t=>t.path===from);
  try{
    if(tab && !(await exSave(tab))) return;
    await exApi('/api/ex/file/rename', exJson('POST', {slug:ex.slug, path:from, to}));
    await exDropTab(from); await exReloadTree(); await exOpenFile(to);
  }catch(e){ exNote(e.message); }
}
async function exDeleteFile(){
  const path=ex.active; if(!confirm('Delete '+path+'?')) return;
  try{ await exApi('/api/ex/file/delete', exJson('POST', {slug:ex.slug, path})); await exDropTab(path); await exReloadTree(); }
  catch(e){ exNote(e.message); }
}
async function exReset(path){
  if(!confirm(path ? 'Put '+path+' back to how it started? Your changes to it will be gone.' : 'Put every file back to how it started? All your changes, and any files you added, will be gone.')) return;
  const slug=ex.slug;
  try{
    const tabs=ex.tabs.filter(t=>!path || t.path===path);
    tabs.forEach(t=>{ clearTimeout(t.timer); t.saved=t.model.getAlternativeVersionId(); }); await Promise.all(tabs.map(t=>t.saving));
    await exApi('/api/ex/reset', exJson('POST', {slug, path}));
    await exReloadTree();
    for(const t of tabs.slice()){
      if(!ex.files.some(f=>f.path===t.path)){ await exDropTab(t.path); continue; }
      await exLoadFromDisk(t);
    }
    exSetMarks([]); exNote(path ? path+' is back to how it started.' : 'Every file is back to how it started.');
  }catch(e){ exNote(e.message); }
}
async function exLoadFromDisk(tab){
  const d=await exApi('/api/ex/file?slug='+encodeURIComponent(ex.slug)+'&path='+encodeURIComponent(tab.path));
  tab.model.setValue(d.text); clearTimeout(tab.timer); tab.timer=0;
  tab.saved=tab.model.getAlternativeVersionId(); tab.mtime=d.mtime_ns; renderExTabs();
}
async function exCompare(){
  const tab=ex.tabs.find(t=>t.path===ex.active); if(!tab) return;
  try{
    const d=await exApi('/api/ex/starter?slug='+encodeURIComponent(ex.slug)+'&path='+encodeURIComponent(tab.path));
    exCloseDiff();
    const box=document.getElementById('exdiff'); box.hidden=false;
    const same=d.text===tab.model.getValue();
    document.getElementById('exdiffttl').textContent=tab.path+(same?': no changes yet':': how it started, and yours');
    exDiff=monaco.editor.createDiffEditor(document.getElementById('exdiffed'), {theme:'ek', readOnly:true, automaticLayout:true, minimap:{enabled:false},
      scrollBeyondLastLine:false, fontFamily:"'JetBrains Mono',monospace", fontSize:ekMobile()?16:13, renderSideBySide:box.clientWidth>760});
    exDiff._first=monaco.editor.createModel(d.text, tab.model.getLanguageId());
    exDiff.setModel({original:exDiff._first, modified:tab.model});
    box.querySelector('button').focus();
  }catch(e){ exNote(e.message); }
}
function exCloseDiff(){
  document.getElementById('exdiff').hidden=true;
  if(exDiff){ const d=exDiff; exDiff=null; d.setModel(null); d._first.dispose(); d.dispose(); }
}
// What the tutor is told about the open lab: saved first, then only its name and where the cursor is;
// the server works out what changed.
async function exForChat(){
  if(!ex) return null;
  try{ await Promise.all(ex.tabs.map(t=>exSave(t))); }catch(_){}
  if(!ex) return null;
  const at=editor.getPosition();
  return {slug:ex.slug, active:ex.active||'', line:at?at.lineNumber:1};
}
function exSay(text){   // a message sent on the learner's behalf (they pressed a button that says so)
  const you=addMsg('you', renderYou(text)).closest('.msg'), turn={text, you, ai:null};
  if(streaming){ queued=turn; return; }
  turns.push(turn); attachEdit(turn); renderTurnCtl(); stream(text);
}
function exSubmit(){
  if(!ex || exBusy) return;
  exPanel('<div class="ex-sure"><p>'+(ex.round?'This ends your timed round. ':'')+'Submitting also runs the hidden checks. How sure are you that it is right?</p>'
    +'<div><button class="ghost" data-c="1">Guessing</button><button class="ghost" data-c="2">Pretty sure</button><button class="ghost" data-c="3">Certain</button>'
    +'<button class="ghost" data-c="">Not yet</button></div></div>');
  document.querySelectorAll('#exres [data-c]').forEach(b=>b.onclick=()=>{ if(b.dataset.c) exSubmitNow(+b.dataset.c); else document.getElementById('exres').classList.add('hidden'); });
  document.querySelector('#exres [data-c="2"]').focus();
}
async function exSubmitNow(sure){   // sure 0: the clock ran out
  if(!ex || exBusy) return;
  const slug=ex.slug, title=ex.title, timed=!!ex.round;
  // the cheat penalty covers graded work: a timed round here, as in the drill modes
  const pasted=timed && deathOnCheat && mode!=='aiinterview' && mode!=='onboard' ? ex.tabs.filter(t=>looksPasted(t.model.getValue(), ex.pastes[t.path]||0)).map(t=>t.path) : [];
  exSetBusy(true); exNote((sure?'':'Time is up. ')+'Saving and running every check…');
  let r=null;
  try{
    const saved=(await Promise.all(ex.tabs.map(t=>exSave(t)))).every(Boolean);
    if(!saved && sure){ exNote('Some files could not be saved, so nothing was submitted.'); return; }
    r=await exApi('/api/ex/submit', exJson('POST', {slug}));
  }catch(e){ exNote(e.message+(sure?'':' Press Submit to try again.')); if(!sure && ex) ex.round=null; }
  finally{ exSetBusy(false); }
  if(!r) return;
  if(ex && ex.slug===slug) ex.round=null;
  exTick(); exRenderSubmission(r);
  if(pasted.length) flagCheat('A full solution was pasted into '+pasted[0]);
  const how={0:'time ran out, so I was not asked how sure I was (use 2)',1:'I was guessing (1)',2:'I was pretty sure (2)',3:'I was certain (3)'}[sure];
  exSay('I submitted the lab "'+title+'" (`'+slug+'`)'+(timed?' at the end of a timed round':'')+'. '+r.passed+' of '+r.total+' checks pass. Confidence: '+how+'.'
    +(pasted.length?' (I pasted a full solution into '+pasted.join(', ')+'.)':'')+' Please grade it.');
}
function exRenderSubmission(r){
  const name=t=>(t.id.split('::').slice(1).join(' › ')||t.id).replace(/^test_/,'').replace(/_/g,' ');
  exPanel('<div class="ed-tests-h"><span>Submitted</span><span class="et-count"><b>'+r.passed+'</b> of '+r.total+' pass</span>'+EX_HIDE+'</div>'
    +'<div class="ex-score">'+(r.all_passed?'<b>Every check passes.</b> ':'')+'Visible tests '+r.visible[0]+' of '+r.visible[1]+', hidden checks '+r.hidden[0]+' of '+r.hidden[1]+'. Ekalavya is grading it in the chat.</div>'
    +r.failed.map(t=>{ const hidden=t.id.startsWith('tests_hidden/');
      return '<div class="ed-test ex-test fail"><span class="et-i">'+ET_FAIL+'</span><div class="ex-tb"><span class="et-n">'+esc(name(t))+'</span>'
        +'<span class="ex-file">'+(hidden?'hidden check':esc(t.id.split('::')[0]))+'</span>'+(t.message?'<div class="ex-why">'+esc(t.message)+'</div>':'')+'</div><span class="et-t">fail</span></div>'; }).join('')
    +(r.problem?'<div class="ex-out"><pre>'+esc(r.problem)+'</pre></div>':''));
}
function toggleExTree(){ exCol().classList.toggle('treeopen'); if(editor) setTimeout(()=>editor.layout(),60); }
function renderExTree(){
  const root={dirs:{}, files:[]};
  for(const f of ex.files){
    let node=root; const parts=f.path.split('/');
    for(const dir of parts.slice(0,-1)) node=node.dirs[dir]=node.dirs[dir]||{dirs:{}, files:[]};
    node.files.push(f);
  }
  const pad=depth=>' style="padding-left:'+(10+depth*14)+'px"';
  const html=(node, depth)=>
    Object.keys(node.dirs).sort().map(dir=>'<details open><summary'+pad(depth)+'>'+esc(dir)+'</summary>'+html(node.dirs[dir], depth+1)+'</details>').join('')
    +node.files.map(f=>'<button class="ext-f" data-path="'+esc(f.path)+'"'+pad(depth)+' title="'+esc(f.path)+'">'
      +esc(f.path.split('/').pop())+(f.readonly?EX_LOCK:'')+'</button>').join('');
  const tree=document.getElementById('extree');
  tree.innerHTML=html(root, 0);
  tree.querySelectorAll('.ext-f').forEach(b=>b.onclick=()=>{
    exOpenFile(b.dataset.path).catch(e=>exNote(e.message));
    if(ekMobile()) exCol().classList.remove('treeopen');
  });
}
function exDirty(t){ return t.model.getAlternativeVersionId()!==t.saved; }
function renderExTabs(){
  const names=ex.tabs.map(t=>t.path.split('/').pop());
  const label=(t,i)=>names.indexOf(names[i])!==names.lastIndexOf(names[i]) ? t.path.split('/').slice(-2).join('/') : names[i];
  const bar=document.getElementById('extabs');
  bar.innerHTML=ex.tabs.map((t,i)=>'<span class="ext-tab'+(t.path===ex.active?' on':'')+'" role="tab" tabindex="0" aria-selected="'+(t.path===ex.active)+'" data-path="'+esc(t.path)+'" title="'+esc(t.path)+'">'
    +esc(label(t,i))+(t.readonly?EX_LOCK:'')+(exDirty(t)?'<span class="ext-dot" title="Not saved yet"></span>':'')
    +'<button class="ext-x" aria-label="Close '+esc(label(t,i))+'">×</button></span>').join('');
  bar.querySelectorAll('.ext-tab').forEach(el=>{
    el.onclick=e=>{ if(e.target.closest('.ext-x')) exCloseTab(el.dataset.path); else exActivate(el.dataset.path); };
    el.onkeydown=e=>{ if(e.key==='Enter'||e.key===' '){ e.preventDefault(); exActivate(el.dataset.path); } };
  });
  const on=bar.querySelector('.ext-tab.on'); if(on) on.scrollIntoView({block:'nearest', inline:'nearest'});
}
async function exOpenFile(path, line, quiet){
  if(!ex) return;
  let tab=ex.tabs.find(t=>t.path===path);
  if(!tab){
    const slug=ex.slug, d=await exApi('/api/ex/file?slug='+encodeURIComponent(slug)+'&path='+encodeURIComponent(path));
    if(!ex || ex.slug!==slug) return;
    const uri=monaco.Uri.parse('file:///'+slug+'/'+path);
    const old=monaco.editor.getModel(uri); if(old) old.dispose();   // a Uri can belong to one model only
    const model=monaco.editor.createModel(d.text, EX_LANG[path.split('.').pop()]||'plaintext', uri);
    tab={path, model, view:null, saved:model.getAlternativeVersionId(), mtime:d.mtime_ns, readonly:d.readonly, timer:0, saving:null};
    model.onDidChangeContent(()=>{ renderExTabs(); clearTimeout(tab.timer); tab.timer=setTimeout(()=>exSave(tab), 800); });
    ex.tabs.push(tab); exMarkModel(tab);
    if(ex.tabs.length>12){ const spare=ex.tabs.find(t=>t.path!==ex.active && t!==tab && !exDirty(t)); if(spare) exCloseTab(spare.path); }
  }
  if(quiet) return;
  exActivate(path);
  exCloseDiff();
  if(line){ editor.revealLineInCenter(line); editor.setPosition({lineNumber:line, column:1}); editor.focus(); }
}
function exActivate(path){
  const tab=ex && ex.tabs.find(t=>t.path===path); if(!tab) return;
  const cur=ex.tabs.find(t=>t.path===ex.active); if(cur && cur!==tab) cur.view=editor.saveViewState();
  ex.active=path;
  const brief=document.getElementById('exbrief'), isBrief=path==='README.md';
  brief.hidden=!isBrief; if(isBrief){ brief.innerHTML=renderMd(tab.model.getValue()); brief.scrollTop=0; }
  if(editor.getModel()!==tab.model){ editor.setModel(tab.model); if(tab.view) editor.restoreViewState(tab.view); }
  editor.updateOptions({readOnly:tab.readonly, wordWrap:tab.path.endsWith('.md')?'on':'off'});
  renderExTabs();
  document.querySelectorAll('#extree .ext-f').forEach(b=>b.classList.toggle('on', b.dataset.path===path));
  exRemember(); setTimeout(()=>editor.layout(),0);
}
async function exCloseTab(path){
  const tab=ex.tabs.find(t=>t.path===path); if(!tab) return;
  if(!(await exSave(tab))) return;   // never drop unsaved work
  const i=ex.tabs.indexOf(tab); ex.tabs.splice(i,1);
  if(ex.active===path){
    const next=ex.tabs[Math.min(i, ex.tabs.length-1)];
    if(next) exActivate(next.path); else { ex.active=null; editor.setModel(monaco.editor.createModel('', 'plaintext')); renderExTabs(); }
  } else renderExTabs();
  tab.model.dispose(); exRemember();
}
function exRemember(){
  if(ex) try{ localStorage.setItem('ek_ex_tabs_'+ex.slug, JSON.stringify({open:ex.tabs.map(t=>t.path), active:ex.active})); }catch(_){}
}
// Saves one tab if it has unsaved changes; resolves true when the disk copy matches the editor.
function exSave(tab, force){
  clearTimeout(tab.timer); tab.timer=0;
  tab.saving=(tab.saving||Promise.resolve()).then(()=>exPut(tab, force));
  return tab.saving;
}
async function exPut(tab, force){
  if(tab.readonly || !exDirty(tab) || !ex) return true;
  const slug=ex.slug, version=tab.model.getAlternativeVersionId();
  try{
    const d=await exApi('/api/ex/file', exJson('PUT', {slug, path:tab.path, text:tab.model.getValue()}, {'If-Match':force||tab.mtime}));
    tab.mtime=d.mtime_ns; tab.saved=version;
    if(ex && ex.slug===slug) renderExTabs();
    return true;
  }catch(e){
    if(e.status===409) exConflict(tab, e.data.mtime_ns);
    else if(e.data && e.data.time_up) exNote(e.message); else exNote('Could not save '+tab.path+': '+e.message);
    return false;
  }
}
function exConflict(tab, mtime){
  const box=document.getElementById('exconflict');
  box.innerHTML='<span>'+esc(tab.path)+' changed on disk since you opened it.</span>'
    +'<button class="ghost" data-act="load">Load the saved version</button><button class="ghost" data-act="keep">Keep mine</button>';
  box.hidden=false;
  box.querySelector('[data-act=keep]').onclick=async()=>{ box.hidden=true; await exSave(tab, mtime); };
  box.querySelector('[data-act=load]').onclick=async()=>{
    box.hidden=true; await exLoadFromDisk(tab);
  };
}
const EX_HIDE='<button type="button" onclick="document.getElementById(\'exres\').classList.add(\'hidden\')">Hide</button>';
function exPanel(html){ const box=document.getElementById('exres'); box.innerHTML=html; box.classList.remove('hidden'); box.scrollTop=0; }
function exNote(text){ exPanel('<div class="ex-note">'+esc(text)+'</div>'); }
function exSetBusy(on){ exBusy=on; ['exruntests','exrunfile','exsubmit'].forEach(id=>document.getElementById(id).disabled=on); }
// Underline, in the learner's own files, the lines the failing tests stopped at.
function exSetMarks(tests){
  if(!ex) return; ex.marks={};
  tests.forEach(t=>[t.crash].concat(t.trace||[]).forEach(l=>{ const f=l && l.path && ex.files.find(x=>x.path===l.path);
    if(f && !f.protected && !f.readonly) (ex.marks[l.path]=ex.marks[l.path]||{})[l.line]=(t.message||'').split('\n')[0]; }));
  ex.tabs.forEach(exMarkModel);
}
function exMarkModel(tab){
  const lines=ex.marks[tab.path]||{};
  monaco.editor.setModelMarkers(tab.model, 'pytest', Object.keys(lines).filter(n=>+n<=tab.model.getLineCount()).map(n=>({startLineNumber:+n, endLineNumber:+n,
    startColumn:tab.model.getLineFirstNonWhitespaceColumn(+n)||1, endColumn:tab.model.getLineMaxColumn(+n), message:lines[n], severity:monaco.MarkerSeverity.Error})));
}
async function exRun(target, test){
  if(!ex || exBusy) return;
  const tab=ex.tabs.find(t=>t.path===ex.active), command=document.getElementById('excmdin').value.trim();
  if(target==='file' && !(tab && tab.path.endsWith('.py'))){ exNote('Open a Python file first, then press Run file.'); return; }
  if(target==='command' && !command) return;
  exSetBusy(true);
  exNote(target==='tests' ? (test?'Saving and running that test…':'Saving and running the tests…') : 'Saving and running '+(target==='command'?command:tab.path)+'…');
  try{
    const saved=(await Promise.all(ex.tabs.map(t=>exSave(t)))).every(Boolean);
    if(!saved){ exNote('Some files could not be saved, so nothing was run.'); return; }
    const r=await exApi('/api/ex/run', exJson('POST', {slug:ex.slug, target, path:target==='file'?tab.path:'', test:test||'', command:target==='command'?command:''}));
    if(r.tests.length) exSetMarks(r.tests.filter(t=>t.outcome!=='passed' && t.outcome!=='skipped'));
    exRenderResult(r, target, command);
  }catch(e){ exNote(e.message); }
  finally{ exSetBusy(false); }
}
const EX_OUTCOME={passed:'pass', failed:'fail', error:'error', skipped:'skipped', 'timed out':'timed out'};
function exTestRow(t){
  const pass=t.outcome==='passed'||t.outcome==='skipped';
  const name=(t.id.split('::').slice(1).join(' › ')||t.id).replace(/^test_/,'').replace(/_/g,' ');
  let more='';
  if(!pass){
    const seen=new Set(), locs=[t.crash].concat(t.trace||[]).filter(l=>l && l.path && ex.files.some(f=>f.path===l.path))
      .filter(l=>{ const k=l.path+':'+l.line; if(seen.has(k)) return false; seen.add(k); return true; });
    more='<div class="ex-why">'+esc((t.message||'').split('\n').slice(0,2).join('\n'))+'</div>'
      +(locs.length?'<div class="ex-locs">'+locs.map(l=>'<button class="ex-loc" data-path="'+esc(l.path)+'" data-line="'+l.line+'">'+esc(l.path)+':'+l.line+'</button>').join('')+'</div>':'')
      +(t.detail?'<details class="ex-detail"><summary>Full details</summary><pre>'+esc(t.detail)+'</pre></details>':'')
      +(t.id.includes('::')?'<div class="ex-rowacts"><button data-again="'+esc(t.id)+'">Run only this test</button>'
        +(ex.round?'':'<button data-ask="'+esc(t.id)+'">Ask Ekalavya about it</button>')+'</div>':'');
  }
  return '<div class="ed-test ex-test '+(pass?'pass':'fail')+'"><span class="et-i">'+(pass?ET_PASS:ET_FAIL)+'</span>'
    +'<div class="ex-tb"><span class="et-n">'+esc(name)+'</span><span class="ex-file">'+esc(t.file)+'</span>'+more+'</div>'
    +'<span class="et-t">'+(EX_OUTCOME[t.outcome]||esc(t.outcome))+'</span></div>';
}
function exRenderResult(r, target, command){
  const box=document.getElementById('exres');
  const out=(r.stdout||'')+(r.stderr?(r.stdout?'\n':'')+r.stderr:'');
  let html='';
  if(r.tests.length){
    const order={failed:0, error:0, 'timed out':0, skipped:1, passed:2};
    const rows=r.tests.slice().sort((a,b)=>order[a.outcome]-order[b.outcome]);
    html='<div class="ed-tests-h"><span>Tests · '+r.seconds+'s</span><span class="et-count"><b>'+r.summary.passed+'</b> of '+r.tests.length+' pass</span>'
      +EX_HIDE+'</div>'
      +rows.map(exTestRow).join('')
      +(r.timed_out?'<div class="ex-note">The run hit its time limit, so it was stopped.</div>':'')
      +'<details class="ex-out"><summary>Full pytest output</summary><pre>'+esc(out)+'</pre></details>';
  } else {
    const head=target!=='tests' && !/^(python3? -m )?pytest\b/.test(target==='command'?command:'') ? (r.ok?'<span class="ok">▶ ran</span>':'<span class="bad">▶ exit '+esc(String(r.exit_code))+'</span>')
      : '<span class="bad">The tests could not run</span>';
    html='<div class="ed-run"><div class="rohead">'+head+' · '+r.seconds+'s<span class="grow"></span>'
      +'<button class="ghost" style="padding:3px 9px;font-size:12px" onclick="document.getElementById(\'exres\').classList.add(\'hidden\')">Hide</button></div>'
      +(out?'<pre class="'+(r.ok?'rostd':'roerr')+'">'+esc(out)+'</pre>':'<div class="roempty">(no output)</div>')+'</div>';
  }
  box.innerHTML=html; box.classList.remove('hidden');
  box.querySelectorAll('[data-again]').forEach(b=>b.onclick=()=>exRun('tests', b.dataset.again));
  box.querySelectorAll('[data-ask]').forEach(b=>b.onclick=()=>{ const t=r.tests.find(x=>x.id===b.dataset.ask);
    exSay('In the lab, the test `'+t.id+'` fails and I am not sure why:\n\n> '+(t.message||t.outcome).split('\n').slice(0,3).join('\n> ')+'\n\nHelp me work it out without giving me the fix.'); });
  box.querySelectorAll('.ex-loc').forEach(b=>b.onclick=()=>exOpenFile(b.dataset.path, +b.dataset.line).catch(e=>exNote(e.message)));
}
window.addEventListener('pagehide',saveScratch);
document.addEventListener('visibilitychange',()=>{ if(document.hidden && ex) ex.tabs.forEach(t=>exSave(t)); });
(function(){const ta=document.getElementById('chatin');
  ta.addEventListener('input',()=>{ta.style.height='auto';ta.style.height=Math.min(ta.scrollHeight,150)+'px';
    if(ta.value.length < biggestChatPaste) biggestChatPaste=0;});   // pasted block deleted → forget it
  ta.addEventListener('paste',e=>{ const n=((e.clipboardData&&e.clipboardData.getData('text'))||'').length;
    if(n>biggestChatPaste) biggestChatPaste=n; });                  // measure only; judged on send
  ta.addEventListener('keydown',e=>{ if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();sendChat();} });
})();
// Single Escape handler with precedence: an OPEN overlay (mode chooser, chat drawer) is
// dismissed first and swallows the key, so Esc never also aborts the in-flight reply. Only when
// nothing is open does Esc cancel a stream (and never while editing a past turn).
document.addEventListener('keydown',function(e){
  if(e.key!=='Escape' || document.querySelector('dialog[open]')) return;   // an open dialog closes itself
  if(document.getElementById('ceremony').classList.contains('on')){ e.preventDefault(); dismissCeremony(); return; }
  const chooser=document.getElementById('chooser-ov');
  // the post-login chooser takes precedence when open — dismiss it and swallow the key so it
  // never also aborts an in-flight reply. Only when it's closed do the other handlers run.
  if(chooser && chooser.classList.contains('on')){ e.preventDefault(); e.stopPropagation(); closeChooser(); return; }
  const modes=document.getElementById('modes'), drawer=document.getElementById('drawer');
  const guide=document.getElementById('guideov'), wrap=document.getElementById('wrapcard');
  if(guide && guide.classList.contains('on')){ e.preventDefault(); closeGuide(); return; }
  if(wrap.classList.contains('on')){ e.preventDefault(); dismissWrap(); return; }
  if(document.getElementById('death').classList.contains('on')){ e.preventDefault(); dismissDeath(); return; }
  if(document.body.dataset.view==='tree' && !document.getElementById('atlasPanel').hidden){ e.preventDefault(); closeAtlasPanel(); return; }
  if(modes && modes.classList.contains('on')){ e.preventDefault(); closeModes(); return; }
  if(drawer && drawer.classList.contains('open')){ e.preventDefault(); closeDrawer(); return; }
  if(streaming && !document.querySelector('.msg.editing')){ e.preventDefault(); cancelStream(); }
});

function flashSubmit(t){ const b=document.querySelector('button.submit'); if(b) b.textContent=t; }
function submitCode(){
  if(!editor) return; const code=editor.getValue().trim(); if(!code)return;
  if(streaming){ queuedSubmit=true; flashSubmit('✓ queued…'); return; }  // sends after the current reply, not silently dropped
  flashSubmit('✓ Submit code');
  const guarded = (mode!=='aiinterview' && mode!=='onboard');  // no anti-cheat in AI-interview or onboarding
  if(guarded && deathOnCheat && looksPasted(code, biggestPaste)){  // penalty on + a big paste dominates → flag, keep the code
    flagCheat('A full solution was pasted into the editor'); return;
  }
  if(guarded && code.length>=80){   // a real answer, not a one-liner
    fetch('/api/reclaim',{method:'POST'}).then(r=>r.json()).then(d=>{  // typed it yourself → reclaim
      if(d.reclaimed>0) showReclaim(d.reclaimed); setHud(d.stats); }).catch(()=>{});
  }
  biggestPaste = 0;
  const msg="Here is my code from the editor:\n```python\n"+code+"\n```";
  const body=addMsg('you','<pre><code class="language-python">'+code.replace(/</g,'&lt;')+'</code></pre>');
  body.querySelectorAll('pre code').forEach(c=>{try{hljs.highlightElement(c);}catch(e){}});  // only the new bubble
  turns.push({text:msg, you:body.closest('.msg'), ai:null, code:true}); renderTurnCtl();  // code submit: no inline edit
  lastSentCode = editor.getValue();   // the agent just saw this code — don't re-attach it next chat
  stream(msg);
}

// --- AI assistant panel (AI-enabled interview mode) ---
let assbusy=false;
function assistFold(btn){ const on=document.getElementById('assistpanel').classList.toggle('folded');
  btn.textContent=on?'Show':'Hide'; btn.setAttribute('aria-expanded',on?'false':'true'); if(editor) setTimeout(()=>editor.layout(),60); }
function applyMode(){  // show the AI-assistant drawer only in aiinterview mode
  document.getElementById('assistpanel').classList.toggle('hidden', mode!=='aiinterview');
  document.getElementById('resumebar').classList.toggle('hidden', mode!=='onboard');  // résumé upload only during onboarding
  showThreshold();  // the framed "Cross the threshold" intro shows only at the start of onboarding
}
// Onboarding threshold (template C) — a framed "Cross the threshold / प्रवेश" intro at the
// head of the chat when a first-time setup begins. It stays above the log until the guru's
// first message arrives, then recedes (clearWelcome removes it with the welcome block).
function showThreshold(){
  const existing=document.getElementById('onbthreshold'); if(existing) existing.remove();
  const log=document.getElementById('log');
  if(mode!=='onboard' || log.querySelector('.msg')) return;  // only before the first real message
  log.insertAdjacentHTML('afterbegin',
    "<div class='onb-threshold' id='onbthreshold'>"+
    "<div class='onb-eye'>◆ Cross the threshold</div>"+
    "<div class='onb-h'>You stand at the <span class='em'>forest's edge</span>.</div>"+
    "<div class='onb-deva'>प्रवेश · welcome</div>"+
    "<div class='onb-sub'>Before Ekalavya can teach you, it needs to know you: your goal, what you already know, and where you get stuck. Answer a few questions. Nothing here is a test.</div>"+
    "</div>");
}
function uploadResume(){
  const inp=document.getElementById('resumefile'); const hint=document.getElementById('resumehint');
  const f=inp.files&&inp.files[0]; if(!f) return;
  hint.className='resumehint'; hint.textContent='reading '+f.name+'…';
  const fd=new FormData(); fd.append('file', f);
  fetch('/api/upload-resume',{method:'POST',body:fd})
    .then(r=>r.json().then(d=>({ok:r.ok,d})))
    .then(({ok,d})=>{
      if(ok&&d.ok){ hint.className='resumehint ok'; hint.textContent='✓ résumé read ('+d.chars+' chars) — Ekalavya will use it';
        // The tutor checks for a résumé once, at the start: tell it, so an upload mid-onboarding isn't missed.
        if(mode==='onboard' && document.querySelector('#log .msg')){
          const inp2=document.getElementById('chatin'); inp2.value="I've uploaded my résumé — please read it."; sendChat(); } }
      else { hint.className='resumehint bad'; hint.textContent=(d&&d.error)||'could not read that PDF'; }
    })
    .catch(()=>{ hint.className='resumehint bad'; hint.textContent='upload failed — please try again'; })
    .finally(()=>{ inp.value=''; });
}
function addAssist(role, html){
  const d=document.createElement('div'); d.className='am '+role; d.innerHTML=html;
  const log=document.getElementById('asslog'); log.appendChild(d); log.scrollTop=log.scrollHeight; return d;
}
async function sendAssist(){
  const inp=document.getElementById('assin'); const t=inp.value.trim(); if(!t||assbusy)return;
  inp.value=''; addAssist('you', t.replace(/</g,'&lt;'));
  const b=addAssist('bot','<span class="dim">thinking…</span>'); assbusy=true;
  const lab=await exForChat();   // like the assistants in real editors, it can see the open project
  fetch('/api/assist',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({thread,text:t,lab:lab||undefined})})
   .then(r=>r.json()).then(d=>{ b.innerHTML=renderMd(d.reply||'');
     b.querySelectorAll('pre code').forEach(c=>{try{hljs.highlightElement(c);}catch(e){}});
     assbusy=false; document.getElementById('asslog').scrollTop=1e9; })
   .catch(()=>{ b.innerHTML='<span class="dim">assistant unavailable.</span>'; assbusy=false; });
}
document.getElementById('assin').addEventListener('keydown',e=>{if(e.key==='Enter')sendAssist();});

function newSession(){
  mode=document.getElementById('mode').value; thread=crypto.randomUUID(); biggestPaste=0; biggestChatPaste=0; lastSentCode='';
  turns=[]; renderTurnCtl();
  if(streaming) leaveReply();                      // the reply under way belongs to the chat being left
  if(editor) putScratchAside();                    // an open lab file is never touched
  const et=document.getElementById('edtests'); if(et) et.classList.add('hidden');   // drop stale run output
  const er=document.getElementById('edrun'); if(er){ er.hidden=true; er.innerHTML=''; }
  document.getElementById('log').innerHTML=''; document.getElementById('asslog').innerHTML=''; showWelcome();
  showPane('editor');  // a fresh session starts on the editor, not a stale canvas
  applyMode(); syncModeLabel(); labsForMode();
}

// ===== visual game-mode chooser (the modes were buried in a 30px dropdown) =====
// Hand-drawn gold-stroked SVG glyphs (monochrome via currentColor → var(--acc)) — replaces the
// off-brand geometric chars + full-colour emoji with iconography consistent with the app's line art.
function _ekG(inner){ return '<svg class="ekg" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
  +'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+inner+'</svg>'; }
const _EKGLYPH={
 // speech bubble — free chat
 chat:_ekG('<path d="M4 5h16v11H9l-5 4z"/><line x1="8" y1="9" x2="16" y2="9"/><line x1="8" y1="12" x2="13" y2="12"/>'),
 // bow + nocked arrow — the daily draw
 practice:_ekG('<path d="M7 3C13 8 13 16 7 21"/><path d="M7 3C5 6 5 18 7 21"/><line x1="6" y1="12" x2="20" y2="12"/><path d="M20 12l-3-2M20 12l-3 2"/>'),
 // crossed swords — the gauntlet
 gauntlet:_ekG('<path d="M18 4l-9 9M6 4l9 9"/><path d="M4 20l4-4M20 20l-4-4"/><path d="M13 13l3 3M11 13l-3 3"/>'),
 // lightning bolt — blitz
 blitz:_ekG('<path d="M13 2L5 13h6l-2 9 8-11h-6z"/>'),
 // coiled serpent-flame — the boss
 boss:_ekG('<path d="M5 15c0-4 3-6 6-6s5 1.5 5 4-2 3.5-4 3.5-3-1-3-2.5 1-2 2-2"/><path d="M16 9c1.5-1.5 2-3.5 1-5"/><circle cx="9.5" cy="13.5" r=".6" fill="currentColor" stroke="none"/>'),
 // scorecard / clipboard — mock interview
 mock:_ekG('<rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 4V3h6v1"/><line x1="8" y1="10" x2="16" y2="10"/><line x1="8" y1="14" x2="14" y2="14"/>'),
 // node graph — AI-enabled interview
 aiinterview:_ekG('<circle cx="12" cy="5" r="2"/><circle cx="5" cy="18" r="2"/><circle cx="19" cy="18" r="2"/><path d="M11 7l-5 9M13 7l5 9M7 18h10"/>'),
 // document / scroll — take-home
 takehome:_ekG('<path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4"/><line x1="10" y1="12" x2="15" y2="12"/><line x1="10" y1="16" x2="15" y2="16"/>'),
 // war banner on a staff — the interview campaign
 campaign:_ekG('<line x1="6" y1="3" x2="6" y2="21"/><path d="M6 4h11l-2.5 3L17 10H6z"/>'),
 // circling arrow — spaced reviews due
 review:_ekG('<path d="M20 12a8 8 0 1 1-2.34-5.66"/><path d="M20 4v5h-5"/>'),
 // aim/target — Ekalavya picks
 pick:_ekG('<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/><line x1="12" y1="1" x2="12" y2="4"/><line x1="12" y1="20" x2="12" y2="23"/>'),
};
const MODES=[
 {v:'chat',       g:_EKGLYPH.chat,       t:'Free chat',            d:'You set the direction. Ask, learn or plan anything.', c:'peacock'},
 {v:'practice',   g:_EKGLYPH.practice,   t:'Daily practice',       d:'Short drills on your weakest spots.',          c:'teal'},
 {v:'gauntlet',   g:_EKGLYPH.gauntlet,   t:'The Gauntlet',         d:'Rounds that keep getting harder. Lose, learn, try again.',  c:'red'},
 {v:'blitz',      g:_EKGLYPH.blitz,      t:'Rapid recall',         d:'Fast recall against the clock.',                    c:'gold'},
 {v:'boss',       g:_EKGLYPH.boss,       t:'Trial of mastery',     d:'One hard problem in several parts, on a whole topic.', c:'dragon'},
 {v:'mock',       g:_EKGLYPH.mock,       t:'Mock interview',       d:'A realistic loop with an honest scorecard.',        c:'peacock'},
 {v:'aiinterview',g:_EKGLYPH.aiinterview,t:'AI-enabled interview', d:'Graded on how you use the AI, not just the answer.', c:'teal'},
 {v:'takehome',   g:_EKGLYPH.takehome,   t:'Take-home',            d:'A longer, build-something assignment.',             c:'forest'},
 {v:'campaign',   g:_EKGLYPH.campaign,   t:'Interview campaign',   d:'Prep a real role end to end, round by round.',      c:'gold'},
];
const modeName=v=>v==='onboard'?'Onboarding':v==='assess'?'Ability test':(MODES.find(x=>x.v===v)||{t:v||''}).t;
function syncModeLabel(){ const m=MODES.find(x=>x.v===mode); const t=mode==='onboard' ? 'Onboarding' : mode==='assess' ? 'Ability test' : (m && m.t);
  if(t){ document.getElementById('modelabel').textContent=t;
  document.querySelectorAll('.hdr-modelabel').forEach(x=>x.textContent=t); } }  // .hdr-modelabel: the phone ⋯ menu copy  // .hdr-modelabel: the phone ⋯ menu copy
function openModes(){
  document.getElementById('modesgrid').innerHTML = MODES.map(m=>
    `<button class="modetile ${m.c}${m.v===mode?' cur':''}" onclick="pickMode('${m.v}')">`+
    `<span class="mt-g">${m.g}</span><span class="mt-body"><span class="mt-t">${m.t}</span>`+
    `<span class="mt-d">${m.d}</span></span></button>`).join('');
  const ov=document.getElementById('modes');
  // Phones: #modes sits inside the editor slide-over, which is translated off-screen while closed, so a
  // position:fixed child would open off-screen too. Lift it to <body> there. Desktop keeps it in place.
  if(ekMobile() && ov.parentNode!==document.body){ document.body.appendChild(ov); }
  ov.classList.add('on');
}
function closeModes(){ document.getElementById('modes').classList.remove('on'); }
function pickMode(v){
  document.getElementById('mode').value=v; closeModes(); newSession(); }
// P4 post-login chooser — "Constellation of the Archer" (top-level themed overlay, shown on the
// Forest landing for an already-onboarded returning user; first-run users go to onboarding, not here).
function _ekEsc(s){ return String(s==null?'':s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];}); }
function _ekAcc(c){ return {teal:'var(--peacock-bright)',red:'var(--vermilion-glow)',gold:'var(--gold)',dragon:'var(--gold-bright)',peacock:'var(--peacock-bright)',forest:'var(--forest-lit)'}[c] || 'var(--gold)'; }
function _ekKal(){ return '<svg class="ekch-kal tl" viewBox="0 0 16 16" aria-hidden="true"><use href="#ekch-kal"/></svg>'+
  '<svg class="ekch-kal tr" viewBox="0 0 16 16" aria-hidden="true"><use href="#ekch-kal"/></svg>'+
  '<svg class="ekch-kal bl" viewBox="0 0 16 16" aria-hidden="true"><use href="#ekch-kal"/></svg>'+
  '<svg class="ekch-kal br" viewBox="0 0 16 16" aria-hidden="true"><use href="#ekch-kal"/></svg>'; }
// Browser history: the chooser and "what I picked" are separate steps, so Back from a mode or
// grove reopens the chooser, and Forward returns. _ekHistNav is set while replaying a step.
var _ekHistNav=false;
window.addEventListener('popstate', function(e){
  var st=e.state||{}; _ekHistNav=true;
  try{ if(st.ek==='chooser'){ showChooser(); } else { closeChooser(); openAddress(); } }
  finally{ _ekHistNav=false; }
});
function showChooser(){
  var ov=document.getElementById('chooser-ov'); if(!ov) return;
  if(!_ekHistNav){
    var st=history.state||{};
    if(st.ek==='app'){ history.pushState({ek:'chooser'}, ''); } else { history.replaceState({ek:'chooser'}, ''); }
  }
  var g=document.getElementById('chooserModesGrid');
  if(g){
    g.innerHTML = MODES.map(function(m){
      return '<button class="ekch-panel" style="--acc:'+_ekAcc(m.c)+'" onclick="pickChooserMode(\''+m.v+'\')">'+
        _ekKal()+'<span class="ekch-glyph">'+m.g+'</span><span class="ekch-tt">'+_ekEsc(m.t)+'</span>'+
        '<span class="ekch-td">'+_ekEsc(m.d)+'</span></button>'; }).join('')
      + '<button class="ekch-panel ekch-pick" style="--acc:var(--gold-deep)"'+(window._firstRun?' disabled':'')+' onclick="pickChooserMode(\'practice\', PICK_KICKOFF)">'+
        _ekKal()+'<span class="ekch-glyph" style="color:var(--gold)">'+_EKGLYPH.pick+'</span><span class="ekch-tt">Ekalavya picks</span>'+
        '<span class="ekch-td">'+(window._firstRun?'Unlocks after onboarding.':'Ekalavya finds your weakest spot.')+'</span></button>';
  }
  ov.classList.add('on');
  var rvb=document.getElementById('chooserReviews'); if(rvb && !rvb.innerHTML) rvb.hidden=true;
  if(!window._firstRun) loadReviews().then(function(r){
    if(!rvb) return; if(!r.count){ rvb.hidden=true; return; }
    rvb.innerHTML='<span class="ekch-rv-g">'+_EKGLYPH.review+'</span><span>'+reviewsLine().replace(/^[^·]*(?= ·)/,'<b>$&</b>')+'</span><span class="ekch-rv-go">Start reviews →</span>';
    rvb.hidden=false;
  });
  loadChooserCampaigns();  // populate the "resume a campaign" strip (read-only, best-effort)
  // Hide <main> entirely while the chooser is open. The chooser is an opaque, position:fixed
  // overlay that fully covers <main>, so this is invisible — but it STOPS the animated Forest
  // scene (SMIL fireflies/god-rays/mist) from repainting behind the overlay, which was churning
  // the GPU compositor and causing the flicker / "things disappear" on real hardware. Restored in
  // closeChooser (and its callers). display:none = zero rendering for that subtree, guaranteed.
  var _m=document.querySelector('main'); if(_m) _m.style.display='none';
  document.querySelector('header').inert=true; document.getElementById('mnav').inert=true;   // Tab stays on this screen
  var _first=ov.querySelector('.ekch-panel'); if(_first && !ekMobile()) _first.focus({preventScroll:true});
  // Grove chips — real curriculum data, so the map's pillars + progress show here too and update as
  // the curriculum grows. Best-effort: the overlay is already shown; a fetch hiccup just omits chips.
  var box=document.getElementById('chooserGroves'); if(!box) return;
  // Only the groves that matter today: the Now-priority ones, or (when none are set) the few most
  // recently practised. Everything else is one tap away on the map.
  fetch('/api/forest').then(function(r){return r.json();}).then(function(d){
    var groves=(d&&d.groves)||[];
    if(!groves.length){ box.innerHTML=''; return; }
    var all=groves.concat(((d&&d.practised_only)||[]).map(function(p){
      return {pillar:p.pillar, total:0, done:0, priority:p.priority, last_practiced:p.last_practiced}; }));
    var pick=all.filter(function(g){return g.priority==='now';}), lbl='YOUR NOW TOPICS';
    if(!pick.length){
      pick=all.filter(function(g){return g.last_practiced;})
        .sort(function(a,b){return a.last_practiced<b.last_practiced?1:-1;}).slice(0,6);
      lbl='PICK UP WHERE YOU LEFT OFF';
    }
    if(!pick.length){
      pick=groves.filter(function(g){return g.status==='active'||g.status==='unlocked';}).slice(0,6);
      lbl='CHOOSE A TOPIC';
    }
    var lab=document.getElementById('chooserGrovesLbl'); if(lab) lab.innerHTML='◑&nbsp;&nbsp;'+lbl;
    box.innerHTML = pick.map(function(gv){
      var pct=gv.total?Math.round(gv.done/gv.total*100):0;
      // Your Now groves, all equal, in your own order (no grove singled out).
      return '<button class="ekch-chip" style="--p:'+pct+'%" data-pillar="'+_ekEsc(gv.pillar)+'">'+
        '<span>'+_ekEsc(gv.pillar)+'</span>'+
        '<span class="ekch-pct">'+(gv.total?pct+'%':'practised')+'</span><span class="ekch-bar"></span></button>';
    }).join('') + '<button class="ekch-chip ekch-all" type="button">See all '+all.length+' on the map</button>';
    Array.prototype.forEach.call(box.querySelectorAll('.ekch-chip[data-pillar]'), function(b){
      b.addEventListener('click', function(){ pickChooserGrove(b.getAttribute('data-pillar')); });
    });
    box.querySelector('.ekch-all').addEventListener('click', function(){ closeChooser(); showView('tree'); });
  }).catch(function(){});
}
function closeChooser(){ var o=document.getElementById('chooser-ov');
  var wasOpen=o && o.classList.contains('on'); if(o) o.classList.remove('on');
  if(wasOpen && !_ekHistNav){ history.pushState({ek:'app'}, ''); }
  document.querySelector('header').inert=false; document.getElementById('mnav').inert=false;
  var _m=document.querySelector('main'); if(_m) _m.style.display=''; }  // restore the forest/app behind
function pickChooserMode(v, kickoff){
  // Prepare a FRESH session (new thread, cleared log, welcome) and show Practice. Nothing is sent
  // until the learner types or presses the welcome button.
  // Campaign is a long-lived project, but STARTING one stays a conversational intake turn — the
  // agent asks for the role/company/loop itself — so the Campaign tile fires the same generic
  // kickoff as any other mode. Resuming a living campaign is handled by the strip below the grid.
  closeChooser(); document.getElementById('mode').value=v; newSession(); showView('practice');
  // The guru speaks first: send the mode's opener straight away instead of waiting on the welcome.
  if(kickoff){ stream(kickoff); } else { beginSession(); }
}
// From the Practice welcome: same as the chooser's "Ekalavya picks" tile, in the current chat.
function pickWeakest(){ if(streaming) return; document.getElementById('mode').value='practice'; mode='practice';
  applyMode(); syncModeLabel(); stream(PICK_KICKOFF); }
// Settings → Update my onboarding: an onboarding chat that starts from what is already saved
// (the server shows the guru the saved goals, map and priorities) and changes only what the
// learner names. Nothing is set aside up front, so leaving half-way loses nothing.
const UPDATE_KICKOFF="I'd like to update my onboarding: some things have changed.";
function updateOnboarding(){
  document.getElementById('mode').value='onboard'; newSession(); showView('practice'); stream(UPDATE_KICKOFF);
}
const PICK_KICKOFF="Pick my weakest spot right now and work on it with me — teach it first if it's new to me.";
// Spaced reviews due now (GET /api/reviews): a tile in the chooser, a button on the welcome,
// and the target of the reminder email's link (/?reviews=1).
window._reviews={count:0};
function reviewsLine(){ const r=window._reviews, n=r.count, first=r.session||n;
  return n.toLocaleString()+' review'+(n===1?'':'s')+' due · '+(first<n ? 'the first '+first+' take' : 'about')+(first<n ? ' about ' : ' ')+r.minutes+' min'; }
function loadReviews(){
  return fetch('/api/reviews').then(r=>r.json()).then(d=>{ window._reviews=d||{count:0};
    if(document.getElementById('arenawelcome')) showWelcome(); return window._reviews; })
    .catch(()=>window._reviews);
}
function startReviews(){
  const r=window._reviews||{}; if(!r.count) return;
  pickChooserMode('practice', r.kickoff);
}
// Pick a GROVE (pillar) instead of a mode → drill into that grove on the Forest Map (existing flow).
function pickChooserGrove(p){ closeChooser(); showView('tree'); if(typeof showGrove==='function'){ showGrove(p); } }

// --- resume-a-campaign strip (post-login chooser) ---
// A campaign spans many sessions around one real role. STARTING one stays a conversational intake
// turn (the Campaign tile fires the generic kickoff and the agent asks for the role/company/loop),
// so there is no setup form here. This strip only RESUMES a living campaign by re-opening a
// campaign-mode session over its file in workspace/campaigns/ — read-only, best-effort.
function loadChooserCampaigns(){
  var box=document.getElementById('chooserCampList'); if(!box) return;
  box.innerHTML='<div class="ekch-cempty">Reading the war-room…</div>';
  fetch('/api/campaigns').then(function(r){return r.json();}).then(function(list){
    box.innerHTML='';
    if(!list.length){ box.innerHTML='<div class="ekch-cempty">No campaigns yet. Choose <b>Interview campaign</b> above and Ekalavya will set one up with you — it lives on here to resume any time.</div>'; return; }
    var pastShown=false;
    list.forEach(function(c){
      if(c.archived&&!pastShown){
        pastShown=true;
        var h=document.createElement('div'); h.className='ekch-cpast';
        h.textContent='Past campaigns — kept so you can reuse the prep and learn from how they went';
        box.appendChild(h);
      }
      var row=document.createElement('button'); row.className='ekch-camp'+(c.archived?' past':''); row.type='button';
      var g=document.createElement('span'); g.className='ekch-cg'; g.setAttribute('aria-hidden','true'); g.innerHTML=_EKGLYPH.campaign;
      var body=document.createElement('div'); body.className='ekch-cbody';
      var t=document.createElement('div'); t.className='ekch-ct';
      t.textContent=(c.role||'Campaign')+(c.company?(' · '+c.company):'');
      var m=document.createElement('div'); m.className='ekch-cm'; m.textContent='updated '+rel(c.updated);
      body.appendChild(t); body.appendChild(m);
      var st=(c.status||'active').toLowerCase();
      var pill=document.createElement('span'); pill.className='ekch-cpill '+st; pill.textContent=st;
      row.appendChild(g); row.appendChild(body); row.appendChild(pill);
      row.addEventListener('click', function(){ c.archived ? reviewPastCampaign(c.file, c.role, c.company) : resumeCampaign(c.file, c.role, c.company); });
      if(c.archived){ box.appendChild(row); return; }
      var wrap=document.createElement('div'); wrap.className='ekch-crow';
      var cl=document.createElement('button'); cl.type='button'; cl.className='ekch-cclose'; cl.textContent='Close…';
      cl.title='Record how it ended and what you learned, then keep it with your past campaigns';
      cl.addEventListener('click', function(){ closeCampaign(c.file, c.role, c.company); });
      wrap.appendChild(row); wrap.appendChild(cl); box.appendChild(wrap);
    });
  }).catch(function(){ box.innerHTML='<div class="ekch-cempty">Could not load campaigns.</div>'; });
}
function resumeCampaign(file, role, company){
  var msg="Let's resume my interview campaign";
  if(role&&company) msg+=" for the "+role+" role at "+company;
  msg+=". Read /workspace/campaigns/"+file+" and pick up where we left off — remind me where the campaign stands and what's next.";
  closeChooser();
  document.getElementById('mode').value='campaign';
  newSession();
  stream(msg);
  showView('practice');
}

function closeCampaign(file, role, company){
  var msg="I want to close my interview campaign";
  if(role&&company) msg+=" for the "+role+" role at "+company;
  msg+=". Read /workspace/campaigns/"+file+", ask me how it ended (offer, rejected, withdrew or on hold) and what I learned, "
    +"write its Outcome & lessons section, then archive it into /workspace/campaigns/archive/ (never delete anything), "
    +"and ask whether to drop or update the goal it served.";
  closeChooser();
  document.getElementById('mode').value='campaign';
  newSession();
  stream(msg);
  showView('practice');
}
function reviewPastCampaign(file, role, company){
  var msg="Let's look back at my past interview campaign";
  if(role&&company) msg+=" for the "+role+" role at "+company;
  msg+=". Read /workspace/campaigns/"+file+" and its folder, tell me how it ended and the lessons, and what from it I can reuse now.";
  closeChooser();
  document.getElementById('mode').value='campaign';
  newSession();
  stream(msg);
  showView('practice');
}

// --- chats drawer (persistent history) ---
// a stored time (UTC) in the learner's own time: "today 14:05", "yesterday 09:10", "12 Dec 18:30"
function rel(s){
  s=(s||'').replace(' ','T').slice(0,19); if(!s) return '';
  const t=new Date(s.length>10 ? s+'Z' : s+'T00:00:00'); if(isNaN(t)) return s;
  const days=Math.round((new Date(new Date().toDateString())-new Date(t.toDateString()))/864e5), now=new Date();
  const day=days===0?'today':days===1?'yesterday':t.toLocaleDateString(undefined,{day:'numeric',month:'short',year:t.getFullYear()===now.getFullYear()?undefined:'numeric'});
  return s.length>10 ? day+' '+t.toLocaleTimeString(undefined,{hour:'2-digit',minute:'2-digit',hour12:false}) : day;
}
async function loadChats(){
  const box=document.getElementById('chatlist');
  try{
    const r=await fetch('/api/chats'); if(!r.ok) throw 0;
    const l=await r.json();
    box.innerHTML='';
    if(!l.length){ box.innerHTML='<div class="dim" style="padding:14px;font-size:12px">No past chats yet.</div>'; return; }
    for(const c of l){
      const it=el('chatitem'); if(c.thread_id===thread) it.classList.add('active');
      const ci=el('ci'), ct=el('ct'), cm=el('cm');
      ct.textContent=c.title||'(untitled)'; cm.textContent=modeName(c.mode)+' · '+rel(c.updated_at);
      ci.appendChild(ct); ci.appendChild(cm);
      const ed=document.createElement('button'); ed.className='cedit'; ed.title='rename';
      ed.innerHTML="<svg class='bico' viewBox='0 0 24 24' fill='none' aria-hidden='true'><path d='M4 20l1-4L16 5l3 3L8 19z' stroke='currentColor' stroke-width='1.5' stroke-linejoin='round'/><path d='M14 7l3 3' stroke='currentColor' stroke-width='1.5'/></svg>";
      const del=document.createElement('button'); del.className='cedit cdel'; del.title='delete';
      del.innerHTML="<svg class='bico' viewBox='0 0 24 24' fill='none' aria-hidden='true'><path d='M5 7h14M10 7V5h4v2M7 7l1 13h8l1-13' stroke='currentColor' stroke-width='1.5' stroke-linejoin='round'/></svg>";
      it.appendChild(ci); it.appendChild(ed); it.appendChild(del);
      ci.onclick=()=>openChat(c.thread_id);
      ed.onclick=(e)=>{ e.stopPropagation(); renameChat(c.thread_id, c.title); };
      del.onclick=(e)=>{ e.stopPropagation(); deleteChat(c.thread_id, c.title); };
      box.appendChild(it);
    }
  }catch(e){ box.innerHTML='<div class="dim" style="padding:14px">Could not load your chats. Check your connection and open this again.</div>'; }
}
function openDrawer(){ loadChats(); document.getElementById('drawer').classList.add('open'); document.getElementById('drawerscrim').classList.add('open'); }
function closeDrawer(){ document.getElementById('drawer').classList.remove('open'); document.getElementById('drawerscrim').classList.remove('open'); }
async function openChat(id){
  if(streaming) await leaveReply();
  if(document.body.dataset.view!=='practice') railGo('practice');  // opened from the rail on another page
  try{
    const got=await fetch('/api/chats/'+id);
    if(!got.ok){ closeDrawer(); newSession(); noteAddress('practice'); return; }   // deleted, or not yours
    const c=await got.json();
    thread=id; mode=c.mode||mode; lastSentCode=''; document.getElementById('mode').value=mode; applyMode(); syncModeLabel();
    const log=document.getElementById('log'); log.innerHTML=''; turns=[];
    for(const m of (c.transcript||[])){
      const b=addMsg(m.role==='you'?'you':'ai','',true); b.innerHTML=(m.role==='you'?renderYou(m.text):renderMd(m.text));  // renderMd already highlights
      // rebuild turn pairs so rewind/edit work on a loaded chat too
      if(m.role==='you'){ const turn={text:m.text, you:b.closest('.msg'), ai:null}; turns.push(turn); attachEdit(turn); }
      else if(turns.length && !turns[turns.length-1].ai){ turns[turns.length-1].ai=b.closest('.msg'); }
      try{ await mermaid.run({nodes:b.querySelectorAll('.mermaid')}); }catch(e){}
      hydrateScenes(b);
    }
    renderTurnCtl(); noteAddress('practice');
    document.getElementById('asslog').innerHTML=''; closeDrawer(); scroll(); refreshHud();
    if(c.approval){ resumePaused(c.approval); }   // it was waiting on you: ask again
  }catch(e){}
}
// A reopened chat paused on a command approval: show the card again; the answer resumes the run.
async function resumePaused(req){
  if(streaming) return; streaming=true; setBusy(true);
  const ui=addAiMsg();
  try{ await askApproval(ui, req); }catch(e){}
  streaming=false; setBusy(false);
  if(ui.buf.trim() || ui.steps>0){ ui.m.style.display=''; finalizeMsg(ui); } else { ui.m.remove(); }
  refreshHud(); pingCanvas();
}
function newChat(){ closeDrawer(); showChooser(); }
function renameChat(id, cur){
  const t=prompt('Rename chat:', cur||''); if(t==null) return;
  fetch('/api/chats/'+id,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({title:t})})
   .then(()=>loadChats()).catch(()=>{});
}
function deleteChat(id, title){
  if(!window.confirm('Delete "'+(title||'untitled')+'"? This removes the chat and its history.')) return;
  fetch('/api/chats/'+id,{method:'DELETE'}).then(()=>{ if(id===thread) newSession(); loadChats(); }).catch(()=>{});
}

// render the provider chip as a compact label (verbose "rotates across N" → tooltip only)
function setWho(c){
  if(_me===null){ _me=c.email||'local'; restoreScratch(); }
  const rn=document.getElementById('railname');
  if(rn){ const local=(c.email||'').split('@')[0]; rn.textContent=local||'You'; rn.title=c.email||''; }
  const ae=document.getElementById('am_email'); if(ae) ae.textContent=c.email||'(local session)';
  const el=document.getElementById('who'); if(!el) return;
  if(!c.configured){ el.textContent='no provider key'; el.title='no provider key set'; return; }
  const nm=x=>(x||'').replace(/\s*\(.*?\)\s*/,'').trim();
  const short=nm(c.provider)||'Auto', serving=nm(c.serving);
  if(serving && serving!==short){   // the chosen provider failed over (e.g. out of quota): show who is answering
    el.textContent=serving;
    el.title=(short==='Auto' ? 'Auto: answering with '+c.serving
      : c.provider+' is unavailable right now (out of quota or down), so '+c.serving+' is answering');
    return;
  }
  el.textContent=short; el.title=c.provider+' · '+c.model;
}
// keep the composer chip in step with the header chip
const _whoObs=new MutationObserver(()=>{ const w=document.getElementById('who'), l=document.getElementById('modelpicklbl');
  if(w&&l){ l.textContent=w.textContent||'AI'; document.getElementById('modelpick').title=(w.title||'Which AI answers')+' · tap to change'; } });
document.addEventListener('DOMContentLoaded', ()=>{ const w=document.getElementById('who');
  if(w) _whoObs.observe(w,{childList:true,characterData:true,subtree:true,attributes:true,attributeFilter:['title']}); });
// In-chat model picker: the same provider/model choice as Settings, without leaving the chat.
async function openModelPicker(e){
  if(e) e.stopPropagation();
  const pop=document.getElementById('mpop'); if(!pop) return;
  if(!pop.hidden){ pop.hidden=true; return; }
  let s; try{ s=await fetch('/api/settings').then(r=>r.json()); }catch(err){ return; }
  const opts=[["auto","Auto: use whichever is working",true]].concat((s.providers||[]).map(p=>[p.key, p.label+(p.configured?"":" ("+p.why_not+")"), p.configured]));
  pop.innerHTML="<div class='mp-h'>Which AI answers</div>"+
    "<label>Provider<select id='mpProv'>"+opts.map(([k,l,ok])=>"<option value='"+esc(k)+"'"+(k===s.active_provider?" selected":"")+(ok?"":" disabled")+">"+esc(l)+"</option>").join('')+"</select></label>"+
    "<label id='mpModelRow'"+(s.active_provider==='auto'?" hidden":"")+">Model<select id='mpModel'>"+modelOpts(s.models,s.active_model)+"</select></label>"+
    "<div class='mp-note' id='mpProblem' role='status'"+(s.provider_problem?"":" hidden")+">"+esc(s.provider_problem)+"</div>"+
    "<div class='mp-note'>Takes effect from your next message. If the one you pick is out of quota or down, the next working one answers and the chip shows which.</div>";
  pop.hidden=false;
  const row=document.getElementById('mpModelRow'), msel=document.getElementById('mpModel');
  document.getElementById('mpProv').onchange=ev=>{ const key=ev.target.value; msel.disabled=true;
    saveSetting({provider:key}).then(d=>{ row.hidden=(key==='auto'); msel.disabled=false;
      if(key!=='auto') msel.innerHTML=modelOpts(d.models,d.active_model);
      const why=document.getElementById('mpProblem'); why.textContent=d.provider_problem; why.hidden=!d.provider_problem;
      refreshWho(); }).catch(()=>{ pop.hidden=true; refreshWho(); }); };
  msel.onchange=ev=>{ saveSetting({model:ev.target.value}).then(refreshWho).catch(()=>{ pop.hidden=true; refreshWho(); }); };
}
document.addEventListener('click', e=>{ const pop=document.getElementById('mpop');
  if(pop && !pop.hidden && !pop.contains(e.target) && !e.target.closest('#modelpick,#who')) pop.hidden=true; });
document.addEventListener('keydown', e=>{ const pop=document.getElementById('mpop');
  if(e.key==='Escape' && pop && !pop.hidden) pop.hidden=true; });
// Tell the server the learner's timezone, so "today", deadlines and streaks are theirs.
(function(){ let tz=''; try{ tz=Intl.DateTimeFormat().resolvedOptions().timeZone||''; }catch(e){}
  if(tz) fetch('/api/settings').then(r=>r.json()).then(s=>{ if(s.timezone!==tz) saveSetting({timezone:tz}).catch(()=>{}); }).catch(()=>{}); })();
function refreshWho(){ fetch('/api/config').then(r=>r.json()).then(setWho).catch(()=>{}); }
// bottom-left account menu: who you're signed in as + Log out
function toggleAcct(e){ if(e) e.stopPropagation(); const m=document.getElementById('acctmenu'); if(m) m.hidden=!m.hidden; }
document.addEventListener('click', function(e){ const m=document.getElementById('acctmenu'), b=document.getElementById('acctbtn');
  if(m && !m.hidden && b && !b.contains(e.target) && !m.contains(e.target)) m.hidden=true; });

// ===== optional focus timer (cosmetic — a self-discipline aid; NEVER auto-ends the session) =====
let _timerLeft=0, _timerId=null;
function _fmtT(s){ const m=Math.floor(s/60), ss=s%60; return m+':'+(ss<10?'0':'')+ss; }
function toggleTimerMenu(e){ if(e) e.stopPropagation(); const m=document.getElementById('timermenu'); if(m) m.hidden=!m.hidden; }
function _updTimer(){ document.getElementById('timerbtn').innerHTML='⏱ '+_fmtT(Math.max(0,_timerLeft)); }
function startTimer(mins){
  document.getElementById('timermenu').hidden=true;
  clearInterval(_timerId); _timerLeft=Math.round(mins*60); _updTimer();
  document.getElementById('timerbtn').classList.add('on');
  _timerId=setInterval(function(){ _timerLeft--; _updTimer();
    if(_timerLeft<=0){ clearInterval(_timerId); _timerId=null; _timerDone(); } }, 1000);
}
function stopTimer(){ clearInterval(_timerId); _timerId=null; _timerLeft=0;
  const b=document.getElementById('timerbtn'); b.innerHTML='⏱ Timer'; b.classList.remove('on');
  document.getElementById('timermenu').hidden=true; }
function customTimer(){ const v=prompt('Focus timer — how many minutes?','25'); const m=parseInt(v,10);
  if(m>0 && m<=240) startTimer(m); }
function _timerDone(){
  const b=document.getElementById('timerbtn'); b.innerHTML='⏱ time’s up'; b.classList.remove('on');
  clearWelcome(); const n=el('sysline');
  n.textContent='⏱ Your focus timer is up — keep going, or hit ⏹ End session (or say “I’m done”) whenever you’re ready.';
  document.getElementById('log').appendChild(n); scroll();
}
document.addEventListener('click', function(e){ const m=document.getElementById('timermenu'), w=document.querySelector('.timerwrap');
  if(m && !m.hidden && w && !w.contains(e.target)) m.hidden=true; });
// ⏹ End session — let the learner end the session on demand; the guru summarizes + saves for next time
function endSession(){
  if(streaming){ return; }
  clearWelcome();
  _closeAfterTurn=true;   // when this reply ends, the session is closed and the wrap-up card shows
  stream("I'm done for today. Please wrap up the session: summarize what we covered and what I "
    +"learned, note where I struggled, save my progress and a hook for next time, then sign off warmly.");
}
// Closing a session on purpose: the End session button, or the tutor ending its reply with
// [[end:session]] after the learner said they are done. The server stamps the end, saves the chat
// as a file the tutor can read later, and starts writing the note for next time.
let _closeAfterTurn=false;
function closeSession(){
  fetch('/api/session/close',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({thread})})
    .then(r=>r.json()).then(showWrap).catch(()=>{});
}
function showWrap(d){
  const card=document.getElementById('wrapcard');
  const fill=(id,items,fmt)=>{ const box=document.getElementById(id); const ul=box.querySelector('ul');
    ul.innerHTML=items.map((x,i)=>"<li style='animation-delay:"+(0.12+0.3*(1-Math.pow(.8,i))).toFixed(2)+"s'>"+fmt(x)+"</li>").join('');
    box.hidden=!items.length; };
  fill('wrapok', d.cleared||[], x=>esc(x));
  fill('wrapagain', d.revisit||[], x=>esc(x));
  fill('wrapback', d.comes_back||[], x=>"<span>"+esc(x.concept)+"</span><span class='d'>"+esc(_wrapDate(x.due))+"</span>");
  const n=(d.cleared||[]).length;
  document.getElementById('wraptitle').textContent = n ? (n===1?'One idea cleared':n+' ideas cleared') : 'Session complete';
  document.getElementById('wrapstats').textContent = [d.minutes?d.minutes+(d.minutes===1?' minute':' minutes'):'', d.xp?'+'+d.xp+' XP':''].filter(Boolean).join(' · ');
  document.getElementById('wraptx').textContent = d.transcript ? 'The chat is saved for next time.' : '';
  const nx=document.getElementById('wrapnext'); nx.classList.add('pending'); nx.textContent='Writing the note for next time…';
  card.classList.add('on'); card.querySelector('.wrapbox').scrollTop=0; card.querySelector('button').focus({preventScroll:true});
  refreshHud();
  if(d.session) _pollNext(d.session, 0);
}
function _wrapDate(iso){ if(!iso) return ''; const t=new Date(iso+'T00:00:00'); const days=Math.round((t-new Date(new Date().toDateString()))/864e5);
  if(days<=0) return 'today'; if(days===1) return 'tomorrow';
  return t.toLocaleDateString(undefined,{day:'numeric',month:'short'}); }
function _pollNext(sid, n){
  fetch('/api/session/'+sid+'/next').then(r=>r.json()).then(j=>{
    const nx=document.getElementById('wrapnext');
    if(j.ready){ nx.classList.remove('pending'); nx.textContent=j.note||'Pick up from your Path or your reviews.'; return; }
    if(n<40 && document.getElementById('wrapcard').classList.contains('on')) setTimeout(()=>_pollNext(sid,n+1),3000);
    else { nx.textContent='The note for next time is still being written; your next session will start from it.'; }
  }).catch(()=>{});
}
function dismissWrap(){ document.getElementById('wrapcard').classList.remove('on'); }
refreshHud();
fetch('/api/config').then(r=>r.json()).then(c=>{
  setWho(c);
  // reduced-motion at boot: honour the OS media query immediately, then OR-in the saved setting
  // (so the celebratory/ambient keyframes are quieted before the first celebration, not only
  // after the Settings screen is opened).
  applyReducedMotion(_osReduceMotion());
  fetch('/api/settings').then(r=>r.json()).then(s=>applyReducedMotion(s.reduced_motion)).catch(()=>{});
  deathOnCheat = c.death_on_cheat === true; updatePenaltyBtn();
  // Leaderboard is a DEPLOYED (multi-user) feature — reveal its nav entries + prime the
  // opt-in state so the Settings section renders the right toggle. Local mode hides the board.
  _deployed = !!c.deployed;
  if(_deployed){
    document.querySelectorAll('.rail-lb,.mnav-lb').forEach(x=>x.hidden=false);
    fetch('/api/leaderboard').then(r=>r.json()).then(d=>{ _lbMe=d.me||_lbMe; }).catch(()=>{});
  }
  // Admin approvals nav is revealed ONLY for the configured owner (EKLAVYA_ADMIN_EMAIL).
  if(c.is_admin){ document.querySelectorAll('.rail-admin,.mnav-admin').forEach(x=>x.hidden=false); }
  window._firstRun=!!c.first_run;
  if(c.first_run){ mode='onboard'; document.getElementById('mode').value='onboard'; }  // new user → onboard, not "welcome back"
  applyMode();
  syncModeLabel();  // the header's mode menu must say Onboarding, not the default "Daily practice"
  if(document.getElementById('arenawelcome')) showWelcome();  // redraw the welcome for this learner's state
  // #78 — default home: a NEW user starts in the onboarding CHAT; an already-onboarded
  // returning user opens on the reworked Forest Map (unless the URL deep-links elsewhere).
  let _deep=Object.keys(ADDRESS).find(k=>ADDRESS[k]===location.pathname);
  if(_deep==='leaderboard' && !_deployed) _deep='prog';
  const _landing = _deep || ((!c.first_run && location.pathname==='/') ? 'tree' : 'practice');
  window._kickoffCfg = c.kickoff;   // the opener the welcome button sends
  if(_landing!=='practice') showView(_landing);
  _booted=true;
  const _chat=new URLSearchParams(location.search).get('chat');
  if(_landing==='practice' && _chat) openChat(_chat);
  // Post-login choice screen: a returning user lands on the Forest Map; surface the mode
  // chooser ("what do you want to do?") on top so it's an explicit choice, not the silent map.
  // Dismiss (click outside) to explore the map instead. First-run onboarding is unaffected;
  // deep-links (URL to a specific view) skip it. try/catch so it can never break the landing.
  const _wantReviews = new URLSearchParams(location.search).get('reviews')==='1';
  if(_wantReviews) history.replaceState(history.state, '', location.pathname);
  if(_wantReviews && !c.first_run){
    loadReviews().then(r=>{ if(r.count) startReviews(); else { showView('tree'); try{ showChooser(); }catch(e){} } });
    return;
  }
  const _q=new URLSearchParams(location.search), _test=parseInt(_q.get('test'),10);
  if(_test||_q.get('labs')) history.replaceState(history.state, '', location.pathname);
  if(_test) lnChat('I finished online test '+_test+'. Read /workspace/online-tests/test-'+_test+'.md and go through what I missed with me, one question at a time.');
  else if(_q.get('labs')) openLabs();
  if(!c.first_run) loadReviews();
  try{ if(!c.first_run && !localStorage.getItem('ek_tour_seen')) document.querySelectorAll('.helpbtn').forEach(b=>b.classList.add('pulse')); }catch(e){}
  if(location.pathname==='/' && !c.first_run && !tourPending()){ try{ showChooser(); }catch(e){} }
});
// deep-link handling for client-only routes now runs inside the /api/config callback above.
</script></body></html>"""


# --- shared cinematic hero scene (Option E) --------------------------------
# The lone Bhil archer repeatedly drawing and loosing arrows at a distant target beside the
# clay statue of Droṇa under a spinning sun (MISS, MISS, then HIT + a celebration burst).
# The SVG below is copied VERBATIM from the "Option E" design mock (scene lines 913–1156);
# only `preserveAspectRatio` is parameterised so the same scene fills a full-viewport slice.
# `_HERO_JS` is the verbatim driving IIFE (source lines 2620–2755) wrapped in a <script>.
# One scene instance per page → no duplicate-id collisions across pages.
def _near_scene() -> str:
    """The same art for the pages that carry text (login, landing): the target, sun and right-hand tree stand
    300 units nearer, so the whole scene fits beside or above the copy, and it has no sky of its own."""
    svg = _hero_scene("xMidYMid meet")
    for far, near in (('viewBox="0 0 1180 620"', 'viewBox="44 50 826 500"'),
                      ('<rect width="1180" height="620" fill="#101528"/>', ''),
                      ('translate(-20,44)', 'translate(-320,44)'), ('translate(1140,430)', 'translate(820,430)'),
                      ('id="hit-target" transform="translate(1070,268)"', 'id="hit-target" transform="translate(770,268)"')):
        assert svg.count(far) == 1, far
        svg = svg.replace(far, near)
    return svg


def _hero_scene(preserve: str) -> str:
    return (
        '<svg viewBox="0 0 1180 620" preserveAspectRatio="' + preserve + '" role="img"'
        + r"""
      aria-label="Ekalavya, the lone forest archer, repeatedly draws and looses arrows at a distant target beside the clay statue of Drona, under a spinning sun, in a cinematic gold-lit forest at night.">
      <defs>
        <!-- ONE uniform indigo-night ground, top to bottom (C's cinematic ground).
             Barely-there horizon warmth stays inside the SAME indigo family — no grey plane. -->
        <linearGradient id="skyE" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stop-color="#0c1226"/><stop offset=".42" stop-color="#101528"/>
          <stop offset=".72" stop-color="#0c1122"/><stop offset="1" stop-color="#0a0d1c"/>
        </linearGradient>
        <!-- a whisper-thin horizon glow in the indigo/gold key, not a distinct band -->
        <radialGradient id="horizonE" cx="50%" cy="100%" r="80%">
          <stop offset="0" stop-color="#1a2340" stop-opacity=".55"/><stop offset=".6" stop-color="#141a30" stop-opacity=".2"/><stop offset="1" stop-color="#101528" stop-opacity="0"/>
        </radialGradient>
        <radialGradient id="sunE" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#fff3c8"/><stop offset=".55" stop-color="#f7d98a"/><stop offset="1" stop-color="#b8862f"/></radialGradient>
        <radialGradient id="sunhaze" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#f7d98a" stop-opacity=".55"/><stop offset="1" stop-color="#e7b64b" stop-opacity="0"/></radialGradient>
        <radialGradient id="groundglow" cx="50%" cy="30%" r="70%"><stop offset="0" stop-color="rgba(231,182,75,.28)"/><stop offset="1" stop-color="rgba(231,182,75,0)"/></radialGradient>
        <pattern id="dotfieldE" width="16" height="16" patternUnits="userSpaceOnUse"><circle cx="8" cy="8" r="1.1" fill="#f2e7cc" opacity="0.13"/></pattern>
        <linearGradient id="goldStroke" x1="0" x2="1"><stop offset="0" stop-color="#b8862f"/><stop offset=".5" stop-color="#f7d98a"/><stop offset="1" stop-color="#b8862f"/></linearGradient>
      </defs>

      <!-- FLAT indigo scene ground — exactly the page's #101528, no vertical gradient, no
           horizon band, and NO full-rect dot texture (that textured band was reading as a faint
           dulled rectangle against the plain copy area below). The scene is now identical to the
           page ground, so no tonal seam can ever show through the title. -->
      <rect width="1180" height="620" fill="#101528"/>

      <!-- SPINNING + GLOWING SUN, top-right — nudged DOWN & IN so the whole disc, rays and dashed
           rings render COMPLETE inside the scene (no clipping at the top or right edge). -->
      <g transform="translate(-20,44)">
        <circle id="sun-glow" cx="1040" cy="150" r="120" fill="url(#sunhaze)"/>
        <circle cx="1040" cy="150" r="52" fill="url(#sunE)"/>
        <g id="sun-spin">
          <g stroke="#f7d98a" stroke-width="2.4" opacity=".9">
            <path d="M1040 60 V80 M1040 220 V240 M950 150 H970 M1110 150 H1130 M976 86 l14 14 M1090 200 l14 14 M1104 86 l-14 14 M990 200 l-14 14"/>
          </g>
          <g stroke="#e7b64b" stroke-width="1.4" opacity=".55">
            <circle cx="1040" cy="150" r="86" fill="none"/>
            <circle cx="1040" cy="150" r="104" fill="none" stroke-dasharray="3 8"/>
          </g>
        </g>
      </g>

      <!-- (removed the faint upper-left Pithora animal motif — at this scale it read as a
           malformed bird rather than a horse, and it clipped at the top edge.) -->

      <!-- forest trees (D's tree-of-life), re-lit in gold-green -->
      <g stroke="#52a061" stroke-width="4" fill="none" opacity="0.9">
        <g transform="translate(80,400)">
          <line x1="0" y1="0" x2="0" y2="170"/>
          <path d="M0,20 C-34,10 -44,-18 -38,-42 M0,20 C34,10 44,-18 38,-42 M0,58 C-30,50 -38,28 -34,6 M0,58 C30,50 38,28 34,6"/>
          <circle cx="-38" cy="-42" r="8" fill="#e7b64b" stroke="none"/><circle cx="38" cy="-42" r="8" fill="#d63b2a" stroke="none"/><circle cx="0" cy="-20" r="9" fill="#2ea3a0" stroke="none"/>
        </g>
        <g transform="translate(1140,430)" opacity=".85">
          <line x1="0" y1="0" x2="0" y2="150"/>
          <path d="M0,10 C-28,2 -36,-20 -32,-42 M0,10 C28,2 36,-20 32,-42"/>
          <circle cx="-32" cy="-42" r="7" fill="#f7d98a" stroke="none"/><circle cx="32" cy="-42" r="7" fill="#2ea3a0" stroke="none"/>
        </g>
        <g transform="translate(250,450)" opacity=".6" stroke-width="3">
          <line x1="0" y1="0" x2="0" y2="120"/>
          <path d="M0,14 C-24,6 -30,-14 -26,-30 M0,14 C24,6 30,-14 26,-30"/>
          <circle cx="0" cy="-16" r="6" fill="#2f6b3c" stroke="none"/>
        </g>
      </g>

      <!-- NO ground-glow ellipses: at low opacity over the dark indigo the gold radial read as a
           muddy, desaturated horizontal smudge (not a glow). The ground stays flat uniform indigo. -->

      <!-- ACTION BAND — sits in the clear upper-middle of the scene, above the copy;
           statue FAR-LEFT shrine · archer left-of-centre · target FAR-RIGHT (long distance) -->
      <g transform="translate(0,0)">

      <!-- ========================================================
           STONE/CLAY STATUE OF DROṆA (idol) — D's design, but rendered
           as an unmistakable CARVED STONE-CLAY IDOL: matte, desaturated
           terracotta-stone, monumental on a clear stepped PEDESTAL, static.
           It is the shrine the self-taught archer practises before.
           Placed FAR-LEFT.
           ======================================================== -->
      <g transform="translate(140,182)">
        <defs>
          <linearGradient id="stoneBody" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stop-color="#9a8574"/><stop offset=".5" stop-color="#7e6a5a"/><stop offset="1" stop-color="#584a3f"/>
          </linearGradient>
          <linearGradient id="stonePlinth" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stop-color="#8b7868"/><stop offset="1" stop-color="#4a3f36"/>
          </linearGradient>
        </defs>
        <!-- cast shadow -->
        <ellipse cx="0" cy="226" rx="80" ry="14" fill="#000" opacity=".4"/>
        <!-- stepped stone PEDESTAL / plinth -->
        <rect x="-56" y="192" width="112" height="34" rx="3" fill="url(#stonePlinth)" stroke="#3a3128" stroke-width="1"/>
        <rect x="-46" y="158" width="92" height="36" rx="2" fill="url(#stonePlinth)" stroke="#3a3128" stroke-width="1"/>
        <line x1="-46" y1="176" x2="46" y2="176" stroke="#3a3128" stroke-width=".6" opacity=".5"/>
        <!-- rigid monumental body (D's silhouette), carved stone -->
        <path d="M0,12 C-26,12 -36,38 -34,66 L-32,128 L32,128 L34,66 C36,38 26,12 0,12 Z" fill="url(#stoneBody)" stroke="#4a3f36" stroke-width="1.2"/>
        <!-- carved/chiselled shading strokes on the robe (matte, not flat) -->
        <g stroke="#3d3229" stroke-width="1" opacity=".45" fill="none">
          <path d="M-20,40 C-14,70 -14,100 -18,124"/>
          <path d="M20,40 C14,70 14,100 18,124"/>
          <path d="M0,34 V126"/>
        </g>
        <!-- head — same stone material -->
        <circle cx="0" cy="-10" r="21" fill="url(#stoneBody)" stroke="#4a3f36" stroke-width="1.2"/>
        <path d="M-21,-16 C-14,-32 14,-32 21,-16" fill="none" stroke="#3d3229" stroke-width="4"/>
        <!-- carved brow + eyes (idol, not living face) -->
        <path d="M-11,-12 h7 M4,-12 h7" stroke="#3d3229" stroke-width="1.4" stroke-linecap="round"/>
        <!-- faint ivory dotwork carved into the robe (D's Pithora signature) -->
        <g fill="#efe6d2" opacity="0.5">
          <circle cx="-14" cy="52" r="1.5"/><circle cx="0" cy="48" r="1.5"/><circle cx="14" cy="52" r="1.5"/>
          <circle cx="-18" cy="78" r="1.5"/><circle cx="-6" cy="74" r="1.5"/><circle cx="6" cy="74" r="1.5"/><circle cx="18" cy="78" r="1.5"/>
          <circle cx="-14" cy="102" r="1.5"/><circle cx="0" cy="98" r="1.5"/><circle cx="14" cy="102" r="1.5"/>
        </g>
        <!-- carved blessing arm (stone) -->
        <path d="M30,44 C50,36 56,48 46,64" fill="none" stroke="url(#stoneBody)" stroke-width="9" stroke-linecap="round"/>
        <!-- faint gold rim-light from the scene, keeps it in C's cinematic key -->
        <path d="M0,12 C-26,12 -36,38 -34,66 L-32,128" fill="none" stroke="#b8862f" stroke-width=".8" opacity=".5"/>
      </g>

      <!-- lit diya at the statue's feet (D) -->
      <g transform="translate(140,322)">
        <ellipse cx="0" cy="4" rx="19" ry="5" fill="#9c6f1c"/>
        <path d="M-17 2 Q0 12 17 2 Q11 -3 0 -3 Q-11 -3 -17 2Z" fill="#e7b64b"/>
        <path class="flick" d="M0 -3 C-2 -9 3 -13 0 -20 C-3 -13 2 -9 0 -3Z" fill="#f7d98a"/>
        <circle cx="0" cy="-9" r="11" fill="rgba(247,217,138,.3)"/>
      </g>

      <!-- DISTANT TARGET — FAR RIGHT (long distance from the archer) -->
      <g id="hit-target" transform="translate(1070,268)">
        <line x1="0" y1="16" x2="0" y2="150" stroke="#3a2f26" stroke-width="7" stroke-linecap="round"/>
        <line x1="0" y1="16" x2="0" y2="150" stroke="#b8862f" stroke-width="2.4"/>
        <circle cx="0" cy="0" r="42" fill="#151b0f" stroke="#e7b64b" stroke-width="2"/>
        <circle cx="0" cy="0" r="31" fill="none" stroke="#f2e7cc" stroke-width="2" opacity=".8"/>
        <circle cx="0" cy="0" r="20" fill="none" stroke="#d63b2a" stroke-width="2.4"/>
        <circle cx="0" cy="0" r="8" fill="#d63b2a"/>
        <!-- (No separate "landed" arrow — there is only ONE arrow (#fly-arrow). On a hit it
             simply STOPS in the bullseye and stays; on a miss it drops short and fades. This
             is why there is never a second arrow appearing in the target.) -->
        <!-- container for the "progress trail": at most a couple of arrows that truly stuck near
             the mark on earlier hits. JS appends correctly-placed single arrows here; never overlaps
             into a fake bullseye. -->
        <g id="stuck-arrows"></g>
        <!-- reduced-motion resolved state: ONE arrow buried head-first in the bullseye -->
        <g id="rest-stuck-arrow">
          <line x1="-70" y1="0" x2="-2" y2="0" stroke="#e8dcc0" stroke-width="2.6"/>
          <path d="M4 0 l-11 -5 l3 5 l-3 5 z" fill="#f7d98a" stroke="#b8862f" stroke-width=".6"/>
          <path d="M-70 0 l-12 -6 l6 6 l-6 6 z" fill="#57d3ce"/>
          <path d="M-63 0 l-10 -5 M-63 0 l-10 5" stroke="#f7d98a" stroke-width="1.8" stroke-linecap="round"/>
        </g>
        <!-- HIT burst (gold ripple) -->
        <g id="hit-burst" transform="translate(0,0)">
          <circle cx="0" cy="0" r="18" fill="none" stroke="#f7d98a" stroke-width="3"/>
          <circle cx="0" cy="0" r="30" fill="none" stroke="#e7b64b" stroke-width="1.6" opacity=".7"/>
          <g stroke="#fff6df" stroke-width="2.2" stroke-linecap="round">
            <path d="M0 -26 V-40 M0 26 V40 M-26 0 H-40 M26 0 H40 M-19 -19 l-9 -9 M19 19 l9 9 M19 -19 l9 -9 M-19 19 l-9 9"/>
          </g>
        </g>
        <!-- soft chime flash -->
        <circle id="chime-flash" cx="0" cy="0" r="52" fill="url(#sunhaze)"/>
      </g>

      <!-- (THE ONE ARROW is rendered AFTER the archer/bow below, so its shaft crosses IN FRONT of the
           bowstring and projects past the bow — never tucked behind the string.) -->

      <!-- ============ EKALAVYA — lone Bhil learner, left-of-centre, FACING RIGHT toward the target ============
           Head is a right-facing PROFILE: a small nose/brow juts right (toward the target), the eye sits on the
           right of the face and gazes at the mark, the single feather sweeps BACK (left) as a head facing right would. -->
      <g transform="translate(330,218)"><g id="archer">
        <!-- back quiver of arrows (behind the torso, on the far shoulder) -->
        <g transform="translate(-20,-8) rotate(-16)" opacity=".92">
          <path d="M0,4 l-7,44 l13,0 l7,-44 z" fill="#3a2f26" stroke="#b8862f" stroke-width=".8"/>
          <line x1="1" y1="2" x2="-1" y2="-14" stroke="#e8dcc0" stroke-width="1.6"/><path d="M-1 -14 l4 3 M-1 -14 l4 -1" stroke="#f7d98a" stroke-width="1.4" stroke-linecap="round"/>
          <line x1="6" y1="2" x2="5" y2="-12" stroke="#e8dcc0" stroke-width="1.6"/><path d="M5 -12 l4 3 M5 -12 l4 -1" stroke="#f7d98a" stroke-width="1.4" stroke-linecap="round"/>
        </g>
        <!-- torso — a slight forward lean toward the target -->
        <path d="M-2,0 C-18,1 -22,20 -19,40 L-16,92 L20,92 L21,40 C22,20 15,0 -2,0 Z" fill="#2f6b3c" stroke="#b8862f" stroke-width=".8"/>
        <g fill="#f2e7cc" opacity="0.72"><circle cx="-6" cy="32" r="1.4"/><circle cx="8" cy="32" r="1.4"/><circle cx="2" cy="54" r="1.4"/><circle cx="-6" cy="68" r="1.4"/><circle cx="10" cy="68" r="1.4"/></g>
        <!-- HEAD (right-facing profile): the face-mass leans right, a small nose juts toward the target -->
        <path d="M-11,-15 C-13,-25 -6,-31 3,-31 C13,-31 18,-24 18,-15 C18,-8 14,-2 6,-1 L8,3 L2,2 C-6,1 -11,-6 -11,-15 Z" fill="#b9764a" stroke="#e7b64b" stroke-width=".9"/>
        <!-- nose ridge jutting to the right (points at the mark) -->
        <path d="M18,-16 l4,3 l-4,3" fill="none" stroke="#a05a35" stroke-width="1.2" stroke-linecap="round"/>
        <!-- EYE on the right of the face, gaze toward the target -->
        <circle cx="10" cy="-17" r="1.9" fill="#241a0e"/>
        <path d="M6,-21 q4,-2 8,0" fill="none" stroke="#3a2f26" stroke-width="1.4" stroke-linecap="round"/>
        <!-- single Bhil feather sweeping BACK-LEFT from the crown (natural for a head facing right) -->
        <path d="M-6,-28 C-16,-36 -24,-40 -32,-44 C-24,-40 -18,-33 -10,-30 Z" fill="#d63b2a" stroke="#8a5e1f" stroke-width=".6"/>
        <line x1="-8" y1="-29" x2="-30" y2="-43" stroke="#8a5e1f" stroke-width=".8"/>
        <!-- a second short feather + a dotwork hair-band -->
        <path d="M-4,-30 C-12,-40 -18,-44 -24,-49 C-17,-42 -12,-35 -6,-32 Z" fill="#e7b64b" stroke="#8a5e1f" stroke-width=".5" opacity=".85"/>
        <path d="M-9,-24 q9,-5 18,-2" fill="none" stroke="#8a5e1f" stroke-width="1.4"/>
        <!-- ===== SHOOTING RIG (rebuilt) =====
             A symmetric bow whose BOTH limbs curve evenly and bulge RIGHT toward the target,
             its tips at (58,-42) and (58,76). The BOWSTRING is a chord that meets those exact tips
             (JS swaps its `d` between the resting chord and the drawn V). The BOW HAND grips the
             riser at the bow's middle; the DRAW HAND holds the nock and pulls the string back. -->
        <g id="shoot-arms">
          <!-- bow-arm: shoulder → riser grip (holds the bow out toward the mark) -->
          <path d="M4,20 C26,15 44,16 56,17" fill="none" stroke="#2f6b3c" stroke-width="8" stroke-linecap="round"/>
          <!-- symmetric bow: both limbs curve evenly, bulging right; tips at (58,-42) & (58,76) -->
          <path d="M58,-42 C92,-24 92,58 58,76" fill="none" stroke="url(#goldStroke)" stroke-width="4.8"/>
          <!-- bow hand gripping the middle (riser). NOTE: no inner "riser highlight" curve —
               it read as a spurious second bow-limb between the string and the bow. -->
          <circle cx="58" cy="17" r="5" fill="#b9764a" stroke="#8a5e1f" stroke-width=".6"/>
          <!-- BOWSTRING — chord meeting the two tips; JS sets its `d` (rest = straight, drawn = V) -->
          <path id="bowstring" d="M58,-42 L16,17 L58,76" fill="none" stroke="#f2e7cc" stroke-width="1.5"/>
          <!-- DRAW HAND — grips the nock at the string (moves with the draw, JS repositions) -->
          <g id="draw-arm">
            <path d="M-2,24 C6,22 12,20 16,17" fill="none" stroke="#2f6b3c" stroke-width="8" stroke-linecap="round"/>
            <circle cx="16" cy="17" r="4.2" fill="#b9764a" stroke="#8a5e1f" stroke-width=".6"/>
          </g>
        </g>
        <!-- CELEBRATION: both arms thrown UP in triumph, bow held aloft overhead (only on a HIT) -->
        <g id="celebrate-arm">
          <!-- right arm flung high, gripping the bow aloft -->
          <path d="M6,18 C24,-4 34,-34 40,-62" fill="none" stroke="#2f6b3c" stroke-width="8" stroke-linecap="round"/>
          <circle cx="40" cy="-62" r="4.5" fill="#b9764a"/>
          <!-- left arm raised high in a triumphant fist -->
          <path d="M-4,18 C-20,-4 -30,-34 -34,-62" fill="none" stroke="#2f6b3c" stroke-width="8" stroke-linecap="round"/>
          <circle cx="-34" cy="-64" r="4.5" fill="#b9764a"/>
          <!-- the bow, lifted horizontally above the head in triumph (clearly overhead) -->
          <g transform="translate(4,-74)">
            <path d="M-40,0 C-16,-24 16,-24 40,0" fill="none" stroke="url(#goldStroke)" stroke-width="4.8"/>
            <line x1="-40" y1="0" x2="40" y2="0" stroke="#f2e7cc" stroke-width="1.4"/>
          </g>
          <!-- little joy-sparks -->
          <g fill="#f7d98a"><circle cx="-46" cy="-40" r="2"/><circle cx="50" cy="-44" r="2"/><circle cx="0" cy="-92" r="2.4"/></g>
        </g>
      </g></g>

      <!-- ================= THE ONE ARROW (rendered on TOP of the bow — never behind the string) =================
           At rest: nock/fletching (~x=366) sits ON the string (scene-x≈388); the shaft CROSSES the string and
           the single arrowHEAD (~x=474) projects PAST the bow toward the target. JS gives it ONE transform per
           shot — a hit buries it in the bullseye; a miss drops it short/below and it fades. Never two arrows. -->
      <g id="fly-arrow">
        <!-- shaft: from the nock (left), across the string, projecting past the bow (right) -->
        <line x1="366" y1="235" x2="466" y2="235" stroke="#e8dcc0" stroke-width="2.6"/>
        <!-- single solid arrowhead at the FRONT (right), leading the flight -->
        <path d="M476 235 l-13 -5 l3 5 l-3 5 z" fill="#f7d98a" stroke="#b8862f" stroke-width=".7"/>
        <!-- fletching (the nock end): swept feathers at the TAIL -->
        <path d="M366 235 l-12 -6 l6 6 l-6 6 z" fill="#57d3ce"/>
        <path d="M374 235 l-11 -5" stroke="#f7d98a" stroke-width="1.8" stroke-linecap="round"/>
        <path d="M374 235 l-11 5" stroke="#f7d98a" stroke-width="1.8" stroke-linecap="round"/>
      </g>
      </g><!-- /action band lift -->
    </svg>"""
    )


# The verbatim shot-loop IIFE (the "Option E" mock, lines 2620–2755), wrapped in a
# <script>. Drives the draw → loose → fly → hit/miss cycle via the Web Animations API.
_HERO_JS = r"""<script>
(function(){
  // The archer shot-loop plays on EVERY device — phones included — and only rests on the
  // static bullseye frame when the OS asks for reduced motion. (It used to be force-frozen on
  // any coarse-pointer / <720px screen, which left the landing hero looking dead on real phones.
  // The loop is a small SVG WAAPI animation, so the cost on mobile is negligible.)
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // ---- the progression knob -------------------------------------------
  var LEVEL = 24, MAX_LEVEL = 40;           // illustrative current rank
  // beginners land ~1 in 5 (0.20); masters land ~9 in 10 (0.90)
  var HIT_MIN = 0.20, HIT_MAX = 0.90;
  var t = Math.max(0, Math.min(1, LEVEL / MAX_LEVEL));
  var hitRate = HIT_MIN + (HIT_MAX - HIT_MIN) * t;   // e.g. Lvl 24/40 -> 0.62

  // Deterministic "n hits per window" schedule so it reads as skill, not luck.
  // Round hitRate to k hits out of WINDOW shots, spread as evenly as possible.
  var WINDOW = 5;
  var hits = Math.round(hitRate * WINDOW);          // Lvl 24 -> 3 of 5
  var schedule = [];
  for (var i=0;i<WINDOW;i++){
    // Bresenham-style even spread of `hits` true values across WINDOW slots
    schedule.push(Math.floor((i+1)*hits/WINDOW) - Math.floor(i*hits/WINDOW) > 0);
  }
  // put an early miss first so the "struggle then succeed" story is legible
  if (schedule[0] === true && hits < WINDOW){
    var j = schedule.indexOf(false); schedule[0]=false; schedule[j]=true;
  }

  var arrow   = document.getElementById('fly-arrow');
  var drawArm = document.getElementById('draw-arm');
  var bowstr  = document.getElementById('bowstring');   // the string path (d swapped: chord vs drawn V)
  var shootArms = document.getElementById('shoot-arms');
  var celeb   = document.getElementById('celebrate-arm');
  var archer  = document.getElementById('archer');
  var burst   = document.getElementById('hit-burst');
  var chime   = document.getElementById('chime-flash');
  var stuck   = document.getElementById('stuck-arrows'); // container for arrows that truly stuck near the mark
  if(!arrow) return;

  // reduced motion: rest on the resolved frame (ONE arrow already stuck in the bullseye)
  if (reduce){ arrow.style.opacity=0; return; }

  // string shapes (archer-local coords): rest = straight chord tip-to-tip; drawn = V pulled to the cheek
  var STRING_REST = 'M58,-42 L58,76';
  var STRING_DRAWN = 'M58,-42 L16,17 L58,76';
  if(bowstr) bowstr.setAttribute('d', STRING_REST);

  var shot = 0, hitsShown = 0;
  // The arrow's HEAD tip sits at scene ~(476,235): the flight to the bullseye is measured from there.
  var mark = document.getElementById('hit-target').transform.baseVal[0].matrix;
  var HIT = {x:mark.e-476, y:mark.f-235};
  // Misses land visibly SHORT or BELOW and stay there briefly, then fade. They never reach the target.
  var MISSES = [
    {x:300, y:150},   // falls short, into the near ground
    {x:470, y:120},   // half-way, drops low
    {x:560, y:150},   // close but drops well BELOW the bullseye
    {x:200, y:70}     // a weak early release, barely past the bow
  ].map(function(m){ return {x:m.x*HIT.x/594, y:m.y}; });   // written for a target 594 away
  var EASE_FLY = 'cubic-bezier(.30,.02,.34,1)';   // a smooth, weighty flight arc
  function anim(el, frames, opts){ return el.animate(frames, Object.assign({fill:'forwards'}, opts)); }

  function shoot(){
    var isHit = schedule[shot % WINDOW];
    var missIdx = shot % MISSES.length;
    shot++;

    // Hard reset — guarantee exactly ONE live arrow, nocked, before every shot.
    if(celeb) celeb.style.opacity = 0; if(shootArms) shootArms.style.opacity = 1;
    arrow.style.opacity = 0;
    arrow.style.transform = 'translate(0,0)';

    // 1) DRAW — string bends into the V, the draw hand + nocked arrow pull back to the cheek (~ -34px)
    if(bowstr) setTimeout(function(){ bowstr.setAttribute('d', STRING_DRAWN); }, 40);
    arrow.style.opacity = 1;
    if(arrow)   anim(arrow,   [{transform:'translate(0,0)'},{transform:'translate(-34px,0)'}], {duration:560, easing:'cubic-bezier(.4,0,.5,1)'});
    if(drawArm) anim(drawArm, [{transform:'translate(0,0)'},{transform:'translate(-34px,0)'}], {duration:560, easing:'cubic-bezier(.4,0,.5,1)'});
    if(archer)  anim(archer,  [{transform:'translateX(0)'},{transform:'translateX(-2px)'}], {duration:560, easing:'ease-out'});

    setTimeout(function(){
      // 2) LOOSE — string snaps to the resting chord, the draw hand releases, a crisp recoil
      if(bowstr) bowstr.setAttribute('d', STRING_REST);
      if(drawArm) anim(drawArm, [{transform:'translate(-34px,0)'},{transform:'translate(2px,0)'},{transform:'translate(0,0)'}], {duration:150, easing:'ease-out'});
      if(archer)  anim(archer, [{transform:'translateX(-2px)'},{transform:'translateX(3px)'},{transform:'translateX(0)'}], {duration:260, easing:'ease-out'});

      // 3) THE ONE ARROW FLIES — from the drawn (-34) position, in a gravity-touched arc to its destination.
      var dest = isHit ? HIT : MISSES[missIdx];
      var midX = -34 + (dest.x+34)*0.52, midY = dest.y*0.5 - (isHit?24:10);   // apex, lifted
      var flight = anim(arrow, [
        {transform:'translate(-34px,0) rotate(-4deg)', opacity:1, offset:0},
        {transform:'translate('+midX+'px,'+midY+'px) rotate(1deg)', opacity:1, offset:0.5},
        {transform:'translate('+dest.x+'px,'+dest.y+'px) rotate('+(isHit?4:16)+'deg)', opacity:1, offset:1}
      ], {duration: isHit?700:560, easing:EASE_FLY});

      flight.onfinish = function(){
        if (isHit){
          // 4a) HIT — the SAME arrow is now buried in the bullseye. Celebrate ONLY here.
          //     Freeze the arrow stuck in the mark, fire the burst/chime, raise the bow, jump.
          arrow.style.transform = 'translate('+HIT.x+'px,'+HIT.y+'px) rotate(4deg)';  // stays stuck
          if(burst){ burst.style.opacity=1; anim(burst,[{transform:'scale(.2)',opacity:1},{transform:'scale(1)',opacity:1,offset:.4},{transform:'scale(1.6)',opacity:0}],{duration:760,easing:'ease-out'}); }
          if(chime){ chime.style.opacity=0; anim(chime,[{opacity:0},{opacity:.6,offset:.3},{opacity:0}],{duration:760,easing:'ease-out'}); }
          if(shootArms) shootArms.style.opacity = 0;
          if(celeb){ celeb.style.opacity=1; }
          if(archer) anim(archer, [
            {transform:'translateY(0)'},{transform:'translateY(-22px)',offset:.34},
            {transform:'translateY(-26px)',offset:.5},{transform:'translateY(-4px)',offset:.8},{transform:'translateY(0)'}
          ], {duration:1000, easing:'cubic-bezier(.3,.7,.35,1)'});
          setTimeout(function(){
            // leave a small "progress trail": keep this hit as a stuck arrow near the mark, then hide the live arrow.
            if(stuck && hitsShown < 2){
              var s = document.createElementNS('http://www.w3.org/2000/svg','g');
              // place trail arrows in the OUTER rings (never the dead-centre bullseye) so they read as
              // "arrows from earlier hits" and can never be mistaken for a second live centre hit.
              var ty = hitsShown ? -24 : 22;
              s.setAttribute('transform','translate(-8,'+ty+') rotate('+(hitsShown?-8:8)+')');
              s.innerHTML='<line x1="-58" y1="0" x2="-8" y2="0" stroke="#e8dcc0" stroke-width="2.2" opacity=".7"/>'+
                '<path d="M-4 0 l-9 -4 l2 4 l-2 4 z" fill="#e7b64b" opacity=".8"/>'+
                '<path d="M-58 0 l-10 -5 l5 5 l-5 5 z" fill="#3fa39f" opacity=".7"/>';
              stuck.appendChild(s); hitsShown++;
            }
            if(celeb) celeb.style.opacity=0; if(shootArms) shootArms.style.opacity=1;
            arrow.style.opacity=0; arrow.style.transform='translate(0,0)';
            next();
          }, 1600);
        } else {
          // 4b) MISS — the SAME arrow lies short/below where it fell; NO celebration.
          //     A brief stick, then it fades, and the archer simply re-nocks and tries again.
          setTimeout(function(){
            anim(arrow, [{opacity:1},{opacity:0}], {duration:340, easing:'ease-in'}).onfinish=function(){
              arrow.style.opacity=0; arrow.style.transform='translate(0,0)';
            };
            setTimeout(next, 360);
          }, 360);
        }
      };
    }, 620);
  }
  function next(){ setTimeout(shoot, 480); }
  // kick off after fonts/paint settle
  setTimeout(shoot, 800);
})();
</script>"""


# --- login page (multi-user) -----------------------------------------------
# Apple-style scroll auth: the page OPENS on the RICH Option E hero (giant gold wordmark, the
# poetic outsider tagline, the four chips — identical to /welcome) over a FIXED animated Option E
# scene (the lone archer looses arrows at a distant target — miss, miss, hit + celebration). The
# scene keeps running behind everything and NEVER reloads; scrolling down (or clicking ↓ enter the
# forest / the nav "Log in") slides a GLASSMORPHIC login/signup card UP over the SAME still-visible
# scene. Reuses the shared design system (/static/eklavya.css) and the Option E hero classes.
# The form action, field names, {{start}}/{{error}} slots and the Log in / Sign up tab toggle are
# all preserved for the auth flow + tests. The scene JS is injected before </body>.
_LOGIN = (r"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Ekalavya — the AI coding tutor that won't give you the answer</title>
<meta name="description" content="It says there's a bug, not where. Practise on small broken projects, get graded by hidden tests, and see what you can do without AI. Free and open source.">
<meta property="og:title" content="Ekalavya — the AI coding tutor that won't give you the answer">
<meta property="og:description" content="It says there's a bug, not where. Small broken projects, hidden tests, mock interviews. Free and open source.">
<meta property="og:type" content="website"><meta property="og:image" content="{{site}}/static/preview.jpg"><meta name="twitter:card" content="summary_large_image">
<link rel="stylesheet" href="/static/fonts.css">
<link rel="stylesheet" href="/static/eklavya.css">
<style>
/* Apple-style scroll: a FIXED full-viewport animated Option E scene, content scrolls above it.
   The hero opens on the RICH brand (Option E hero); scrolling slides a glassmorphic auth card UP
   over the SAME still-running scene (visible around/through the frosted glass). ONE .scene-fixed
   instance is rendered → the background is byte-identical in both states and never reloads. */
html{scroll-behavior:smooth;overflow-x:clip}
body{min-height:100vh;margin:0;padding:0;background:var(--indigo-night);overflow-x:clip}
/* 1) the animated scene. Wide screens: a fixed right-hand column, with the copy and the form on the left, so
   nothing is ever read on top of it. Narrower: a band above the wordmark that scrolls away with the page. */
.scene-fixed{position:fixed;z-index:0;top:0;bottom:0;left:57vw;right:0}
.scene-fixed svg{width:100%;height:100%;display:block}
@media(max-width:999px){
 .scene-fixed{position:absolute;left:0;top:58px;bottom:auto;height:var(--scene-h)}
}
/* dark-indigo scrim over the scene for legibility (keeps the artwork readable behind glass) */
.scene-scrim{position:fixed;inset:0;z-index:0;pointer-events:none;
  background:linear-gradient(180deg,rgba(10,13,28,.34) 0%,rgba(10,13,28,.20) 42%,rgba(10,13,28,.58) 100%)}
/* 2) scrolling content above the scene */
.scroll{position:relative;z-index:1}
/* a thin brand bar floating over the top of the hero (transparent, never competes with the wordmark) */
.land-nav{position:absolute;top:0;left:0;right:0;z-index:5;border-bottom:0;background:transparent;padding:20px clamp(26px,6vw,90px)}
/* HERO — the rich Option E hero, full-viewport, copy pinned to the bottom-left like the Option E mock */
.auth-hero{position:relative;min-height:100svh;display:flex;flex-direction:column;justify-content:flex-end}
/* AUTH — a full-viewport section that slides its glassmorphic card UP over the same scene */
.auth-sec{min-height:100svh;display:flex;flex-direction:column;align-items:center;justify-content:center;
  padding:56px 22px;text-align:center}
@media(min-width:1000px){.auth-sec{align-items:flex-start;padding-left:clamp(26px,6vw,90px)}}
.glass{width:100%;max-width:460px;text-align:left;
  background:rgba(10,13,28,.55);backdrop-filter:blur(16px) saturate(1.25);-webkit-backdrop-filter:blur(16px) saturate(1.25);
  border:1px solid var(--line-gold);border-radius:18px;
  box-shadow:0 24px 70px -20px rgba(0,0,0,.7),0 1px 0 rgba(247,217,138,.08) inset;
  padding:34px 34px 30px;
  /* rest state for the slide-up reveal (JS toggles .in when the card scrolls into view) */
  opacity:0;transform:translateY(38px);transition:opacity .7s cubic-bezier(.2,.7,.3,1),transform .7s cubic-bezier(.2,.7,.3,1)}
.glass.in{opacity:1;transform:none}
.glass form{display:flex;flex-direction:column}
.err{font-family:var(--f-mono);font-size:12px;letter-spacing:.02em;color:var(--vermilion-glow);
  border:1px solid rgba(214,59,42,.4);background:rgba(143,35,24,.16);border-radius:4px;
  padding:9px 12px;margin:0 0 16px}
/* honour reduced-motion: no slide, no bob — the card is simply present */
@media(prefers-reduced-motion:reduce){.glass{opacity:1;transform:none;transition:none}}
@media(max-width:560px){.glass{padding:26px 20px 24px}.glass .ah{font-size:24px}.auth-sec{padding:44px 16px}}
/* MOBILE tidy (phones): the fixed target/sun/bow scene bled awkwardly past the right edge of
   the auth card and left dead space above it. Deepen the scrim behind the card so the artwork
   reads as a calm backdrop (not a cropped graphic beside the form), and lift the card up so it
   sits just below the hero instead of floating mid-void. Desktop scene is untouched. */
@media(max-width:560px){
 .auth-sec{min-height:auto;padding:20px 16px calc(40px + env(safe-area-inset-bottom,0px));justify-content:flex-start}
 .scene-scrim{background:linear-gradient(180deg,rgba(10,13,28,.5) 0%,rgba(10,13,28,.42) 40%,rgba(10,13,28,.72) 100%)}
 /* a soft vignette right behind the card kills the right-edge bleed of the target graphic */
 .auth-sec::before{content:"";position:fixed;inset:0;z-index:0;pointer-events:none;
   background:radial-gradient(120% 80% at 50% 88%,rgba(10,13,28,.82),rgba(10,13,28,.35) 60%,transparent)}
 .glass{position:relative;z-index:1}
}
/* PHONES (≤430px): the full-height hero pushed the sign-in card entirely below the fold, so the
   first paint was a near-empty brand screen. Shrink the hero to ~64svh and give the scroll cue a
   pulsing gold pill so the card peeks into the first viewport and the way down is obvious. Desktop
   (rules above, no max-width) is untouched. */
@media(max-width:430px){
 .auth-hero{min-height:62svh;padding-bottom:14px}
 /* the shared phone rule pushes hero copy down 52vh (to clear the landing scene); on the AUTH
    route pull it back up so the hero fits ~62svh and the sign-in card peeks into the first paint. */
 .auth-hero .hero-copy{padding-top:10px;padding-bottom:14px}
 .auth-hero .hero-sub{margin-bottom:8px;font-size:clamp(14px,4vw,20px)}
 .auth-hero .hero-meta{display:none}   /* the four meta chips are decorative — drop them so the card rises */
 .auth-sec{padding-top:8px}
 .auth-hero .scrollcue{display:none !important}   /* the form is already in view */
 .scrollcue{display:inline-block;margin-top:10px;padding:8px 18px;border-radius:999px;
   color:var(--gold-bright);background:rgba(9,12,24,.6);border:1px solid var(--line-gold);
   box-shadow:0 6px 18px -8px rgba(0,0,0,.8);animation:cuebob 1.6s ease-in-out infinite}
 @keyframes cuebob{0%,100%{transform:translateY(0)}50%{transform:translateY(4px)}}
 @media(prefers-reduced-motion:reduce){.scrollcue{animation:none}}
}
</style></head><body>
<div class="scene-fixed">""" + _near_scene() + r"""</div>
<div class="scene-scrim"></div>
<div class="scroll">
  <!-- thin brand bar; "Log in" scrolls to the auth card over the same scene -->
  <div class="land-nav">
    <div class="brand"><svg width="22" height="26" viewBox="0 0 58 76"><path d="M14 6 C40 24 40 52 14 70" stroke="#e7b64b" stroke-width="3.4" stroke-linecap="round" fill="none"/><line x1="14" y1="6" x2="14" y2="70" stroke="#57d3ce" stroke-width="1.4"/><line x1="14" y1="38" x2="50" y2="38" stroke="#f7d98a" stroke-width="2"/><path d="M50 38 l-7 -5 M50 38 l-7 5" stroke="#f7d98a" stroke-width="2" stroke-linecap="round"/></svg> EKALAVYA</div>
    <div class="links"><a href="/about" style="color:inherit;text-decoration:none">The Method</a><a href="/about" style="color:inherit;text-decoration:none">Manifesto</a><a href="/story" style="color:inherit;text-decoration:none">The Story</a><a href="https://github.com/govinda610/ekalavya" style="color:inherit;text-decoration:none">GitHub</a></div>
    <span style="flex:1"></span>
    <a class="btn btn-ghost" style="padding:9px 18px" href="#auth" onclick="authMode('login')">Log in</a>
    <a class="btn btn-ghost" style="padding:9px 18px" href="#auth" onclick="authMode('signup')">Sign up</a>
  </div>

  <!-- ============================================================
       HERO — the RICH Option E hero (identical to /welcome), over the
       FIXED animated scene. the Option E mock · hero-copy.
       ============================================================ -->
  <header class="auth-hero" id="hero">
    <!-- rotating yantra behind (from Option E) -->
    <svg class="hero-yantra" viewBox="0 0 400 400" aria-hidden="true">
      <g class="spin" fill="none" stroke="#e7b64b" stroke-width="1">
        <circle cx="200" cy="200" r="190"/><circle cx="200" cy="200" r="150"/><circle cx="200" cy="200" r="110"/><circle cx="200" cy="200" r="70"/>
      </g>
    </svg>
    <div class="hero-copy">
      <div class="hero-tag">An AI tutor for the self-taught</div>
      <h1 class="eka">EKALAVYA</h1>
      <div class="eka-deva">एकलव्य · स्वाध्याय · self-study</div>
      <p class="hero-sub">An AI coding tutor that <b>won't give you the answer.</b> It says there is a bug, not where. You practise on small broken projects, hidden tests grade you, and it tracks <b>what you can do without AI.</b> Named after the archer who was refused a teacher and taught himself.</p>
      <div class="hero-meta">
        <span>Free and <b>open source</b></span>
        <span>Runs on <b>your computer</b></span>
        <a href="https://github.com/govinda610/ekalavya" style="text-decoration:none;display:flex"><span><b>Get it on GitHub →</b></span></a>
      </div>
    </div>
    <!-- ↓ scrolls the auth card UP over the same scene (no page/scene reload) -->
    <a class="scrollcue" href="#auth" style="text-decoration:none">↓ log in or sign up</a>
  </header>
  <section class="auth-sec" id="auth">
    <div class="glass auth-form">
      <div class="auth-tabs" id="auth-tabs" role="tablist" aria-label="Authentication mode">
        <span class="on" id="tab-login" role="tab" tabindex="0" aria-selected="true" onclick="authMode('login')">Log in</span>
        <span id="tab-signup" role="tab" tabindex="0" aria-selected="false" onclick="authMode('signup')">Sign up</span>
      </div>
      <div class="ah" id="auth-h">Welcome</div>
      <div class="asub" id="auth-sub">Pick up where you left off.</div>
      {{notice}}
      {{error}}
      <div class="err" id="client-err" style="display:none"></div>
      <form method="post" action="/login" id="authform">
        <input type="hidden" name="token" value="{{token}}">
        <div class="field" id="email-field"><label class="field-lbl" for="email">Email</label>
          <input id="email" class="inp" name="email" type="email" autocomplete="username" required></div>
        <div class="field" id="password-field"><label class="field-lbl" for="password" id="password-lbl">Password</label>
          <input id="password" class="inp" name="password" type="password" autocomplete="current-password" required></div>
        <div class="field" id="confirm-field" style="display:none"><label class="field-lbl" for="confirm">Confirm password</label>
          <input id="confirm" class="inp" name="confirm" type="password" autocomplete="new-password"></div>
        <div class="signup-note" id="pw-hint" style="display:none;font-family:var(--f-serif);font-style:italic;font-size:13px;color:var(--parch-dim);margin:-2px 0 14px">At least 10 characters. We never store your password itself, only a scrambled form of it.</div>
        <button type="submit" class="btn btn-gold" id="auth-submit" style="width:100%;justify-content:center;margin-top:8px">Log in</button>
        <p style="margin:18px 0 0;text-align:center;font-family:var(--f-body);font-size:15px"><a id="auth-other" href="/forgot" style="color:var(--gold-bright);text-underline-offset:4px;display:inline-block;padding:8px">Forgot your password?</a></p>
      </form>
      <p style="margin:14px 0 0;text-align:center;font-family:var(--f-body);font-size:15px;color:var(--parch-dim)">Free and open source: <a href="https://github.com/govinda610/ekalavya" style="color:var(--gold-bright);text-underline-offset:4px">run it on your own computer</a></p>
    </div>
  </section>
</div>
<script>
// Visual Log-in ↔ Sign-up toggle. Auth is email/password only (no OAuth). Both tabs post a
// REAL form — login → /login, signup → /signup (which creates the account) — sharing one
// themed form; the signup tab reveals a confirm field + a password hint. /forgot (email only)
// and /reset (new password twice) are the same form with other fields showing.
function authMode(m){
  const login=m==='login', forgot=m==='forgot', reset=m==='reset', newpw=m==='signup'||reset;
  const show=(id,on)=>{ document.getElementById(id).style.display=on?'':'none'; };
  show('auth-tabs',login||m==='signup'); show('email-field',!reset); show('password-field',!forgot);
  document.getElementById('email').required=!reset; document.getElementById('password').required=!forgot;
  document.getElementById('password-lbl').textContent=reset?'New password':'Password';
  const other=document.getElementById('auth-other'); other.textContent=login?'Forgot your password?':'Back to log in';
  other.href=login?'/forgot':'/login'; other.parentNode.style.display=m==='signup'?'none':'';
  document.getElementById('tab-login').classList.toggle('on',login);
  document.getElementById('tab-login').setAttribute('aria-selected',login);
  document.getElementById('tab-signup').classList.toggle('on',!login);
  document.getElementById('tab-signup').setAttribute('aria-selected',!login);
  document.getElementById('auth-h').textContent = login ? 'Welcome' : forgot ? 'Forgot your password?' : reset ? 'Choose a new password' : 'Create your account';
  document.getElementById('auth-sub').textContent = login
    ? 'Pick up where you left off.'
    : forgot ? 'Enter your email and we will send you a link to choose a new one.'
    : reset ? 'You will be signed out everywhere else.'
    : '{{signup_note}}';
  document.getElementById('confirm-field').style.display = newpw ? 'block' : 'none';
  document.getElementById('pw-hint').style.display = newpw ? 'block' : 'none';
  document.getElementById('confirm').required = newpw;
  document.getElementById('password').setAttribute('autocomplete', login ? 'current-password' : 'new-password');
  document.getElementById('authform').setAttribute('action', '/'+m);
  document.getElementById('auth-submit').textContent = login ? 'Log in' : forgot ? 'Send me a link' : reset ? 'Save the new password' : 'Create account';
  document.getElementById('client-err').style.display='none';
}
// client-side guard on a new password: length + match, so obvious mistakes never round-trip.
try{ if(hasError()) document.getElementById('email').value=sessionStorage.getItem('ek_login_email')||''; }catch(_){}
function hasError(){ return [...document.querySelectorAll('.err')].some(x=>x.id!=='client-err' && x.textContent.trim()); }
document.getElementById('authform').addEventListener('submit',function(e){
  try{ sessionStorage.setItem('ek_login_email', document.getElementById('email').value); }catch(_){}
  if(document.getElementById('confirm').required){
    const p=document.getElementById('password').value, c=document.getElementById('confirm').value;
    const msg = p.length<10 ? 'Password must be at least 10 characters.' : (p!==c ? 'Passwords do not match.' : '');
    if(msg){ e.preventDefault(); const el=document.getElementById('client-err'); el.textContent=msg; el.style.display='block'; }
  }
});
// Slide-up reveal: the glass card fades + rises the first time it scrolls into view — the
// FIXED scene behind it never moves or reloads. If the page should open ON the auth card
// (arriving on /signup, an explicit #auth link, or a bounced-back error/notice), reveal it
// straightaway, scroll it into view over the same scene, and focus the first field.
(function(){
  const card=document.querySelector('.glass');
  const auth=document.getElementById('auth');
  // a SERVER-rendered error/notice means the visitor already submitted — jump to the card.
  // (Ignore the always-present, hidden #client-err validation placeholder.)
  const hasMsg=[...card.querySelectorAll('.err, .notice')].some(el=>el.id!=='client-err' && el.textContent.trim());
  const openOnAuth = location.hash==='#auth' || {{open_on_form}} || hasMsg;
  if(openOnAuth){
    card.classList.add('in');
    auth.scrollIntoView({block:'center'});   // over the SAME fixed scene — no reload
    document.getElementById('{{start}}'==='reset' ? 'password' : 'email').focus({preventScroll:true});
  } else if('IntersectionObserver' in window){
    const io=new IntersectionObserver(function(es){
      es.forEach(function(en){ if(en.isIntersecting){ card.classList.add('in'); io.disconnect(); } });
    },{threshold:.35});
    io.observe(card);
  } else { card.classList.add('in'); }  // no-IO fallback: just show it
})();
authMode('{{start}}');
</script>
""" + _HERO_JS + r"""
</body></html>""")


# --- public landing (brand mode, marketing) --------------------------------
# Reuses the Option-E landing markup: the outsider pitch as the anchor, one hero
# illustration (lone archer before the stone idol), one clear CTA, varied-weight feature
# cards. Sparing gold on the uniform indigo ground.
_HEAD = (
    '<link rel="stylesheet" href="/static/fonts.css">'
    '<link rel="stylesheet" href="/static/eklavya.css">'
)

_LANDING = r"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Ekalavya — the archer who taught himself</title>
<meta name="description" content="Ekalavya is a self-directed coaching guru for technical interview prep: gated drills tuned to your weakest spots, honest scorecards, and a mastery forest that grows as you do.">
<meta name="robots" content="index,follow">
<meta property="og:title" content="Ekalavya — the archer who taught himself">
<meta property="og:description" content="A self-directed coaching guru for technical interview prep — gated drills, honest scorecards, and a mastery forest that grows as you do.">
<meta property="og:type" content="website">
""" + _HEAD + r"""
<style>body{padding:0;min-height:100vh}
/* the landing sits ON the hero itself — the animated Option E scene fills the hero band,
   the copy is pinned to the bottom, exactly as in the Option E mock. The
   shared .landing indigo ground carries the section below the hero (feature cards). */
/* a fixed brand bar floats over the top of the full-bleed hero (Option E has no nav; we add a
   thin one for auth entry, kept transparent so it never competes with the giant wordmark) */
.land-nav{position:absolute;top:0;left:0;right:0;z-index:5;border-bottom:0;background:transparent;padding:20px clamp(26px,6vw,90px)}
</style></head><body>
<div class="landing">
  <div class="land-nav">
    <div class="brand"><svg width="22" height="26" viewBox="0 0 58 76"><path d="M14 6 C40 24 40 52 14 70" stroke="#e7b64b" stroke-width="3.4" stroke-linecap="round" fill="none"/><line x1="14" y1="6" x2="14" y2="70" stroke="#57d3ce" stroke-width="1.4"/><line x1="14" y1="38" x2="50" y2="38" stroke="#f7d98a" stroke-width="2"/><path d="M50 38 l-7 -5 M50 38 l-7 5" stroke="#f7d98a" stroke-width="2" stroke-linecap="round"/></svg> EKALAVYA</div>
    <div class="links"><a href="/about" style="color:inherit;text-decoration:none">The Method</a><a href="/about#loop" style="color:inherit;text-decoration:none">Skill Forest</a><a href="/about" style="color:inherit;text-decoration:none">Manifesto</a><a href="/story" style="color:inherit;text-decoration:none">The Story</a></div>
    <span style="flex:1"></span>
    <a class="btn btn-ghost" style="padding:9px 18px" href="/login">Log in</a>
    <a class="btn btn-stone" style="padding:9px 20px" href="/signup">Begin your self-study</a>
  </div>

  <!-- ============================================================
       HERO — FULL-BLEED · DYNAMIC (Option E, ported verbatim)
       the Option E mock · <header class="hero"> …
       ============================================================ -->
  <header class="hero">
    <!-- rotating yantra behind (from Option E) -->
    <svg class="hero-yantra" viewBox="0 0 400 400" aria-hidden="true">
      <g class="spin" fill="none" stroke="#e7b64b" stroke-width="1">
        <circle cx="200" cy="200" r="190"/><circle cx="200" cy="200" r="150"/><circle cx="200" cy="200" r="110"/><circle cx="200" cy="200" r="70"/>
      </g>
    </svg>

    <!-- the scene: lone Bhil archer + clay Droṇa + spinning sun + flying arrow + target, beside the copy
         on wide screens and above it on the rest -->
    <div class="hero-scene">""" + _near_scene() + r"""</div>

    <div class="hero-copy">
      <div class="hero-tag">An AI tutor for the self-taught</div>
      <h1 class="eka">EKALAVYA</h1>
      <div class="eka-deva">एकलव्य · स्वाध्याय · self-study</div>
      <p class="hero-sub">The <b>hall was closed</b> to him — so he walked into the forest, raised a statue of the guru who refused him, and taught himself to outshoot the princes. An AI coding tutor for <b>the self-taught, the boundary-crossers, the ones told they couldn't be taught.</b></p>
      <div class="hero-meta">
        <span>Guru: <b>the statue</b></span>
        <span>Arena: <b>the forest</b></span>
        <span>Path: <b>svādhyāya</b> · self-study</span>
        <span>Teacher’s fee (dakshinā): <b>the thumb</b></span>
      </div>
    </div>
    <!-- the CTA: "enter the forest" leads into the app (multi-user → /login) -->
    <a class="scrollcue" href="/" style="text-decoration:none">↓ log in or sign up</a>
  </header>
  <div class="land-feats" id="method">
    <div class="frame feat big"><div class="corner-tr"></div><div class="corner-bl"></div>
      <div class="fi"><svg width="26" height="26" viewBox="0 0 24 24" fill="none"><path d="M4 12 C10 7 14 7 20 12 C14 17 10 17 4 12" stroke="#f7d98a" stroke-width="1.6"/><line x1="4" y1="12" x2="20" y2="12" stroke="#f7d98a" stroke-width="1.6"/><path d="M20 12 l-5 -3 M20 12 l-5 3" stroke="#f7d98a" stroke-width="1.6"/></svg></div>
      <h4>Grades what you can do alone</h4><p>Ekalavya measures your <b>unaided</b> accuracy and separates it from AI-assisted — so you always know your real, portable skill. Paste a full answer and the round is lost; type it yourself and win the XP back.</p></div>
    <div class="frame feat"><div class="corner-tr"></div><div class="corner-bl"></div>
      <div class="fi"><svg width="24" height="24" viewBox="0 0 24 24" fill="none"><path d="M12 3 L20 8 V16 L12 21 L4 16 V8 Z" stroke="#e7b64b" stroke-width="1.6"/></svg></div>
      <h4>A forest to walk</h4><p>Your topics on a winding path, not a tangle of hundreds. Master one, the next lights up.</p></div>
    <div class="frame feat"><div class="corner-tr"></div><div class="corner-bl"></div>
      <div class="fi"><svg width="24" height="24" viewBox="0 0 24 24" fill="none"><path d="M6 4h11a2 2 0 0 1 2 2v14H8a2 2 0 0 1-2-2z" stroke="#57d3ce" stroke-width="1.6"/></svg></div>
      <h4>A guru that writes</h4><p>Lessons, diagrams, and interactive visuals authored right in your canvas — and saved to a library you revisit.</p></div>
  </div>
</div>
""" + _HERO_JS + r"""
</body></html>"""


# --- About Ekalavya (public, brand mode) -----------------------------------
# A static page in Option E's typography: WHAT it is, WHAT it stands for (the Ekalavya story),
# and HOW to use it (the loop: practice → drills graded unaided → forest/mastery → effectiveness).
# Reachable from the landing/login nav ("The Method" / "Manifesto"). Reuses the shared Option E
# design-system classes (.wrap, .eyebrow, h2.sec, .sec-sub, .frame, .divider, .dotrule, footer).
_ABOUT = r"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Ekalavya — About the method</title>
<meta name="description" content="What Ekalavya is, the self-taught-archer story it is named for, and how its practice loop turns every stumble into a scheduled drill.">
<meta name="robots" content="index,follow">
<meta property="og:title" content="Ekalavya — About the method">
<meta property="og:description" content="The self-taught-archer story behind Ekalavya, and how its practice loop turns every stumble into a scheduled drill.">
<meta property="og:type" content="website">
""" + _HEAD + r"""
<style>body{padding:0}
/* a slim About hero: the gold wordmark on the uniform indigo ground (no scene — this is a read page) */
.about-nav{display:flex;align-items:center;gap:14px;padding:20px clamp(26px,6vw,90px);border-bottom:1px solid var(--line-soft)}
.about-hero{padding:clamp(56px,9vw,110px) clamp(26px,6vw,90px) clamp(30px,5vw,60px);max-width:1000px}
.about-hero .hero-tag{margin-bottom:18px}
.about-hero h1.eka{font-size:clamp(46px,8vw,104px)}
/* the how-to loop: four numbered steps on a winding gold thread */
.loop{display:grid;grid-template-columns:repeat(4,1fr);gap:18px;margin-top:8px}
.loop .step{padding:22px 22px 24px;position:relative}
.loop .step .n{font-family:var(--f-display);font-weight:800;font-size:30px;color:transparent;
  background:linear-gradient(180deg,#fff6df,var(--gold) 60%,var(--gold-deep));-webkit-background-clip:text;background-clip:text;
  font-variant-numeric:tabular-nums;line-height:1}
.loop .step h4{font-family:var(--f-title);font-size:18px;color:var(--parch);margin:12px 0 6px}
.loop .step p{font-family:var(--f-body);font-size:14px;color:var(--parch-dim);margin:0;line-height:1.55}
.loop .step .deva{font-family:var(--f-deva);font-size:14px;color:var(--gold-bright);margin-top:8px}
@media(max-width:820px){.loop{grid-template-columns:1fr 1fr}}
@media(max-width:520px){.loop{grid-template-columns:1fr}}
/* the story reads as one flowing column of serif prose */
.story{max-width:70ch}
.story p{font-family:var(--f-body);font-size:17px;color:var(--parch-dim);line-height:1.7;margin:0 0 18px}
.story p b{color:var(--parch);font-weight:600}
.story .pull{font-family:var(--f-serif);font-style:italic;font-size:clamp(20px,2.6vw,28px);color:var(--gold-bright);
  line-height:1.4;margin:26px 0;padding-left:20px;border-left:2px solid var(--gold-deep)}
.stands{display:grid;grid-template-columns:repeat(2,1fr);gap:18px;margin-top:8px}
.stands .frame{padding:24px 26px}
.stands h4{font-family:var(--f-title);font-size:19px;color:var(--gold-bright);margin:0 0 6px}
.stands p{font-family:var(--f-body);font-size:15px;color:var(--parch-dim);margin:0;line-height:1.6}
@media(max-width:640px){.stands{grid-template-columns:1fr}}
@media(max-width:520px){.about-home{display:none}}
</style></head><body>
<div class="landing">
  <!-- thin brand bar, mirrors the landing/login nav -->
  <div class="about-nav">
    <div class="brand" style="font-family:var(--f-display);font-weight:700;font-size:18px;color:var(--gold-bright);letter-spacing:.08em;display:flex;align-items:center;gap:9px"><svg width="22" height="26" viewBox="0 0 58 76"><path d="M14 6 C40 24 40 52 14 70" stroke="#e7b64b" stroke-width="3.4" stroke-linecap="round" fill="none"/><line x1="14" y1="6" x2="14" y2="70" stroke="#57d3ce" stroke-width="1.4"/><line x1="14" y1="38" x2="50" y2="38" stroke="#f7d98a" stroke-width="2"/><path d="M50 38 l-7 -5 M50 38 l-7 5" stroke="#f7d98a" stroke-width="2" stroke-linecap="round"/></svg> EKALAVYA</div>
    <span style="flex:1"></span>
    <a class="btn btn-ghost about-home" style="padding:9px 18px" href="/welcome">Home</a>
    <a class="btn btn-stone" style="padding:9px 20px" href="/login">Enter the forest</a>
  </div>

  <!-- HERO — the gold wordmark + the one-line claim -->
  <header class="about-hero">
    <div class="hero-tag">About the method</div>
    <h1 class="eka">EKALAVYA</h1>
    <div class="eka-deva">एकलव्य · स्वाध्याय · self-study</div>
    <p class="hero-sub">An AI coding tutor for <b>the self-taught, the boundary-crossers, the ones told they couldn't be taught</b> — built to grade what you can do <b>unaided</b>, and to grow that unaided ability the honest way.</p>
  </header>

  <!-- 1 · WHAT IT IS -->
  <section class="wrap">
    <div class="eyebrow"><span class="num">01</span> What it is</div>
    <h2 class="sec">A guru that refuses to do the work for you</h2>
    <p class="sec-sub">Most AI tutors hand you the answer. Ekalavya does the opposite: it is a Socratic coding guru that teaches, sets drills, and then <b>grades what you can do on your own</b> — separating your real, portable skill from what the AI carried for you.</p>
    <div class="story">
      <p>Ekalavya is a terminal-and-web coding tutor. It authors lessons, diagrams, and interactive visuals into a canvas you keep; it walks you along a <b>forest of mastery</b> — learning groves on a winding path rather than a flat wall of nodes; and after every session it shows you, honestly, whether you are actually getting better.</p>
      <p>Its one non-negotiable: it measures your <b>unaided accuracy</b> and keeps it separate from AI-assisted work. Paste a full answer and the round is lost — the streak breaks, merit drops. Type it yourself and you reclaim it. The point is not to look productive; it is to <b>become</b> capable.</p>
    </div>
  </section>
  <div class="divider"></div>

  <!-- 2 · WHAT IT STANDS FOR — the story -->
  <section class="wrap">
    <div class="eyebrow"><span class="num">02</span> What it stands for · the story</div>
    <h2 class="sec">The hall was closed to him — so he taught himself</h2>
    <div class="story">
      <p>In the Mahābhārata, <b>Ekalavya</b> is a forest-dwelling Bhil boy who wants to learn archery from Droṇa, the greatest teacher of the age. Droṇa refuses him — he is an outsider, born outside the circle allowed to be taught.</p>
      <p>So Ekalavya walks back into the forest, shapes a <b>clay statue</b> of the guru who turned him away, and practises before it, alone, until he can outshoot the very princes the hall was built for. When Droṇa discovers this self-taught mastery, he demands his fee — <b>dakshinā</b> — and asks for Ekalavya's right thumb, so the outsider can never surpass his favoured student. Ekalavya gives it, without a word.</p>
      <p class="pull">A story of a boundary-crosser who was denied a teacher, taught himself anyway, and was made to pay for it.</p>
      <p>We keep the discipline and the devotion — and we refuse the ending. This tutor is the statue turned kind: the guru you were denied, rebuilt to <b>teach you rather than break you</b>. It stands for the self-taught, and it is engineered so that what you earn here is <b>yours to keep</b> — no thumb owed.</p>
    </div>
    <div class="stands">
      <div class="frame"><div class="corner-tr"></div><div class="corner-bl"></div>
        <h4>Merit you can carry</h4><p>Your unaided score is portable proof of skill — not a number inflated by the model doing your thinking.</p></div>
      <div class="frame"><div class="corner-tr"></div><div class="corner-bl"></div>
        <h4>Honesty over comfort</h4><p>It tells you when you only <i>think</i> you know something — the calibration gap between confidence and truth.</p></div>
    </div>
  </section>
  <div class="divider"></div>

  <!-- 3 · HOW TO USE IT — the loop -->
  <section class="wrap">
    <div class="eyebrow"><span class="num">03</span> How to use it · the loop</div>
    <h2 class="sec">Practise · graded unaided · walk the forest · check the trend</h2>
    <p class="sec-sub">One simple loop, repeated. Each turn of it moves a grove from locked to lit, and moves your real ability up.</p>
    <div class="loop">
      <div class="frame step"><div class="corner-tr"></div><div class="corner-bl"></div>
        <div class="n">01</div><h4>Practise in the Arena</h4><p>The guru sets a drill and teaches around it — lessons and visuals authored into your canvas as you go.</p><div class="deva">अभ्यास · practice</div></div>
      <div class="frame step"><div class="corner-tr"></div><div class="corner-bl"></div>
        <div class="n">02</div><h4>Graded unaided</h4><p>Solve it yourself and your unaided accuracy is recorded; lean on the AI and that round is scored as assisted, kept separate.</p><div class="deva">स्वाध्याय · self-study</div></div>
      <div class="frame step"><div class="corner-tr"></div><div class="corner-bl"></div>
        <div class="n">03</div><h4>Walk the forest</h4><p>Mastered skills light up groves on the winding path; the next grove unlocks only when the last is truly yours.</p><div class="deva">वन · the forest</div></div>
      <div class="frame step"><div class="corner-tr"></div><div class="corner-bl"></div>
        <div class="n">04</div><h4>Check the trend</h4><p>Effectiveness answers one question — <i>am I getting better?</i> — with your unaided trend, dependency gap, and ability curve.</p><div class="deva">प्रगति · progress</div></div>
    </div>
    <div class="dotrule" style="margin-top:34px"><i></i><i></i><i></i><i></i><i></i><i></i><i></i></div>
    <div class="btn-row" style="justify-content:center;margin-top:26px">
      <a class="btn btn-gold" href="/login">Enter the forest — begin</a>
      <a class="btn btn-stone" href="/welcome">Back to home</a>
    </div>
  </section>

  <footer>
    <div class="fw">EKALAVYA</div>
    <div class="fd">विद्या ददाति विनयम् — knowledge gives humility</div>
    <div class="fm">एकलव्य · स्वाध्याय · an AI coding tutor for the self-taught</div>
  </footer>
</div>
</body></html>"""
