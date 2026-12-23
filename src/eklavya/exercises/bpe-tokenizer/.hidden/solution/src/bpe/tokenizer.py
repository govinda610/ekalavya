import re
from collections import Counter


class Tokenizer:
    def __init__(self):
        self.merges: list[tuple[int, int]] = []
        self.special: dict[str, int] = {}

    def train(self, text: str, merges: int) -> None:
        ids = list(text.encode("utf-8"))
        self.merges = []
        for new in range(256, 256 + merges):
            counts = Counter(zip(ids, ids[1:]))
            if not counts:
                break
            pair = min(counts, key=lambda p: (-counts[p], p))
            if counts[pair] < 2:
                break
            ids = _merge(ids, pair, new)
            self.merges.append(pair)

    def add_special(self, name: str) -> int:
        """Give `name` an id of its own and return it."""
        return self.special.setdefault(name, 256 + len(self.merges) + len(self.special))

    def encode(self, text: str) -> list[int]:
        if not self.special:
            return self._encode_plain(text)
        names = sorted(self.special, key=len, reverse=True)
        ids = []
        for part in re.split("(" + "|".join(map(re.escape, names)) + ")", text):
            ids += [self.special[part]] if part in self.special else self._encode_plain(part)
        return ids

    def decode(self, ids: list[int]) -> str:
        pieces = {i: bytes([i]) for i in range(256)}
        for new, (a, b) in enumerate(self.merges, 256):
            pieces[new] = pieces[a] + pieces[b]
        pieces.update({i: name.encode("utf-8") for name, i in self.special.items()})
        for i in ids:
            if i not in pieces:
                raise ValueError(f"unknown token {i}")
        return b"".join(pieces[i] for i in ids).decode("utf-8", errors="replace")

    def _encode_plain(self, text: str) -> list[int]:
        rank = {pair: i for i, pair in enumerate(self.merges)}
        ids = list(text.encode("utf-8"))
        while len(ids) > 1:
            pair = min(zip(ids, ids[1:]), key=lambda p: rank.get(p, len(rank)))
            if pair not in rank:
                break
            ids = _merge(ids, pair, 256 + rank[pair])
        return ids


def _merge(ids: list[int], pair: tuple[int, int], new: int) -> list[int]:
    out, i = [], 0
    while i < len(ids):
        if i + 1 < len(ids) and (ids[i], ids[i + 1]) == pair:
            out.append(new)
            i += 2
        else:
            out.append(ids[i])
            i += 1
    return out
