"""Claude Code and Antigravity as model providers, against a stand-in for both programs."""

import os
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ.setdefault("EKLAVYA_HOME", tempfile.mkdtemp(prefix="eklavya-cli-"))

import pytest  # noqa: E402
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage  # noqa: E402
from langchain_core.tools import tool  # noqa: E402

from eklavya import agent_cli, config, fallback, providers, settings, webapp  # noqa: E402
from eklavya.agent_cli import AgentCliError, AgentCliModel  # noqa: E402

BOTH = pytest.mark.parametrize("key", ["claude-code", "antigravity"])
KEYS = [name for p in providers.PROVIDERS.values() for name in p.token_env]


@tool
def look_up(word: str) -> str:
    """Look a word up."""
    return f"meaning of {word}"


@pytest.fixture(autouse=True)
def programs(monkeypatch, tmp_path):
    """Both programs on PATH and signed in, no provider keys, and an account of our own."""
    folder = tmp_path / "bin"
    folder.mkdir()
    source = (Path(__file__).parent / "fake_agent_cli.py").read_text()
    for name in ("claude", "agy"):
        (folder / name).write_text(f"#!{sys.executable}\n{source}")
        (folder / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}:/usr/bin:/bin")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("FAKE_LOG", str(tmp_path / "agy.log"))
    monkeypatch.setenv("EKLAVYA_PROVIDERS", str(tmp_path / "providers.json"))
    for name in KEYS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(config, "DEFAULT_PROVIDER", "glm")
    monkeypatch.setattr(config, "DEPLOYED", False)
    config._current_home.set(tmp_path / "home")
    agent_cli._checks.clear()
    fallback._reset_balancer_state()
    yield folder
    agent_cli.close_all()
    agent_cli._checks.clear()


def _ask(model, history, text=None):
    if text:
        history.append(HumanMessage(text))
    reply = model.invoke(history)
    history.append(reply)
    return reply


def _run_tools(history):
    for call in history[-1].tool_calls:
        history.append(ToolMessage(look_up.invoke(call["args"]), tool_call_id=call["id"], name=call["name"]))


@BOTH
def test_langgraph_runs_the_tools_and_the_same_program_carries_on(key):
    model, history = AgentCliModel(key=key).bind_tools([look_up]), [SystemMessage("Teach.")]
    reply = _ask(model, history, "FAKE_TOOLS please")
    words = []
    while reply.tool_calls:   # Claude Code asks for both at once, Antigravity one after the other
        words += [c["args"]["word"] for c in reply.tool_calls]
        assert {c["name"] for c in reply.tool_calls} == {"look_up"}
        _run_tools(history)
        reply = _ask(model, history)
    assert words == ["a", "b"]
    assert reply.content == "Results: meaning of a | meaning of b"
    assert reply.usage_metadata is None or reply.usage_metadata["input_tokens"] == 10
    assert _ask(model, history, "and now?").content == "2: and now?"   # its second message: not a new program


@BOTH
def test_a_chat_goes_on_from_its_history_when_the_program_is_gone(key):
    model, history = AgentCliModel(key=key).bind_tools([look_up]), [SystemMessage("Teach.")]
    _ask(model, history, "FAKE_TOOLS please")
    agent_cli.close_all()   # as after a restart, while a tool was running
    _run_tools(history)
    reply = _ask(model, history).content
    assert reply.startswith("1: This conversation is already under way")
    assert "FAKE_TOOLS please" in reply and "meaning of a" in reply


@BOTH
def test_an_edited_conversation_starts_again(key):
    model, history = AgentCliModel(key=key).bind_tools([look_up]), [SystemMessage("Teach.")]
    _ask(model, history, "first")
    history[1] = HumanMessage("first, edited")
    assert "first, edited" in _ask(model, history, "second").content


