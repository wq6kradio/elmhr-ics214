#!/usr/bin/env bash
# ELMHR ICS-214 Activity Log -- Copyright 2026 Don Chase, WQ6K
# Stops the kit. Your log, roster and scripts are kept and come back with ./start.sh
cd "$(dirname "$0")"
DOCKER=docker
docker info >/dev/null 2>&1 || DOCKER="sudo docker"
$DOCKER compose --env-file settings.env down
