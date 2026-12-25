# Eklavya — Live Deployment Runbook (as-built)

> The **authoritative, as-built** record of the running private deployment: what's where, how it
> runs, and how to update / maintain / fix it. For the generic from-scratch guide see `DEPLOY.md`.
> **No secrets live in this file** — every credential is only in `/etc/eklavya.env` on the server
> (and mirrored in `~/eklavya-deploy.env` on Govind's Mac, both `chmod 600`, both git-ignored/outside git).

Deployed: 2026-08-16.

---

## 1. The facts (where everything is)

| Thing | Value |
|---|---|
| **URL** | https://eklavyatheaitutor.duckdns.org |
| **Cloud** | AWS Lightsail · Ubuntu 22.04 · 1 GB RAM / 2 vCPU / 40 GB · **ap-south-1 (Mumbai)** |
| **Public IP** | 43.205.76.228 (static, pinned in Lightsail) · DNS via DuckDNS |
| **SSH** | `ssh -i ~/.ssh/LightsailDefaultKey-ap-south-1.pem ubuntu@43.205.76.228` |
| **App code** | `/opt/eklavya/app` (git clone of `github.com/govinda610/ekalavya`, branch `main`) |
| **App data** | `/var/lib/eklavya` (`EKLAVYA_DATA_ROOT`) — per-user SQLite + artifacts, `chmod 700` |
| **Env file** | `/etc/eklavya.env` (`chmod 600`, root-owned) — all keys + config |
| **Runs as** | system user **`eklavya`** (low-privilege; home `/opt/eklavya`) |
| **App port** | `127.0.0.1:4646` (localhost only — never exposed) |
| **Service** | `systemd` unit `eklavya.service` |
| **Web/TLS** | nginx reverse proxy + certbot (Let's Encrypt); config `/etc/nginx/sites-available/eklavya` |
| **Provider** | primary **Qwen**, sticky failover → GLM → MiniMax → Kimi → Claude (all keys set; Claude bills per use, so it is last) |
| **Admin** | `govindmittal610@gmail.com` (only this account sees the Admin page) |
| **Signups** | approval-gated (new users land pending; admin approves) |
| **Email** | Gmail SMTP (signup → admin, approval → user, forgotten password → a one-hour link; that one also needs `EKLAVYA_PUBLIC_URL`); no-ops if unset |

Co-tenant services on the same box (do **not** disturb): `nginx`, `wedding_backend.service`,
`docker` (+ a librespeed container), the `govindkiginni.duckdns.org` site.

## 2. How it runs (request flow)

```
Browser ──DNS──▶ 43.205.76.228 ──443──▶ nginx (TLS termination, routes by domain)
                                          └─▶ proxy_pass 127.0.0.1:4646
                                                └─▶ uvicorn (systemd: eklavya.service, user=eklavya)
                                                      └─▶ FastAPI app → per-user SQLite in /var/lib/eklavya
                                                            └─▶ LLM providers (Qwen→Kimi→GLM→MiniMax)
```
- **nginx** does HTTPS + reverse-proxies only; the app is invisible to the internet (localhost bind + Lightsail firewall opens just 22/80/443).
- **systemd** keeps the app alive (`Restart=always`) and starts it on boot; it injects `/etc/eklavya.env`.
- **certbot** auto-renews the TLS cert (systemd timer).

## 3. Everyday operations (as `ubuntu`, via SSH; `sudo` is passwordless)

```bash
# status / health
sudo systemctl status eklavya
sudo journalctl -u eklavya -f            # live logs
curl -s -o /dev/null -w '%{http_code}\n' https://eklavyatheaitutor.duckdns.org/login   # expect 200

# restart / stop / start
sudo systemctl restart eklavya
sudo systemctl stop eklavya
sudo systemctl start eklavya
```

### Update to the latest code (after pushing to `main`)
```bash
sudo -u eklavya -H bash -lc 'cd /opt/eklavya/app && git pull && ~/.local/bin/uv sync --all-extras'
sudo systemctl restart eklavya
sudo journalctl -u eklavya -n 30         # confirm it came back
```
> Migrations are additive and run automatically on first use per user — no manual migrate step.

### Approve / manage users
- **Preferred:** log in as the admin (`govindmittal610@gmail.com`) → **Admin** in the nav → Approve/Reject.
- **From the shell (fallback):**
  ```bash
  # list pending
  sudo -u eklavya python3 -c "import sqlite3;print(sqlite3.connect('/var/lib/eklavya/users.db').execute(\"SELECT email,status FROM users WHERE status!='active'\").fetchall())"
  # approve
  sudo -u eklavya python3 -c "import sqlite3;c=sqlite3.connect('/var/lib/eklavya/users.db');c.execute(\"UPDATE users SET status='active' WHERE email='PERSON@example.com'\");c.commit()"
  ```
  (The Admin page also sends the approval email; the SQL path does not.)

### Change / add provider keys, SMTP, or any config
Secrets live only in `/etc/eklavya.env`; `~/eklavya-deploy.env` on the Mac is a copy, and copies go
stale: check it matches the server before pushing the whole file back (on 24 Dec 2026 its secret key and
provider order were old, and pushing it would have logged everyone out). To add one setting, append it on
the server and restart:
```bash
# on the Mac; new.env holds just the new KEY=value line
ssh -i ~/.ssh/LightsailDefaultKey-ap-south-1.pem ubuntu@43.205.76.228 \
  'sudo tee -a /etc/eklavya.env >/dev/null && sudo systemctl restart eklavya' < new.env
```
Or edit in place: `sudo nano /etc/eklavya.env` then `sudo systemctl restart eklavya`.
(Keep `EKLAVYA_SECRET_KEY` stable — changing it logs everyone out.)

### Reminder emails
Learners who turn on "Reminder emails" (in Settings, or when asked right after onboarding) get one
short email that bundles what is due: spaced reviews, the next items on their Path, a weekly digest,
and a one-time note if they have gone quiet for 4 days. They pick the frequency (daily, weekdays, every 2 or 3 days, weekly) and the hour, in
their own timezone; never twice a day, never if they practised in the last 12 hours. It reuses
the SMTP settings above plus `EKLAVYA_PUBLIC_URL` (for the links). An hourly timer runs it (after
changing the timer file, re-copy it and `daemon-reload`):
```bash
sudo cp /opt/eklavya/app/deploy/eklavya-reminders.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now eklavya-reminders.timer
systemctl list-timers eklavya-reminders.timer          # next run (every hour at :05 UTC)
sudo bash -c 'set -a; . /etc/eklavya.env; cd /opt/eklavya/app; EKLAVYA_DEPLOYED=1 \
  EKLAVYA_DATA_ROOT=/var/lib/eklavya sudo -E -H -u eklavya /opt/eklavya/.local/bin/uv run eklavya reminders --dry-run'
```
The dry run lists each account (email masked) and what would happen; nothing is sent.

### Daily refresh of the feed
`eklavya-collect.timer` runs `eklavya collect` at 01:30 UTC. It reads each learner's sources through the `ws`
command (`/usr/local/bin/ws`, copied from web-search-mcp) with their own profile token (`ws.env` in their data
folder, set with `eklavya --user EMAIL ws-profile`). Learners without a profile are skipped. Give a profile of
its own to this server, never the search server's owner token: that one opens the owner's logged-in browser.
Run it now: `sudo systemctl start eklavya-collect`, then `journalctl -u eklavya-collect`.

### Practise from another app, on the same record
`deploy/eklavya-mcp` (installed in `/usr/local/bin`) runs Ekalavya's tools for one learner over SSH, so pi or
Claude Code on your own computer reads and writes the live record. Nothing is copied, so nothing can drift.
```bash
ssh -T -i ~/.ssh/LightsailDefaultKey-ap-south-1.pem ubuntu@43.205.76.228 eklavya-mcp EMAIL   # a stdio MCP server
```
The full app on a local port, still on the live record (a local `eklavya serve` has its own data and never syncs):
```bash
ssh -N -L 127.0.0.1:4799:127.0.0.1:4646 -i ~/.ssh/LightsailDefaultKey-ap-south-1.pem ubuntu@43.205.76.228   # http://localhost:4799
```

Some sites (Reddit, at times X) refuse servers. `deploy/eklavya-fetch-here`, run on your own computer, reads what the
last refresh could not, with your own `ws`, and sends only the text to the live record. No login leaves your computer.
```bash
deploy/eklavya-fetch-here EMAIL ssh -T -i ~/.ssh/LightsailDefaultKey-ap-south-1.pem ubuntu@43.205.76.228
```

### TLS
Auto-renews. Check: `sudo certbot certificates`. Force test: `sudo certbot renew --dry-run`.

## 4. Data safety & backups
- **Data** is at `/var/lib/eklavya` (owned by `eklavya`). The app also keeps per-user snapshots under
  each user's `backups/`.
- **Lightsail automatic snapshots** are ON (whole-box rollback point — the primary safety net).
- **Manual backup / download to the Mac:**
  ```bash
  ssh -i ~/.ssh/LightsailDefaultKey-ap-south-1.pem ubuntu@43.205.76.228 \
    'sudo tar -C /var/lib -czf /tmp/eklavya-data.tgz eklavya && sudo chown ubuntu /tmp/eklavya-data.tgz'
  scp -i ~/.ssh/LightsailDefaultKey-ap-south-1.pem ubuntu@43.205.76.228:/tmp/eklavya-data.tgz ~/eklavya-backups/
  ```
- **Restore:** stop the service, replace `/var/lib/eklavya` from a tarball/snapshot, `chown -R eklavya:eklavya`, restart.
- Govind's **original laptop data** (`~/.eklavya-data`) is the ultimate source of truth — the deploy is a verified copy; it was never modified.

## 5. Troubleshooting
| Symptom | Cause / fix |
|---|---|
| `502 Bad Gateway` | app is down/restarting → `sudo systemctl status eklavya` + `journalctl -u eklavya -n 50` |
| `ModuleNotFoundError: textual` | deps out of date → `uv sync --all-extras` then restart (the web path imports the TUI helper) |
| Chat errors / "provider not configured" | a provider key wrong/expired in `/etc/eklavya.env` → fix + restart; check order `EKLAVYA_PROVIDER_ORDER` |
| Emails not arriving | Gmail App Password wrong/revoked, or `SMTP_*` unset → fix in `/etc/eklavya.env`; app still works without email |
| Out-of-memory / slow | 1 GB box is tight (uses ~1.2 GB swap). If it thrashes: `sudo docker stop librespeed` frees ~100 MB (reversible: `docker start librespeed`) |
| Cert expired | `sudo certbot renew` then `sudo systemctl reload nginx` |
| Site 404/wrong content | check `sudo nginx -T | grep -A3 eklavyatheaitutor` and that `eklavya.service` is active |

## 6. Security posture
- App runs as a **low-priv user**, bound to **localhost**, behind nginx TLS; Lightsail firewall opens only 22/80/443.
- All secrets are in `/etc/eklavya.env` (600) — **never in git** (`.env` is git-ignored; verified no keys in history).
- Signups are **approval-gated**; only the admin email sees the Admin page.
- ⚠️ **Residual (task #49):** `run_bash` is *confined, not jailed*. Fine for the current **private, trusted** users (you + wife). **Before any public/untrusted signups**, do the bubblewrap/nsjail sandbox first.

## 7. Rollback
- Fastest: **restore the Lightsail snapshot** (whole box → exactly the pre-change state).
- Code only: `cd /opt/eklavya/app && git checkout <good-sha> && uv sync --all-extras && sudo systemctl restart eklavya`.
- Data: restore `/var/lib/eklavya` from a tarball/snapshot (see §4). Laptop `~/.eklavya-data` is untouched.
