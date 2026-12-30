#!/usr/bin/env python3
# ELMHR ICS-214 Activity Log  --  Copyright 2026 Don Chase, WQ6K
# Free for non-commercial use under the PolyForm Noncommercial License 1.0.0 (see LICENSE.md).
# Keep this notice in all copies.
"""ics214-api.py  --  the small local service behind the Grafana "ELMHR ICS-214 Activity Log" dashboard.

Grafana's Business Forms panels post here. Every entry gets the time plus the frequency, mode and radio
that the recorder (rig-poll.py) saw in the last 2 minutes, and is stored in InfluxDB
(measurement `ics214`, tag `shift`). It never talks to the radios, so MEMO mode is never disturbed.

  GET  /shift                        current shift  {"active", "name", "start", "mode"}
  POST /shift   {"action":"start","name":"Centralia ARES net","mode":"inout|in"}  or  {"action":"end"}
  POST /log     {"call":"KK7ROJ","note":"relocating to Fire Stn 2"}      (note up to 100 characters)
  GET  /roster                       net roster (net-roster.txt + visitors) with in/out status
  POST /roster  {"action":"add|remove","call":"KK7ROJ","name":"Bob"}
  POST /checkin {"call":"KK7ROJ"}    "checked in" (or "checked out" when the shift uses in + out)
  GET  /scripts?name=&fill=1&shift=  net script text; fill=1 replaces {NET} {COUNT} ... for reading on air
  POST /script  {"name":"2-closing","view":"edit","text_uri":"..."}
  POST /deleteshift {"shift":NAME,"confirm":"DELETE"}
  GET  /csv?shift=NAME               ICS-214 CSV download   (GET /text?shift= plain text, GET /shifts all shift names)
  GET  /prefs ; POST /winlink {"to":"W7EOC","shift":NAME}   ICS-214 into Pat's Outbox (text + CSV attached)

Listens on 127.0.0.1:8214 (ICS214_BIND changes that).   Operator callsign: CALLSIGN or OP_CALL (default WQ6K)
InfluxDB settings come from influx.env in the data folder, or from INFLUX_URL / INFLUX_ORG / INFLUX_BUCKET / INFLUX_TOKEN.
"""
import csv, io, json, os, re, shutil, subprocess, tempfile, time, urllib.parse, urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ---------------------------------------------------------------- settings and files
OP = (os.environ.get("CALLSIGN") or os.environ.get("OP_CALL") or "WQ6K").strip().upper()
PORT = int(os.environ.get("ICS214_PORT", "8214"))
BIND = os.environ.get("ICS214_BIND", "127.0.0.1")
HOME = os.environ.get("ICS214_DATA") or os.path.expanduser("~/elmhr/cwlp")
STATE = os.path.join(HOME, "ics214-shift.json")     # the running shift
ROSTER = os.path.join(HOME, "net-roster.txt")       # one station per line: CALL  optional name
PREFS = os.path.join(HOME, "ics214-prefs.json")     # last Winlink To address
SCRIPTS = os.path.join(HOME, "net-scripts")         # every .txt here becomes a script button
NOTE_MAX = 100
IN, OUT = "checked in", "checked out"

ENVF = os.path.join(HOME, "influx.env")
cfg = dict(l.strip().split("=", 1) for l in open(ENVF) if "=" in l and not l.startswith("#")) if os.path.isfile(ENVF) else {}
cfg.update({k: v for k, v in os.environ.items() if k.startswith("INFLUX_") and v})
INFLUX = cfg.get("INFLUX_URL", "http://localhost:8086").rstrip("/")
ORG, BUCKET = cfg.get("INFLUX_ORG", "elmhr"), cfg.get("INFLUX_BUCKET", "cwlp")
AUTH = {"Authorization": "Token " + cfg["INFLUX_TOKEN"]}


class Oops(Exception):
    """A friendly error that is shown in Grafana as a red pop-up."""
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.code = code


# ---------------------------------------------------------------- InfluxDB
def influx(path, body, ctype="text/plain"):
    req = urllib.request.Request(INFLUX + path, data=body.encode(), headers=dict(AUTH, **{"Content-Type": ctype}))
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.read().decode()


