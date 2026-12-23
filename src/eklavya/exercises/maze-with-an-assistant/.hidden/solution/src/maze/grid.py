from dataclasses import dataclass

ARROWS = {">": (0, 1), "<": (0, -1), "^": (-1, 0), "v": (1, 0)}


@dataclass(frozen=True)
class Grid:
    rows: tuple[str, ...]

    @classmethod
    def parse(cls, text: str) -> "Grid":
        rows = tuple(line.rstrip() for line in text.split("\n") if line.strip())
        for mark in "SE":
            if sum(row.count(mark) for row in rows) != 1:
                raise ValueError(f"the maze needs exactly one {mark}")
        return cls(rows)

    def cell(self, row: int, column: int) -> str:
        """The character at a place; everything outside the maze is wall."""
        if 0 <= row < len(self.rows) and 0 <= column < len(self.rows[row]):
            return self.rows[row][column]
        return "#"

    def find(self, mark: str) -> tuple[int, int]:
        for r, row in enumerate(self.rows):
            if mark in row:
                return r, row.index(mark)
        raise ValueError(f"no {mark} in the maze")
