class Tokenizer:
    def __init__(self):
        self.merges: list[tuple[int, int]] = []
        self.special: dict[str, int] = {}

    def train(self, text: str, merges: int) -> None:
        raise NotImplementedError

    def add_special(self, name: str) -> int:
        """Give `name` an id of its own and return it."""
        raise NotImplementedError

    def encode(self, text: str) -> list[int]:
        raise NotImplementedError

    def decode(self, ids: list[int]) -> str:
        raise NotImplementedError
