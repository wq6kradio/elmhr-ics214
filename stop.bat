@echo off
rem ELMHR ICS-214 Activity Log -- Copyright 2026 Don Chase, WQ6K
rem Stops the kit. Your log, roster and scripts are kept and come back with start.bat
cd /d "%~dp0"
docker compose --env-file settings.env down
pause
