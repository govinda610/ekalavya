import random
import time

from pair.problems import Node, longest_path, longest_valid


def slow_valid(text):
    def good(s):
        depth = 0
        for c in s:
            depth += 1 if c == "(" else -1
            if depth < 0:
                return False
        return depth == 0
    best = (0, 0)
    for i in range(len(text)):
        for j in range(i + 2, len(text) + 1, 2):
            if j - i > best[1] and good(text[i:j]):
                best = (i, j - i)
    return best


def test_brackets_against_a_slow_version():
    rng = random.Random(4)
    for _ in range(300):
        text = "".join(rng.choice("()") for _ in range(rng.randrange(16)))
        assert longest_valid(text) == slow_valid(text), text


def test_long_inputs():
    start = time.perf_counter()
    assert longest_valid("(" * 100_000 + ")" * 100_000) == (0, 200_000)
    root = node = Node(0)
    for i in range(50_000):
        node.left = Node(i % 2)
        node = node.left
    assert longest_path(root) == 50_001 and time.perf_counter() - start < 3


def test_equal_values_that_are_not_connected():
    assert longest_path(Node(1, Node(2, Node(1)), Node(2, Node(1))), same=True) == 1


def test_same_value_path_through_a_middle_node():
    assert longest_path(Node(9, Node(5, Node(5, Node(5)), Node(5, None, Node(5)))), same=True) == 5
