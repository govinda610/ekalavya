class Breaker:
    """Decides whether a provider may be called. `clock()` returns the time in seconds."""

    def __init__(self, clock, limit: int = 3, rest: float = 10, max_rest: float = 120):
        self.clock, self.limit, self.first_rest, self.max_rest = clock, limit, rest, max_rest
        self.failures = 0
        self.rest = rest               # how long the next rest will be
        self.until = 0.0               # not to be called before this time
        self.open = False
        self.trying = False            # a half-open try is running

    def allow(self) -> bool:
        """May a request call the provider now? In the half-open state only the first may, until it
        reports back with `success` or `failure`."""
        if self.trying or self.clock() < self.until:
            return False
        self.trying = self.open
        return True

    def success(self) -> None:
        self.failures, self.rest, self.open, self.trying, self.until = 0, self.first_rest, False, False, 0.0

    def failure(self, retry_after: float = 0) -> None:
        """The provider failed; it asked not to be called for `retry_after` seconds."""
        self.failures += 1
        now = self.clock()
        if self.trying or self.failures >= self.limit:
            self.until = now + self.rest
            self.rest = min(self.max_rest, self.rest * 2)
            self.open, self.trying = True, False
        self.until = max(self.until, now + retry_after)

    def cancel(self) -> None:
        """The request ended without saying anything about the provider."""
        self.trying = False
