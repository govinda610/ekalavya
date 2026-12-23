class Bank:
    def __init__(self):
        self._history: dict[str, list[tuple[int, int]]] = {}   # account -> [(time, balance after it)]
        self._spent: dict[str, int] = {}
        self._waiting: list[dict] = []                         # in the order they were planned
        self._planned = 0

    # --- level 1 ---

    def create(self, now: int, account: str) -> bool:
        self._pay_due(now)
        if account in self._history:
            return False
        self._history[account] = [(now, 0)]
        self._spent[account] = 0
        return True

    def deposit(self, now: int, account: str, amount: int) -> int | None:
        self._pay_due(now)
        if account not in self._history:
            return None
        return self._change(now, account, amount)

    def transfer(self, now: int, source: str, target: str, amount: int) -> int | None:
        self._pay_due(now)
        if source == target or source not in self._history or target not in self._history:
            return None
        if self._balance(source) < amount:
            return None
        self._change(now, target, amount)
        self._spent[source] += amount
        return self._change(now, source, -amount)

    # --- level 2 ---

    def top_spenders(self, now: int, n: int) -> list[str]:
        self._pay_due(now)
        ranked = sorted(self._spent.items(), key=lambda pair: (-pair[1], pair[0]))
        return [f"{account}({total})" for account, total in ranked[:n]]

    # --- level 3 ---

    def schedule(self, now: int, account: str, amount: int, delay: int) -> str | None:
        self._pay_due(now)
        if account not in self._history:
            return None
        self._planned += 1
        name = f"payment{self._planned}"
        self._waiting.append({"name": name, "account": account, "amount": amount, "due": now + delay})
        return name

    def cancel(self, now: int, account: str, payment: str) -> bool:
        self._pay_due(now)
        for p in self._waiting:
            if p["name"] == payment and p["account"] == account:
                self._waiting.remove(p)
                return True
        return False

    # --- level 4 ---

    def merge(self, now: int, first: str, second: str) -> bool:
        self._pay_due(now)
        if first == second or first not in self._history or second not in self._history:
            return False
        self._change(now, first, self._balance(second))
        self._spent[first] += self._spent.pop(second)
        for p in self._waiting:
            if p["account"] == second:
                p["account"] = first
        del self._history[second]
        return True

    def balance_at(self, now: int, account: str, at: int) -> int | None:
        self._pay_due(now)
        known = [balance for time, balance in self._history.get(account, []) if time <= at]
        return known[-1] if known else None

    def _balance(self, account: str) -> int:
        return self._history[account][-1][1]

    def _change(self, now: int, account: str, amount: int) -> int:
        self._history[account].append((now, self._balance(account) + amount))
        return self._balance(account)

    def _pay_due(self, now: int) -> None:
        due = sorted((p for p in self._waiting if p["due"] <= now), key=lambda p: p["due"])
        for p in due:
            self._waiting.remove(p)
            if self._balance(p["account"]) >= p["amount"]:
                self._change(p["due"], p["account"], -p["amount"])
                self._spent[p["account"]] += p["amount"]
