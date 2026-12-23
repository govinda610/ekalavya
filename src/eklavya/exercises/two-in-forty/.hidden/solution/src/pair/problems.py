from dataclasses import dataclass


@dataclass
class Node:
    value: int
    left: "Node | None" = None
    right: "Node | None" = None


def longest_path(root: Node | None, same: bool = False) -> int:
    if root is None:
        return 0
    order, stack = [], [root]
    while stack:                            # parents before children, without recursion
        node = stack.pop()
        order.append(node)
        stack += [c for c in (node.left, node.right) if c]
    best, down = 0, {}                      # down: nodes on the longest way down from here
    for node in reversed(order):
        arms = [down[id(c)] if c and (not same or c.value == node.value) else 0 for c in (node.left, node.right)]
        best = max(best, 1 + sum(arms))
        down[id(node)] = 1 + max(arms)
    return best


def longest_valid(text: str) -> tuple[int, int]:
    best = (0, 0)
    open_ = [-1]                            # the last position that cannot be inside, then open brackets
    for i, c in enumerate(text):
        if c == "(":
            open_.append(i)
            continue
        open_.pop()
        if not open_:
            open_.append(i)
        elif i - open_[-1] > best[1]:
            best = (open_[-1] + 1, i - open_[-1])
    return best
