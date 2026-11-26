#!/usr/bin/env bash
set -euo pipefail

# Ubuntu 22.04 / 24.04 (ARM64 Ampere A1 & x86-64) installer for Durga Voice Agent
APP_DIR="${APP_DIR:-/opt/durga}"
DATA_DIR="${DATA_DIR:-/var/lib/durga}"
SERVICE_USER="${SERVICE_USER:-durga}"

echo "[1/7] Checking architecture: $(uname -m)"
sudo apt-get update
sudo apt-get install -y --no-install-recommends \
  python3 python3-venv python3-pip libgomp1 sqlite3 curl ca-certificates

if ! id -u "$SERVICE_USER" >/dev/null 2>&1; then
  sudo useradd --system --create-home --shell /usr/sbin/nologin "$SERVICE_USER"
fi

sudo mkdir -p "$APP_DIR" "$DATA_DIR"
sudo chown -R "$USER":"$USER" "$APP_DIR"
cp -r app config deploy knowledge_base prompts scripts tests web server.py requirements-server.txt .env.example "$APP_DIR"/
mkdir -p "$APP_DIR/artifacts/voice_samples" "$APP_DIR/cached_audio"
if [ -d artifacts/voice_samples ]; then
  cp -r artifacts/voice_samples/* "$APP_DIR/artifacts/voice_samples/" || true
fi

cd "$APP_DIR"
echo "[2/7] Creating virtual environment..."
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/pip install -r requirements-server.txt

echo "[3/7] Downloading offline Indic Female TTS and Vosk Telugu STT models..."
.venv/bin/python -m scripts.download_models indic
.venv/bin/python -m scripts.download_models vosk

echo "[4/7] Verifying offline model loading..."
.venv/bin/python -c "from app.speech import FemaleVoice, TeluguRecognizer; FemaleVoice(); TeluguRecognizer(); print('Models OK')"

echo "[5/7] Configuring environment and private SQLite storage..."
if [ ! -f "$APP_DIR/.env" ]; then
  cp "$APP_DIR/.env.example" "$APP_DIR/.env"
  TOKEN="$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))')"
  sed -i "s|replace-with-strong-random-token-at-least-32-chars|$TOKEN|" "$APP_DIR/.env"
  sed -i "s|DURGA_DATA_DIR=./data|DURGA_DATA_DIR=$DATA_DIR|" "$APP_DIR/.env"
  echo "Generated DURGA_ACCESS_TOKEN in $APP_DIR/.env (keep this secret!)."
fi

sudo chown -R "$SERVICE_USER":"$SERVICE_USER" "$APP_DIR" "$DATA_DIR"
sudo chmod 700 "$DATA_DIR"
sudo chmod 600 "$APP_DIR/.env"

echo "[6/7] Installing systemd service..."
sudo cp deploy/durga-voice.service /etc/systemd/system/durga-voice.service
sudo systemctl daemon-reload
sudo systemctl enable --now durga-voice.service

echo "[7/7] Checking local health endpoint..."
sleep 3
curl -fsS http://127.0.0.1:8000/health && echo ""
echo "Installation complete."
