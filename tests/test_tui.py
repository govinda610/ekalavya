"""Headless TUI tests using Textual's run_test + a stub responder.

use_worker=False makes the responder run synchronously, so the tests are
deterministic (no threads).
"""

import pytest
from langgraph.types import Command

from eklavya.tui import ApprovalScreen, EklavyaApp, make_stream_responder


@pytest.fixture(autouse=True)
def own_home(monkeypatch, tmp_path):
    from eklavya.db import init_db

    monkeypatch.setenv("EKLAVYA_HOME", str(tmp_path))
    init_db()


class Recorder:
    def __init__(self):
        self.calls = []

    def __call__(self, text: str) -> str:
        self.calls.append(text)
        return f"reply to: {text[:24]}"


def _stats():
    return {"xp": 0, "streak": 1, "level": 1}


async def test_kickoff_and_chat():
    rec = Recorder()
    app = EklavyaApp(responder=rec, stats_fn=_stats, kickoff="KICK", use_worker=False)
    async with app.run_test() as pilot:
        # Kickoff was delivered on mount (as a hidden turn).
        assert rec.calls and rec.calls[0] == "KICK"
        assert ("agent", "reply to: KICK") in app.history

        # The learner types a message and submits.
        app.query_one("#msg").focus()
        app.query_one("#msg").value = "hello there"
        await pilot.press("enter")
        assert "hello there" in rec.calls
        assert ("user", "hello there") in app.history


async def test_streaming_accumulates_then_finalizes():
    def stream_fn(_text):
        yield from ["Hel", "lo ", "wor", "ld"]

    app = EklavyaApp(responder=lambda t: "unused", stream_fn=stream_fn, use_worker=False)
    async with app.run_test() as pilot:
        app.query_one("#msg").focus()
        app.query_one("#msg").value = "hi"
        await pilot.press("enter")
        # Streamed tokens were assembled into one final reply, and the live pane closed.
        assert ("agent", "Hello world") in app.history
        assert not app.query_one("#streaming").has_class("live")


class _FakeAgentWithBash:
    """Streams tokens, then pauses on a run_bash interrupt on the first turn.

    A resume Command clears the interrupt so the loop terminates. Records the
    resume decisions it received so tests can assert the approve/reject wiring."""

    def __init__(self):
        self._pending = True
        self.resumed = []

    def stream(self, inputs, config=None, stream_mode=None):
        if isinstance(inputs, Command):
            self._pending = False  # resume clears the interrupt
            self.resumed.append(inputs.resume)
            return iter([])
        return iter([(_Chunk("running your code…"), {})])

    def get_state(self, config):
        if self._pending:
            interrupt = _Interrupt({"action_requests": [
                {"name": "run_bash", "args": {"command": "python sol.py",
                                              "explanation": "runs your solution"}}]})
            return _State((interrupt,))
        return _State(())


class _Chunk:
    def __init__(self, text):
        self.content = text


class _Interrupt:
    def __init__(self, value):
        self.value = value


class _State:
    def __init__(self, interrupts):
        self.interrupts = interrupts


def test_stream_responder_approve_resumes_with_approve():
    agent = _FakeAgentWithBash()
    approvals = []

    def approve(command, explanation):
        approvals.append((command, explanation))
        return True

    stream = make_stream_responder(agent, {}, approve=approve)
    out = "".join(stream("go"))

    assert approvals == [("python sol.py", "runs your solution")]
    assert agent.resumed == [{"decisions": [{"type": "approve"}]}]
    assert "rejected" not in out


def test_stream_responder_reject_resumes_with_reject():
    agent = _FakeAgentWithBash()
    stream = make_stream_responder(agent, {}, approve=lambda c, e: False)
    out = "".join(stream("go"))

    assert agent.resumed == [{"decisions": [{"type": "reject"}]}]
    assert "rejected" in out


def test_stream_responder_no_approve_callback_rejects():
    agent = _FakeAgentWithBash()
    stream = make_stream_responder(agent, {})  # no approve callback → safe default
    list(stream("go"))
    assert agent.resumed == [{"decisions": [{"type": "reject"}]}]


