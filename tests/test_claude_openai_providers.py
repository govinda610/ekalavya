"""Claude and OpenAI providers: opt-in keys, the right client, and settings those models reject."""
from eklavya import providers


def test_plain_vendor_keys_never_opt_you_in(monkeypatch):
    # A key exported for other tools must not join the failover chain and start billing.
    monkeypatch.setenv("OPENAI_API_KEY", "sk-other-tool")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-other-tool")
    monkeypatch.delenv("EKLAVYA_OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("EKLAVYA_ANTHROPIC_API_KEY", raising=False)
    keys = {p.key for p in providers.configured_providers()}
    assert "openai" not in keys and "claude" not in keys


def test_claude_drops_sampling_and_leaves_room_to_think(monkeypatch):
    monkeypatch.setenv("EKLAVYA_ANTHROPIC_API_KEY", "sk-ant-test")
    m = providers.build_chat_model("claude", max_tokens=900, temperature=0)
    assert type(m).__name__ == "ChatAnthropic"
    assert m.model == "claude-opus-5-6" and m.max_tokens == 8000
    assert m.temperature is None


def test_openai_uses_the_responses_api(monkeypatch):
    monkeypatch.setenv("EKLAVYA_OPENAI_API_KEY", "sk-test")
    m = providers.build_chat_model("openai", max_tokens=900, temperature=0)
    assert type(m).__name__ == "ChatOpenAI"
    assert m.use_responses_api is True and m.model_name == "gpt-6.2-sol"
    assert m.temperature is None and m.max_tokens == 8000
    assert str(m.openai_api_base).rstrip("/") == "https://api.openai.com/v1"


def test_the_tutor_on_claude_caches_its_instructions_and_one_off_calls_do_not(monkeypatch):
    from langchain_core.tools import tool

    from eklavya.fallback import build_fallback_chat_model

    @tool
    def look() -> str:
        """Look."""
        return ""

    monkeypatch.setenv("EKLAVYA_ANTHROPIC_API_KEY", "test")
    monkeypatch.setenv("EKLAVYA_GLM_API_KEY", "test")
    chat = build_fallback_chat_model("claude")
    tutor = chat.bind_tools([look])
    assert tutor._provider_runnable("claude").kwargs["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert "cache_control" not in tutor._provider_runnable("glm").kwargs
    assert not hasattr(chat._provider_runnable("claude"), "kwargs")