@BOTH
def test_two_chats_at_once_do_not_mix(key):
    model = AgentCliModel(key=key).bind_tools([look_up])
    chats = {name: [SystemMessage("Teach."), HumanMessage(f"I am {name}")] for name in ("asha", "ravi")}

    def talk(name):
        _ask(model, chats[name])
        _ask(model, chats[name], f"still {name}")

    threads = [threading.Thread(target=talk, args=[name]) for name in chats]
    [t.start() for t in threads], [t.join() for t in threads]
    for name, history in chats.items():
        assert [m.content for m in history if isinstance(m, AIMessage)] == [f"1: I am {name}", f"2: still {name}"]


@BOTH
def test_text_streams_and_stopping_ends_the_program(key):
    stream = AgentCliModel(key=key).bind_tools([look_up]).stream([HumanMessage("FAKE_SLOW")])
    assert [next(stream).content for _ in range(3)] == ["tick "] * 3
    (session,) = agent_cli._by_secret.values()
    stream.close()
    assert session.process.poll() is not None and not session.folder.exists()
    assert not agent_cli._by_secret


@BOTH
def test_stopping_a_reply_in_a_chat_ends_the_program_at_once(key, monkeypatch):
    from langgraph.checkpoint.memory import InMemorySaver

    from eklavya.agent import build_agent
    from eklavya.tui import make_stream_responder

    monkeypatch.setenv("EKLAVYA_GLM_API_KEY", "k")   # must not answer in place of the stopped reply
    agent = build_agent("Teach.", [look_up], provider=key, checkpointer=InMemorySaver())
    reply = make_stream_responder(agent, {"configurable": {"thread_id": "t1"}})("FAKE_SLOW")
    assert next(reply) == "tick "
    reply.close()   # would hang here if the program were left to finish its reply
    assert not agent_cli._by_secret


@BOTH
def test_stopping_a_reply_leaves_the_next_one_in_the_chat_alone(key):
    from langgraph.checkpoint.memory import InMemorySaver

    from eklavya.agent import build_agent
    from eklavya.tui import make_stream_responder

    agent = build_agent("Teach.", [look_up], provider=key, checkpointer=InMemorySaver())
    respond = make_stream_responder(agent, {"configurable": {"thread_id": "t1"}})
    first, second = respond("FAKE_SLOW"), respond("FAKE_SLOW")
    assert next(first) == next(second) == "tick "
    first.close()        # noticed late, when the learner had already sent the next message
    assert next(second) == "tick "
    second.close()
    assert not agent_cli._by_secret


