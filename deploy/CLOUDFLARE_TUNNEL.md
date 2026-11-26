# Local Hosting with Cloudflare Tunnel (No Port Forwarding)

Use **Cloudflare Tunnel (`cloudflared`)** to securely expose your locally running Durga voice server over HTTPS (`wss://`) to your mobile phone or remote test browser without opening router ports or paying for cloud hosting.

---

## 1. Prerequisites

- Durga installed locally (Windows or Linux) with `requirements-server.txt` and local speech models (`models/indic` and `models/vosk-model-small-te-0.42`).
- `.env` configured with a strong `DURGA_ACCESS_TOKEN` and `DURGA_HOST=127.0.0.1`, `DURGA_PORT=8000`.

---

## 2. Start the Local Durga Server

### Windows (PowerShell)
```powershell
Copy-Item .env.example .env
# Edit .env and set a strong DURGA_ACCESS_TOKEN and DURGA_SECURE_COOKIES=1
.\.venv\Scripts\python.exe server.py
```

### Linux
```bash
cp .env.example .env
# Edit .env and set DURGA_ACCESS_TOKEN and DURGA_SECURE_COOKIES=1
.venv/bin/python server.py
```

Verify locally:
```bash
curl http://127.0.0.1:8000/health
```

---

## 3. Install & Run Cloudflare Tunnel

### Option A: Quick Ephemeral Tunnel (Zero Account Required for Testing)

1. Install `cloudflared`:
   - **Windows**: `winget install --id Cloudflare.cloudflared`
   - **Ubuntu/Debian**:
     ```bash
     curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg | sudo tee /usr/share/keyrings/cloudflare-main.gpg >/dev/null
     echo "deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main" | sudo tee /etc/apt/sources.list.d/cloudflared.list
     sudo apt-get update && sudo apt-get install -y cloudflared
     ```
2. Start the tunnel:
   ```bash
   cloudflared tunnel --url http://127.0.0.1:8000
   ```
3. `cloudflared` prints a temporary `https://....trycloudflare.com` URL.
4. Open that URL on your mobile phone or computer, enter your `DURGA_ACCESS_TOKEN`, and test the voice agent over HTTPS/WSS.

### Option B: Named Persistent Tunnel (Custom Domain)

1. Authenticate and create a named tunnel:
   ```bash
   cloudflared tunnel login
   cloudflared tunnel create durga-voice
   cloudflared tunnel route dns durga-voice durga.yourdomain.com
   ```
2. Create `~/.cloudflared/config.yml`:
   ```yaml
   tunnel: <TUNNEL_UUID>
   credentials-file: /home/<user>/.cloudflared/<TUNNEL_UUID>.json

   ingress:
     - hostname: durga.yourdomain.com
       service: http://127.0.0.1:8000
     - service: http_status:404
   ```
3. Set `DURGA_ALLOWED_ORIGINS=https://durga.yourdomain.com` and `DURGA_SECURE_COOKIES=1` in `.env`, restart `server.py`, and run:
   ```bash
   cloudflared tunnel run durga-voice
   ```

---

## Security Notes

- Always keep `DURGA_HOST=127.0.0.1` so the local server is only reachable via the encrypted Cloudflare Tunnel.
- Keep `DURGA_ACCESS_TOKEN` secret; never share it publicly.
- Disable the tunnel (`Ctrl+C`) when testing is finished.
