# Security

**Please report a problem privately** through [GitHub's private report form](https://github.com/govinda610/ekalavya/security/advisories/new). Include what you did, what happened, and the commit you used. Only the latest `main` gets fixes.

## What protects you

- **Practice code runs in a sandbox** (bubblewrap on Linux, `sandbox-exec` on macOS): it can't read your files or use the network. Without a working sandbox it is refused. `uv run eklavya doctor` shows the state.
- **Shell commands from the tutor** ask you first, except read-only ones inside your own workspace. On your own computer an approved command runs as you, so read it before you approve.
- **On a shared server** (`EKLAVYA_DEPLOYED=1`) approved commands run in the sandbox too, and each account sees only its own workspace.
- **Model keys** stay in `.env`, and are removed from the environment of every command.

What you type goes to the model provider whose key you set.
