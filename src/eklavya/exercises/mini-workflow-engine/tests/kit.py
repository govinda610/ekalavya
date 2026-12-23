from flow.engine import END, Flow


def adder(amount=1):
    return lambda state: {"n": state["n"] + amount}


def counting(limit: int, **options) -> Flow:
    """Adds 1 until n reaches the limit."""
    f = Flow(**options)
    f.step("add", adder())
    f.branch("add", lambda s: "more" if s["n"] < limit else "enough", {"more": "add", "enough": END})
    f.start("add")
    return f
