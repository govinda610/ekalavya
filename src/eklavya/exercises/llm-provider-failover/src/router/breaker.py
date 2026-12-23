class Breaker:
    """Decides whether a provider may be called. `clock()` returns the time in seconds."""

    def __init__(self, clock, limit: int = 3, rest: float = 10, max_rest: float = 120):
        pass

    def allow(self) -> bool:
        """May a request call the provider now? In the half-open state only the first may, until it
        reports back with `success` or `failure`."""
        raise NotImplementedError

    def success(self) -> None:
        raise NotImplementedError

    def failure(self, retry_after: float = 0) -> None:
        """The provider failed; it asked not to be called for `retry_after` seconds."""
        raise NotImplementedError

    def cancel(self) -> None:
        """The request ended without saying anything about the provider."""
        raise NotImplementedError
