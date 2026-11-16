#!/usr/bin/env bash
# ELMHR ICS-214 Activity Log  --  Copyright 2026 Don Chase, WQ6K
# Free for non-commercial use under the PolyForm Noncommercial License 1.0.0 (see LICENSE.md).
#
# Mac / Linux / Raspberry Pi:   ./start.sh          start (asks your callsign the first time)
#                               ./start.sh setup    change callsign, password or network setting
set -e
cd "$(dirname "$0")"
DOCKER=docker
docker info >/dev/null 2>&1 || DOCKER="sudo docker"
$DOCKER info >/dev/null 2>&1 || { echo "Docker is not running or not installed. See README.md (step 1)."; exit 1; }

if [ ! -f settings.env ] || [ "$1" = "setup" ]; then
  echo "=== ELMHR ICS-214 setup ==="
  read -rp "Your callsign: " CALL
  CALL=$(echo "$CALL" | tr '[:lower:]' '[:upper:]' | tr -cd 'A-Z0-9/')
  [ -n "$CALL" ] || { echo "A callsign is needed."; exit 1; }
  read -rp "Choose a dashboard password [elmhr]: " PW; PW=${PW:-elmhr}
  echo "Who will open the dashboard?"
  echo "  1) Only this computer (laptop / desktop)"
  echo "  2) Other phones, tablets or laptops on my network too (Raspberry Pi go-kit)"
  read -rp "Pick 1 or 2 [1]: " NET
  if [ "$NET" = "2" ]; then
    HOST="$(hostname).local"
    read -rp "Address other devices will use for this computer [$HOST]: " H; HOST=${H:-$HOST}
    LISTEN=0.0.0.0
  else
    HOST=localhost; LISTEN=127.0.0.1
  fi
  cat > settings.env <<EOF
# ELMHR ICS-214 settings (re-create with: ./start.sh setup)
CALLSIGN=$CALL
GRAFANA_PASSWORD=$PW
LISTEN=$LISTEN
ICS214_URL=http://$HOST:8214
DASH_HOST=$HOST
GRAFANA_PORT=3000
# Pacific time. Other zones: MST7MDT,M3.2.0,M11.1.0  CST6CDT,M3.2.0,M11.1.0  EST5EDT,M3.2.0,M11.1.0
TIMEZONE=PST8PDT,M3.2.0,M11.1.0
EOF
  # a new password only applies to a fresh Grafana, so reset Grafana's settings (your log is kept)
  $DOCKER compose --env-file settings.env rm -sf grafana >/dev/null 2>&1 || true
  $DOCKER volume rm elmhr-ics214_grafana-data >/dev/null 2>&1 || true
fi

set -a; . ./settings.env; set +a
$DOCKER compose --env-file settings.env up -d
echo
echo "ELMHR ICS-214 is starting (the first start downloads about 1 GB and can take a few minutes)."
echo "Open:  http://${DASH_HOST:-localhost}:${GRAFANA_PORT:-3000}    user: admin   password: $GRAFANA_PASSWORD"