@BOTH
def test_only_ekalavyas_tools_and_no_api_keys(key, monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.setenv(name, "secret")
    sees = providers.json.loads(_ask(AgentCliModel(key=key).bind_tools([look_up]), [], "FAKE_SEES").content)
    assert sees["tools"] == ["look_up"]
    hidden = ("ANTHROPIC_", "CLAUDECODE") if key == "claude-code" else ("GEMINI_", "GOOGLE_")
    assert not [name for name in sees["env"] if name.startswith(hidden)]
    assert "ekalavya-" in sees["cwd"]   # an empty folder of its own, not the learner's project
    if key == "claude-code":
        args = sees["args"]
        assert args[args.index("--tools") + 1] == "" and args[args.index("--setting-sources") + 1] == ""
        assert {"--strict-mcp-config", "--restricted", "--no-session-persistence"} <= set(args)


def test_antigravitys_own_tools_are_off_and_its_saved_conversation_is_removed(tmp_path):
    session = agent_cli._AgySession("default", "Teach.", [], False, 5)
    about = (session.folder / ".agents/agents/ekalavya/agent.md").read_text()
    assert '"tools": []' in about and '"inheritCustomizations": false' in about and "Teach." in about
    session.close()
    log = tmp_path / "agy.log"
    for _ in range(50):
        if log.exists() and log.read_text():
            break
        time.sleep(0.1)
    assert log.read_text() == "conversations clean --yes s1\n"


@BOTH
def test_plain_words_when_it_stops_is_signed_out_or_is_missing(key, monkeypatch):
    model = AgentCliModel(key=key)
    with pytest.raises(AgentCliError, match="stopped unexpectedly"):
        model.invoke("FAKE_DIE")
    monkeypatch.setenv("FAKE_SIGNED_OUT", "1")
    with pytest.raises(AgentCliError, match="not signed in"):
        model.invoke("hello")
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    with pytest.raises(AgentCliError, match="not installed") as error:
        model.invoke("hello")
    assert providers.key_problem(fallback.AllProvidersFailed([(key, error.value)])) == str(error.value)
    assert not agent_cli._by_secret


def test_a_result_antigravity_would_cut_goes_through_the_history():
    model, history = AgentCliModel(key="antigravity").bind_tools([look_up]), []
    _ask(model, history, "FAKE_TOOLS please")
    call = history[-1].tool_calls[0]
    history.append(ToolMessage("x" * 20_000 + "END", tool_call_id=call["id"], name=call["name"]))
    assert "x" * 20_000 + "END" in _ask(model, history).content


def test_only_the_latest_chats_keep_a_running_program(monkeypatch):
    monkeypatch.setattr(agent_cli, "MAX_IDLE", 1)
    model, first = AgentCliModel(key="claude-code").bind_tools([look_up]), []
    _ask(model, first, "one")
    _ask(model, [], "two")
    assert len(agent_cli._by_secret) == 1
    assert "already under way" in _ask(model, first, "three").content


# --- choosing it -----------------------------------------------------------


def test_never_used_unless_chosen(monkeypatch):
    assert providers.configured_providers() == []
    monkeypatch.setenv("EKLAVYA_GLM_API_KEY", "k")
    assert fallback.priority_order() == ["glm"]            # not in anyone else's failover
    assert fallback.priority_order("claude-code") == ["claude-code", "glm"]
    settings.update(provider="claude-code")
    assert [p.key for p in providers.configured_providers()] == ["glm"]


def test_chosen_with_no_key_does_every_job_with_the_chosen_model():
    settings.update(provider="claude-code", model="haiku")
    assert fallback.priority_order() == ["claude-code"]
    assert providers.pick(None).key == "claude-code"
    assert providers.build_chat_model("claude-code").model == "haiku"


def test_chosen_by_environment(monkeypatch):
    monkeypatch.setattr(config, "DEFAULT_PROVIDER", "antigravity")
    assert providers.pick(None).key == "antigravity"
    monkeypatch.setenv("EKLAVYA_GLM_API_KEY", "k")
    assert fallback.priority_order() == ["antigravity", "glm"]
    monkeypatch.setattr(config, "DEPLOYED", True)
    assert fallback.priority_order() == ["glm"]


@BOTH
def test_never_when_hosted(key, monkeypatch):
    model = providers.build_chat_model(key)
    monkeypatch.setattr(config, "DEPLOYED", True)
    settings.update(provider=key)
    assert key not in providers.all_providers() and providers.configured_providers() == []
    with pytest.raises(KeyError):
        providers.build_chat_model(key)
    with pytest.raises(AgentCliError, match="your own computer"):
        model.invoke("hello")


def test_settings_page_shows_models_and_what_is_wrong(monkeypatch, programs):
    from starlette.testclient import TestClient

    monkeypatch.setenv("EKLAVYA_DATA_ROOT", str(programs.parent / "data"))
    client = TestClient(webapp.create_app())
    saved = client.put("/api/settings", json={"provider": "claude-code"}).json()
    assert saved["active_provider"] == "claude-code" and saved["models"] == ["default", "haiku"]
    assert saved["provider_problem"] == ""
    assert client.get("/api/models?provider=antigravity").json()["models"] == ["default", "gemini-x-low"]
    agent_cli._checks.clear()
    monkeypatch.setenv("FAKE_SIGNED_OUT", "1")
    assert "not signed in" in client.get("/api/settings").json()["provider_problem"]
    (programs / "agy").unlink()
    listed = {p["key"]: p for p in client.get("/api/settings").json()["providers"]}
    assert listed["antigravity"]["configured"] is False and listed["antigravity"]["why_not"] == "not installed"
