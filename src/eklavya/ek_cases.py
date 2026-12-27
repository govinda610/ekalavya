"""Runs one answer to a test problem on many inputs, one process per input. This file is copied into the
sandbox and run there: python ek_cases.py <job.json> <report.json>. It knows no expected answers."""

import json
import subprocess
import sys
import time

_CALL = """
import json, sys
sys.setrecursionlimit(20000)
sys.path.insert(0, ".")
args = json.load(open(sys.argv[1]))
import solution
result = solution.solution(*args)
json.dump(result, open(sys.argv[2], "w"))
"""

_SQL = """
import json, sqlite3, sys
job = json.load(open(sys.argv[1]))
db = sqlite3.connect(":memory:")
db.executescript(job["schema"])
for table, rows in job["rows"].items():
    if rows:
        db.executemany("INSERT INTO %s VALUES(%s)" % (table, ",".join("?" * len(rows[0]))), rows)
db.execute("PRAGMA query_only = ON")
try:
    cur = db.execute(open("solution.sql").read())
except (sqlite3.Error, sqlite3.Warning, sqlite3.ProgrammingError) as e:
    sys.exit("%s: %s" % (type(e).__name__, e))
if cur.description is None:
    sys.exit("Your answer must be one SELECT query.")
json.dump({"columns": [c[0] for c in cur.description], "rows": cur.fetchall()}, open(sys.argv[2], "w"))
"""


def main(job_path: str, report_path: str) -> None:
    with open(job_path) as f:
        job = json.load(f)
    how, limit, most = job["how"], job["limit"], job["max_output"]
    slow, report = 0, []
    for i, case in enumerate(job["cases"]):
        if slow >= job["max_timeouts"]:   # it is too slow: do not spend minutes finding that out again
            report.append({"timed_out": True, "seconds": limit, "stdout": "", "stderr": "", "exit": -1})
            continue
        with open(f"in_{i}", "w") as f:
            f.write(case) if how == "stdin" else json.dump(case, f)
        argv = {"stdin": [sys.executable, "solution.py"],
                "function": [sys.executable, "-c", _CALL, f"in_{i}", f"out_{i}"],
                "sql": [sys.executable, "-c", _SQL, f"in_{i}", f"out_{i}"]}[how]
        start, timed_out = time.monotonic(), False
        with open(f"in_{i}") as fin, open(f"std_{i}", "w") as fout, open(f"err_{i}", "w") as ferr:
            p = subprocess.Popen(argv, stdin=fin if how == "stdin" else subprocess.DEVNULL, stdout=fout, stderr=ferr)
            try:
                p.wait(timeout=limit)
            except subprocess.TimeoutExpired:
                timed_out = True
                slow += 1
                p.kill()
                p.wait()
        row = {"timed_out": timed_out, "seconds": round(time.monotonic() - start, 2), "exit": p.returncode}
        for key, name in (("stdout", f"std_{i}"), ("stderr", f"err_{i}"), ("result", f"out_{i}")):
            try:
                with open(name, errors="replace") as f:
                    row[key] = f.read(most) if key != "stderr" else f.read()[-3000:]
            except OSError:
                row[key] = ""
        report.append(row)
    with open(report_path, "w") as f:
        json.dump(report, f)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