def flux(q):
    """Run a Flux query and return the rows as a list of dicts."""
    hdr, res = None, []
    for r in csv.reader(io.StringIO(influx("/api/v2/query?org=%s" % ORG, q, "application/vnd.flux"))):
        if not r or not any(r):
            hdr = None
        elif hdr is None:
            hdr = r
        else:
            res.append(dict(zip(hdr, r)))
    return res


def field_str(s):
    return '"%s"' % str(s).replace("\\", "/").replace('"', "'").replace("\n", " ")


def tag_str(s):
    return re.sub(r"[ ,=\\]", r"\\\g<0>", s)


def rig_now():
    """Frequency, mode and radio the recorder saw in the last 2 minutes."""
    r = flux('from(bucket: "%s") |> range(start: -2m) |> filter(fn: (r) => r._measurement == "rig" and r._field == "freq")'
             ' |> group(columns: ["radio"]) |> last() |> group() |> sort(columns: ["_time"], desc: true) |> limit(n: 1)' % BUCKET)
    return (float(r[0]["_value"]), r[0].get("mode", ""), r[0].get("radio", "")) if r else (None, "", "")


def write(sh, call, note):
    freq, mode, radio = rig_now()
    f = ["call=%s" % field_str(call or "-"), "note=%s" % field_str(note), "op=%s" % field_str(OP),
         "mode=%s" % field_str(mode or "-"), "radio=%s" % field_str(radio or "-")]
    if freq:
        f.append("freq=%d" % freq)
    influx("/api/v2/write?org=%s&bucket=%s&precision=ns" % (ORG, BUCKET), "ics214,shift=%s %s %d" % (tag_str(sh), ",".join(f), time.time_ns()))
    return {"ok": True, "freq": freq, "mode": mode, "radio": radio}


def entries(sh):
    """Every entry of one shift, oldest first."""
    return flux('from(bucket: "%s") |> range(start: -400d) |> filter(fn: (r) => r._measurement == "ics214" and r.shift == "%s")'
                ' |> pivot(rowKey: ["_time"], columnKey: ["_field"], valueColumn: "_value") |> group() |> sort(columns: ["_time"])'
                % (BUCKET, sh.replace("\\", "").replace('"', "")))


def delete_shift(sh):
    body = json.dumps({"start": "1970-01-01T00:00:00Z", "stop": "2100-01-01T00:00:00Z",
                       "predicate": '_measurement="ics214" AND shift="%s"' % sh.replace('"', "")})
    influx("/api/v2/delete?org=%s&bucket=%s" % (ORG, BUCKET), body, "application/json")
    if shift().get("name") == sh:
        os.remove(STATE)


# ---------------------------------------------------------------- small helpers
def load_json(path):
    try:
        return json.load(open(path))
    except (OSError, ValueError):
        return {}


def shift():
    return load_json(STATE)


def local(ts):
    return datetime.fromisoformat(re.sub(r"\.\d+", "", ts).replace("Z", "+00:00")).astimezone()


def one_line(s, n=None):
    s = re.sub(r"\s+", " ", str(s)).strip()
    return s[:n] if n else s


def clean_call(c):
    return re.sub(r"[^A-Z0-9/-]", "", str(c).upper())[:12]


def mhz(r):
    return "%.4f" % (float(r["freq"]) / 1e6) if r.get("freq") else ""


def file_safe(sh):
    return re.sub(r"[^\w-]+", "_", sh).strip("_")


def checkins(sh):
    """{call: ("in" | "out", "HH:MM")} from the last check-in / check-out of each station."""
    st = {}
    for r in (entries(sh) if sh else []):
        if r.get("note") in (IN, OUT):
            st[r.get("call", "")] = ("in" if r["note"] == IN else "out", local(r["_time"]).strftime("%H:%M"))
    return st


# ---------------------------------------------------------------- ICS-214 exports (CSV + Winlink)
def to_csv(sh):
    rows, out = entries(sh), io.StringIO()
    w = csv.writer(out)
    t = [local(r["_time"]) for r in rows]
    w.writerow(["ICS 214 ACTIVITY LOG"])
    w.writerow(["1. Incident Name", sh])
    w.writerow(["2. Operational Period From", t[0].strftime("%Y-%m-%d %H:%M") if t else "", "To", t[-1].strftime("%Y-%m-%d %H:%M") if t else ""])
    w.writerow(["3. Name", OP, "ICS Position", "Radio Operator"])
    w.writerow([])
    w.writerow(["Date", "Time", "Station", "Notable Activity", "Freq MHz", "Mode", "Radio"])
    for dt, r in zip(t, rows):
        w.writerow([dt.strftime("%Y-%m-%d"), dt.strftime("%H:%M"), r.get("call", ""), r.get("note", ""), mhz(r), r.get("mode", ""), r.get("radio", "")])
    return out.getvalue()


