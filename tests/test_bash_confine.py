"""is_safe_bash must be target-aware, not verb-only.

The old check auto-approved any whitelisted verb regardless of its target, so
`cat /etc/passwd` and `cat ~/.eklavya-data/users.db` ran silently (an exfil vector).
Now a command auto-runs ONLY when its verb is whitelisted AND every path argument
resolves inside the tenant workspace; file-read verbs (cat/head/tail/grep/nl/cut) are
off the whitelist entirely, so any file read needs explicit approval.
"""

import os
import tempfile

import pytest

_TMP = tempfile.mkdtemp(prefix="eklavya-bash-")
os.environ["EKLAVYA_HOME"] = _TMP

from eklavya import agent as ag, tools  # noqa: E402
from eklavya.workspace import real_paths, workspace_dir  # noqa: E402


def test_file_read_and_escapes_are_not_auto_approved():
    workspace_dir()  # ensure the workspace exists so path resolution is stable
    # File-content reads are the exfil vector — never auto-approved now.
    assert ag.is_safe_bash("cat /etc/passwd") is False
    assert ag.is_safe_bash("cat ~/.eklavya-data/users.db") is False
    assert ag.is_safe_bash("grep -r x /") is False
    assert ag.is_safe_bash("cat ../../x") is False
    # Absolute / escaping targets on a still-whitelisted verb are refused too.
    assert ag.is_safe_bash("ls /") is False
    assert ag.is_safe_bash("stat ../../etc/passwd") is False
    assert ag.is_safe_bash("du ~/.eklavya-data") is False


@pytest.mark.parametrize("command", [
    "ls a#; rm -rf x",                      # shlex reads `#` as a comment, the shell does not
    "cat {/etc/passwd,x}", "cat .*/x",      # the shell expands these after the check
    "grep -f/etc/passwd x", "diff --from-file=/etc/passwd x",
    "sort -uo x y", "sort --compress-program=sh x", "tree -o x", "find . -ok rm x",
    "sqlite3 -readonly eklavya.db \"SELECT readfile('/etc/passwd')\"",
    "sqlite3 -readonly eklavya.db \"SELECT writefile('x', 'y')\"",
    "ls & ls", "(ls; ls)", "ls; rm x", "ls || cat /etc/passwd", "cat x 2>&1 > y",
])
def test_commands_the_shell_reads_differently_from_us_are_asked_about(command):
    workspace_dir()
    assert ag.is_safe_bash(command) is False


@pytest.mark.parametrize("command", [
    "ls -a; echo '=== x'; cat a/b.py 2>&1 | head", "ls labs || ls", "cat a.py | sort -k2,2nr -t, | uniq -c",
    "grep -rn '#' x", "find . -name '*.py' | head -5",
])
def test_reading_several_things_in_one_command_does_not_ask(command):
    workspace_dir()
    assert ag.is_safe_bash(command) is True


def test_workspace_local_read_only_commands_still_auto_approve():
    workspace_dir()
    assert ag.is_safe_bash("pwd") is True
    assert ag.is_safe_bash("ls") is True
    assert ag.is_safe_bash("ls -la") is True
    assert ag.is_safe_bash("wc sol.py") is True  # a plain workspace-relative file
    assert ag.is_safe_bash("date") is True


def test_metacharacters_still_blocked():
    assert ag.is_safe_bash("ls; rm -rf /") is False
    assert ag.is_safe_bash("cat $(echo x)") is False
    assert ag.is_safe_bash("cat `echo x`") is False
    assert ag.is_safe_bash("ls > out.txt") is False                 # redirect writes a file
    assert ag.is_safe_bash("ls && rm x") is False
    assert ag.is_safe_bash("ls && cat notes.md | wc -l") is True     # two reads in one line are still only reads
    assert ag.is_safe_bash("ls & rm x") is False
    assert ag.is_safe_bash("ls && cat /etc/passwd") is False
    assert ag.is_safe_bash("ls &&") is False
    assert ag.is_safe_bash("ls | sh") is False                      # piping into a non-read verb
    assert ag.is_safe_bash("cat sol.py | python3") is False
    assert ag.is_safe_bash("ls | head ../../etc") is False          # every stage stays in the workspace


def test_pipes_between_reads_and_quoted_operators_run_without_asking():
    workspace_dir()
    assert ag.is_safe_bash("ls | grep x") is True
    assert ag.is_safe_bash("ls -la | head -30") is True
    assert ag.is_safe_bash("ls -la 2>/dev/null | head") is True
    assert ag.is_safe_bash('sqlite3 -readonly eklavya.db "SELECT name FROM sqlite_master WHERE type=\'table\' LIMIT 40;"') is True
    assert ag.is_safe_bash('sqlite3 -readonly eklavya.db "SELECT a || b FROM t"') is True
    assert ag.is_safe_bash('sqlite3 -readonly eklavya.db "DELETE FROM goals;"') is False


