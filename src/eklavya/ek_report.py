"""A tiny pytest plugin that reports each test as one JSON line (loaded with `-p ek_report`).

It runs inside the sandbox with the learner's project, so it imports nothing from eklavya.
The file it writes to is named by the EK_REPORT environment variable. A line is written when a
test starts and again when it finishes, so if the run is killed mid-test the server can still
say which test was running. Paths are made relative to the project root; a location outside
the project (the standard library, pytest itself) has path null.
"""

import json
import os
from pathlib import Path

_root: Path | None = None


def _write(line: dict) -> None:
    with open(os.environ["EK_REPORT"], "a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")


def _rel(path) -> str | None:
    try:
        p = Path(str(path))
        p = p if p.is_absolute() else Path.cwd() / p
        return p.resolve().relative_to(_root).as_posix()
    except (ValueError, OSError, TypeError):
        return None


def _failure(report) -> dict:
    longrepr = report.longrepr
    crash = getattr(longrepr, "reprcrash", None)
    entries = getattr(getattr(longrepr, "reprtraceback", None), "reprentries", None) or []
    trace = []
    for entry in entries:
        loc = getattr(entry, "reprfileloc", None)
        if loc is not None:
            trace.append({"path": _rel(loc.path), "line": loc.lineno})
    if crash is not None:
        message = crash.message
    else:
        lines = str(longrepr).strip().splitlines()
        message = lines[-1] if lines else ""
    return {
        "message": message,
        "crash": {"path": _rel(crash.path), "line": crash.lineno} if crash is not None else None,
        "trace": trace,
        "detail": report.longreprtext[-8000:],
    }


def pytest_configure(config):
    global _root
    _root = Path(str(config.rootpath)).resolve()


    config.addinivalue_line("markers", "concept(name): the idea this test checks")


def pytest_collection_modifyitems(items):
    for item in items:  # carried on the report, so a failed test names the idea to review
        item.user_properties += [("concept", m.args[0]) for m in item.iter_markers("concept") if m.args]


def pytest_runtest_logstart(nodeid, location):
    _write({"event": "start", "id": nodeid})


def pytest_runtest_logreport(report):
    # one result per test: the call phase, or a setup/teardown phase that failed or skipped
    if report.when != "call" and report.passed:
        return
    line = {"event": "result", "id": report.nodeid, "when": report.when,
            "outcome": report.outcome if report.when == "call" or report.skipped else "error",
            "duration": round(report.duration, 4),
            "concepts": [v for k, v in report.user_properties if k == "concept"]}
    if report.failed:
        line.update(_failure(report))
    _write(line)


def pytest_collectreport(report):
    if report.failed:
        line = {"event": "result", "id": report.nodeid or "collection", "when": "collect",
                "outcome": "error", "duration": 0.0}
        line.update(_failure(report))
        _write(line)