def report_lines(sh, rows):
    """The ICS-214 as plain text lines (Winlink message body, USB-stick copy)."""
    lines = ["ICS 214 ACTIVITY LOG", "1. Incident Name: " + sh]
    if rows:
        lines.append("2. Operational Period: %s to %s" % (local(rows[0]["_time"]).strftime("%Y-%m-%d %H:%M"),
                                                          local(rows[-1]["_time"]).strftime("%Y-%m-%d %H:%M")))
    lines += ["3. Name: %s   ICS Position: Radio Operator" % OP, "", "%-5s %-10s %-9s %s" % ("TIME", "STATION", "MHZ", "NOTABLE ACTIVITY")]
    for r in rows:
        lines.append("%-5s %-10s %-9s %s" % (local(r["_time"]).strftime("%H:%M"), r.get("call", ""), mhz(r) or "-", r.get("note", "")))
    return lines


def winlink(to, sh):
    """Compose the ICS-214 (plain text + CSV attached) into Pat's Outbox."""
    pat = shutil.which("pat")
    if not pat:
        raise Oops("Winlink send needs Pat on this computer. Use Download ICS-214 CSV and attach it in your Winlink program.")
    rows = entries(sh)
    lines = report_lines(sh, rows)
    lines += ["", "%d entries. Spreadsheet copy attached (CSV)." % len(rows), "-- %s via ELMHR" % OP]
    d = tempfile.mkdtemp()
    try:
        f = os.path.join(d, "ICS214_%s.csv" % file_safe(sh))
        open(f, "w").write(to_csv(sh))
        p = subprocess.run([pat, "compose", "-s", "ICS-214 " + sh, "-a", f] + to,
                           input="\r\n".join(lines) + "\r\n", capture_output=True, text=True, timeout=30)
    finally:
        shutil.rmtree(d, ignore_errors=True)
    if p.returncode != 0:
        raise RuntimeError("pat compose failed: " + (p.stderr or p.stdout).strip()[-200:])
    return len(rows)


# ---------------------------------------------------------------- net roster
DEFAULT_TEAM = "Net roster"
TEAMS = os.path.join(HOME, "teams")                 # one file per team: teams/<Team name>.txt


def team_name(t):
    return re.sub(r"[^\w .'-]", "", str(t or "")).strip()[:30]


def teams():
    """Team names: the default net roster first, then the saved teams."""
    try:
        extra = sorted(f[:-4] for f in os.listdir(TEAMS) if f.endswith(".txt"))
    except OSError:
        extra = []
    return [DEFAULT_TEAM] + [t for t in extra if t != DEFAULT_TEAM]


def team_path(t):
    t = team_name(t)
    return ROSTER if not t or t == DEFAULT_TEAM else os.path.join(TEAMS, t + ".txt")


def current_team(q_team=""):
    """The running shift's team, else the one asked for, else the default."""
    t = shift().get("team") or team_name(q_team)
    return t if t in teams() else DEFAULT_TEAM


def roster_file(team=""):
    """[(call, name)] from the team's roster file, in file order (comments after # are ignored)."""
    out = []
    try:
        for line in open(team_path(team)):
            parts = line.split("#")[0].split(None, 1)
            if parts and clean_call(parts[0]):
                out.append((clean_call(parts[0]), parts[1].strip() if len(parts) > 1 else ""))
    except OSError:
        pass
    return out


SORTS = ("suffix", "team", "call")                 # button order: by suffix, as entered, or A to Z


def team_sort(t):
    """The team's button order (teams/.sort.json); new teams sort by suffix."""
    try:
        return json.load(open(os.path.join(TEAMS, ".sort.json"))).get(t, "suffix")
    except (OSError, ValueError):
        return "suffix"


