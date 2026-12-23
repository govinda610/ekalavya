class Buffer:
    def __init__(self, text: str = ""):
        self._text = text
        # an edit is a list of (position, removed, added), lowest position first, all
        # positions counted in the text as it was before the edit
        self._undo: list[list[tuple[int, str, str]]] = []
        self._redo: list[list[tuple[int, str, str]]] = []
        self._typing_at: int | None = None       # where the next typed character would join in

    # --- part 1 ---

    def text(self) -> str:
        return self._text

    def insert(self, at: int, text: str) -> None:
        self._check(at)
        if not text:
            return
        joins = len(text) == 1 and text != "\n"
        if joins and self._typing_at == at and not self._redo:
            start, removed, added = self._undo[-1][0]
            self._undo[-1] = [(start, removed, added + text)]
            self._text = self._text[:at] + text + self._text[at:]
        else:
            self._do([(at, "", text)])
        self._typing_at = at + 1 if joins else None

    def delete(self, at: int, count: int) -> str:
        self._check(at)
        removed = self._text[at:at + max(0, count)]
        if removed:
            self._do([(at, removed, "")])
        return removed

    def line(self, n: int) -> str:
        lines = self._text.split("\n")
        if not 0 <= n < len(lines):
            raise IndexError(f"there is no line {n}")
        return lines[n]

    def where(self, at: int) -> tuple[int, int]:
        self._check(at)
        before = self._text[:at]
        return before.count("\n"), at - (before.rfind("\n") + 1)

    def at(self, line: int, column: int) -> int:
        length = len(self.line(line))
        start = sum(len(x) + 1 for x in self._text.split("\n")[:line])
        return start + min(max(0, column), length)

    # --- part 2 ---

    def undo(self) -> bool:
        if not self._undo:
            return False
        edit = self._undo.pop()
        self._redo.append(edit)
        self._typing_at = None
        for at, removed, added in edit:          # lowest first: what is before it is already restored
            self._text = self._text[:at] + removed + self._text[at + len(added):]
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        edit = self._redo.pop()
        self._apply(edit)
        self._undo.append(edit)
        self._typing_at = None
        return True

    # --- part 3 ---

    def edit_all(self, cursors: list[int], text: str, delete: int = 0) -> list[int]:
        for at in cursors:
            self._check(at)
        order = sorted(cursors)
        for a, b in zip(order, order[1:]):
            if a == b or a + delete > b:
                raise ValueError("two of the edits touch the same place")
        edit = [(at, self._text[at:at + delete], text) for at in order]
        if any(removed != added for _, removed, added in edit):
            self._do(edit)
        behind, shift = {}, 0
        for at, removed, added in edit:
            behind[at] = at + shift + len(added)
            shift += len(added) - len(removed)
        return [behind[at] for at in cursors]

    def _check(self, at: int) -> None:
        if not 0 <= at <= len(self._text):
            raise IndexError(f"{at} is outside the text")

    def _do(self, edit) -> None:
        self._apply(edit)
        self._undo.append(edit)
        self._redo.clear()
        self._typing_at = None

    def _apply(self, edit) -> None:
        for at, removed, added in reversed(edit):  # last first, so earlier positions stay right
            self._text = self._text[:at] + added + self._text[at + len(removed):]
