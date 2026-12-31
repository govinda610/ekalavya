"""Expose Ekalavya's deterministic spine as an MCP server.

This realises "any agent can drive Ekalavya": a coding agent (Claude Code, Cursor,
…) becomes the teaching brain, while Ekalavya provides the real state — spaced
repetition, ratings, sandbox grading, streaks. The other agent runs the session
by calling these tools.

Note: over stdio, stdout IS the protocol wire, so nothing here prints to it.
"""

from __future__ import annotations

# Told to every agent that connects, before it calls anything.
INSTRUCTIONS = """Ekalavya is the learner's own tutor state: profile, vision and goals, priorities,
mastery ratings, spaced-repetition reviews and graded attempts. You are the teacher; these tools
are the record. Start a session with `session_brief` (who they are, what to work on, what is due).
Teach Socratically: make them recall and produce before you explain, and never hand over a full
solution they have not attempted. Record every answer through a grader (`grade_and_record` for a
code drill, `grade` for maths, numeric, choice or written answers); never record a result you
judged yourself. Ask their confidence on a 1-3 scale (1 guessing, 2 pretty sure, 3 certain)
before revealing anything. Use `schedule_review` for a gap that came up without a drill. When
they are done, call `end_session` with a note, so the next session, here or in the app, carries on
from it. The
`practice_session` prompt has the full teaching method."""