def set_team_sort(t, mode):
    path = os.path.join(TEAMS, ".sort.json")
    try:
        d = json.load(open(path))
    except (OSError, ValueError):
        d = {}
    d[t] = mode
    os.makedirs(TEAMS, exist_ok=True)
    json.dump(d, open(path, "w"))


def call_key(c):
    """Sort key by suffix: KK7ROJ -> (ROJ, 7, KK). Net control hears the suffix first."""
    m = re.match(r"([A-Z0-9]*?[A-Z]?)(\d)([A-Z]+)", c.split("/")[0].split("-")[0])
    return (m.group(3), m.group(2), m.group(1)) if m else (c, "", "")


def roster(team=""):
    """Roster stations (the shift's team, in its button order), then visitors who checked in this shift."""
    t = current_team(team)
    s, names = shift(), dict(roster_file(t))
    st = checkins(s.get("name", "")) if s else {}
    mode = team_sort(t)
    calls = sorted(names, key=call_key) if mode == "suffix" else sorted(names) if mode == "call" else list(names)
    order = dict.fromkeys(calls + list(st))
    out = []
    for c in order:
        nm, _, role = names.get(c, "").partition("|")       # roster line: CALL  name | role or location
        out.append({"call": c, "name": nm.strip(), "role": role.strip(),
                    "status": st.get(c, ("", ""))[0], "at": st.get(c, ("", ""))[1]})
    return s, out


def roster_edit(action, call, name, team=""):
    """Add or remove one station line in a team's roster, keeping comments and order."""
    path = team_path(team)
    try:
        lines = open(path).read().splitlines()
    except OSError:
        lines = ["# ELMHR net roster: one station per line (CALL  optional name)"]
    keep = [l for l in lines if clean_call((l.split("#")[0].split() or [""])[0]) != call]
    if action == "remove" and len(keep) == len(lines):
        raise Oops("%s is not on the roster" % call, 409)
    if action == "add":
        if len(keep) != len(lines) and not name:
            raise Oops("%s is already on the roster" % call, 409)
        keep.append(("%s  %s" % (call, name)).strip())       # an existing station is updated (new name / role)
    open(path, "w").write("\n".join(keep) + "\n")


# ---------------------------------------------------------------- net scripts
SAMPLE_SCRIPTS = {
    "1-preamble": "Good evening, this is {OP}, net control for the {NET}.\n"
                  "Today is {DATE}, the time is {TIME}.\n"
                  "This is a directed net. All traffic goes through net control.\n"
                  "Is there any emergency or priority traffic? ... (pause) ...\n\n"
                  "We will now take check-ins. Please give your call sign phonetically,\n"
                  "your name, location, and whether you have traffic.\n"
                  "Check-ins from the roster, please call now ...\n",
    "2-closing": "Last call for check-ins or traffic ... (pause) ...\n\n"
                 "Thank you all for checking in to the {NET}. We had {COUNT} stations tonight.\n"
                 "This net is now closed at {TIME} and the frequency returned to normal use.\n"
                 "This is {OP}, clear.\n",
}
TOKENS = ("NET", "SHIFT", "COUNT", "ONNET", "OUT", "OP", "DATE", "TIME")


def scripts():
    """Script names (file names without .txt); writes the two samples the first time."""
    if not os.path.isdir(SCRIPTS):
        os.makedirs(SCRIPTS)
        for n, t in SAMPLE_SCRIPTS.items():
            open(os.path.join(SCRIPTS, n + ".txt"), "w").write(t)
    return sorted(f[:-4] for f in os.listdir(SCRIPTS) if f.endswith(".txt"))


def script_label(n):
    return re.sub(r"^\d+[-_ ]*", "", n).replace("-", " ").replace("_", " ").title() or n


def script_name(n):
    return re.sub(r"[^\w-]", "", str(n))[:40]


def fill(text, picked=""):
    """Replace {NET} {SHIFT} {COUNT} {ONNET} {OUT} {OP} {DATE} {TIME} (running shift first, else the one picked)."""
    sh = shift().get("name", "") or picked
    st = [v[0] for v in checkins(sh).values()]
    now = datetime.now()
    vals = {"NET": re.sub(r"^\d{4}-\d\d-\d\d ", "", sh) or "<no shift running>", "SHIFT": sh or "<no shift running>",
            "COUNT": str(len(st)), "ONNET": str(st.count("in")), "OUT": str(st.count("out")), "OP": OP,
            "DATE": now.strftime("%A %B %d, %Y"), "TIME": now.strftime("%H:%M")}
    return re.sub(r"\{(%s)\}" % "|".join(TOKENS), lambda m: vals[m.group(1)], text)


