# ELMHR ICS-214 Activity Log

**Copyright 2026 Don Chase, WQ6K** · free for non-commercial use (see [LICENSE.md](LICENSE.md))

A net-control and incident logbook for ARES / RACES operators, built on Grafana. It is the ICS-214 tool from the ELMHR field station.

- **Log activity** with one line per entry. The time is stamped automatically.
- **Start and end shifts** (nets or incidents). Today's date is added to the name for you.
- **Teams**: save as many rosters as you need (net roster, parade crew, shelter team) and pick one when you start a shift.
  Each team's check-in buttons can be sorted by suffix (ROJ, K...), as entered, or by call sign A-Z (Teams and rosters > Button order).
  Up to 60 buttons show; any other call can be typed in the Visitor box.
- **Net check-in buttons**: tap a station on the team to check it in or out, or type in a visitor.
- **Roles and locations**: give a station a post like "Shelter 2" or "Tower & Main" and it shows on its button.
- **Paste a list**: add a whole roster at once, one station per line, e.g. `KK7ROJ Bob | Shelter 2`.
- **Live counts** of stations on net now, checked out, and total.
- **Net scripts** for the preamble and closing, with `{NET}`, `{COUNT}`, `{DATE}`, `{TIME}` and `{OP}` filled in for reading on air.
- **ICS-214 export**: download a CSV for the shift, or put it in Pat's Winlink Outbox (needs Pat, see Notes).
- **Delete shift** to clear out practice nets.

It runs on Windows, Mac, Linux and Raspberry Pi. Everything stays on your own computer, and no internet is needed once it is installed.

---

## 1. Install Docker (one time)

| Computer | What to install |
|---|---|
| Windows 10/11 or Mac | **Docker Desktop** from <https://www.docker.com/products/docker-desktop/>. Start it once and leave it running. |
| Linux Mint / Ubuntu | In a terminal: `curl -fsSL https://get.docker.com \| sudo sh` |
| Raspberry Pi 4/5 | Nothing to do now. `pi-setup.sh` installs it (see step 2). |

## 2. Start the kit

Unzip the kit (or download it from GitHub with **Code → Download ZIP**), then:

| Computer | Do this |
|---|---|
| Windows | Double-click **start.bat** |
| Mac / Linux | Open a terminal in the folder and run `./start.sh` |
| Raspberry Pi | Open a terminal in the folder and run `./pi-setup.sh` |

The first time, it asks for **your callsign** and a **dashboard password**. The first start downloads about 1 GB, so give it a few minutes.

## 3. Open the dashboard

Go to **<http://localhost:3000>** and log in as **admin** with the password you chose (default `elmhr`). The ICS-214 dashboard opens straight away.

On a Raspberry Pi go-kit, pick option **2** during setup. Phones and laptops on the same network can then open `http://<pi-name>.local:3000`.

## Everyday use

- **Stop:** run `stop.bat` or `./stop.sh`. Your log, teams and scripts are kept.
- **Start again:** run `start.bat` or `./start.sh`. On a Pi, the kit starts by itself at every power-up.
- **Change callsign or password:** run `./start.sh setup`. On Windows, delete `settings.env` and run `start.bat` again.
- **Time zone:** Pacific time is the default. To change it, edit `TIMEZONE` in `settings.env`, then start again.
- **Remove everything, including the log:** run `docker compose --env-file settings.env down -v`.

## Making a ready-to-run Raspberry Pi card for other members

1. Use Raspberry Pi Imager to write **Raspberry Pi OS (64-bit)** to a card. Boot the Pi, copy this folder to it, and run `./pi-setup.sh`.
2. Check that the dashboard works. Then shut the Pi down and copy the card, using **SD Card Copier** on the Pi desktop, or Win32 Disk Imager / balenaEtcher on a PC.
3. Each member runs `./start.sh setup` once to put in **their own callsign**.

## Notes

- **Frequency stamping:** on the ELMHR field station, each entry also records the radio's frequency and mode. In this kit that column shows "-".
- **Winlink send** only works where the Pat Winlink client is installed next to the ICS-214 service, as on the ELMHR station. Elsewhere, use **Download ICS-214 CSV** and attach the file in Winlink Express or Pat.
- **Ports used:** 3000 (dashboard) and 8214 (ICS-214 service). If another program already uses port 3000, change `GRAFANA_PORT` in `settings.env`.

## Credits and license

The ELMHR ICS-214 Activity Log was designed by **Don Chase, WQ6K**.
It is built on Grafana, InfluxDB and the Business Forms panel by Volkov Labs. Those are separate projects with their own licenses.

It is free for hams, ARES/RACES groups, clubs and served agencies to use, copy, share and change, as long as it is **not sold** and the notice
"Copyright 2026 Don Chase, WQ6K" stays on every copy. The full terms are in the [PolyForm Noncommercial License 1.0.0](LICENSE.md).

73 de WQ6K