def test_workspace_reads_and_read_only_sql_auto_approve():
    workspace_dir()
    assert ag.is_safe_bash("cat profile.md") is True
    assert ag.is_safe_bash("head -n 20 sol.py") is True
    assert ag.is_safe_bash("grep -rn lambda .") is True
    assert ag.is_safe_bash("find . -name '*.py'") is True
    assert ag.is_safe_bash('sqlite3 -readonly eklavya.db "SELECT text FROM goals"') is True


def test_writes_scripts_and_non_readonly_sql_still_ask():
    workspace_dir()
    assert ag.is_safe_bash("python3 sol.py") is False             # running code asks
    assert ag.is_safe_bash("rm sol.py") is False
    assert ag.is_safe_bash("find . -delete") is False
    assert ag.is_safe_bash("find . -fprint out.txt") is False
    assert ag.is_safe_bash("sort -o sol.py sol.py") is False      # sort can write
    assert ag.is_safe_bash("uniq in.txt out.txt") is False        # uniq can write
    assert ag.is_safe_bash("cat a > b") is False
    assert ag.is_safe_bash('sqlite3 eklavya.db "SELECT 1"') is False        # no -readonly
    assert ag.is_safe_bash('sqlite3 -readonly eklavya.db "DELETE FROM goals;"') is False
    assert ag.is_safe_bash('sqlite3 -readonly /etc/x.db "SELECT 1"') is False  # outside workspace


def test_readonly_sqlite_works_when_the_app_has_no_connection_open():
    # eklavya.db runs in WAL mode; with no open connection its -shm file is gone and a plain
    # `sqlite3 -readonly` cannot open it ("unable to open database file (14)"). run_bash must
    # keep it readable, since that is how the tutor is told to read the learner's state.
    import sqlite3

    from eklavya import tools

    db = workspace_dir() / "eklavya.db"
    db.unlink(missing_ok=True)
    conn = sqlite3.connect(db)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE goals(text TEXT)")
    conn.execute("INSERT INTO goals VALUES ('learn python')")
    conn.commit()
    conn.close()
    assert not (workspace_dir() / "eklavya.db-shm").exists()
    out = tools.run_bash('sqlite3 -readonly eklavya.db "SELECT text FROM goals"', "read goals")
    assert out.strip() == "learn python", out


def test_tutor_runs_python_in_the_editor_sandbox_without_approval():
    from eklavya import tools

    out = tools.run_python('def f(s):\n    return s * 2\nprint(f("ab"))\n')
    assert out.startswith("abab") and "[exit 0" in out
    leak = tools.run_python("import os\nprint(sorted(k for k in os.environ if 'KEY' in k))")
    assert leak.startswith("[]")                                 # no API keys inside the sandbox
    assert "run_python" in [t.__name__ for t in tools.tools_for("practice")]


def test_the_shell_knows_the_workspace_by_the_name_the_file_tools_use():
    ws = workspace_dir()
    (ws / "confine-note.txt").write_text("hello\n")
    assert ag.is_safe_bash("cat /workspace/confine-note.txt") is True
    assert ag.is_safe_bash("cat /workspace/../secret") is False
    assert tools.run_bash("cat /workspace/confine-note.txt; ls -d /workspace", "read a note").split() == ["hello", str(ws)]
    assert real_paths("cat x/workspace /workspaces ./workspace") == "cat x/workspace /workspaces ./workspace"


def test_starting_with_cd_to_the_workspace_or_testing_a_file_does_not_ask():
    assert ag.is_safe_bash('cd /workspace && sqlite3 -readonly eklavya.db "SELECT concept FROM curriculum" | head -5')
    assert ag.is_safe_bash("test -f /workspace/resume.txt && wc -l /workspace/resume.txt || echo none")
    for bad in ("cd && cat .ssh/id_rsa", "cd - && ls", "cd /tmp && ls", "cd .. && ls", "cd /workspace /tmp && ls",
                "cd /workspace | ls", "cd /workspace; ls", "ls && cd / && cat etc/passwd", "test -f /etc/passwd"):
        assert not ag.is_safe_bash(bad), bad


def test_after_cd_paths_are_judged_from_that_folder(tmp_path):
    from eklavya.workspace import workspace_dir

    inner = workspace_dir() / "projects" / "cdtest"
    inner.mkdir(parents=True, exist_ok=True)
    (tmp_path / "secret").write_text("x")
    link = inner / "out"
    if not link.is_symlink():
        link.symlink_to(tmp_path)
    assert ag.is_safe_bash("cd /workspace/projects/cdtest && find . -type f | sort && cat README.md")
    assert ag.is_safe_bash("cd /workspace/projects/cdtest && cat ../other/README.md")
    for bad in ("cd /workspace/projects/cdtest && cat out/secret", "cd /workspace/projects/cdtest/out && ls",
                "cd /workspace/projects/cdtest && cat ../../../secret", "cd /workspace/projects/nowhere && ls",
                "cd /workspace/projects/cdtest && cd / && ls", "cd /workspace/projects/cdtest && rm -r ."):
        assert not ag.is_safe_bash(bad), bad