# ---------------------------------------------------------------- GET handlers  (query dict -> response)
def get_shift(q):
    s = shift()
    return {"active": bool(s), "name": s.get("name", ""), "start": s.get("start", 0), "mode": s.get("mode", "inout"),
            "team": s.get("team", DEFAULT_TEAM) if s else ""}


def get_roster(q):
    s, st = roster(q.get("team", ""))
    opts = [{"value": x["call"], "label": x["call"] + (" \u00b7 " + x["role"] if x["role"] else "")
             + {"in": " \u2713", "out": " (out)"}.get(x["status"], "")} for x in st]
    t = current_team(q.get("team", ""))
    return {"shift": s.get("name", ""), "mode": s.get("mode", "inout"), "stations": st, "team": t, "rteam": t,
            "teams": teams(), "teamsjson": json.dumps([{"value": n, "label": n} for n in teams()]),
            "sort": team_sort(t), "rsort": team_sort(t),
            **{"roster%d" % i: "" for i in range(15)},         # clears the 15 button rows after each tap
            "rosterjson": json.dumps(opts)}      # roster shows even before a shift starts


def get_scripts(q):
    names = scripts()
    n = script_name(q.get("name", "")) or (names[0] if names else "")
    p = os.path.join(SCRIPTS, n + ".txt")
    txt = open(p).read() if os.path.isfile(p) else ""
    air = q.get("fill") == "1"
    return {"sname": n, "stext": fill(txt, q.get("shift", "")) if air else txt, "sview": "air" if air else "edit", "_": 0,
            "scriptsjson": json.dumps([{"value": x, "label": script_label(x)} for x in names])}


def get_shifts(q):
    """Every shift (event) in the log, newest first: for copying them all to a USB stick."""
    rows = flux('from(bucket: "%s") |> range(start: 0) |> filter(fn: (r) => r._measurement == "ics214" and r._field == "note")'
                ' |> group(columns: ["shift"]) |> last() |> group()' % BUCKET)
    rows.sort(key=lambda r: r.get("_time", ""), reverse=True)
    return {"shifts": [r["shift"] for r in rows if r.get("shift")]}


def get_text(q):
    sh = q.get("shift", "")
    if not sh:
        raise Oops("no shift chosen")
    rows = entries(sh)
    return "\n".join(report_lines(sh, rows) + ["", "%d entries." % len(rows)]) + "\n", "text/plain; charset=utf-8"


