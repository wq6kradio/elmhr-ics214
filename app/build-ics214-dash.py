#!/usr/bin/env python3
# ELMHR ICS-214 Activity Log  --  Copyright 2026 Don Chase, WQ6K
# Free for non-commercial use under the PolyForm Noncommercial License 1.0.0 (see LICENSE.md).
# Keep this notice in all copies.
"""build-ics214-dash.py  --  writes grafana-dashboard-ics214.json (ELMHR ICS-214 Activity Log).

Needs the Grafana Business Forms panel plugin (volkovlabs-form-panel) and ics214-api.py on 127.0.0.1:8214.
Layout (24 columns wide):
   y 0   Log activity (14)          | Shift (10)
   y 6   Net check-in buttons (14)  | Send by Winlink (10)
   y 15  Check-in counts (12)       | Roster editor (12)
   y 20  Net script (24)
   y 35  Current shift (10)         | CSV download (7) | Delete shift (7)
   y 39  Activity log table (24)
   y 53  Credit line (24)
Settings (optional): ICS214_URL  address of ics214-api.py as the browser sees it (default http://localhost:8214)
                     DS_UID      fixed InfluxDB data source uid (for Grafana provisioning; default: asked at import)
                     DASH_OUT    where to write the JSON (default: next to this script)
"""
import json, os

API = os.environ.get("ICS214_URL", "http://localhost:8214").rstrip("/")
DS = {"type": "influxdb", "uid": os.environ.get("DS_UID") or "${DS_INFLUXDB}"}
CREDIT = "ELMHR ICS-214 Activity Log · Copyright 2026 Don Chase, WQ6K · free for non-commercial use (PolyForm Noncommercial 1.0.0)"
BASE = 'from(bucket: "cwlp")\n  |> range(start: -400d)\n  |> filter(fn: (r) => r._measurement == "ics214")\n'
SHIFT_ROWS = BASE + '  |> filter(fn: (r) => r.shift == "${shift}")\n  |> pivot(rowKey: ["_time"], columnKey: ["_field"], valueColumn: "_value")\n'


# ---------------------------------------------------------------- building blocks
def val(id_, default=""):
    """JavaScript that reads one form box (default=None: no fallback value)."""
    js = "context.panel.elements.find((e) => e.id === '%s').value" % id_
    return js if default is None else js + " || '%s'" % default


def payload(**fields):
    """JavaScript getPayload: return { key: value, ... } (values are JavaScript expressions)."""
    return "return { " + ",\n         ".join("%s: %s" % kv for kv in fields.items()) + " };"


def grid(x, y, w, h):
    return {"h": h, "w": w, "x": x, "y": y}


def el(id_, title, typ="string", width=None, label=14, **kw):
    """One form element (text box, radio row, textarea, hidden value)."""
    e = {"id": id_, "title": title, "type": typ, "uid": "ics214-" + id_, "labelWidth": label, "section": "", "tooltip": "", "unit": "", "value": "", "hidden": False}
    if width:
        e["width"] = width
    e.update(kw)
    return e


def radio(id_, title, label, choices, value=""):
    """Radio row from [(value, label), ...]."""
    return el(id_, title, "radio", label=label, value=value, options=[{"id": v, "label": t, "value": v} for v, t in choices])


def code_radio(id_, title, label, options_js, **kw):
    """Radio row whose buttons come from a hidden JSON element."""
    return el(id_, title, "radio", label=label, optionsSource="Code", options=[], getOptions=options_js, **kw)


def from_hidden(hidden_id, expr, fallback):
    return ("const e = context.panel.elements.find((x) => x.id === '%s');\n"
            "try { return %s; } catch (err) { return %s; }" % (hidden_id, expr, fallback))