async def test_approval_modal_approve_and_reject():
    """The ApprovalScreen dismisses True on Approve and False on Reject/Esc."""
    app = EklavyaApp(responder=lambda t: "x", use_worker=False)
    async with app.run_test() as pilot:
        results = []
        app.push_screen(ApprovalScreen("ls -la", "lists files"), results.append)
        await pilot.pause()
        await pilot.click("#approve-yes")
        await pilot.pause()
        assert results == [True]

        app.push_screen(ApprovalScreen("rm x", "removes"), results.append)
        await pilot.pause()
        await pilot.press("escape")
        await pilot.pause()
        assert results == [True, False]


async def test_esc_cancels_in_flight_response():
    """Esc cancels an in-flight response: closes the stream pane, re-enables input."""
    app = EklavyaApp(responder=lambda t: "x", stats_fn=_stats, use_worker=False)
    async with app.run_test() as pilot:
        # Simulate an in-flight streaming turn.
        app._in_flight = True
        app.query_one("#streaming").add_class("live")
        app.query_one("#msg").disabled = True

        await pilot.press("escape")

        assert app._in_flight is False
        assert not app.query_one("#streaming").has_class("live")
        assert app.query_one("#msg").disabled is False


async def test_esc_noop_when_idle():
    """Esc does nothing when no response is in flight (doesn't clobber the UI)."""
    app = EklavyaApp(responder=lambda t: "x", stats_fn=_stats, use_worker=False)
    async with app.run_test() as pilot:
        assert app._in_flight is False
        # Input is enabled when idle; Esc must leave it that way.
        await pilot.press("escape")
        assert app._in_flight is False
        assert app.query_one("#msg").disabled is False


async def test_code_editor_submit_sends_fenced_code():
    rec = Recorder()
    app = EklavyaApp(responder=rec, stats_fn=_stats, use_worker=False)
    async with app.run_test() as pilot:
        await pilot.press("ctrl+e")  # open the editor
        editor = app.query_one("#editor")
        assert editor.has_class("on")

        editor.text = "def f():\n    return 1"
        app.action_submit_code()

        assert any("```python" in c and "def f()" in c for c in rec.calls)
        assert not editor.has_class("on")  # editor closes after submitting


async def test_run_code_shows_output_and_keeps_editor(monkeypatch):
    from eklavya import sandbox

    ran = []

    def fake_run(code):
        ran.append(code)
        return sandbox.RunResult(ok=False, stdout="hello", stderr="boom", exit_code=1, seconds=0.5)

    monkeypatch.setattr(sandbox, "run_python", fake_run)
    rec = Recorder()
    app = EklavyaApp(responder=rec, stats_fn=_stats, use_worker=False)
    async with app.run_test() as pilot:
        await pilot.press("ctrl+e")
        editor = app.query_one("#editor")
        editor.text = "print('hello')"
        await pilot.press("ctrl+r")
        await app.workers.wait_for_complete()
        await pilot.pause()

        log = "\n".join(line.text for line in app.query_one("#log").lines)
        assert ran == ["print('hello')"]
        assert "Run output" in log and "hello" in log and "boom" in log and "exit code 1" in log
        assert rec.calls == []  # nothing sent to the tutor
        assert editor.has_class("on") and editor.text == "print('hello')"


async def test_run_code_with_closed_editor_shows_hint():
    app = EklavyaApp(responder=Recorder(), stats_fn=_stats, use_worker=False)
    async with app.run_test() as pilot:
        await pilot.press("ctrl+r")
        await pilot.pause()
        log = "\n".join(line.text for line in app.query_one("#log").lines)
        assert "Ctrl+E" in log


