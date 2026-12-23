class Buffer:
    def __init__(self, text: str = ""):
        pass

    # --- part 1 ---

    def text(self) -> str:
        raise NotImplementedError

    def insert(self, at: int, text: str) -> None:
        raise NotImplementedError

    def delete(self, at: int, count: int) -> str:
        raise NotImplementedError

    def line(self, n: int) -> str:
        raise NotImplementedError

    def where(self, at: int) -> tuple[int, int]:
        raise NotImplementedError

    def at(self, line: int, column: int) -> int:
        raise NotImplementedError

    # --- part 2 ---

    def undo(self) -> bool:
        raise NotImplementedError

    def redo(self) -> bool:
        raise NotImplementedError

    # --- part 3 ---

    def edit_all(self, cursors: list[int], text: str, delete: int = 0) -> list[int]:
        raise NotImplementedError
