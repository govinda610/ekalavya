"""What the tutor is told each turn about the lab open in the learner's editor.

Small and delta-based: the file list and the open file go once per chat, then only what changed
since the learner's last message (as diffs) and the latest test run. The files are saved as the
learner types, so the tutor reads anything else it needs from the workspace itself.
"""

from __future__ import annotations

import difflib
import re
import time
from collections import OrderedDict

from . import exercises, settings

_AROUND = 100        # lines shown either side of the cursor when a file is first opened
_DIFF_LINES = 200    # per message; a bigger rewrite is quicker read from the file itself
_seen: "OrderedDict[str, dict]" = OrderedDict()   # chat -> {slug, files, shown, run_at}
_MAX_CHATS = 64


def forget(thread: str) -> None:
    """The chat was rewound: what the tutor saw may be gone, so start over next time."""
    _seen.pop(thread, None)


def _window(text: str, line: int) -> str:
    lines = text.splitlines()
    start = max(0, line - 1 - _AROUND)
    shown = lines[start:line + _AROUND]
    body = "\n".join(f"{start + i + 1:4} {row}" for i, row in enumerate(shown))
    return body + ("" if len(shown) == len(lines) else f"\n(showing {len(shown)} of {len(lines)} lines)")


def _diff(rel: str, old: str, new: str) -> list[str]:
    return list(difflib.unified_diff(old.splitlines(), new.splitlines(), rel, rel, lineterm="", n=2))


def _round_line(r: dict) -> str:
    left = (r["deadline"] - time.time()) / 60
    clock = f"about {left:.0f} min left" if left >= 1 else ("under a minute left" if left > 0 else "time is up")
    return (f"TIMED ROUND, {clock}. Behave like the interviewer: no hints or fixes unless they ask, and if you "
            "give one, count it in `hints_given` when you grade. They end it with Submit.")


def _tutor_watches(m: dict) -> bool:
    """During a timed round: an interviewer in a live round watches the code and the test runs; with a
    take-home nobody sees anything before it is handed in. The learner can choose otherwise."""
    view = settings.get_all()["round_view"]
    return view == "all" or (view == "real" and m["kind"] != "takehome")


def _file_list(files: dict[str, str], m: dict) -> str:
    """Every file with its length; a downloaded repository is one entry."""
    folders = [r.get("folder") or "repo" for r in m.get("repos") or []]
    own = [f"{rel} ({text.count(chr(10)) + 1} lines)" for rel, text in files.items() if rel.split("/")[0] not in folders]
    return ", ".join(own + [f"{f}/ (a repository, {sum(rel.startswith(f + '/') for rel in files)} files)" for f in folders])


def _run_lines(run: dict, graded: bool) -> list[str]:
    head = f"Last test run ({run['what']}): {run['passed']} of {run['total']} passed."
    if run.get("problem"):
        return [head, "The tests could not run: " + run["problem"]]
    out = [head]
    for t in run["failing"][:3]:
        keep = 1 if graded else 3
        message = " / ".join(x.strip() for x in t["message"].splitlines()[:keep] if x.strip())
        at = f" ({t['crash']['path']}:{t['crash']['line']})" if t.get("crash") and t["crash"].get("path") else ""
        out.append(f"- {t['id']}{at}: {message}")
    if len(run["failing"]) > 3:
        out.append("- also failing: " + ", ".join(t["id"].split("::")[-1] for t in run["failing"][3:]))
    return out


def block(thread: str, lab: dict, graded: bool = False) -> str:
    """The context text for one turn, or "" if that lab is not there. `lab` comes from the browser:
    {slug, active, line}."""
    slug, active = lab.get("slug"), lab.get("active") or ""
    try:
        m = exercises.manifest(slug)
        folder = exercises.exercise_dir(slug)
        files = exercises._files(folder)
    except exercises.ExerciseError:
        return ""
    files.pop("exercise.json", None)
    s = exercises.state(slug)
    line = lab.get("line") if isinstance(lab.get("line"), int) and lab["line"] > 0 else 1
    before = _seen.pop(thread, None)
    if not before or before["slug"] != slug:
        before = None
    out = [f'(For context: the lab "{m["title"]}" is open in my editor, in /workspace/exercises/{slug}/. '
           "Files are saved as I type.)"]
    if s.get("round"):
        out.append(_round_line(s["round"]))
        if not _tutor_watches(m):
            out.append("You do not see their code or test runs until they submit. If they ask about "
                       "something in it, read just that file.")
            return "\n".join(out)
    if before is None:
        out.append(f"{exercises.KIND_NAMES[m['kind']]}. {exercises._summary(folder)}")
        out.append("Files (read any of them with `read_file`): " + _file_list(files, m))
    else:
        for word, names in (("New", files.keys() - before["files"].keys()),
                            ("Deleted", before["files"].keys() - files.keys())):
            if names:
                out.append(f"{word} files: " + ", ".join(sorted(names)))
    shown = set(before["shown"]) if before else set()
    diffs: list[str] = []
    for rel, text in files.items():
        old = before["files"].get(rel) if before else None
        if old is not None and old != text and (rel in shown or rel != active):
            diffs += _diff(rel, old, text)
    if diffs:
        cut = len(diffs) > _DIFF_LINES
        out.append("Changed since my last message:\n```diff\n" + "\n".join(diffs[:_DIFF_LINES]) + "\n```"
                   + ("\n(more changes; read the files for the rest)" if cut else ""))
    if active in files:
        if active not in shown:
            out.append(f"Open now: {active}, cursor on line {line}:\n```\n{_window(files[active], line)}\n```")
            shown.add(active)
        else:
            out.append(f"Open now: {active}, cursor on line {line}.")
    run = s.get("last_run")
    if run and (not before or before["run_at"] != run["at"]):
        out += _run_lines(run, graded or bool(s.get("round")))
    if s.get("hints_used"):
        out.append(f"Hints they opened from the lab itself: {s['hints_used']} (count these in `hints_given`).")
    if s.get("round_result"):
        r = s["round_result"]
        out.append(f"They submitted a timed round: {r['passed']} of {r['total']} checks passed. Not graded yet: "
                   f'call `grade(answer_type="project", answer="{slug}", ...)`.')
    _seen[thread] = {"slug": slug, "files": files, "shown": sorted(shown), "run_at": run["at"] if run else 0}
    while len(_seen) > _MAX_CHATS:
        _seen.popitem(last=False)
    return "\n".join(out)


_LAB_PATH = re.compile(r"^(?:/?workspace/)?exercises/([^/]+)/(.+)$")


def split_path(path: str) -> tuple[str, str]:
    """`/workspace/exercises/<slug>/src/x.py` -> (slug, "src/x.py")."""
    match = _LAB_PATH.match((path or "").strip())
    if not match:
        raise exercises.ExerciseError("give `path` in full, as /workspace/exercises/<lab>/<file>.")
    return match.group(1), match.group(2)