def get_summary(q):
    """After-action summary of one shift: period, time on the air, check-ins, frequencies."""
    sh = q.get("shift", "")
    if not sh:
        raise Oops("no shift chosen")
    rows = entries(sh)
    L = ["EVENT: " + sh]
    if not rows:
        return "\n".join(L + ["  no entries", ""]), "text/plain; charset=utf-8"
    a, b = local(rows[0]["_time"]), local(rows[-1]["_time"])
    m = int((b - a).total_seconds() // 60)
    first, calls, freqs = {}, set(), {}
    for r in rows:
        c = r.get("call", "")
        if c and c != "-":
            calls.add(c)
        if r.get("note") == IN and c not in first:
            first[c] = local(r["_time"]).strftime("%H:%M")
        f = mhz(r)
        if f:
            freqs[f] = freqs.get(f, 0) + 1
    L += ["  Operator:        %s" % OP,
          "  Period:          %s to %s" % (a.strftime("%Y-%m-%d %H:%M"), b.strftime("%H:%M" if a.date() == b.date() else "%Y-%m-%d %H:%M")),
          "  Time on the air: %d h %02d min (first to last log entry)" % (m // 60, m % 60),
          "  Log entries:     %d" % len(rows),
          "  Stations heard:  %d" % len(calls),
          "  Checked in:      %d" % len(first)]
    if first:
        items = ["%s %s" % (c, t) for c, t in sorted(first.items(), key=lambda x: x[1])]
        for i in range(0, len(items), 5):
            L.append("    " + ",  ".join(items[i:i + 5]))
    if freqs:
        L.append("  Frequencies:     " + ", ".join("%s MHz (%d)" % kv for kv in sorted(freqs.items(), key=lambda x: -x[1])))
    return "\n".join(L + [""]), "text/plain; charset=utf-8"


def get_prefs(q):
    return load_json(PREFS)


def get_csv(q):
    sh = q.get("shift", shift().get("name", ""))
    if not sh:
        raise Oops("no shift chosen")
    return to_csv(sh), "text/csv; charset=utf-8", {"Content-Disposition": 'attachment; filename="ICS214_%s.csv"' % file_safe(sh)}


# ---------------------------------------------------------------- POST handlers  (body dict -> response)
def post_shift(b):
    act, s = str(b.get("action", "")).lower(), shift()
    if act == "start":
        name = one_line(b.get("name", ""), 60)
        if not name:
            raise Oops("type an incident / net name first")
        if s:
            write(s["name"], OP, "SHIFT END")
        name = "%s %s" % (datetime.now().strftime("%Y-%m-%d"), name)
        mode = "in" if str(b.get("mode", "inout")) == "in" else "inout"
        team = team_name(b.get("team")) or DEFAULT_TEAM
        if team not in teams():
            raise Oops("no team called %s" % team, 404)
        json.dump({"name": name, "start": int(time.time()), "mode": mode, "team": team}, open(STATE, "w"))
        write(name, OP, "SHIFT START (team %s)" % team)
        return {"ok": True, "name": name, "mode": mode, "team": team}
    if act == "end":
        if not s:
            raise Oops("no shift is running")
        write(s["name"], OP, "SHIFT END")
        os.remove(STATE)
        return {"ok": True, "name": s["name"]}
    raise Oops("action must be start or end")


def post_log(b):
    note, call = one_line(b.get("note", "")), clean_call(b.get("call", ""))
    if not note:
        raise Oops("activity note is empty")
    if len(note) > NOTE_MAX:
        raise Oops("note is %d characters, keep it under %d" % (len(note), NOTE_MAX))
    s = shift()
    r = write(s.get("name") or datetime.now().strftime("%Y-%m-%d") + " (no shift)", call, note)
    return dict(r, shift=s.get("name", ""))


def post_roster(b):
    act = str(b.get("action", "add"))
    if act == "newteam":
        t = team_name(b.get("newteam"))
        if not t:
            raise Oops("type a name for the new team")
        if t in teams():
            raise Oops("team %s already exists" % t, 409)
        os.makedirs(TEAMS, exist_ok=True)
        open(team_path(t), "w").write("# ELMHR team %s: one station per line (CALL  optional name)\n" % t)
        return {"ok": True, "call": t, "action": act, "team": t}
    team = team_name(b.get("team")) or DEFAULT_TEAM
    if team not in teams():
        raise Oops("no team called %s" % team, 404)
    if act == "sort":
        mode = str(b.get("sort", "suffix"))
        if mode not in SORTS:
            raise Oops("sort must be suffix, team or call")
        set_team_sort(team, mode)
        return {"ok": True, "call": team, "action": act, "team": team, "sort": mode}
    if act == "delteam":
        if team == DEFAULT_TEAM:
            raise Oops("the Net roster team can't be deleted (empty it instead)")
        if shift().get("team") == team:
            raise Oops("end the shift using team %s first" % team, 409)
        os.remove(team_path(team))
        return {"ok": True, "call": team, "action": act, "team": DEFAULT_TEAM}
    if act == "import":
        n, skipped = 0, []
        have = dict(roster_file(team))
        for line in (urllib.parse.unquote(b["paste_uri"]) if "paste_uri" in b else str(b.get("paste", ""))).replace(",", " ").splitlines():
            parts = line.split("#")[0].split(None, 1)
            c = clean_call(parts[0]) if parts else ""
            if c and not re.fullmatch(r"[A-Z0-9]{1,3}\d[A-Z]{1,4}(-\d{1,2}|/[A-Z0-9]+)?", c):
                c = ""                                       # not a callsign (e.g. a heading line)
            if not c:
                if parts:
                    skipped.append(parts[0])
                continue
            rest = one_line(parts[1], 60) if len(parts) > 1 else ""
            if c in have and not rest:
                continue
            roster_edit("add", c, rest, team)
            have[c], n = rest, n + 1
        return {"ok": True, "call": "%d stations" % n, "action": act, "team": team,
                "skipped": skipped[:10]}
    act = "remove" if act == "remove" else "add"
    call = clean_call(b.get("call", ""))
    if not call:
        raise Oops("type a callsign")
    nm, role = one_line(re.sub(r"[#|]", " ", str(b.get("name", ""))), 30), one_line(re.sub(r"[#|]", " ", str(b.get("role", ""))), 24)
    roster_edit(act, call, nm + (" | " + role if role else ""), team)
    return {"ok": True, "call": call, "action": act, "team": team}


def post_checkin(b):
    call = clean_call(b.get("call", ""))
    if not call:
        raise Oops("type or pick a callsign")
    s, st = roster()
    if not s:
        raise Oops("start a shift first (Shift box)")
    cur = next((x for x in st if x["call"] == call), {"status": "", "at": ""})
    if cur["status"] == "in" and s.get("mode") == "in":
        raise Oops("%s already checked in at %s" % (call, cur["at"]), 409)
    note = OUT if cur["status"] == "in" else IN
    return dict(write(s["name"], call, note), call=call, note=note)


def post_script(b):
    n = script_name(b.get("name", ""))
    if not n:
        raise Oops("pick a script first")
    if b.get("view") == "air":
        raise Oops("switch to Edit first, then change and save the script")
    scripts()
    txt = urllib.parse.unquote(b["text_uri"]) if "text_uri" in b else str(b.get("text", ""))
    txt = txt.replace("\\r\\n", "\n").replace("\\n", "\n")  # Grafana's textarea sends newlines as backslash-n
    open(os.path.join(SCRIPTS, n + ".txt"), "w").write(txt[:20000])
    return {"ok": True, "name": n}


def post_deleteshift(b):
    sh = str(b.get("shift", "")).strip()
    if str(b.get("confirm", "")).strip().upper() != "DELETE":
        raise Oops("type DELETE in the box to confirm")
    if not sh:
        raise Oops("pick the shift to delete in the Shift drop-down")
    delete_shift(sh)
    return {"ok": True, "shift": sh}


def post_winlink(b):
    to = [t.strip() if "@" in t else clean_call(t) for t in re.split(r"[\s,;]+", str(b.get("to", ""))) if t.strip()]
    sh = str(b.get("shift", "")).strip() or shift().get("name", "")
    if not to:
        raise Oops("fill in the To box (Winlink address)")
    if not sh:
        raise Oops("no shift chosen")
    n = winlink(to, sh)
    json.dump({"to": " ".join(to)}, open(PREFS, "w"))
    return {"ok": True, "to": " ".join(to), "entries": n, "shift": sh}


GET = {"/shift": get_shift, "/roster": get_roster, "/scripts": get_scripts, "/prefs": get_prefs, "/csv": get_csv, "/shifts": get_shifts, "/text": get_text,
       "/summary": get_summary}
POST = {"/shift": post_shift, "/log": post_log, "/roster": post_roster, "/checkin": post_checkin,
        "/script": post_script, "/deleteshift": post_deleteshift, "/winlink": post_winlink}


# ---------------------------------------------------------------- web server
class H(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json", extra=None):
        data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _run(self, routes, path, arg):
        if path not in routes:
            return self._send(404, {"error": "not found"})
        try:
            r = routes[path](arg)
        except Oops as e:
            return self._send(e.code, {"error": str(e)})
        except Exception as e:  # noqa: BLE001  (InfluxDB down etc. -> show it in Grafana)
            return self._send(500, {"error": str(e)})
        self._send(200, *r) if isinstance(r, tuple) else self._send(200, r)

    def do_OPTIONS(self):
        self._send(204, "")

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        self._run(GET, u.path, {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            b = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            b = {}
        self._run(POST, urllib.parse.urlparse(self.path).path, b if isinstance(b, dict) else {})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    os.makedirs(HOME, exist_ok=True)
    print("[ics214] ELMHR ICS-214 (c) 2026 Don Chase, WQ6K -- listening on %s:%d (operator %s)" % (BIND, PORT, OP), flush=True)
    ThreadingHTTPServer((BIND, PORT), H).serve_forever()
