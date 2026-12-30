"""The model provider layer.

Both GLM (z.ai) and MiniMax expose Anthropic-compatible endpoints, so a single
client speaks to either — we just swap base_url + token + model. Adding Claude
later is trivial (same shape); Gemini/Ollama get thin adapters down the line.

Nothing here hardcodes a secret: tokens come from the environment only.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path
from dataclasses import dataclass, field

from . import config  # importing this loads .env, so tokens are available


log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Provider:
    key: str
    label: str
    base_url: str
    # Env var names checked in order; first one set wins.
    token_env: tuple[str, ...]
    default_model: str
    models: tuple[str, ...] = field(default_factory=tuple)
    # The most output tokens one reply may use (thinking included), from the provider's docs.
    # build_chat_model(max_tokens=MAX_OUTPUT) sends this instead of a fixed cap of our own.
    max_output: int = 32_768
    # Which wire protocol: "anthropic" (Messages API, incl. the compatible GLM/MiniMax/Qwen/Kimi
    # endpoints), "openai" (OpenAI's Responses API) or "cli" (a program on this computer that is
    # already signed in, see agent_cli.py: no address and no key).
    api: str = "anthropic"
    # False for models that reject sampling settings (current Claude and OpenAI reasoning models
    # 400 on temperature/top_p/top_k): build_chat_model drops them instead of failing the call.
    sampling: bool = True
    # What `quick=True` sends as `thinking`, for replies someone is waiting for. Left alone these models
    # can think for minutes before the first word. None: leave it to the provider.
    quick: dict | None = None
    # Smallest max_tokens worth sending. Models that always think spend output tokens on that
    # first, so a tiny cap (e.g. the 900-token judge) would leave no room for the answer.
    min_output: int = 0

    def token(self) -> str | None:
        for name in self.token_env:
            value = os.environ.get(name)
            if value:
                return value
        return None

    def is_configured(self) -> bool:
        if self.api == "cli":
            from . import agent_cli

            return agent_cli.find(self.key) is not None
        return self.token() is not None


PROVIDERS: dict[str, Provider] = {
    "glm": Provider(
        key="glm",
        label="GLM (z.ai)",
        base_url="https://api.z.ai/api/anthropic",
        token_env=("EKLAVYA_GLM_API_KEY", "GLM_API_KEY", "Z_AI_API_KEY"),
        default_model="glm-5.2",
        max_output=128_000,  # Z.ai docs: 128K max output for GLM-5.2
        quick={"type": "disabled"},
        # glm-5.3 = current flagship + fast (~2.4s TTFT; 5.2/5.1 already route to it server-side).
        # glm-5.3-flash = cheaper/more-usage but NOT faster on this plan (reasoning always-on →
        # ~8s TTFT when tested). glm-5.3-flashx is NOT on the current coding plan (429), so omitted.
        # NOTE: only `default_model` is actually used today — see the providers note below.
        models=("glm-5.3", "glm-5.3-flash", "glm-5.2", "glm-5-turbo", "glm-4.6V"),
    ),
    "minimax": Provider(
        key="minimax",
        label="MiniMax",
        base_url="https://api.minimax.io/anthropic",
        token_env=("EKLAVYA_MINIMAX_API_KEY", "MINIMAX_API_KEY"),
        default_model="MiniMax-M3",
        max_output=131_072,  # MiniMax docs: recommended output limit 131,072 (hard max 524,288)
        quick={"type": "disabled"},
        models=("MiniMax-M3", "MiniMax-M2.7"),
    ),
    "qwen": Provider(
        key="qwen",
        label="Qwen (Alibaba)",
        base_url="https://token-plan.ap-southeast-1.maas.aliyuncs.com/apps/anthropic",
        token_env=("EKLAVYA_QWEN_API_KEY", "QWEN_API_KEY", "DASHSCOPE_API_KEY"),
        # Default = qwen3.8-flash: cheap/fast tier (~$0.15/$0.47 per M vs $2/$6 for max), 1M context,
        # ~1.2s TTFT (validated live) — far more usage + cost headroom at ~same speed. qwen3.8-max-preview
        # remains available for max quality (select it as the model if a picker/override is wired).
        default_model="qwen3.8-flash",
        max_output=131_072,  # Alibaba Model Studio: qwen3.8-flash max output 131,072
        quick={"type": "enabled", "budget_tokens": 1_024},  # with none at all it reasons out loud in the reply
        models=("qwen3.8-flash", "qwen3.8-max-preview", "qwen3.7-max", "qwen3.7-plus", "qwen3.6-flash"),
    ),
    "kimi": Provider(
        key="kimi",
        label="Kimi (Moonshot)",
        base_url="https://api.kimi.com/coding",
        token_env=("EKLAVYA_KIMI_API_KEY", "KIMI_API_KEY", "MOONSHOT_API_KEY"),
        default_model="k3",
        quick={"type": "disabled"},
        models=("k3", "k3-256k", "kimi-for-coding", "kimi-for-coding-highspeed"),
    ),
    # Claude and OpenAI read ONLY their Eklavya-prefixed key, never a plain ANTHROPIC_API_KEY /
    # OPENAI_API_KEY already exported for other tools: otherwise that key would silently join
    # the failover chain and start billing. Setting the prefixed key is the opt-in.
    "claude": Provider(
        key="claude",
        label="Claude (Anthropic)",
        base_url="https://api.anthropic.com",
        token_env=("EKLAVYA_ANTHROPIC_API_KEY",),
        default_model="claude-opus-5-6",
        max_output=128_000,  # Anthropic docs: 128K max output on all four current models
        sampling=False,      # sampling params return a 400 on current Claude models
        min_output=8_000,    # thinking is always on, and it shares the output budget
        models=("claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5", "claude-fable-5-2"),
    ),
    "openai": Provider(
        key="openai",
        label="OpenAI",
        base_url="https://api.openai.com",
        token_env=("EKLAVYA_OPENAI_API_KEY",),
        default_model="gpt-6.2-sol",  # OpenAI's balance of intelligence and cost
        api="openai",
        sampling=False,      # reasoning models reject temperature
        min_output=8_000,    # reasoning tokens count toward the output cap
        models=("gpt-6.2-sol", "gpt-6.2-astra", "gpt-6.1-terra", "gpt-6-luna"),
    ),
    # The Claude Code or Antigravity app on the learner's own computer, with the login it already
    # has. Used only when chosen by name (see configured_providers), and never when hosted.
    "claude-code": Provider(
        key="claude-code", label="Claude Code (your login)", base_url="", token_env=(), api="cli",
        default_model="default", models=("default", "opus", "sonnet", "haiku"),
    ),
    "antigravity": Provider(
        key="antigravity", label="Antigravity (your login)", base_url="", token_env=(), api="cli",
        default_model="default", models=("default",),
    ),
}


# --- user-defined providers (providers.json) ------------------------------


def providers_file() -> Path:
    """Where custom providers are read from: $EKLAVYA_PROVIDERS, else <data root>/providers.json."""
    override = os.environ.get("EKLAVYA_PROVIDERS")
    return Path(override) if override else config.data_root() / "providers.json"


def _parse_custom(entry: dict) -> tuple[Provider, bool]:
    """One providers.json entry -> (Provider, override flag). Raises ValueError if unusable."""
    key = str(entry.get("key", "")).strip()
    base_url = str(entry.get("base_url", "")).strip().rstrip("/")
    token_env = entry.get("token_env")
    if isinstance(token_env, str):
        token_env = [token_env]
    default_model = str(entry.get("default_model", "")).strip()
    if not key or not default_model or not token_env:
        raise ValueError("key, default_model and token_env are required")
    if not base_url.startswith(("http://", "https://")):
        raise ValueError("base_url must start with http:// or https://")
    models = tuple(str(m) for m in entry.get("models") or ()) or (default_model,)
    return Provider(
        key=key,
        label=str(entry.get("label") or key),
        base_url=base_url,
        token_env=tuple(str(t) for t in token_env),
        default_model=default_model,
        models=models,
        max_output=int(entry.get("max_output") or 32_768),
    ), bool(entry.get("override"))


def load_custom_providers() -> list[tuple[Provider, bool]]:
    """Read providers.json. A missing file is normal; a bad file or entry is skipped with a warning."""
    path = providers_file()
    try:
        raw = json.loads(path.read_text())
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        log.warning("ignoring %s: %s", path, exc)
        return []
    entries = raw.get("providers", []) if isinstance(raw, dict) else raw
    found = []
    for entry in entries if isinstance(entries, list) else []:
        try:
            found.append(_parse_custom(entry))
        except (ValueError, TypeError, AttributeError) as exc:
            log.warning("skipping a provider in %s: %s", path, exc)
    return found


def all_providers() -> dict[str, Provider]:
    """Built-ins merged with providers.json. A built-in wins a key clash unless the file
    entry sets "override": true. Re-read on each call (a tiny file), so edits apply live."""
    merged = {k: p for k, p in PROVIDERS.items() if p.api != "cli" or not config.DEPLOYED}
    for provider, override in load_custom_providers():
        if provider.key not in PROVIDERS or override:
            merged[provider.key] = provider
    return merged


def get_provider(key: str | None = None) -> Provider:
    providers = all_providers()
    provider = providers.get(key or config.DEFAULT_PROVIDER)
    if provider is None:
        raise KeyError(f"Unknown provider {key!r}. Known: {', '.join(providers)}")
    return provider


def configured_providers() -> list[Provider]:
    """The providers that may be used without being asked for by name. An app login never joins
    them on its own: only when the learner chose it and there is no provider with a key."""
    ready = [p for p in all_providers().values() if p.is_configured()]
    with_key = [p for p in ready if p.api != "cli"]
    return with_key or [p for p in ready if p.key in (_saved("provider"), config.DEFAULT_PROVIDER)]


def _saved(setting: str) -> str | None:
    from . import settings

    return settings.get_all().get(setting)


def key_problem(exc: Exception) -> str:
    """What to tell the learner when a model call failed because of their key ('' = another cause)."""
    from .agent_cli import AgentCliError

    for cause in (exc, *(e for _, e in getattr(exc, "errors", ()))):
        if isinstance(cause, AgentCliError):
            return str(cause)
    if not configured_providers():
        return ("There is no model key yet. Add one to the `.env` file (see `.env.example`), then restart Ekalavya."
                + ("" if config.DEPLOYED else " Or pick Claude Code or Antigravity in Settings, if you have one of them."))
    if getattr(exc, "status_code", None) in (401, 403):
        return "The model provider refused your key. Check it in the `.env` file, then restart Ekalavya."
    return ""


# --- model discovery -------------------------------------------------------

_MODELS_TTL = 3600       # a successful listing is reused for an hour
_MODELS_FAIL_TTL = 60    # a failed one is retried after a minute
_MAX_PAGES = 5
_models_cache: dict[tuple[str, str], tuple[float, tuple[str, ...]]] = {}
_models_lock = threading.Lock()
# Tests swap this for an httpx.MockTransport; None means the real network.
_transport = None


def _fetch_model_ids(provider: Provider, token: str) -> list[str]:
    """GET {base_url}/v1/models (Anthropic shape), following has_more/last_id a few pages."""
    import httpx

    headers = {"x-api-key": token, "authorization": f"Bearer {token}",
               "anthropic-version": "2023-06-01"}
    ids: list[str] = []
    params: dict = {"limit": 100}
    with httpx.Client(transport=_transport, timeout=5.0, headers=headers) as client:
        for _ in range(_MAX_PAGES):
            resp = client.get(f"{provider.base_url}/v1/models", params=params)
            resp.raise_for_status()
            body = resp.json()
            ids += [str(m["id"]) for m in body.get("data", []) if m.get("id")]
            if not (body.get("has_more") and body.get("last_id")):
                break
            params = {"limit": 100, "after_id": body["last_id"]}
    if provider.api == "openai":  # OpenAI also lists embedding/speech/image models: keep chat ones
        ids = [i for i in ids if i.startswith("gpt-")]
    return ids


def list_models(provider: Provider) -> list[str]:
    """Model ids to offer for a provider: discovered from its /v1/models (cached ~1 hour),
    else the hard-coded `models` tuple when there is no key, the call fails, or it lists nothing.
    The provider's default_model is always included."""
    if provider.api == "cli":
        from . import agent_cli

        return agent_cli.check(provider.key)[0] or list(provider.models)
    cache_key = (provider.key, provider.base_url)
    now = time.time()
    with _models_lock:
        hit = _models_cache.get(cache_key)
    if hit and hit[0] > now:
        ids = list(hit[1])
    else:
        token = provider.token()
        ids = []
        ttl = _MODELS_FAIL_TTL
        if token:
            try:
                ids = _fetch_model_ids(provider, token)
                ttl = _MODELS_TTL
            except Exception as exc:  # noqa: BLE001 — any failure means "use the static list"
                log.info("model discovery failed for %s: %s", provider.key, type(exc).__name__)
        with _models_lock:
            _models_cache[cache_key] = (now + ttl, tuple(ids))
    ids = ids or list(provider.models)
    if provider.default_model not in ids:
        ids.insert(0, provider.default_model)
    return ids


