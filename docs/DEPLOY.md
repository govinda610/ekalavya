# Running Ekalavya on a server

For your own computer, use the [quick start in the README](../README.md#quick-start). This page is for a small shared server: you and a few people you know, behind HTTPS and a login. **You pay for the model calls of everyone you let in.**

### 0. What you need
- A Linux server (these steps are for Ubuntu) with at least 1 GB of memory for one or two people; plan for 2 GB or more beyond that.
- A domain whose DNS A record points at the server. Open ports 80 and 443 only; keep 4646 closed.

### 1. Install
```bash
sudo apt install -y git nginx certbot python3-certbot-nginx bubblewrap
sudo adduser --system --group --home /opt/eklavya --shell /bin/bash eklavya
sudo mkdir -p /var/lib/eklavya && sudo chown eklavya:eklavya /var/lib/eklavya && sudo chmod 700 /var/lib/eklavya
sudo -u eklavya -H bash -c 'curl -LsSf https://astral.sh/uv/install.sh | sh'
sudo -u eklavya -H git clone https://github.com/govinda610/ekalavya.git /opt/eklavya/app
sudo -u eklavya -H bash -c 'cd /opt/eklavya/app && ~/.local/bin/uv sync --frozen --all-extras'
```

On Ubuntu 24.04 and later, bubblewrap also needs `kernel.apparmor_restrict_unprivileged_userns=0`; put that line in `/etc/sysctl.d/60-eklavya.conf` and run `sudo sysctl --system`. Code is refused until the sandbox works.

### 2. Settings
Create `/etc/eklavya.env`, then `sudo chmod 600 /etc/eklavya.env`. Never put it in git.
```ini
EKLAVYA_SECRET_KEY=<output of: openssl rand -hex 32>
EKLAVYA_GLM_API_KEY=<at least one provider key>
EKLAVYA_ADMIN_EMAIL=you@example.com
EKLAVYA_PUBLIC_URL=https://learn.example.com
EKLAVYA_SIGNUP_APPROVAL=1
EKLAVYA_DAILY_TURNS=200
```
**Keep `EKLAVYA_SIGNUP_APPROVAL=1`.** Without it, anyone who finds the page can sign up and use your key. The other settings are in [`.env.example`](../.env.example).

### 3. Start it
```bash
sudo cp /opt/eklavya/app/deploy/eklavya.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now eklavya
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:4646/login    # expect 200
```
It is one process on purpose, because the rate limits are kept in memory.

### 4. HTTPS
```bash
sudo cp /opt/eklavya/app/deploy/nginx-eklavya.conf /etc/nginx/sites-available/eklavya   # change server_name to your domain
sudo ln -s /etc/nginx/sites-available/eklavya /etc/nginx/sites-enabled/eklavya
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d learn.example.com
```
There is a `deploy/Caddyfile` if you prefer Caddy.

### 5. Accounts
Create yours with the admin email, then approve others on the Admin page or with `eklavya approve <email>`:
```bash
sudo bash -c 'set -a; . /etc/eklavya.env; export EKLAVYA_DATA_ROOT=/var/lib/eklavya; cd /opt/eklavya/app; exec sudo -E -H -u eklavya .venv/bin/eklavya adduser --email you@example.com'
```

### 6. Update and back up
```bash
sudo -u eklavya -H bash -c 'cd /opt/eklavya/app && git pull --ff-only && ~/.local/bin/uv sync --frozen --all-extras'
sudo systemctl restart eklavya
```
Everything people have done is in `/var/lib/eklavya`. Copy that folder somewhere else regularly, with the service stopped or with `sqlite3 <file> ".backup <copy>"`.

### What keeps people apart
- Online tests in Java, C++ and JavaScript need `openjdk-17-jdk-headless`, `g++` and Node.js on the server; without them the page offers fewer languages.
- Practice code and shell commands run in the bubblewrap sandbox with only that person's workspace, and no network.
- Each account has its own database and workspace, a rate limit and a daily limit.
- Lab downloads (packages and repositories) are off, because they use your disk. `EKLAVYA_LAB_DOWNLOADS=1` allows them.

This is built for people you trust, not for open public sign-up.
