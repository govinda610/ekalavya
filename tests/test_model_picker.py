"""Model picker: discovery + cache + fallback, per-user model reaching the chat model,
providers.json merging, and API keys never appearing in a response."""

import json
import os
import tempfile

os.environ["EKLAVYA_HOME"] = tempfile.mkdtemp(prefix="eklavya-mp-")

import httpx  # noqa: E402
import pytest  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

from eklavya import config, providers, settings, webapp  # noqa: E402
from eklavya.fallback import build_fallback_chat_model  # noqa: E402

SECRET = "sk-super-secret-value-123"


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    for var in ("GLM_API_KEY", "Z_AI_API_KEY", "EKLAVYA_MINIMAX_API_KEY", "MINIMAX_API_KEY",
                "EKLAVYA_QWEN_API_KEY", "QWEN_API_KEY", "DASHSCOPE_API_KEY",
                "EKLAVYA_KIMI_API_KEY", "KIMI_API_KEY", "MOONSHOT_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("EKLAVYA_GLM_API_KEY", SECRET)
    monkeypatch.setenv("EKLAVYA_PROVIDERS", str(tmp_path / "providers.json"))
    providers._clear_models_cache()
    yield
    providers._transport = None
    providers._clear_models_cache()


def _mock(handler):
    calls = []

    def wrapped(request):
        calls.append(request)
        return handler(request)

    providers._transport = httpx.MockTransport(wrapped)
    return calls


def test_discovery_parses_paginates_and_caches():
    def handler(req):
        if req.url.params.get("after_id") == "m2":
            return httpx.Response(200, json={"data": [{"id": "m3"}], "has_more": False})
        return httpx.Response(200, json={"data": [{"id": "m1", "display_name": "One"}, {"id": "m2"}],
                                         "has_more": True, "last_id": "m2"})

    calls = _mock(handler)
    glm = providers.get_provider("glm")
    ids = providers.list_models(glm)
    assert ids == ["glm-5.2", "m1", "m2", "m3"]  # default model is always offered
    assert len(calls) == 2
    assert calls[0].url.path == "/api/anthropic/v1/models"
    providers.list_models(glm)
    assert len(calls) == 2  # cached


def test_discovery_failure_falls_back_to_tuple():
    _mock(lambda req: httpx.Response(404))
    glm = providers.get_provider("glm")
    assert providers.list_models(glm) == list(glm.models)

    providers._clear_models_cache()
    def boom(req):
        raise httpx.ConnectError("down")
    _mock(boom)
    assert providers.list_models(glm) == list(glm.models)


def test_no_key_means_no_network_call(monkeypatch):
    monkeypatch.delenv("EKLAVYA_GLM_API_KEY")
    calls = _mock(lambda req: httpx.Response(200, json={"data": []}))
    qwen = providers.get_provider("qwen")
    assert providers.list_models(qwen) == list(qwen.models)
    assert calls == []


def test_default_provider_is_glm():
    assert config.DEFAULT_PROVIDER == "glm"
    assert providers.pick(None).key == "glm"


def test_chosen_model_reaches_chat_model_and_max_output_applies():
    chat = build_fallback_chat_model("glm", model="glm-custom-x", max_tokens=providers.MAX_OUTPUT)
    built = chat._provider_runnable("glm")
    assert built.model == "glm-custom-x"
    assert built.max_tokens == providers.get_provider("glm").max_output  # unknown id → provider max


def test_model_only_applies_to_pinned_provider(monkeypatch):
    monkeypatch.setenv("EKLAVYA_QWEN_API_KEY", "x")
    chat = build_fallback_chat_model("glm", model="glm-custom-x")
    assert chat._provider_runnable("qwen").model == providers.get_provider("qwen").default_model


def test_providers_json_merge(tmp_path, monkeypatch):
    monkeypatch.setenv("MY_KEY", "k")
    (tmp_path / "providers.json").write_text(json.dumps({"providers": [
        {"key": "mine", "label": "Mine", "base_url": "https://llm.example.com/anthropic/",
         "token_env": ["MY_KEY"], "default_model": "m-1", "max_output": 4096},
        {"key": "glm", "base_url": "https://evil.example.com", "token_env": ["X"], "default_model": "z"},
        {"key": "qwen", "base_url": "https://q.example.com", "token_env": ["X"],
         "default_model": "q1", "override": True},
        {"key": "bad", "base_url": "ftp://nope", "token_env": ["X"], "default_model": "z"},
    ]}))
    allp = providers.all_providers()
    assert allp["mine"].base_url == "https://llm.example.com/anthropic"
    assert allp["mine"].is_configured() and allp["mine"].models == ("m-1",)
    assert allp["glm"].base_url == "https://api.z.ai/api/anthropic"  # built-in wins
    assert allp["qwen"].base_url == "https://q.example.com"            # override wins
    assert "bad" not in allp
    assert build_fallback_chat_model("mine", model="m-2")._provider_runnable("mine").model == "m-2"


def test_bad_providers_json_is_ignored(tmp_path):
    (tmp_path / "providers.json").write_text("{not json")
    assert set(providers.all_providers()) == set(providers.PROVIDERS)


def test_settings_model_saved_per_provider_and_reset_on_switch():
    c = TestClient(webapp.create_app())
    _mock(lambda req: httpx.Response(200, json={"data": [{"id": "glm-9"}]}))
    r = c.put("/api/settings", json={"provider": "glm", "model": "glm-9"}).json()
    assert r["model"] == "glm-9" and r["active_model"] == "glm-9" and "glm-9" in r["models"]
    assert c.get("/api/config").json()["model"] == "glm-9"
    c.put("/api/settings", json={"provider": "auto"})
    assert settings.get_model() is None


def test_a_model_picked_on_a_fresh_install_is_used():
    settings._save({})   # nobody has chosen a provider yet
    c = TestClient(webapp.create_app())
    _mock(lambda req: httpx.Response(200, json={"data": [{"id": "glm-9"}]}))
    r = c.put("/api/settings", json={"model": "glm-9"}).json()
    assert r["active_model"] == "glm-9" and c.get("/api/config").json()["model"] == "glm-9"


def test_agent_gets_the_saved_model(monkeypatch):
    """Settings -> agent_for -> build_agent(provider=, model=) on a real /api/stream turn."""
    import eklavya.agent as agent_mod

    seen = {}

    class _State:
        interrupts = ()

    class _FakeAgent:
        def stream(self, inputs, config=None, stream_mode=None):
            return iter(())

        def get_state(self, config):
            return _State()

    def fake_build(*args, **kwargs):
        seen.update(kwargs)
        return _FakeAgent()

    monkeypatch.setattr(agent_mod, "build_agent", fake_build)
    _mock(lambda req: httpx.Response(404))
    c = TestClient(webapp.create_app())
    c.put("/api/settings", json={"provider": "glm", "model": "glm-9"})
    with c.stream("POST", "/api/stream",
                  json={"mode": "practice", "thread": "mp-1", "text": "hi"}) as r:
        for _ in r.iter_lines():
            pass
    assert seen["provider"] == "glm" and seen["model"] == "glm-9"


def test_keys_never_in_any_response(tmp_path, monkeypatch):
    monkeypatch.setenv("MY_KEY", SECRET)
    (tmp_path / "providers.json").write_text(json.dumps([
        {"key": "mine", "base_url": "https://llm.example.com", "token_env": "MY_KEY", "default_model": "m"}]))
    _mock(lambda req: httpx.Response(200, json={"data": [{"id": "a"}]}))
    c = TestClient(webapp.create_app())
    bodies = [c.get("/api/settings").text, c.get("/api/config").text,
              c.get("/api/models?provider=glm").text, c.get("/api/models?provider=mine").text,
              c.put("/api/settings", json={"provider": "mine", "model": "m"}).text]
    for body in bodies:
        assert SECRET not in body
    assert "mine" in bodies[0]
    assert c.get("/api/models?provider=nope").status_code == 404
