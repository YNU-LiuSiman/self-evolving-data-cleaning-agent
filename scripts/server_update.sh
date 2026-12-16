#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
echo "[CleanVault] Pulling latest changes from origin/main..."
git pull --ff-only origin main

echo "[CleanVault] Syncing Python dependencies..."
.venv/bin/pip install --quiet -r requirements.txt -r web/backend/requirements-web.txt

echo "[CleanVault] Restarting cleanvault systemd service..."
sudo systemctl restart cleanvault
sleep 2
sudo systemctl status cleanvault --no-pager -n 12
echo "[CleanVault] Local health check:"
curl -sSf http://127.0.0.1:8000/api/overview | head -c 260
echo ""
