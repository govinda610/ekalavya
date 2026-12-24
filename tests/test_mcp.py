"""MCP server tests — the tools are registered and callable through the server."""

import os
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="eklavya-mcp-")
os.environ["EKLAVYA_HOME"] = _TMP
os.environ["EKLAVYA_PROFILE"] = str(Path(_TMP) / "profile.md")

from eklavya.mcp_server import build_server  # noqa: E402


async def test_server_exposes_expected_tools():
    server = build_server()
    names = {t.name for t in await server.list_tools()}
    # aligned with the app's spine: tamper-proof grading + web search, not the old
    # run_code/grade_code (dropped as redundant with grade_and_record).
    assert {
        "get_progress", "suggest_focus", "list_goals",
        "grade_and_record", "record_attempt", "web_search",
    } <= names
    assert "run_code" not in names and "grade_code" not in names


async def test_grade_and_record_tool_works_through_server():
    server = build_server()
    # call_tool returns provider-specific content; assert the tamper-proof grader ran
    # in the sandbox and marked a correct solution as passing.
    result = await server.call_tool("grade_and_record", {
        "pillar": "Python Fundamentals", "axis": "syntax_recall", "concept": "sum a list",
        "code": "def s(xs): return sum(xs)",
        "tests": "assert s([1,2,3]) == 6",
        "confidence": 3, "reference": "def s(xs): return sum(xs)",
    })
    assert "PASS" in str(result)


async def test_server_gives_an_outside_agent_what_it_needs_to_teach():
    server = build_server()
    names = {t.name for t in await server.list_tools()}
    assert {"session_brief", "get_priorities", "add_goal", "get_curriculum", "grade",
            "schedule_review", "get_questions"} <= names
    assert "practice_session" in {p.name for p in await server.list_prompts()}
    assert "grader" in (server.instructions or "")


async def test_goal_added_through_server_shows_in_the_brief():
    server = build_server()
    await server.call_tool("add_goal", {"horizon": "vision", "text": "Lead a research lab"})
    brief = str(await server.call_tool("session_brief", {}))
    assert "Lead a research lab" in brief


async def test_numeric_answer_is_graded_through_server():
    server = build_server()
    out = str(await server.call_tool("grade", {
        "pillar": "Probability", "axis": "recall", "concept": "fair die mean", "subject": "maths",
        "answer_type": "numeric", "answer": "3.5", "key": "3.5", "confidence": 2}))
    assert "PASS" in out.upper() or "correct" in out.lower()


async def test_goal_dropped_through_server_leaves_the_list():
    server = build_server()
    await server.call_tool("add_goal", {"horizon": "short", "text": "Finish the RAG course"})
    result = await server.call_tool("drop_goal", {"text": "Finish the RAG course"})
    assert "1 goals set aside" in str(result)
    assert "Finish the RAG course" not in str(await server.call_tool("list_goals", {}))


async def test_priorities_can_be_set_through_server():
    from eklavya import tools

    tools.save_baseline(pillars=[{"name": "Shell, Bash & Linux"}])
    server = build_server()
    out = str(await server.call_tool("set_priorities", {"items": [{"pillar": "Shell, Bash & Linux", "horizon": "next", "rank": 0}]}))
    assert "saved 1 priority" in out
    pr = str(await server.call_tool("get_priorities", {}))
    assert "Shell, Bash & Linux" in pr and "next" in pr
    assert "not saved" in str(await server.call_tool("set_priorities", {"items": [{"pillar": "No such track", "horizon": "now"}]}))


async def test_a_session_run_by_another_agent_hands_over_to_the_next_one():
    server = build_server()
    await server.call_tool("session_brief", {})
    await server.call_tool("grade_and_record", {
        "pillar": "Python Fundamentals", "axis": "syntax_recall", "concept": "double a number",
        "code": "def d(x): return 2*x", "tests": "assert d(2) == 4", "confidence": 3, "reference": "def d(x): return 2*x"})
    out = str(await server.call_tool("end_session", {"note": "Cleared doubling.\nNext: closures."}))
    assert "double a number" in out
    assert "Cleared doubling. Next: closures." in str(await server.call_tool("session_brief", {}))
    from eklavya.report import carryover_note
    assert "Next: closures." in carryover_note()                    # the app's own tutor reads the same note
