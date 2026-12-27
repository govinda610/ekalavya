"""Where do the brackets go wrong?"""
from ._topics import STACKS

TITLE, LEVEL, TOPIC, MINUTES = "The first wrong bracket", 2, STACKS, 14
STATEMENT = """A line of code has the brackets `()`, `[]` and `{}` and other characters. Return the position (counting from 0) of the
first closing bracket that does not close the last bracket still open. If there is none but brackets are left open at the end,
return the position of the last one opened. If all is well, return -1."""
PARAMS, RETURNS = [("line", "str")], "int"
LIMITS = ["1 to 200 000 characters, no spaces"]
SAMPLES = [["f(a[0)]"], ["{x(y)"], ["ok()"]]
WHY = "In the first line the `)` at 5 comes while `[` is open. In the second the `{` at 0 is never closed."
IDEA = "Keep the open brackets with their positions on a stack. A closing bracket must match the top one; what is left at the end was never closed."


def solve(line):
    pairs, stack = {")": "(", "]": "[", "}": "{"}, []
    for i, c in enumerate(line):
        if c in "([{":
            stack.append((c, i))
        elif c in pairs:
            if not stack or stack[-1][0] != pairs[c]:
                return i
            stack.pop()
    return stack[-1][1] if stack else -1


def edges():
    return [["a"], [")"], ["("], ["(("], ["()("], ["([)]"], ["{[()()]}"], ["())("]]


def small(r):
    return ["".join(r.choice("()[]{}ab") for _ in range(r.randint(2, 9)))]


def big(r):
    return [["(" * 100_000 + ")" * 100_000], ["[]" * 99_999 + "]("]]
