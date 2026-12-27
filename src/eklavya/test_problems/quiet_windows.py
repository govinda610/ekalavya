"""Requests in a moving minute."""
from ._topics import ARRAYS

TITLE, LEVEL, TOPIC, MINUTES = "Who is too fast?", 2, ARRAYS, 15
STATEMENT = """A server writes one line per request: the second it came and the user, such as `17 ann`. The lines are in order of time.
A user is *too fast* if there are more than `limit` requests of that user within some 60 seconds, that is, in seconds `t` to `t + 59`
for some `t`. Return the names of the users that are too fast, in the order of the alphabet. If there are none, return an empty list."""
PARAMS, RETURNS = [("log", "str[]"), ("limit", "int")], "str[]"
LIMITS = ["1 to 100 000 lines; seconds are from 0 to 1 000 000 000", "a name is 1 to 10 small letters", "`limit` is from 1 to 1000"]
SAMPLES = [[["0 ann", "10 bo", "59 ann", "60 ann", "69 bo", "70 bo"], 2]]
WHY = "In no 60 seconds does ann have three requests: 0, 59 and 60 span 61. bo has 10, 69 and 70, which span 61 too. So nobody is too fast."
IDEA = "Keep a queue of times per user. When a request comes, drop the times that are 60 seconds old or older, then look at the length."


def solve(log, limit):
    from collections import deque
    recent, fast = {}, set()
    for line in log:
        t, user = line.split()
        q = recent.setdefault(user, deque())
        q.append(int(t))
        while q[0] <= int(t) - 60:
            q.popleft()
        if len(q) > limit:
            fast.add(user)
    return sorted(fast)


def slow(log, limit):
    rows = [(int(x.split()[0]), x.split()[1]) for x in log]
    return sorted({u for t, u in rows if sum(1 for s, v in rows if v == u and t <= s < t + 60) > limit})


def edges():
    return [[["5 a"], 1], [["5 a", "5 a"], 1], [["0 a", "59 a"], 1], [["0 a", "60 a"], 1], [["1 b", "1 a", "2 b", "2 a", "3 c"], 1]]


def small(r):
    t, out = 0, []
    for _ in range(12):
        t += r.randint(0, 30)
        out.append(f"{t} {r.choice(['ann', 'bo'])}")
    return [out, 2]


def big(r):
    t, out = 0, []
    for _ in range(100_000):
        t += r.randint(0, 1)
        out.append(f"{t} {r.choice(['ann', 'bo', 'cy', 'dee'])}")
    return [[out, 13], [out, 1000]]
