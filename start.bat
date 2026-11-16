@echo off
rem ELMHR ICS-214 Activity Log  --  Copyright 2026 Don Chase, WQ6K
rem Free for non-commercial use under the PolyForm Noncommercial License 1.0.0 (see LICENSE.md).
rem Windows: double-click to start (asks your callsign the first time).
rem          To change callsign or password later: delete settings.env and double-click again.
cd /d "%~dp0"
docker info >nul 2>&1
if errorlevel 1 (
  echo Docker Desktop is not running or not installed. Start Docker Desktop, then try again. See README.md step 1.
  pause
  exit /b 1
)
if exist settings.env goto run
echo === ELMHR ICS-214 setup ===
set /p CALL=Your callsign: 
if "%CALL%"=="" (
  echo A callsign is needed.
  pause
  exit /b 1
)
set PW=elmhr
set /p PW=Choose a dashboard password [elmhr]: 
(
  echo # ELMHR ICS-214 settings. To change: delete this file and run start.bat again
  echo CALLSIGN=%CALL%
  echo GRAFANA_PASSWORD=%PW%
  echo LISTEN=127.0.0.1
  echo ICS214_URL=http://localhost:8214
  echo GRAFANA_PORT=3000
  echo # Pacific time. Other zones: MST7MDT,M3.2.0,M11.1.0  CST6CDT,M3.2.0,M11.1.0  EST5EDT,M3.2.0,M11.1.0
  echo TIMEZONE=PST8PDT,M3.2.0,M11.1.0
) > settings.env
docker compose --env-file settings.env rm -sf grafana >nul 2>&1
docker volume rm elmhr-ics214_grafana-data >nul 2>&1
:run
docker compose --env-file settings.env up -d
echo.
echo ELMHR ICS-214 is starting (the first start downloads about 1 GB and can take a few minutes).
echo Open http://localhost:3000   user: admin   password: the one you chose (default elmhr)
start "" http://localhost:3000
pause
