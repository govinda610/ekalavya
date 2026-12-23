class Engine:
    def __init__(self):
        self._priority: dict[str, int] = {}          # in the order they were added
        self._needs: dict[str, set[str]] = {}
        self._own: dict[str, str] = {}               # "", "running", "done" or "failed"; the rest follows

    # --- part 1 ---

    def add(self, name: str, priority: int = 0) -> None:
        if name in self._priority:
            raise ValueError(f"{name} exists already")
        self._priority[name], self._needs[name], self._own[name] = priority, set(), ""

    def get(self, name: str) -> dict:
        return {"name": name, "priority": self._priority[name], "state": self._state(name)}

    def update(self, name: str, priority: int) -> None:
        self._priority[name]  # KeyError for an unknown name
        self._priority[name] = priority

    # --- part 2 ---

    def depends(self, name: str, on: str) -> None:
        if self._own[name]:
            raise ValueError(f"{name} was started already")
        if name == on or name in self._below(on):
            raise ValueError(f"{name} and {on} would wait for each other")
        self._needs[name].add(on)

    def start(self, name: str) -> None:
        self._move(name, "ready", "running")

    def finish(self, name: str) -> None:
        self._move(name, "running", "done")

    # --- part 3 ---

    def fail(self, name: str) -> None:
        self._move(name, "running", "failed")

    def next(self) -> str | None:
        ready = [n for n in self._priority if self._state(n) == "ready"]
        return max(ready, key=self._priority.get, default=None)     # max keeps the first of equals

    # --- part 4 ---

    def retry(self, name: str) -> None:
        self._move(name, "failed", "")

    def order(self) -> list[str]:
        done, order = set(), []
        while len(order) < len(self._priority):
            open_ = [n for n in self._priority if n not in done and self._needs[n] <= done]
            order.append(max(open_, key=self._priority.get))
            done.add(order[-1])
        return order

    def _state(self, name: str) -> str:
        if self._own[name]:
            return self._own[name]
        if any(self._own[n] == "failed" for n in self._below(name)):
            return "skipped"
        return "ready" if all(self._own[n] == "done" for n in self._needs[name]) else "blocked"

    def _move(self, name: str, before: str, after: str) -> None:
        if self._state(name) != before:
            raise ValueError(f"{name} is {self._state(name)}, not {before}")
        self._own[name] = after

    def _below(self, name: str) -> set[str]:
        """Everything `name` depends on, directly or not."""
        self._own[name]
        found, stack = set(), [name]
        while stack:
            for n in self._needs[stack.pop()] - found:
                found.add(n)
                stack.append(n)
        return found