def form(pid, title, gpos, elements, url, payload_js, ok_js, submit_text, initial=None, changed="", manual=False, sync=False):
    """A Business Forms panel that POSTs to the ICS-214 service and shows success / error pop-ups."""
    o = {
        "layout": {"variant": "single", "orientation": "horizontal", "padding": 10, "sectionVariant": "default"},
        "buttonGroup": {"orientation": "left", "size": "md"},
        "submit": {"text": submit_text, "variant": "primary", "icon": "plus-circle", "orientation": "left", "size": "md",
                   "backgroundColor": "purple", "foregroundColor": "yellow"},
        "reset": {"variant": "hidden", "text": "Reset", "icon": "process", "backgroundColor": "purple", "foregroundColor": "yellow"},
        "saveDefault": {"variant": "hidden", "text": "Save Default", "icon": "save"},
        "resetAction": {"mode": "initial", "confirm": False, "code": "", "getPayload": "return {}", "payload": {}},
        "confirmModal": {"title": "Confirm", "body": "Confirm?", "confirm": "Confirm", "cancel": "Cancel",
                         "columns": {"include": ["name", "oldValue", "newValue"], "name": "Label", "oldValue": "Old Value", "newValue": "New Value"},
                         "elementDisplayMode": "modified"},
        "elementValueChanged": changed,
        "sync": sync,
        "updateEnabled": "manual" if manual else "auto",
        "initial": {"method": "-", "url": "", "code": "", "contentType": "application/json", "getPayload": "return {}",
                    "payload": {}, "payloadMode": "all", "highlight": False, "highlightColor": "red"},
        "update": {"method": "POST", "url": API + url, "contentType": "application/json", "confirm": False,
                   "payloadMode": "custom", "payload": {}, "getPayload": payload_js,
                   "code": ("const r = context.panel.response;\n"
                            "if (!r) { context.grafana.notifyError(['ICS-214', 'ICS-214 service not reachable (systemctl --user status ics214-api)']); return; }\n"
                            "r.json().then((j) => {\n  if (r.ok) {\n" + ok_js + "\n    context.grafana.refresh();\n"
                            "  } else { context.grafana.notifyError(['ICS-214', j.error || ('error ' + r.status)]); }\n});")},
        "elements": elements,
    }
    if initial:
        o["initial"].update(initial)
    return {"id": pid, "type": "volkovlabs-form-panel", "title": title, "gridPos": gpos, "options": o}


def stat(pid, title, gpos, targets, defaults, overrides, **options):
    return {"id": pid, "type": "stat", "title": title, "datasource": DS, "gridPos": gpos,
            "targets": [{"refId": r, "datasource": DS, "query": q} for r, q in targets],
            "fieldConfig": {"defaults": defaults, "overrides": overrides},
            "options": dict({"colorMode": "background", "graphMode": "none", "justifyMode": "center"}, **options)}


# ---------------------------------------------------------------- row 1: log activity + shift
log_form = form(
    1, "Log activity (time + frequency stamped automatically)", grid(0, 0, 14, 6),
    [el("call", "Station", width=14, label=10, tooltip="Callsign worked, e.g. KK7ROJ (leave blank for your own note)"),
     el("note", "Activity", width=60, label=10, tooltip="Short note, under 100 characters: checking in, relocating to X, incident ...")],
    "/log", payload(call=val("call"), note=val("note")),
    "    const f = j.freq ? (j.freq / 1e6).toFixed(4) + ' MHz ' + (j.mode || '') : 'no frequency (recorder idle?)';\n"
    "    context.grafana.notifySuccess(['ICS-214', 'Logged on ' + f]);\n"
    "    context.panel.setFormValue({ call: '', note: '' });",
    "Log it")

shift_form = form(
    2, "Shift", grid(14, 0, 10, 6),
    [radio("action", "Action", 16, [("start", "Start shift"), ("end", "End shift")], "start"),
     radio("mode", "Check-ins", 16, [("inout", "In + out"), ("in", "In only")], "inout"),
     el("name", "Incident / net", width=30, label=16, tooltip="e.g. Centralia ARES Sunday net (today's date is added for you)"),
     code_radio("team", "Team", 16, from_hidden("teamsjson", "JSON.parse((e && e.value) || '[]')", "[]")),
     el("teamsjson", "teamsjson", hidden=True)],
    "/shift", payload(action=val("action", "start"), mode=val("mode", "inout"), name=val("name"), team=val("team", "Net roster")),
    "    context.grafana.notifySuccess(['ICS-214', (%s === 'end' ? 'Shift ended: ' : 'Shift started: ') + j.name]);\n"
    "    context.panel.setFormValue({ name: '' });\n"
    "    context.grafana.locationService.partial({ 'var-shift': j.name }, true);\n"
    "    setTimeout(() => location.reload(), 1200);   // check-in buttons switch to the shift's team" % val("action", None),
    "Apply", initial={"method": "GET", "url": API + "/roster", "code": ""})

