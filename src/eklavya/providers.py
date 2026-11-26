"""The model provider layer.

Both GLM (z.ai) and MiniMax expose Anthropic-compatible endpoints, so a single
client speaks to either — we just swap base_url + token + model. Adding Claude
later is trivial (same shape); Gemini/Ollama get thin adapters down the line.

Nothing here hardcodes a secret: tokens come from the environment only.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from . import config  # importing this loads .env, so tokens are available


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

    def token(self) -> str | None:
        for name in self.token_env:
            value = os.environ.get(name)
            if value:
                return value
        return None

    def is_configured(self) -> bool:
        return self.token() is not None


PROVIDERS: dict[str, Provider] = {
    "glm": Provider(
        key="glm",
        label="GLM (z.ai)",
        base_url="https://api.z.ai/api/anthropic",
        token_env=("EKLAVYA_GLM_API_KEY", "GLM_API_KEY", "Z_AI_API_KEY"),
        default_model="glm-5.2",
        max_output=128_000,  # Z.ai docs: 128K max output for GLM-5.2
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
        models=("qwen3.8-flash", "qwen3.8-max-preview", "qwen3.7-max", "qwen3.7-plus", "qwen3.6-flash"),
    ),
    "kimi": Provider(
        key="kimi",
        label="Kimi (Moonshot)",
        base_url="https://api.kimi.com/coding",
        token_env=("EKLAVYA_KIMI_API_KEY", "KIMI_API_KEY", "MOONSHOT_API_KEY"),
        default_model="k3",
        models=("k3", "k3-256k", "kimi-for-coding", "kimi-for-coding-highspeed"),
    ),
}


def get_provider(key: str | None = None) -> Provider:
    provider = PROVIDERS.get(key or config.DEFAULT_PROVIDER)
    if provider is None:
        raise KeyError(f"Unknown provider {key!r}. Known: {', '.join(PROVIDERS)}")
    return provider


def configured_providers() -> list[Provider]:
    return [p for p in PROVIDERS.values() if p.is_configured()]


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


def build_chat_model(provider_key: str | None = None, model: str | None = None, **kwargs):
    """Build a chat model for a provider.

    GLM and MiniMax both speak the Anthropic API, so one ChatAnthropic client
    handles either — we just point base_url + api_key + model at the right place.
    Because every provider returns the same LangChain interface, switching
    providers mid-conversation is just calling a different model with the same
    message history.
    """
    from langchain_anthropic import ChatAnthropic

    provider = get_provider(provider_key)
    token = provider.token()
    if not token:
        raise RuntimeError(f"{provider.label} is not configured (set {provider.token_env[0]}).")
    if kwargs.get("max_tokens") == MAX_OUTPUT:
        kwargs["max_tokens"] = provider.max_output
    return ChatAnthropic(
        model=model or provider.default_model,
        base_url=provider.base_url,
        api_key=token,
        **kwargs,
    )
