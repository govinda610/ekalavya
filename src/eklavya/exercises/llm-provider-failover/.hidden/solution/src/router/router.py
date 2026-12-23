from dataclasses import dataclass, field

from router.breaker import Breaker


class Overloaded(Exception):
    def __init__(self, text: str = "overloaded", retry_after: float = 0):
        super().__init__(text)
        self.retry_after = retry_after


class Unreachable(Exception):
    pass


class BadRequest(Exception):
    pass


class AllFailed(Exception):
    def __init__(self, reasons: dict[str, str]):
        super().__init__("; ".join(f"{name}: {why}" for name, why in reasons.items()))
        self.reasons = reasons


@dataclass
class Answer:
    text: str
    provider: str
    tried: list[str] = field(default_factory=list)


class Router:
    def __init__(self, providers: list, clock, **breaker_options):
        """Each provider has a `name` and `complete(prompt) -> str`."""
        self.providers = providers
        self.breakers = {p.name: Breaker(clock, **breaker_options) for p in providers}

    def ask(self, prompt: str) -> Answer:
        reasons, tried = {}, []
        for provider in self.providers:
            breaker = self.breakers[provider.name]
            if not breaker.allow():
                reasons[provider.name] = "resting"
                continue
            tried.append(provider.name)
            try:
                text = provider.complete(prompt)
            except (Overloaded, Unreachable) as e:
                breaker.failure(getattr(e, "retry_after", 0))
                reasons[provider.name] = str(e)
            except BaseException:
                breaker.cancel()
                raise
            else:
                breaker.success()
                return Answer(text, provider.name, tried)
        raise AllFailed(reasons)