# ---------------------------------------------------------------- row 2: net check-in buttons + Winlink
ROWS, PER_ROW = 15, 4   # up to 60 station buttons, 4 per row (more: type the call in Visitor)
TAP_CHECKIN = ("const CALL = context.element.value;\n(async () => {\n"
               "const r = await fetch('%s/checkin', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ call: CALL }) });\n"
               "const j = await r.json();\n"
               "if (r.ok) { context.grafana.notifySuccess(['Net', j.call + ' ' + j.note]); } else { context.grafana.notifyError(['Net', j.error || ('error ' + r.status)]); }\n"
               "context.panel.initialRequest && context.panel.initialRequest();\n"
               "context.grafana.refresh();\n})();" % API)
checkin = form(
    6, "Net check-in (tap a station)", grid(0, 6, 14, 9),
    [*[code_radio("roster%d" % i, "Tap station" if i == 0 else " ", 16,
                  from_hidden("rosterjson", "JSON.parse((e && e.value) || '[]').slice(%d, %d)" % (i * PER_ROW, (i + 1) * PER_ROW), "[]"),
                  showIf=from_hidden("rosterjson", "%d === 0 || JSON.parse((e && e.value) || '[]').length > %d" % (i, i * PER_ROW), "false"))
       for i in range(ROWS)],
     el("rosterjson", "rosterjson", hidden=True),
     el("visitor", "Visitor", width=14, label=16, tooltip="Station not on your roster: type the call, then Check in visitor")],
    "/checkin", payload(call=val("visitor")),
    "    context.grafana.notifySuccess(['Net', j.call + ' ' + j.note]);\n"
    "    context.panel.setFormValue({ visitor: '' });\n"
    "    context.panel.initialRequest && context.panel.initialRequest();",
    "Check in visitor",
    initial={"method": "GET", "url": API + "/roster", "code": ""}, sync=True,
    changed="if (!context.element.id.startsWith('roster') || context.element.id === 'rosterjson' || !context.element.value) return;\n" + TAP_CHECKIN)

wl = form(
    7, "Send ICS-214 by Winlink (shift picked above)", grid(14, 6, 10, 9),
    [el("to", "To", width=30, label=8, tooltip="Winlink address(es): callsign or name@winlink.org, separated by spaces")],
    "/winlink", payload(to=val("to"), shift="'${shift}'"),
    "    context.grafana.notifySuccess(['Winlink', 'ICS-214 (' + j.entries + ' entries) is in Pat\\'s Outbox for ' + j.to + '. Connect in Pat to send.']);",
    "Put in Pat Outbox",
    initial={"method": "GET", "url": API + "/prefs", "code": "context.panel.enableSubmit();"}, manual=True)

# ---------------------------------------------------------------- row 3: check-in counts + roster editor
LAST_STATUS = (SHIFT_ROWS + '  |> filter(fn: (r) => r.note == "checked in" or r.note == "checked out")\n'
               '  |> group(columns: ["call"])\n  |> sort(columns: ["_time"])\n  |> last(column: "note")\n  |> group()\n'
               '  |> map(fn: (r) => ({r with _value: if r.note == "checked in" then 1 else 0}))\n  |> keep(columns: ["_value"])\n')
COUNTS = (("A", "On net now", "green", "  |> sum()\n"),
          ("B", "Checked out", "orange", "  |> map(fn: (r) => ({r with _value: 1 - r._value}))\n  |> sum()\n"),
          ("C", "Stations total", "blue", "  |> count()\n"))
counts = stat(8, "Check-ins: ${shift}", grid(0, 15, 12, 14), [(r, LAST_STATUS + q) for r, _, _, q in COUNTS],
              {"decimals": 0, "noValue": "0", "color": {"mode": "fixed", "fixedColor": "blue"}},
              [{"matcher": {"id": "byFrameRefID", "options": r},
                "properties": [{"id": "displayName", "value": n}, {"id": "color", "value": {"mode": "fixed", "fixedColor": c}}]} for r, n, c, _ in COUNTS],
              textMode="value_and_name", orientation="vertical", reduceOptions={"calcs": ["lastNotNull"], "fields": ""})

