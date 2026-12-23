from collections import deque


class WorkQueue:
    def __init__(self, visibility: float = 30, max_tries: int = 3):
        self.visibility = visibility
        self.max_tries = max_tries
        self.dead: list[str] = []
        self._ready: deque[str] = deque()
        self._held: dict[str, tuple[str, float]] = {}   # receipt -> (job, runs out at), oldest first
        self._tries: dict[str, int] = {}
        self._after: dict[str, set[str]] = {}           # every job ever added -> what it still waits for
        self._done: set[str] = set()
        self._receipts = 0

    def add(self, job: str, after: list[str] = ()) -> None:
        if job in self._after:
            raise ValueError(f"{job} was added before")
        if self._reaches(after, job):
            raise ValueError(f"{job} would wait for itself")
        self._after[job] = set(after) - self._done
        self._tries[job] = 0
        if any(a in self.dead for a in after):
            self._die(job)
        elif not self._after[job]:
            self._ready.append(job)

    def reserve(self, now: float) -> tuple[str, str] | None:
        self._run_out(now)
        if not self._ready:
            return None
        job = self._ready.popleft()
        self._tries[job] += 1
        self._receipts += 1
        receipt = f"r{self._receipts}"
        self._held[receipt] = (job, now + self.visibility)
        return job, receipt

    def complete(self, receipt: str, now: float) -> bool:
        self._run_out(now)
        if receipt not in self._held:
            return False
        job, _ = self._held.pop(receipt)
        self._done.add(job)
        for other, waits in self._after.items():
            if job in waits:
                waits.remove(job)
                if not waits and other not in self.dead:
                    self._ready.append(other)
        return True

    def fail(self, receipt: str, now: float) -> bool:
        self._run_out(now)
        if receipt not in self._held:
            return False
        self._give_back(receipt)
        return True

    def _run_out(self, now: float) -> None:
        # reservations all last equally long, so the oldest runs out first
        for receipt in [r for r, (_, until) in self._held.items() if until <= now]:
            self._give_back(receipt)

    def _give_back(self, receipt: str) -> None:
        job, _ = self._held.pop(receipt)
        if self._tries[job] >= self.max_tries:
            self._die(job)
        else:
            self._ready.append(job)

    def _die(self, job: str) -> None:
        """Bury the job and everything that waits for it, directly or not."""
        lost = {job}
        grew = True
        while grew:
            more = {j for j, waits in self._after.items() if waits & lost} - lost
            lost |= more
            grew = bool(more)
        self.dead.append(job)
        self.dead += [j for j in self._after if j in lost and j != job and j not in self.dead]

    def _reaches(self, start, job: str) -> bool:
        seen, stack = set(), list(start)
        while stack:
            j = stack.pop()
            if j == job:
                return True
            if j not in seen:
                seen.add(j)
                stack += self._after.get(j, ())
        return False
