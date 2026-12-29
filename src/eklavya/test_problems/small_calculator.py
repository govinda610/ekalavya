"""Work out a sum with brackets."""
from ._topics import STACKS

TITLE, LEVEL, TOPIC, MINUTES = "A small calculator", 3, STACKS, 25
STATEMENT = """Work out a sum written as text. It has whole numbers, `+`, `-`, `*` and round brackets, and no spaces. `*` comes before `+` and
`-`, brackets come first, and equal signs are done from the left. A `-` is always between two values, never in front of one. Return
the result. Do not use `eval`."""
PARAMS, RETURNS = [("text", "str")], "int"
WIDE = ("return",)
LIMITS = ["1 to 50 000 characters; the sum is written correctly", "brackets are at most 100 deep", "every value on the way is between -10^15 and 10^15"]
SAMPLES = [["2+3*4"], ["10-(2+3)*2-1"]]
WHY = "3 x 4 first gives 14. In the second sample 10 - 10 - 1 = -1."
IDEA = "A sum is a list of parts to add; `*` joins to the last part, `-` adds a negative one. A bracket is a sum of its own: put the unfinished one on a stack, or call the same function again."


def solve(text):
    stack, parts, sign, i = [], [], "+", 0

    def put(parts, sign, v):
        if sign == "*":
            parts[-1] *= v
        else:
            parts.append(v if sign == "+" else -v)
    while i < len(text):
        c = text[i]
        if c.isdigit():
            j = i
            while j < len(text) and text[j].isdigit():
                j += 1
            put(parts, sign, int(text[i:j]))
            i = j
            continue
        if c == "(":
            stack.append((parts, sign))
            parts, sign = [], "+"
        elif c == ")":
            v = sum(parts)
            parts, sign = stack.pop()
            put(parts, sign, v)
        else:
            sign = c
        i += 1
    return sum(parts)


def edges():
    return [["7"], ["(7)"], ["2*3*4"], ["1-2-3"], ["1-(2-3)"], ["2*(3+4)*5"], ["((((5))))-5"], ["100-20*3"], ["8-3*2+1"]]


def small(r):
    def make(d):
        if d == 0 or r.random() < .3:
            return str(r.randint(0, 9))
        a, b = make(d - 1), make(d - 1)
        s = a + r.choice("+-*") + b
        return f"({s})" if r.random() < .5 else s
    return [make(3)]


def big(r):
    return [["+".join(f"({r.randint(1, 99)}-{r.randint(1, 99)}*{r.randint(1, 9)})" for _ in range(4500))], ["(" * 100 + "1" + "+1)" * 100]]