def build_server():
    """Build the FastMCP server with Ekalavya's tools registered."""
    from mcp.server.fastmcp import FastMCP

    from . import progress, report, tools
    from .db import init_db

    init_db()
    server = FastMCP("Ekalavya", instructions=INSTRUCTIONS)

    def _with_paste_penalty(result: str, pasted: bool) -> str:
        # Over MCP we can't see keystrokes, so the connected assistant reports a paste
        # (`pasted_solution`). With the cheat penalty on, that costs XP like a paste on the web;
        # with it off, nothing happens.
        from . import settings

        if not (pasted and settings.get_death_on_cheat()):
            return result
        lost = progress.penalise("a pasted solution, reported over MCP")["lost"]
        return (result + f"\nCheat penalty applied: -{lost} XP and the streak is broken, because the "
                "learner pasted the solution. Tell them plainly; typing the next answer themselves "
                "reclaims the XP.")

    @server.tool()
    def session_brief() -> str:
        """Call first. The learner's profile (vision, goals, standing instructions, notes from
        past sessions), their priorities, saved teaching preferences, time since the last
        session and what is due for review."""
        from . import doubts, learned, online_test, oss, papers, priorities

        progress.ensure_session(30, "agent")
        parts = [report.session_context_line(), priorities.summary_line(),
                 report.preferences_block(), report.projects_block(), report.carryover_note(), doubts.block(), learned.block(), papers.block(), oss.block(), online_test.block(for_agent=True), tools.list_goals(),
                 "Profile:\n" + tools.read_profile()]
        return "\n\n".join(p for p in parts if p)

    @server.tool()
    def end_session(note: str) -> dict:
        """Call when the learner is done. `note`: 1-3 sentences for the start of their next session,
        in the app or here: what they worked on, where they stopped, what to do next. Returns what they
        cleared, what to revisit and when each review comes back; tell them."""
        from .session_close import close_with_note

        return close_with_note(note)

    @server.tool()
    def review_queue() -> dict:
        """The spaced reviews due now, most overdue first (concept, track, days overdue, lapses),
        and `kickoff`: how to run them. Quiz each from memory before any hint, then grade it under
        that exact concept name so its next review is rescheduled."""
        from .scheduling import review_kickoff, session_minutes
        from .scheduling import review_queue as _queue

        queue = _queue()
        return {"count": len(queue), "minutes": session_minutes(len(queue)), "items": queue,
                "kickoff": review_kickoff(queue) if queue else ""}

    @server.tool()
    def get_priorities() -> list[dict]:
        """The tracks the learner chose to work on: horizon (now, next, later, paused), order,
        the reason for each, and a warning when one sits ahead of its prerequisite."""
        from . import priorities

        return [p for p in priorities.list_priorities() if p["horizon"]]

    @server.tool()
    def set_priorities(items: list[dict]) -> str:
        """Change which tracks the learner works on now, next, later or paused, with the learner's
        agreement. Each item: {"pillar": exact track name, "horizon": "now"|"next"|"later"|"paused"|"none",
        "rank"?: position (0 = first), "note"?: why}. Tracks left out keep their setting; "none" removes
        a track's priority. Read get_priorities first."""
        from . import priorities

        try:
            n = priorities.save_priorities(items)
        except ValueError as e:
            return f"not saved: {e}"
        return f"saved {n} priorit{'y' if n == 1 else 'ies'}"

    @server.tool()
    def path_next(n: int = 5) -> str:
        """What is next on the learner's Path, in order, with why each item is there."""
        from . import tools

        return tools.path_next(n)

    @server.tool()
    def follow_source(kind: str, ref: str, label: str = "") -> str:
        """Follow a source for the learner's Path (youtube_playlist id, youtube_channel @handle,
        reddit r/name, x @handle, arxiv_query topic, substack/rss URL, course = a YouTube playlist to take in order, local_folder path, paper = a paper's link for their reading list)."""
        from . import tools

        return tools.follow_source(kind, ref, label)

    @server.tool()
    def read_source(what: str, find: str = "", start: int = 0) -> str:
        """What a video, paper or article on their Path actually says (a video's full transcript). Read it before
        you explain it or test them on it. what: link, title words, or a course's name to list its lectures.
        find: return only the passages about these words. start: next page."""
        return tools.read_source(what, find, start)

    @server.tool()
    def log_learned(what: str, understood: str = "", takeaway: str = "", unclear: str = "", new: bool = False) -> str:
        """The learner has already watched or read something: record it and what they got out of it. what: its
        link, or words from its title. understood: got, partly, lost. takeaway / unclear: in their own words.
        It is then read and compared with their note; call again with only `what` for the result and a short
        test. new=True only for something with no link (a book, a talk)."""
        return tools.log_learned(what, understood, takeaway, unclear, new)

    @server.tool()
    def answer_learned(what: str, question: int, answer: str, confidence: int = 2) -> str:
        """Mark and record one answer to the test from log_learned. answer: the option's number, or their own
        words exactly as given. confidence: 1 guessing, 2 pretty sure, 3 certain."""
        return tools.answer_learned(what, question, answer, confidence)

    @server.tool()
    def open_source(issue: str = "", step: str = "", note: str = "", pr: str = "", unaided: bool | None = None) -> str:
        """Guide the learner through fixing a real issue in someone else's project; they write the code. No
        arguments: their issues. issue: link, owner/project#123 or title words; returns the issue and how to teach
        the current step (understand, reproduce, test, fix, pr). step + note: that step is done, with what shows it.
        pr: the pull request THEY opened; unaided: True only if they say AI did not write the fix."""
        return tools.open_source(issue, step, note, pr, unaided)

    @server.tool()
    def read_code(repo: str, path: str = "", find: str = "", start: int = 1) -> str:
        """The current code of a public GitHub project (owner/name), or the copy of one of the learner's own projects (its
        name in list_projects): its files, one file (400 lines at a time) or, with find, matching lines."""
        return tools.read_code(repo, path, find, start)

    @server.tool()
    def list_projects() -> list[dict]:
        """The learner's projects in priority order, with why each matters, recent activity, and how many
        files of its code Ekalavya has (0 = none yet; save_projects with `code` brings it in)."""
        from . import path, project_code

        return [{**{k: p[k] for k in ("name", "rank", "horizon", "why", "goal", "sessions_30d", "last_active")},
                 "code_files": len(project_code.files(p["name"]))}
                for p in path.list_projects()]

    @server.tool()
    def save_projects(projects: list[dict]) -> str:
        """Add or update the learner's projects. Each: name, and optionally rank (1 = most
        important), horizon (now, next, later, paused), why (why it matters to them), goal (the
        job or end goal it serves), path, code (a public GitHub link, or a folder on this computer: its
        code is copied, without keys and libraries, so they can practise on it). Fields left out keep
        their saved value."""
        from . import path, project_code
        from .exercises import ExerciseError

        try:
            said = f"saved {path.save_projects(projects)} projects"
            for p in projects:
                if p.get("code"):
                    said += f"; {p['name']}: {len(project_code.bring_in(p['name'], p['code']))} files of code"
            return said
        except (ValueError, ExerciseError) as e:
            return f"not saved: {e}"

    @server.tool()
    def add_goal(horizon: str, text: str, deadline: str = "") -> str:
        """Save a goal the learner states. horizon: vision (where they want to end up, no
        deadline), long, medium, short or adhoc. deadline: YYYY-MM or YYYY-MM-DD."""
        return tools.add_goal(horizon, text, deadline)

    @server.tool()
    def drop_goal(text: str) -> str:
        """Set aside a goal the learner no longer wants (kept, not deleted). `text` is the goal's
        exact text from list_goals. To reword a goal, drop the old text, then add_goal the new one."""
        return tools.save_baseline(drop_goals=[text])

    @server.tool()
    def get_curriculum() -> str:
        """The learner's curriculum: every concept with its track and prerequisites. Use the
        exact concept name as `curriculum_concept` when grading."""
        return tools.get_curriculum()

    @server.tool()
    def grade(pillar: str, axis: str, concept: str, answer_type: str, answer: str, confidence: int,
              reference: str = "", tests: str = "", key: str = "", rubric: list | str | None = None,
              prompt: str = "", tolerance: str = "", subject: str = "coding", seconds: float = 0.0,
              ai_off: bool = True, hints_given: int = 0, answers_revealed: int = 0,
              pasted_solution: bool = False, curriculum_concept: str = "") -> str:
        """Grade any answer and record the verified result. answer_type: code (needs `tests` and
        your own `reference`), numeric | symbolic | units | choice (needs `key`; `tolerance` JSON
        for numeric, e.g. '{"abs": 0.01}'), or proof | interpretation | explanation | essay (needs
        `prompt`, a model `reference` and a `rubric` list of {"id", "description"}), or project
        (`answer` = the name of a lab they worked on; see open_exercise). confidence:
        1 guessing, 2 pretty sure, 3 certain. subject: coding, maths, stats, ml, ...
        pasted_solution: True if the learner pasted a full solution instead of writing it
        (when their cheat penalty is on, this costs XP and the streak)."""
        return _with_paste_penalty(tools.grade(pillar, axis, concept, answer_type, answer, confidence, reference, tests,
                           key, rubric, prompt, tolerance, subject, seconds, ai_off, hints_given,
                           answers_revealed, pasted_solution, curriculum_concept), pasted_solution)

    @server.tool()
    def open_exercise(name: str, timed: bool = False, download: bool = False) -> str:
        """Open a multi-file exercise (a small codebase with failing tests) for the learner: copies it
        into their workspace and says which folder to edit. Any other text searches the labs:
        a firm ("OpenAI"), a topic, a kind; "" lists them all.
        timed=True starts a timed round. Grade it with grade(answer_type="project", answer=name).
        If the lab needs packages or a GitHub repository, nothing is fetched: you get the list with
        sizes. Show it to the learner, and call again with download=True only if they say yes."""
        out = tools._open_exercise(name, timed, lambda _: download)
        return out.split("\n", 1)[-1] if out.startswith(tools.EXERCISE_MARK) else out

    @server.tool()
    def schedule_review(concept: str, note: str = "") -> str:
        """Log a gap that showed up without a graded drill and schedule it for spaced review.
        `note` is what exposed it."""
        return tools.schedule_review(concept, note)

    @server.tool()
    def remember_preference(key: str, value: str) -> str:
        """Save how the learner wants to be taught (style, pace, hints, ...). Re-using a key
        replaces its value: include everything from the old value that is still true."""
        return tools.remember_preference(key, value)

    @server.tool()
    def clear_misconception(concept: str, evidence: str = "") -> str:
        """Mark a recorded misconception cleared once the learner shows the right idea unaided.
        `evidence` is what they said or did that shows it."""
        return tools.clear_misconception(concept, evidence)

    @server.tool()
    def get_questions(topic: str = "", company: str = "", role: str = "", n: int = 5) -> str:
        """Real interview questions from the learner's bank, filtered by topic, company or role."""
        return tools.get_questions(topic=topic, company=company, role=role, n=n)

    @server.prompt()
    def practice_session(minutes: int = 30) -> str:
        """Run a daily practice session the Ekalavya way."""
        from .prompts import PERSONA, TEACHING_PRINCIPLES

        return (PERSONA + TEACHING_PRINCIPLES
                + f"\n# Now\nRun a {minutes}-minute practice session. Call session_brief, then "
                  "suggest_focus, pick the weakest cell in a 'now' track, and drill it. Grade every "
                  "answer with grade_and_record or grade. Close by saying what improved and what "
                  "is due next.")

    @server.tool()
    def get_progress() -> dict:
        """Return the learner's streak, level, XP, and mastery grid."""
        return {"stats": progress.stats(), "mastery": report.grid()}

    @server.tool()
    def suggest_focus(minutes: int = 30) -> str:
        """Suggest what to practise now — weakest (pillar, axis) cells + due reviews."""
        return tools.suggest_focus(minutes)

    @server.tool()
    def list_goals() -> str:
        """List the learner's active goals."""
        return tools.list_goals()

    @server.tool()
    def grade_and_record(pillar: str, axis: str, concept: str, code: str, tests: str,
                         confidence: int, reference: str, seconds: float = 0.0,
                         hints_given: int = 0, answers_revealed: int = 0,
                         pasted_solution: bool = False) -> str:
        """Tamper-proof grading of a code drill: validates YOUR `tests` against YOUR
        `reference` solution first, then runs the learner's `code` in the sandbox and
        records the real verdict (rating + spaced-repetition + XP) in one step — the
        outcome can't be faked. Use for every code drill. axis: syntax_recall |
        debugging | code_reading | api_memory | decomposition. pasted_solution: True if the
        learner pasted the code instead of writing it (costs XP when their penalty is on)."""
        return _with_paste_penalty(tools.grade_and_record(pillar, axis, concept, code, tests, confidence, reference, seconds,
                                      hints_given=hints_given, answers_revealed=answers_revealed,
                                      pasted_solution=pasted_solution), pasted_solution)

    @server.tool()
    def record_attempt(pillar: str, axis: str, concept: str, confidence: int,
                       correct: bool, seconds: float = 0.0, ai_off: bool = True,
                       hints_given: int = 0, answers_revealed: int = 0,
                       pasted_solution: bool = False) -> str:
        """Record one NON-code graded attempt (conceptual / self-assessed): updates the
        rating, schedules the spaced-repetition review, logs it, and awards XP. axis is one
        of syntax_recall, debugging, code_reading, api_memory, decomposition."""
        return _with_paste_penalty(tools.record_attempt(pillar, axis, concept, confidence, correct, seconds, ai_off,
                                    hints_given=hints_given, answers_revealed=answers_revealed,
                                    pasted_solution=pasted_solution), pasted_solution)

    @server.tool()
    def review_ai_usage() -> str:
        """AI-enabled interview only: read the in-interview AI-assistant usage log for THIS
        interview, INCLUDING any bug the assistant deliberately planted (the candidate never
        saw it flagged). Each planted bug shows an `assist_id=` — pass it to record_bug_verdict."""
        return tools.review_ai_usage()

    @server.tool()
    def record_bug_verdict(assist_id: int, verdict: str, note: str = "") -> str:
        """AI-enabled interview only: record structurally whether the candidate CAUGHT /
        MISSED / PARTIALLY caught a specific planted bug. `assist_id` comes from
        review_ai_usage(); `verdict` is one of caught | missed | partial."""
        return tools.record_bug_verdict(assist_id, verdict, note)

    @server.tool()
    def web_search(query: str) -> str:
        """Search the live web (Tavily → Serper) for real, current interview questions,
        references, or to research a target role's requirements."""
        return tools.web_search(query)

    return server


def run() -> None:
    """Run the server over stdio (the default transport)."""
    build_server().run()
