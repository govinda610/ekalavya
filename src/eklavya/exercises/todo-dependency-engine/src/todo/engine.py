class Engine:
    def __init__(self):
        pass

    # --- part 1 ---

    def add(self, name: str, priority: int = 0) -> None:
        raise NotImplementedError

    def get(self, name: str) -> dict:
        raise NotImplementedError

    def update(self, name: str, priority: int) -> None:
        raise NotImplementedError

    # --- part 2 ---

    def depends(self, name: str, on: str) -> None:
        raise NotImplementedError

    def start(self, name: str) -> None:
        raise NotImplementedError

    def finish(self, name: str) -> None:
        raise NotImplementedError

    # --- part 3 ---

    def fail(self, name: str) -> None:
        raise NotImplementedError

    def next(self) -> str | None:
        raise NotImplementedError

    # --- part 4 ---

    def retry(self, name: str) -> None:
        raise NotImplementedError

    def order(self) -> list[str]:
        raise NotImplementedError
