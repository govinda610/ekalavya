import pytest

from pair.problems import Node, longest_path


@pytest.mark.concept("DS&A: trees, BSTs, heaps")
def test_counts_nodes_not_edges():
    assert longest_path(None) == 0 and longest_path(Node(1)) == 1
    assert longest_path(Node(1, Node(2, Node(4), Node(5)), Node(3))) == 4


def test_the_best_path_can_avoid_the_root():
    deep = Node(1, Node(2, Node(3, Node(4, Node(5))), Node(6, None, Node(7, None, Node(8)))))
    assert longest_path(deep) == 7


def test_the_twist():
    assert longest_path(Node(1, Node(1, Node(1), Node(2)), Node(1)), same=True) == 4
    assert longest_path(Node(1, Node(2, Node(2), Node(2)), Node(3)), same=True) == 3
