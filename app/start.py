#!/usr/bin/env python3
# ELMHR ICS-214 Activity Log  --  Copyright 2026 Don Chase, WQ6K
# Free for non-commercial use under the PolyForm Noncommercial License 1.0.0 (see LICENSE.md).
"""Container start-up: first-run roster, build the Grafana dashboard for this setup, then run the ICS-214 service."""
import os, runpy

HERE = os.path.dirname(os.path.abspath(__file__))

DATA = os.environ.get("ICS214_DATA", "/data")
os.makedirs(DATA, exist_ok=True)
roster = os.path.join(DATA, "net-roster.txt")
if not os.path.exists(roster):
    open(roster, "w").write("# ELMHR net roster: one station per line (CALL  optional name), up to 32.\n"
                            "# Easiest: use the Roster editor box on the dashboard.\n")
os.makedirs(os.path.dirname(os.environ.get("DASH_OUT", "/dashboards/ics214.json")), exist_ok=True)
runpy.run_path(os.path.join(HERE, "build-ics214-dash.py"), run_name="__main__")
runpy.run_path(os.path.join(HERE, "ics214-api.py"), run_name="__main__")
