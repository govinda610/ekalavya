"""On a shared host a shell command, even one its own user approved, sees only that user's workspace."""
import pytest

from eklavya import config, sandbox, tools


@pytest.fixture
def two_users(tmp_path, monkeypatch):
    homes = [tmp_path / n for n in ("a", "b")]
    for h in homes:
        (h / "workspace").mkdir(parents=True)
    (homes[1] / "workspace" / "secret.txt").write_text("belongs-to-b")
    monkeypatch.setattr(config, "DEPLOYED", True)
    monkeypatch.setenv("SMTP_PASS", "mail-secret")
    config.set_current_home(homes[0])
    return homes


def test_without_a_jail_a_shared_host_refuses(two_users, monkeypatch):
    monkeypatch.setattr(sandbox, "_jail_ok", lambda: False)
    out = tools.run_bash("echo hello > made.txt", "write a file")
    assert "refused" in out and not (two_users[0] / "workspace" / "made.txt").exists()


@pytest.mark.skipif(not sandbox.jail_active(), reason="needs bubblewrap")
def test_one_user_cannot_read_another_or_the_apps_secrets(two_users):
    b = two_users[1] / "workspace" / "secret.txt"
    half = len(str(b)) // 2   # split, so that only the jail can stop it
    read = f"python3 -c \"print(open('{str(b)[:half]}'+'{str(b)[half:]}').read())\""
    assert "belongs-to-b" not in tools.run_bash(read, "read a file")
    assert "mail-secret" not in tools.run_bash("env; cat /proc/*/environ", "look around")
    assert tools.run_bash("echo hi > mine.txt; cat mine.txt", "write and read").strip() == "hi"
    assert (two_users[0] / "workspace" / "mine.txt").exists()
