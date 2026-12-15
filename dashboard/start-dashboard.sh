#!/usr/bin/env bash
# PS3 Timer — Dashboard Server (Linux/Mac).
# Jalankan:  ./start-dashboard.sh
# Terus buka di browser (PC atau HP, satu WiFi):  http://<IP-PC>:8080
set -u
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 tidak ditemukan. Install Python 3 dulu."
  exit 1
fi
echo "Menjalankan PS3 Timer Dashboard Server..."
exec python3 server.py "$@"
