from dataclasses import dataclass


@dataclass
class Node:
    value: int
    left: "Node | None" = None
    right: "Node | None" = None


def longest_path(root: Node | None, same: bool = False) -> int:
    raise NotImplementedError


def longest_valid(text: str) -> tuple[int, int]:
    raise NotImplementedError