def test_stream_shows_only_the_tutors_words_not_tool_output():
    class Msg:
        def __init__(self, text, kind, mid):
            self.content, self.type, self.id = text, kind, mid

    class Agent:
        def stream(self, inputs, config=None, stream_mode=None):
            return iter([(Msg("Right, recording it.", "AIMessageChunk", "a1"), {}),
                         (Msg("PASS ✓ (numeric grader)", "tool", "t1"), {}),
                         (Msg("Next one:", "AIMessageChunk", "a2"), {})])

        def get_state(self, config):
            return _State(())

    out = "".join(make_stream_responder(Agent(), {})("go"))
    assert "PASS" not in out
    assert out == "Right, recording it.\n\nNext one:"


async def test_a_failed_reply_keeps_the_app_open_and_says_so():
    def stream_fn(_text):
        yield "Let me see. "
        raise ValueError("model fell over")

    app = EklavyaApp(responder=lambda t: "unused", stream_fn=stream_fn, stats_fn=_stats)
    async with app.run_test() as pilot:
        app.query_one("#msg").focus()
        app.query_one("#msg").value = "hi"
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert "Let me see." in app.history[-1][1] and "Send your message again" in app.history[-1][1]
        assert not app.query_one("#msg").disabled


def test_each_tool_the_tutor_uses_is_counted_for_the_waiting_line():
    class Msg:
        type, content, id = "AIMessageChunk", "", "a1"

        def __init__(self, name):
            self.tool_call_chunks = [{"name": name}]

    class Agent:
        def stream(self, inputs, config=None, stream_mode=None):
            return iter([(Msg("save_baseline"), {}), (Msg(None), {}), (Msg("grade"), {})])

        def get_state(self, config):
            return _State(())

    steps = []
    list(make_stream_responder(Agent(), {}, on_step=steps.append)("go"))
    assert steps == [1, 2]


def test_the_terminal_app_onboards_a_newcomer_first(monkeypatch, tmp_path):
    from typer.testing import CliRunner

    from eklavya import agent, cli, tui

    monkeypatch.setenv("EKLAVYA_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(cli, "_configured_provider", lambda p: type("P", (), {"key": "x"}))
    prompts = []
    monkeypatch.setattr(agent, "build_agent", lambda prompt, tools, provider=None: prompts.append(prompt))
    shown = []
    monkeypatch.setattr(tui.EklavyaApp, "run", lambda self: shown.append(self.kickoff))
    result = CliRunner().invoke(cli.app, ["tui"])
    assert result.exit_code == 0, result.output
    assert shown == ["Begin my first-time onboarding now."] and "onboarding conversation" in prompts[0]


def test_serve_says_so_when_the_port_is_taken(monkeypatch, tmp_path):
    import socket

    from typer.testing import CliRunner

    from eklavya import cli

    monkeypatch.setenv("EKLAVYA_HOME", str(tmp_path / "home"))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        port = s.getsockname()[1]
        result = CliRunner().invoke(cli.app, ["serve", "--no-open", "--port", str(port)])
    assert result.exit_code == 1 and f"Port {port} is already in use" in result.output


async def test_esc_ends_the_reply_itself_and_the_next_message_is_answered():
    import threading

    said, closed, go_on = [], threading.Event(), threading.Event()

    def stream_fn(text):
        said.append(text)
        if text != "long":
            yield "short answer"
            return
        try:
            yield "Once upon"
            go_on.wait(5)
            for _ in range(100):
                yield ""        # a tool step: nothing to show
                yield " a time"
        finally:
            closed.set()

    app = EklavyaApp(responder=lambda t: "unused", stream_fn=stream_fn, stats_fn=_stats)
    async with app.run_test() as pilot:
        msg = app.query_one("#msg")
        msg.focus()
        msg.value = "long"
        await pilot.press("enter")
        await pilot.pause(0.2)
        await pilot.press("escape")
        go_on.set()
        assert closed.wait(5), "the reply went on after Esc"
        assert not msg.disabled
        msg.value = "short"
        await pilot.press("enter")
        await pilot.pause(0.3)
        assert said == ["long", "short"]
        assert [text for who, text in app.history if who == "agent"] == ["short answer"]
