class WorkQueue:
    def __init__(self, visibility: float = 30, max_tries: int = 3):
        self.visibility = visibility
        self.max_tries = max_tries
        self.dead: list[str] = []

    def add(self, job: str, after: list[str] = ()) -> None:
        raise NotImplementedError

    def reserve(self, now: float) -> tuple[str, str] | None:
        raise NotImplementedError

    def complete(self, receipt: str, now: float) -> bool:
        raise NotImplementedError

    def fail(self, receipt: str, now: float) -> bool:
        raise NotImplementedError