editor = form(
    9, "Teams and rosters: 1 pick what to do, 2 pick the team, 3 type, 4 tap Save", grid(12, 15, 12, 14),
    [radio("ract", "1. What", 16, [("add", "Add / update station"), ("remove", "Remove station"), ("import", "Paste a list"), ("newteam", "New team"), ("delteam", "Delete team"), ("sort", "Button order")], "add"),
     code_radio("rteam", "2. Team", 16, from_hidden("teamsjson", "JSON.parse((e && e.value) || '[]')", "[]")),
     el("teamsjson", "teamsjson", hidden=True),
     el("rcall", "3. Callsign", width=14, label=16),
     el("rname", "   Name", width=20, label=16, tooltip="Optional, e.g. Bob"),
     el("rrole", "   Role / location", width=20, label=16, tooltip="Optional, shown on the station's button, e.g. Shelter 2 or Net relay"),
     el("paste", "   List to paste", "textarea", label=16, rows=5,
        tooltip="Only for Paste a list: one station per line, e.g.  KK7ROJ Bob | Shelter 2"),
     el("newteam", "   New team name", width=24, label=16, tooltip="Only for New team, e.g. Shelter team"),
     radio("rsort", "   Button order", 16, [("suffix", "By suffix (ROJ, K...)"), ("team", "Team order (as entered)"), ("call", "By call sign A-Z")], "suffix")],
    "/roster", payload(action=val("ract", "add"), team=val("rteam", "Net roster"), call=val("rcall"), name=val("rname"), role=val("rrole"), newteam=val("newteam"), sort=val("rsort", "suffix"), paste_uri="encodeURIComponent(%s)" % val("paste")),
    "    const W = {add: ' saved in ' + j.team, remove: ' removed from ' + j.team, import: ' added to ' + j.team + ((j.skipped || []).length ? ' (skipped: ' + j.skipped.join(' ') + ')' : ''), newteam: ' team created', delteam: ' team deleted', sort: ' buttons now sorted ' + {suffix: 'by suffix', team: 'in team order', call: 'by call sign'}[j.sort]};\n"
    "    context.grafana.notifySuccess(['Teams', j.call + W[j.action]]);\n"
    "    context.panel.setFormValue({ rcall: '', rname: '', rrole: '', newteam: '', paste: '' });\n"
    "    setTimeout(() => location.reload(), 1200);   // redraw the check-in buttons with the new station",
    "4. Save", initial={"method": "GET", "url": API + "/roster", "code": ""})

# ---------------------------------------------------------------- row 4: net script (On air = tokens filled in / Edit template)
RELOAD_SCRIPT = ("if (context.element.id !== 'sname' && context.element.id !== 'sview') return;\n"
                 "const nm = %s;\n"
                 "const air = (%s) === 'air';\n"
                 "fetch('%s/scripts?fill=' + (air ? 1 : 0) + '&shift=' + encodeURIComponent('${shift}') + '&name=' + encodeURIComponent(nm)).then((r) => r.json())\n"
                 "  .then((j) => context.panel.patchFormValue({ stext: j.stext }));" % (val("sname"), val("sview", "air"), API))
netscript = form(
    10, "Net script (read on air; edit and Save script to change it)", grid(0, 29, 24, 15),
    [radio("sview", "View", 10, [("air", "On air (filled in)"), ("edit", "Edit template")], "air"),
     code_radio("sname", "Script", 10, from_hidden("scriptsjson", "JSON.parse((e && e.value) || '[]')", "[]")),
     el("scriptsjson", "scriptsjson", hidden=True),
     el("stext", " ", "textarea", label=10, rows=16)],
    "/script", payload(name=val("sname"), view=val("sview", "air"), text_uri="encodeURIComponent(%s)" % val("stext")),
    "    context.grafana.notifySuccess(['Net script', 'Saved ' + j.name]);",
    "Save script",
    initial={"method": "GET", "url": API + "/scripts?fill=1&shift=${shift:percentencode}", "code": ""},
    changed=RELOAD_SCRIPT)

# ---------------------------------------------------------------- row 5: current shift, CSV download, delete shift
status_q = (BASE + '  |> filter(fn: (r) => r._field == "note" and (r._value == "SHIFT START" or r._value == "SHIFT END"))\n'
            '  |> group()\n  |> last()\n'
            '  |> map(fn: (r) => ({_value: if r._value == "SHIFT START" then "ON SHIFT: " + r.shift else "No shift running"}))\n')
status = stat(3, "Current shift", grid(0, 44, 10, 4), [("A", status_q)],
              {"noValue": "No shift running", "color": {"mode": "thresholds"},
               "mappings": [{"type": "regex", "options": {"pattern": "^ON SHIFT.*", "result": {"color": "green"}}},
                            {"type": "value", "options": {"No shift running": {"color": "text"}}}],
               "thresholds": {"mode": "absolute", "steps": [{"color": "text", "value": None}]}}, [],
              textMode="value", reduceOptions={"calcs": ["lastNotNull"], "fields": "/.*/"})

