"""Each mode gets only the tools its prompt uses, framework builtins we never use are hidden,
and the tool-call failure modes seen in real chats are handled."""

import os
import tempfile

_TMP = tempfile.mkdtemp()
os.environ["EKLAVYA_HOME"] = _TMP

import pytest  # noqa: E402

from eklavya import agent as ag  # noqa: E402
from eklavya import prompts, tools  # noqa: E402


@pytest.fixture()
def fresh_db():
    from eklavya import config
    from eklavya.db import init_db

    if config.DB_PATH.exists():
        config.DB_PATH.unlink()
    init_db()


def _names(toolset):
    return {t.__name__ for t in toolset}


def test_ai_interview_tools_only_in_that_mode():
    only_there = {"review_ai_usage", "record_bug_verdict"}
    assert only_there <= _names(tools.tools_for("aiinterview"))
    for mode in ("practice", "mock", "gauntlet", "blitz", "boss", "takehome", "campaign", "onboard", "chat"):
        assert not (only_there & _names(tools.tools_for(mode))), mode


def test_read_github_only_where_prompts_use_it():
    for mode in ("onboard", "campaign", "chat"):
        assert "read_github" in _names(tools.tools_for(mode)), mode
    for mode in ("practice", "mock", "gauntlet", "blitz", "boss", "takehome", "aiinterview"):
        assert "read_github" not in _names(tools.tools_for(mode)), mode


def test_every_mode_keeps_the_graders_and_the_core():
    core = {"grade", "run_bash",
            "save_baseline", "suggest_focus", "remember_preference", "web_search", "check_scene"}
    for mode in ("practice", "mock", "gauntlet", "blitz", "boss", "takehome", "aiinterview",
                 "campaign", "onboard", "chat"):
        assert core <= _names(tools.tools_for(mode)), mode


def test_removed_tools_are_gone_from_every_toolset_and_prompt():
    for mode in ("practice", "aiinterview", "campaign", "onboard"):
        assert not ({"recall_preferences", "read_resume"} & _names(tools.tools_for(mode)))
    for name in ("SESSION", "MOCK", "AI_INTERVIEW", "CAMPAIGN", "ONBOARDING", "GAUNTLET"):
        text = getattr(prompts, name)
        assert "recall_preferences" not in text and "read_resume" not in text, name
        assert "`glob`" not in text and "write_todos" not in text, name


def test_hidden_builtins_include_the_unused_framework_tools():
    assert {"task", "write_todos", "glob", "grep", "ls", "execute"} <= ag._HIDDEN_BUILTINS


def test_model_never_sees_the_hidden_builtins():
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from langchain_core.messages import AIMessage, HumanMessage
    from langgraph.checkpoint.memory import MemorySaver

    seen: list[str] = []

    # The harness profile is keyed on the class name of the model (FallbackChatModel in prod).
    class FallbackChatModel(GenericFakeChatModel):
        def bind_tools(self, tools, **kw):
            seen.extend(getattr(t, "name", None) or t["name"] for t in tools)
            return self

    model = FallbackChatModel(messages=iter([AIMessage(content="hi")]))
    orig = ag.build_fallback_chat_model
    ag.build_fallback_chat_model = lambda *a, **k: model
    try:
        agent = ag.build_agent("system", tools.tools_for("practice"), checkpointer=MemorySaver())
        agent.invoke({"messages": [HumanMessage("hello")]}, {"configurable": {"thread_id": "t"}})
    finally:
        ag.build_fallback_chat_model = orig
    assert not (set(seen) & ag._HIDDEN_BUILTINS), set(seen) & ag._HIDDEN_BUILTINS
    assert {"read_file", "write_file", "edit_file", "run_bash", "grade"} <= set(seen)


def test_save_baseline_accepts_json_strings_like_the_model_sent(fresh_db):
    tools.save_baseline(curriculum='[{"concept": "Name binding", "pillar": "Python Object Model"}]',
                        pillars='["Python Object Model"]')
    out = tools.save_baseline(goals='[{"horizon": "short", "text": "finish python basics"}]')
    assert "1 goals" in out


def test_save_baseline_rejects_non_lists_with_a_clear_message():
    with pytest.raises(ValueError, match="curriculum must be a list"):
        tools.save_baseline(curriculum="not json at all")


def test_argument_missing_error_explains_the_cut_off():
    err = ("Error invoking tool 'write_file' with kwargs {'content': 'abc'} with error:\n"
           " file_path: Field required\n Please fix the error and try again.")
    assert "write it in parts" in ag._with_cut_off_hint(err)
    assert ag._with_cut_off_hint(err + ag._CUT_OFF_HINT).count("write it in parts") == 1
    other = "FAIL ✗ (verified in sandbox)"
    assert ag._with_cut_off_hint(other) == other


def test_agent_uses_each_providers_documented_output_maximum(monkeypatch):
    from eklavya import providers

    monkeypatch.setenv("EKLAVYA_QWEN_API_KEY", "test-key")
    m = providers.build_chat_model("qwen", max_tokens=providers.MAX_OUTPUT)
    assert m.max_tokens == providers.get_provider("qwen").max_output == 131_072
    assert providers.build_chat_model("qwen", max_tokens=900).max_tokens == 900  # explicit caps stay
    # no cap given: the provider's maximum, never the client library's 1,024 default
    assert providers.build_chat_model("qwen").max_tokens == 131_072
    monkeypatch.setenv("EKLAVYA_GLM_API_KEY", "test-key")
    assert providers.build_chat_model("glm").max_tokens == providers.get_provider("glm").max_output


def _agent_that_calls(tool, args, monkeypatch, tool_list):
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from langchain_core.messages import AIMessage
    from langgraph.checkpoint.memory import MemorySaver

    class FallbackChatModel(GenericFakeChatModel):
        def bind_tools(self, tools, **kw):
            return self

    model = FallbackChatModel(messages=iter([
        AIMessage(content="", tool_calls=[{"name": tool, "args": args, "id": "c1"}]), AIMessage(content="fixed it")]))
    monkeypatch.setattr(ag, "build_fallback_chat_model", lambda *a, **k: model)
    return ag.build_agent("system", tool_list, checkpointer=MemorySaver())


def test_a_malformed_tool_call_goes_back_to_the_tutor_not_to_the_learner(monkeypatch):
    def score(rubric: str) -> str:
        """Score."""
        raise ValueError("rubric must be a list")

    agent = _agent_that_calls("score", {"rubric": "[{]"}, monkeypatch, [score])
    out = agent.invoke({"messages": [{"role": "user", "content": "hi"}]}, {"configurable": {"thread_id": "t"}})["messages"]
    assert out[-1].content == "fixed it"
    assert out[-2].status == "error" and "rubric must be a list" in out[-2].content


def test_a_tool_waiting_for_the_learners_yes_still_pauses(monkeypatch):
    from langgraph.types import interrupt

    def ask() -> str:
        """Ask."""
        return interrupt({"q": "download?"})

    agent = _agent_that_calls("ask", {}, monkeypatch, [ask])
    conf = {"configurable": {"thread_id": "t"}}
    agent.invoke({"messages": [{"role": "user", "content": "hi"}]}, conf)
    assert agent.get_state(conf).interrupts[0].value == {"q": "download?"}
