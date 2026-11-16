#!/usr/bin/env bash
# ELMHR ICS-214 Activity Log  --  Copyright 2026 Don Chase, WQ6K
# Free for non-commercial use under the PolyForm Noncommercial License 1.0.0 (see LICENSE.md).
#
# Raspberry Pi 4 / 5 (Raspberry Pi OS 64-bit): installs Docker, then starts the kit.
# The kit comes back by itself after every power-up.      Run once:   ./pi-setup.sh
set -e
cd "$(dirname "$0")"
[ "$(uname -m)" = "aarch64" ] || echo "Note: this is not 64-bit Raspberry Pi OS ($(uname -m)). Use the 64-bit version if setup fails."
if ! command -v docker >/dev/null; then
  echo "--- installing Docker (asks for your password)"
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker "$USER"
fi
sudo systemctl enable --now docker
chmod +x start.sh stop.sh
./start.sh setup
echo "Tip: pick option 2 during setup so phones and laptops on the go-kit network can open the dashboard."