csv_link = {"id": 4, "type": "text", "title": "End of shift", "gridPos": grid(10, 44, 7, 4),
            "options": {"mode": "markdown", "content":
                        "### [⬇ Download ICS-214 CSV](%s/csv?shift=${shift:percentencode})\nfor the shift picked in the *Shift* drop-down" % API}}

delbox = form(
    11, "Delete shift (erases the shift picked above)", grid(17, 44, 7, 4),
    [el("confirm", "Type DELETE", width=10, label=15, tooltip="Permanently erases every entry of the shift picked in the Shift drop-down")],
    "/deleteshift", payload(shift="'${shift}'", confirm=val("confirm")),
    "    context.grafana.notifySuccess(['ICS-214', 'Deleted ' + j.shift]);\n"
    "    setTimeout(() => { window.location.href = window.location.pathname; }, 1500);",
    "Delete shift")

# ---------------------------------------------------------------- row 6: activity log table
COLUMNS = {"_time": ("Time", 170), "call": ("Station", 110), "note": ("Notable activity", None),
           "mhz": ("MHz", 100), "mode": ("Mode", 80), "radio": ("Radio", 80)}
EXTRA = {"Time": [{"id": "unit", "value": "dateTimeAsLocal"}],
         "MHz": [{"id": "decimals", "value": 4}, {"id": "mappings", "value": [{"type": "value", "options": {"0": {"text": "-"}}}]}]}
table_q = (SHIFT_ROWS + '  |> group()\n'
           '  |> map(fn: (r) => ({r with mhz: if exists r.freq then r.freq / 1000000.0 else 0.0}))\n'
           '  |> keep(columns: ["_time", "call", "note", "mhz", "mode", "radio"])\n  |> sort(columns: ["_time"], desc: true)\n')
table = {"id": 5, "type": "table", "title": "Activity log: ${shift} (newest first)", "datasource": DS,
         "gridPos": grid(0, 48, 24, 14), "targets": [{"refId": "A", "datasource": DS, "query": table_q}],
         "transformations": [{"id": "organize", "options": {"indexByName": {k: i for i, k in enumerate(COLUMNS)},
                                                             "renameByName": {k: v[0] for k, v in COLUMNS.items()}}}],
         "fieldConfig": {"defaults": {"custom": {"align": "left"}}, "overrides": [
             {"matcher": {"id": "byName", "options": n}, "properties": [{"id": "custom.width", "value": w}] + EXTRA.get(n, [])}
             for n, w in COLUMNS.values() if w]},
         "options": {"showHeader": True, "cellHeight": "sm"}}

# ---------------------------------------------------------------- row 7: credit line
credit = {"id": 12, "type": "text", "title": "", "transparent": True, "gridPos": grid(0, 62, 24, 2),
          "options": {"mode": "markdown", "content": "<div style=\"text-align:center;opacity:0.7\">%s</div>" % CREDIT}}

# ---------------------------------------------------------------- dashboard
SHIFT_LIST = (BASE + '  |> filter(fn: (r) => r._field == "note")\n  |> group(columns: ["shift"])\n  |> last()\n'
              '  |> group()\n  |> sort(columns: ["_time"], desc: true)\n  |> map(fn: (r) => ({_value: r.shift}))\n')
dash = {
    "__inputs": [{"name": "DS_INFLUXDB", "label": "InfluxDB", "type": "datasource", "pluginId": "influxdb", "pluginName": "InfluxDB"}],
    "__requires": [{"type": "panel", "id": "volkovlabs-form-panel", "name": "Business Forms", "version": ""}],
    "title": "ELMHR ICS-214 Activity Log", "description": CREDIT, "uid": "elmhr-ics214", "schemaVersion": 39, "refresh": "30s",
    "time": {"from": "now-24h", "to": "now"},
    "templating": {"list": [{"name": "shift", "label": "Shift", "type": "query", "datasource": DS, "refresh": 1, "sort": 0, "query": SHIFT_LIST}]},
    "annotations": {"list": []},
    "panels": [log_form, shift_form, checkin, wl, counts, editor, netscript, status, csv_link, delbox, table, credit]}

out = os.environ.get("DASH_OUT") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "grafana-dashboard-ics214.json")
json.dump(dash, open(out, "w"), separators=(",", ":"), ensure_ascii=False)
print(out)