def login_problem(provider: Provider) -> str:
    """For an app login (Claude Code, Antigravity): what the learner must fix first, or ''."""
    if provider.api != "cli":
        return ""
    from . import agent_cli

    return agent_cli.check(provider.key)[1]


def _clear_models_cache() -> None:
    """Forget discovered models (tests only)."""
    with _models_lock:
        _models_cache.clear()


def pick(key: str | None = None) -> Provider:
    """Choose a provider: an explicit key as-is; otherwise the default if it's
    configured, else any configured one (so it just works with a single key set).
    """
    if key:
        return get_provider(key)
    default = get_provider()
    if default.is_configured():
        return default
    others = configured_providers()
    return others[0] if others else default


MAX_OUTPUT = "max"  # pass as max_tokens to use the provider's documented maximum


def build_chat_model(provider_key: str | None = None, model: str | None = None, quick: bool = False, **kwargs):
    """Build a chat model for a provider. `quick` keeps its thinking short (see Provider.quick).

    GLM and MiniMax both speak the Anthropic API, so one ChatAnthropic client
    handles either — we just point base_url + api_key + model at the right place.
    Because every provider returns the same LangChain interface, switching
    providers mid-conversation is just calling a different model with the same
    message history.
    """
    provider = get_provider(provider_key)
    if provider.api == "cli":
        from .agent_cli import AgentCliModel

        if model is None and _saved("provider") == provider.key:
            model = _saved("model")   # the smaller jobs around a chat use the learner's choice too
        return AgentCliModel(key=provider.key, model=model or provider.default_model, quick=quick,
                             timeout=kwargs.get("timeout") or 150)
    token = provider.token()
    if not token:
        raise RuntimeError(f"{provider.label} is not configured (set {provider.token_env[0]}).")
    # No cap of our own, and never a library default (LangChain's Anthropic client would send
    # 1,024, which silently cut off long replies): every call gets the provider's documented maximum.
    if kwargs.get("max_tokens") in (None, MAX_OUTPUT):
        kwargs["max_tokens"] = provider.max_output
    if kwargs.get("max_tokens") and kwargs["max_tokens"] < provider.min_output:
        kwargs["max_tokens"] = provider.min_output
    if quick and provider.quick:
        kwargs["thinking"] = provider.quick
    if not provider.sampling:
        for name in ("temperature", "top_p", "top_k"):
            kwargs.pop(name, None)
    if provider.api == "openai":
        from langchain_openai import ChatOpenAI

        # The Responses API: OpenAI's current models only call tools there.
        return ChatOpenAI(
            model=model or provider.default_model,
            base_url=f"{provider.base_url}/v1",
            api_key=token,
            use_responses_api=True,
            **kwargs,
        )
    from langchain_anthropic import ChatAnthropic

    return ChatAnthropic(
        model=model or provider.default_model,
        base_url=provider.base_url,
        api_key=token,
        **kwargs,
    )
