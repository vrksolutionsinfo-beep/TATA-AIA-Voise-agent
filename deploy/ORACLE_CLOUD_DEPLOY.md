# Oracle Cloud Always Free (Ampere A1) Deployment Guide

This guide deploys **Durga** (female Telugu AI recruitment voice agent) on **Oracle Cloud Infrastructure (OCI) Always Free Ampere A1 Flex** with **2 OCPUs and 12 GB RAM**, running 100% offline local CPU inference.

> **Important**: ARM64 runtime compatibility and production OCI deployment must be verified on your target Ampere A1 instance after provisioning, as local Windows x86-64 development does not execute `linux/arm64` binaries.

---

## 1. Provision the Always Free Ampere A1 Instance

1. Sign in to Oracle Cloud Console -> **Compute** -> **Instances** -> **Create Instance**.
2. **Image**: Canonical **Ubuntu 24.04 Minimal aarch64** (or **Ubuntu 22.04 aarch64**).
3. **Shape**: **Ampere** (`VM.Standard.A1.Flex`):
   - **OCPUs**: `2`
   - **Memory**: `12 GB`
   - Both fit comfortably within OCI Always Free limits (up to 4 OCPUs / 24 GB RAM).
4. **Boot Volume**: Default 47 GB (or 50–100 GB within the 200 GB Always Free block storage quota).
5. **Networking**: Assign a Public IPv4 address and upload your SSH public key.

---

## 2. Configure OCI VCN Security List & Ubuntu Firewall

In OCI Console -> **Networking** -> **Virtual Cloud Networks** -> your VCN -> **Security Lists**:
- Add **Ingress Rules** for:
  - `TCP 22` (SSH — restrict to your admin IP)
  - `TCP 80` and `TCP 443` (HTTPS reverse proxy for browser microphone/WebSocket access; browsers require HTTPS for `getUserMedia` on non-localhost origins)

On the Ubuntu instance via SSH:
```bash
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
sudo netfilter-persistent save
```

---

## 3. Install Durga and Offline Speech Models

Upload or clone the project onto the server, then run the Ubuntu installer:
```bash
cd ~/tata-aia-telugu-voice-agent
chmod +x deploy/install_ubuntu.sh
./deploy/install_ubuntu.sh
```

The installer:
1. Installs Python 3, `venv`, `libgomp1`, and `sqlite3`.
2. Creates a dedicated `durga` system user and `/var/lib/durga` (`0700` permissions).
3. Installs `requirements-server.txt` (zero external AI APIs).
4. Downloads the local **Indic Tiny Female TTS** and **Vosk Telugu STT (`vosk-model-small-te-0.42`)** models.
5. Generates a strong random `DURGA_ACCESS_TOKEN` in `/opt/durga/.env`.
6. Installs and starts `durga-voice.service` via `systemd` bound to `127.0.0.1:8000`.

Check the generated access token (keep it private):
```bash
sudo grep DURGA_ACCESS_TOKEN /opt/durga/.env
```

---

## 4. Enable HTTPS Reverse Proxy (Caddy or Nginx)

Browsers block microphone capture (`navigator.mediaDevices.getUserMedia`) on plain HTTP except `localhost`.

### Option A: Caddy (Recommended — Automatic Let's Encrypt TLS)
```bash
sudo apt-get install -y caddy
sudo cp /opt/durga/deploy/Caddyfile /etc/caddy/Caddyfile
# Edit /etc/caddy/Caddyfile to replace durga.example.com with your domain
sudo systemctl reload caddy
```
Update `/opt/durga/.env`:
```env
DURGA_SECURE_COOKIES=1
DURGA_ALLOWED_ORIGINS=https://durga.example.com
```
Restart Durga:
```bash
sudo systemctl restart durga-voice.service
```

### Option B: Nginx + Certbot
Use `deploy/nginx-durga.conf` in `/etc/nginx/sites-available/durga`, obtain a certificate via `certbot --nginx -d durga.example.com`, and reload Nginx.

---

## 5. Persistent SQLite Storage & Backups

Candidate records and suppression digests are stored in `/var/lib/durga/leads.sqlite` (`0600` permissions, owned by `durga:durga`).

### Safe Online Backup (SQLite `.backup`)
Never copy a live SQLite file with plain `cp` during writes. Use `sqlite3 .backup`:
```bash
sudo -u durga sqlite3 /var/lib/durga/leads.sqlite ".backup '/var/lib/durga/leads-backup-$(date +%F).sqlite'"
chmod 600 /var/lib/durga/leads-backup-*.sqlite
```

### Automated Daily Encrypted Backup (Cron + GPG)
```bash
# Example root/durga cron job at 02:30 UTC daily:
30 2 * * * sqlite3 /var/lib/durga/leads.sqlite ".backup '/tmp/leads.bak'" && gpg --batch --yes --symmetric --cipher-algo AES256 --passphrase-file /etc/durga-backup.key -o /var/backups/durga/leads-$(date +\%F).sqlite.gpg /tmp/leads.bak && rm -f /tmp/leads.bak
```

### Export or Delete Candidate Records
```bash
sudo -u durga /opt/durga/.venv/bin/python -m app.main --export /tmp/leads.csv
sudo -u durga /opt/durga/.venv/bin/python -m app.main --delete <CANDIDATE_ID>
```

---

## 6. Verification on the Server

Run the server verification tests and benchmark on the OCI instance:
```bash
cd /opt/durga
sudo -u durga .venv/bin/python -m pytest -q
sudo -u durga .venv/bin/python -m scripts.benchmark_server
curl -fsS http://127.0.0.1:8000/health
```
Open `https://durga.example.com` from your phone or laptop, enter your `DURGA_ACCESS_TOKEN`, allow microphone access, and click **Start Conversation**.
