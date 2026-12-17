"""
Barangay Emergency Incident Reporting and Dispatch System - web app.

Run:   python3 app.py           (then open http://localhost:8000)
Needs: Python 3 only (standard library). No pip install, no internet.

Every button calls the same SQLite database (barangay.db) and the same
triggers in rules.sql, so the business rules are enforced by the database
itself, not just by this page.
"""
import json
import os
import re
import sqlite3
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "barangay.db")
STATUSES = ["Reported", "Verified", "Dispatched", "Resolved", "Closed", "False Alarm"]


# ---------------------------------------------------------------- database
def connect():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    return c


def rows(c, sql, args=()):
    return [dict(r) for r in c.execute(sql, args).fetchall()]


def write(fn):
    """Run fn(conn) in one transaction; roll back if any rule trigger fires."""
    c = connect()
    try:
        result = fn(c)
        c.commit()
        return result
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def read(fn):
    c = connect()
    try:
        return fn(c)
    finally:
        c.close()


def set_actor(c, user_id):
    # The audit trigger (rule 12) reads the acting user from APP_CONTEXT.
    c.execute("UPDATE APP_CONTEXT SET user_id = ? WHERE id = 1", (int(user_id),))


# ---------------------------------------------------------------- queries
def get_options(c):
    return {
        "statuses": STATUSES,
        "users": rows(c, """SELECT u.user_id, u.full_name, r.role_name
                            FROM USER u JOIN ROLE r ON r.role_id = u.role_id
                            ORDER BY u.user_id"""),
        "types": rows(c, "SELECT type_id, type_name, priority_level FROM INCIDENT_TYPE ORDER BY type_id"),
        "locations": rows(c, "SELECT location_id, address, purok FROM LOCATION ORDER BY location_id"),
        "responders": rows(c, """SELECT r.responder_id, u.full_name, rt.team_name, r.availability
                                 FROM RESPONDER r
                                 JOIN USER u ON u.user_id = r.user_id
                                 JOIN RESPONDER_TEAM rt ON rt.team_id = r.team_id
                                 ORDER BY r.responder_id"""),
    }


def get_summary(c):
    counts = {s: 0 for s in STATUSES}
    for r in rows(c, "SELECT status, COUNT(*) AS n FROM INCIDENT GROUP BY status"):
        counts[r["status"]] = r["n"]
    return {
        "counts": counts,
        "total_incidents": sum(counts.values()),
        "active_dispatches": c.execute(
            "SELECT COUNT(*) FROM DISPATCH WHERE status IN ('Assigned','Arrived')").fetchone()[0],
        "available_responders": c.execute(
            "SELECT COUNT(*) FROM RESPONDER WHERE availability = 'Available'").fetchone()[0],
        "avg_response_minutes": c.execute(
            """SELECT ROUND(AVG((julianday(resolved_at) - julianday(reported_at)) * 1440), 1)
               FROM INCIDENT WHERE resolved_at IS NOT NULL""").fetchone()[0],
        "recent_log": rows(c, """SELECT l.log_id, l.incident_id, l.old_status, l.new_status,
                                        l.remarks, l.changed_at, u.full_name AS changed_by
                                 FROM INCIDENT_LOG l JOIN USER u ON u.user_id = l.changed_by
                                 ORDER BY l.log_id DESC LIMIT 10"""),
    }


def get_incidents(c):
    return rows(c, """
        SELECT i.incident_id, i.status, i.reported_at, i.resolved_at, i.description,
               t.type_name, t.priority_level, l.address, l.purok,
               u.full_name AS reporter,
               ROUND((julianday(i.resolved_at) - julianday(i.reported_at)) * 1440, 1) AS response_minutes,
               (SELECT group_concat(ru.full_name || ' (' || d.status || ')', ', ')
                  FROM DISPATCH d
                  JOIN RESPONDER r ON r.responder_id = d.responder_id
                  JOIN USER ru ON ru.user_id = r.user_id
                 WHERE d.incident_id = i.incident_id) AS responders
        FROM INCIDENT i
        JOIN INCIDENT_TYPE t ON t.type_id = i.type_id
        JOIN LOCATION l ON l.location_id = i.location_id
        JOIN USER u ON u.user_id = i.reporter_id
        ORDER BY i.incident_id DESC""")


def get_incident_log(c, incident_id):
    return rows(c, """SELECT l.log_id, l.old_status, l.new_status, l.remarks, l.changed_at,
                             u.full_name AS changed_by
                      FROM INCIDENT_LOG l JOIN USER u ON u.user_id = l.changed_by
                      WHERE l.incident_id = ? ORDER BY l.log_id""", (incident_id,))


def get_active_dispatches(c):
    return rows(c, """
        SELECT d.dispatch_id, d.incident_id, d.status, d.assigned_at,
               u.full_name AS responder, rt.team_name, t.type_name, i.status AS incident_status
        FROM DISPATCH d
        JOIN RESPONDER r ON r.responder_id = d.responder_id
        JOIN USER u ON u.user_id = r.user_id
        JOIN RESPONDER_TEAM rt ON rt.team_id = r.team_id
        JOIN INCIDENT i ON i.incident_id = d.incident_id
        JOIN INCIDENT_TYPE t ON t.type_id = i.type_id
        WHERE d.status IN ('Assigned','Arrived')
        ORDER BY d.dispatch_id DESC""")


# ---------------------------------------------------------------- commands
def create_incident(data):
    def f(c):
        location_id = data.get("location_id")
        if not location_id:  # "new location" typed in the form
            if not data.get("address"):
                raise ValueError("Enter an address or pick an existing location.")
            cur = c.execute(
                "INSERT INTO LOCATION (latitude, longitude, address, purok) VALUES (?,?,?,?)",
                (float(data.get("latitude") or 14.6760), float(data.get("longitude") or 121.0437),
                 data["address"], data.get("purok") or None))
            location_id = cur.lastrowid
        set_actor(c, data["reporter_id"])
        cur = c.execute(
            "INSERT INTO INCIDENT (reporter_id, type_id, location_id, description) VALUES (?,?,?,?)",
            (int(data["reporter_id"]), int(data["type_id"]), int(location_id), data.get("description", "")))
        incident_id = cur.lastrowid
        c.execute("""INSERT INTO INCIDENT_LOG (incident_id, changed_by, old_status, new_status, remarks)
                     VALUES (?, ?, NULL, 'Reported', 'Report submitted')""",
                  (incident_id, int(data["reporter_id"])))
        return {"incident_id": incident_id}
    return write(f)


def change_status(incident_id, data):
    def f(c):
        old = c.execute("SELECT status FROM INCIDENT WHERE incident_id = ?", (incident_id,)).fetchone()
        if old is None:
            raise ValueError("Incident not found.")
        set_actor(c, data["user_id"])
        new = data["new_status"]
        c.execute("""UPDATE INCIDENT
                     SET status = ?,
                         resolved_at = CASE WHEN ? = 'Resolved' THEN datetime('now') ELSE resolved_at END
                     WHERE incident_id = ?""", (new, new, incident_id))
        if data.get("remarks") and old["status"] != new:
            c.execute("""UPDATE INCIDENT_LOG SET remarks = ?
                         WHERE log_id = (SELECT MAX(log_id) FROM INCIDENT_LOG WHERE incident_id = ?)""",
                      (data["remarks"], incident_id))
        return {"ok": True}
    return write(f)


def assign_responder(data):
    def f(c):
        incident_id = int(data["incident_id"])
        responder_id = int(data["responder_id"])
        set_actor(c, data["dispatched_by"])
        c.execute("INSERT INTO DISPATCH (incident_id, responder_id, dispatched_by) VALUES (?,?,?)",
                  (incident_id, responder_id, int(data["dispatched_by"])))
        # Notifications: the responder (assigned) and the reporter (always allowed by rule 13).
        responder_user = c.execute("SELECT user_id FROM RESPONDER WHERE responder_id = ?",
                                   (responder_id,)).fetchone()[0]
        reporter = c.execute("SELECT reporter_id FROM INCIDENT WHERE incident_id = ?",
                             (incident_id,)).fetchone()[0]
        c.execute("""INSERT INTO NOTIFICATION (incident_id, recipient_id, channel, message, delivery_status, sent_at)
                     VALUES (?, ?, 'SMS', ?, 'Sent', datetime('now'))""",
                  (incident_id, responder_user, f"You were assigned to incident #{incident_id}."))
        c.execute("""INSERT INTO NOTIFICATION (incident_id, recipient_id, channel, message, delivery_status, sent_at)
                     VALUES (?, ?, 'SMS', ?, 'Sent', datetime('now'))""",
                  (incident_id, reporter, f"A responder has been dispatched to your report #{incident_id}."))
        return {"ok": True}
    return write(f)


def complete_dispatch(dispatch_id, data):
    def f(c):
        set_actor(c, data.get("user_id", 1))
        cur = c.execute("""UPDATE DISPATCH SET status = 'Completed', completed_at = datetime('now')
                           WHERE dispatch_id = ?""", (dispatch_id,))
        if cur.rowcount == 0:
            raise ValueError("Dispatch not found.")
        return {"ok": True}
    return write(f)


def run_tests():
    p = subprocess.run([sys.executable, "tests.py"], cwd=BASE, capture_output=True, text=True, timeout=180)
    return {"passed": p.returncode == 0, "output": (p.stdout + p.stderr).strip()}


def reset_database():
    if os.path.exists(DB):
        os.remove(DB)
    c = sqlite3.connect(DB)
    try:
        for name in ["schema.sql", "rules.sql", "seed.sql"]:  # order is mandatory
            with open(os.path.join(BASE, name), encoding="utf-8") as fh:
                c.executescript(fh.read())
        c.commit()
    finally:
        c.close()
    return {"ok": True}


# ---------------------------------------------------------------- HTTP
def clean_error(exc):
    msg = str(exc)
    # Trigger messages look like "Rule 11: ..."; show them exactly.
    return msg.replace("UNIQUE constraint failed: ", "Duplicate value: ")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # keep the console quiet
        pass

    def send_body(self, code, body, ctype):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, obj, code=200):
        self.send_body(code, json.dumps(obj, default=str), "application/json; charset=utf-8")

    def read_json(self):
        n = int(self.headers.get("Content-Length", 0) or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        path = urlparse(self.path).path
        try:
            if path == "/":
                return self.send_body(200, PAGE, "text/html; charset=utf-8")
            if path == "/api/options":
                return self.send_json(read(get_options))
            if path == "/api/summary":
                return self.send_json(read(get_summary))
            if path == "/api/incidents":
                return self.send_json(read(get_incidents))
            if path == "/api/dispatches":
                return self.send_json(read(get_active_dispatches))
            m = re.fullmatch(r"/api/incidents/(\d+)/log", path)
            if m:
                return self.send_json(read(lambda c: get_incident_log(c, int(m.group(1)))))
            if path == "/api/tests":
                return self.send_json(run_tests())
            return self.send_json({"error": "Not found"}, 404)
        except Exception as exc:
            return self.send_json({"error": clean_error(exc)}, 500)

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            data = self.read_json()
            if path == "/api/incidents":
                return self.send_json(create_incident(data))
            if path == "/api/dispatch":
                return self.send_json(assign_responder(data))
            if path == "/api/reset":
                return self.send_json(reset_database())
            m = re.fullmatch(r"/api/incidents/(\d+)/status", path)
            if m:
                return self.send_json(change_status(int(m.group(1)), data))
            m = re.fullmatch(r"/api/dispatch/(\d+)/complete", path)
            if m:
                return self.send_json(complete_dispatch(int(m.group(1)), data))
            return self.send_json({"error": "Not found"}, 404)
        except Exception as exc:
            # Rule violations arrive here as sqlite3.IntegrityError with the rule text.
            return self.send_json({"error": clean_error(exc)}, 400)


# ---------------------------------------------------------------- page
PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Barangay Emergency Incident Reporting and Dispatch System</title>
<style>
 *{box-sizing:border-box} body{margin:0;font-family:Arial,Helvetica,sans-serif;background:#f3f5f8;color:#1d2530}
 header{background:#1f3a5f;color:#fff;padding:14px 22px;display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between}
 header h1{font-size:18px;margin:0} header small{opacity:.8}
 nav{background:#27496f;display:flex;flex-wrap:wrap}
 nav button{background:none;border:0;color:#cfe0f5;padding:12px 16px;cursor:pointer;font-size:14px}
 nav button.on,nav button:hover{background:#345d8c;color:#fff}
 main{padding:20px 22px;max-width:1200px;margin:auto}
 section h2{margin:4px 0 14px;font-size:20px} section h3{font-size:15px;margin:22px 0 8px}
 .card{background:#fff;border-radius:8px;padding:16px;box-shadow:0 1px 3px rgba(0,0,0,.08);margin-bottom:16px}
 .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
 .stat{background:#fff;border-radius:8px;padding:14px;box-shadow:0 1px 3px rgba(0,0,0,.08)}
 .stat b{display:block;font-size:26px;color:#1f3a5f} .stat span{font-size:13px;color:#555}
 table{width:100%;border-collapse:collapse;background:#fff;font-size:13px}
 th,td{text-align:left;padding:8px;border-bottom:1px solid #e3e7ee;vertical-align:top}
 th{background:#eef2f8} tr.click:hover{background:#f7fbff;cursor:pointer}
 .pill{display:inline-block;padding:2px 8px;border-radius:10px;background:#e3e7ee;font-size:12px}
 .Reported{background:#fde7c8}.Verified{background:#fff3b0}.Dispatched{background:#cfe8ff}
 .Resolved{background:#d4f5d8}.Closed{background:#c9ced6}.False-Alarm{background:#eac9c9}
 form.row{display:flex;flex-wrap:wrap;gap:10px;align-items:flex-end}
 label{font-size:13px;display:flex;flex-direction:column;gap:4px;min-width:180px;flex:1}
 input,select,textarea{padding:7px;border:1px solid #bcc6d4;border-radius:5px;font-size:14px;font-family:inherit}
 textarea{width:100%;min-height:60px}
 button.primary,button.btn{background:#1f3a5f;color:#fff;border:0;padding:9px 14px;border-radius:5px;cursor:pointer;font-size:14px}
 button.btn:hover,button.primary:hover{background:#345d8c} button.warn{background:#a33a3a;color:#fff;border:0;padding:9px 14px;border-radius:5px;cursor:pointer}
 pre{background:#101820;color:#d7f7d0;padding:14px;border-radius:6px;overflow:auto;font-size:12px;max-height:420px;white-space:pre-wrap}
 .muted{color:#667;font-size:13px} .hidden{display:none}
 #toast{position:fixed;right:20px;bottom:20px;max-width:420px;padding:14px 16px;border-radius:6px;background:#a33a3a;color:#fff;box-shadow:0 4px 14px rgba(0,0,0,.25);opacity:0;transform:translateY(10px);transition:.25s;pointer-events:none}
 #toast.show{opacity:1;transform:none} #toast.ok{background:#2e7d4f}
 ol li{margin-bottom:8px;line-height:1.5} code{background:#eef2f8;padding:1px 5px;border-radius:3px}
</style></head>
<body>
<header>
  <div><h1>Barangay Emergency Incident Reporting and Dispatch System</h1>
  <small>Live demo of the SQLite database and its 7 business-rule triggers</small></div>
  <label style="min-width:240px;color:#fff">Acting as (logged-in user)
    <select id="actor" onchange="setActor(this.value)" style="color:#1d2530"></select></label>
</header>
<nav>
  <button data-s="dash" class="on" onclick="show('dash')">Dashboard</button>
  <button data-s="inc" onclick="show('inc')">Incidents</button>
  <button data-s="rep" onclick="show('rep')">Report Incident</button>
  <button data-s="disp" onclick="show('disp')">Dispatch</button>
  <button data-s="db" onclick="show('db')">Database and Tests</button>
  <button data-s="how" onclick="show('how')">How to Run</button>
</nav>
<main>

<section id="dash">
  <h2>Dashboard</h2>
  <div class="grid" id="cards"></div>
  <h3>Recent audit trail (rule 12, written automatically by the database)</h3>
  <table><thead><tr><th>Log</th><th>Incident</th><th>From</th><th>To</th><th>Remarks</th><th>By</th><th>When</th></tr></thead>
  <tbody id="logbody"></tbody></table>
</section>

<section id="inc" hidden>
  <h2>Incidents</h2>
  <p class="muted">Only the status moves allowed by rule 11 are offered. Try an illegal move from the Dispatch tab or the API and the database itself rejects it.</p>
  <table><thead><tr><th>#</th><th>Type</th><th>Priority</th><th>Location</th><th>Reporter</th><th>Status</th><th>Responders</th><th>Response min</th><th>Change status</th></tr></thead>
  <tbody id="incbody"></tbody></table>
  <h3 id="logtitle" class="hidden">Audit log for incident <span id="logid"></span></h3>
  <table id="logtable" class="hidden"><thead><tr><th>Log</th><th>From</th><th>To</th><th>Remarks</th><th>By</th><th>When</th></tr></thead><tbody id="logrows"></tbody></table>
</section>

<section id="rep" hidden>
  <h2>Report an Incident</h2>
  <div class="card">
    <form class="row" onsubmit="submitReport(event)">
      <label>Reporter<select id="r_reporter" required></select></label>
      <label>Incident type<select id="r_type" required></select></label>
      <label>Location<select id="r_loc" onchange="toggleNewLoc()"></select></label>
      <label class="newloc hidden">New address<input id="r_addr"></label>
      <label class="newloc hidden">Purok<input id="r_purok" placeholder="e.g. Purok 3"></label>
      <label class="newloc hidden">Latitude<input id="r_lat" placeholder="14.6760"></label>
      <label class="newloc hidden">Longitude<input id="r_lon" placeholder="121.0437"></label>
      <label style="flex:100%">Description<textarea id="r_desc" placeholder="What happened?"></textarea></label>
      <button class="primary" type="submit">Submit report</button>
    </form>
  </div>
  <p class="muted">A new report starts as <b>Reported</b> and an audit row is written at once.</p>
</section>

<section id="disp" hidden>
  <h2>Dispatch Responders</h2>
  <div class="card">
    <form class="row" onsubmit="assign(event)">
      <label>Incident<select id="d_inc" required></select></label>
      <label>Responder<select id="d_resp" required></select></label>
      <button class="primary" type="submit">Assign responder</button>
    </form>
    <p class="muted">Rule 6: only an Admin or Dispatcher can assign (use the Acting as selector). Rule 8: a responder already on an active job is refused.</p>
  </div>
  <h3>Active dispatches</h3>
  <table><thead><tr><th>Dispatch</th><th>Incident</th><th>Type</th><th>Responder</th><th>Team</th><th>Status</th><th>Assigned</th><th></th></tr></thead>
  <tbody id="dispbody"></tbody></table>
</section>

<section id="db" hidden>
  <h2>Database and Tests</h2>
  <div class="card">
    <p>The whole system is one file: <code>database/barangay.db</code> (SQLite, 13 tables, 7 triggers). Open it with DB Browser for SQLite to see the same data.</p>
    <button class="btn" onclick="runTests()">Run the 17 rule tests</button>
    <button class="warn" onclick="resetDb()">Reset to demo data</button>
    <p class="muted">The tests use their own temporary copy, so they never change the live data.</p>
    <pre id="testout">Press the button to run the tests.</pre>
  </div>
</section>

<section id="how" hidden>
  <h2>How to Run This System</h2>
  <div class="card">
    <ol>
      <li>Install Python 3 (version 3.8 or newer). No other installation is needed.</li>
      <li>Open a terminal in the <code>database</code> folder.</li>
      <li>Run <code>python3 app.py</code> (on Windows, <code>py app.py</code>).</li>
      <li>Open <code>http://localhost:8000</code> in your browser.</li>
      <li>To rebuild the database from scratch, run <code>bash build_db.sh</code> or use "Reset to demo data".</li>
      <li>Optional: run <code>python3 tests.py</code> to prove the 17 business-rule tests pass.</li>
      <li>Optional: run <code>python3 demo.py</code> for the console walkthrough.</li>
    </ol>
    <p class="muted">Files: app.py (website), schema.sql (tables), rules.sql (triggers), seed.sql (demo data), tests.py, demo.py, barangay.db (ready database).</p>
  </div>
</section>

</main>
<div id="toast"></div>

<script>
const NEXT={Reported:['Verified','False Alarm'],Verified:['Dispatched','False Alarm'],Dispatched:['Resolved'],Resolved:['Closed'],Closed:[],'False Alarm':[]};
let OPT={}, ACTOR=1;

async function api(method,path,body){
  const r=await fetch(path,{method,headers:{'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});
  const j=await r.json();
  if(!r.ok) throw new Error(j.error||'Request failed');
  return j;
}
function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function toast(msg,ok){const t=document.getElementById('toast');t.textContent=msg;t.className=(ok?'ok ':'')+'show';clearTimeout(window._tt);window._tt=setTimeout(()=>t.className='',4500);}
function fill(id,items,valFn,labelFn,first){const s=document.getElementById(id);s.innerHTML=(first?`<option value="">${first}</option>`:'')+items.map(i=>`<option value="${esc(valFn(i))}">${esc(labelFn(i))}</option>`).join('');}
function pill(s){return `<span class="pill ${esc(s).replace(/ /g,'-')}">${esc(s)}</span>`;}

function show(name){
  document.querySelectorAll('section').forEach(s=>s.hidden=s.id!==name);
  document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('on',b.dataset.s===name));
  if(name==='dash')loadDash(); if(name==='inc')loadInc(); if(name==='disp')loadDisp();
}
function setActor(v){ACTOR=Number(v);}
function toggleNewLoc(){const isNew=document.getElementById('r_loc').value==='';document.querySelectorAll('.newloc').forEach(e=>e.classList.toggle('hidden',!isNew));}

async function loadOptions(){
  OPT=await api('GET','/api/options');
  fill('actor',OPT.users,u=>u.user_id,u=>`${u.full_name} (${u.role_name})`);
  document.getElementById('actor').value=ACTOR;
  fill('r_reporter',OPT.users,u=>u.user_id,u=>u.full_name);
  fill('r_type',OPT.types,t=>t.type_id,t=>`${t.type_name} (${t.priority_level})`);
  fill('r_loc',OPT.locations,l=>l.location_id,l=>`${l.address}${l.purok?' - '+l.purok:''}`,'+ New location (type below)');
  fill('d_resp',OPT.responders,r=>r.responder_id,r=>`${r.full_name} - ${r.team_name} [${r.availability}]`);
  toggleNewLoc();
}

async function loadDash(){
  const s=await api('GET','/api/summary');
  const cards=[['Total incidents',s.total_incidents],['Active dispatches',s.active_dispatches],['Available responders',s.available_responders],['Avg response (min)',s.avg_response_minutes??'n/a']]
    .concat(STATUSES().map(x=>[x,s.counts[x]]));
  document.getElementById('cards').innerHTML=cards.map(([a,b])=>`<div class="stat"><b>${esc(b)}</b><span>${esc(a)}</span></div>`).join('');
  document.getElementById('logbody').innerHTML=s.recent_log.map(l=>`<tr><td>${l.log_id}</td><td>#${l.incident_id}</td><td>${esc(l.old_status||'-')}</td><td>${pill(l.new_status)}</td><td>${esc(l.remarks||'')}</td><td>${esc(l.changed_by)}</td><td>${esc(l.changed_at)}</td></tr>`).join('');
}
function STATUSES(){return OPT.statuses||['Reported','Verified','Dispatched','Resolved','Closed','False Alarm'];}

async function loadInc(){
  const list=await api('GET','/api/incidents');
  document.getElementById('incbody').innerHTML=list.map(i=>{
    const opts=NEXT[i.status]||[];
    const action=opts.length?`<select id="ns${i.incident_id}">${opts.map(o=>`<option>${o}</option>`).join('')}</select> <button class="btn" onclick="move(${i.incident_id})">Move</button>`:'<span class="muted">Final</span>';
    return `<tr><td class="click" onclick="loadLog(${i.incident_id})"><b>#${i.incident_id}</b></td><td>${esc(i.type_name)}</td><td>${esc(i.priority_level)}</td><td>${esc(i.address)}${i.purok?' - '+esc(i.purok):''}</td><td>${esc(i.reporter)}</td><td>${pill(i.status)}</td><td>${esc(i.responders||'-')}</td><td>${i.response_minutes??'-'}</td><td>${action}</td></tr>`;
  }).join('');
}
async function move(id){
  try{
    await api('POST',`/api/incidents/${id}/status`,{user_id:ACTOR,new_status:document.getElementById('ns'+id).value,remarks:'Updated via web app'});
    toast('Status updated. Audit row written.',true); loadInc();
  }catch(e){toast(e.message);}
}
async function loadLog(id){
  const log=await api('GET',`/api/incidents/${id}/log`);
  document.getElementById('logtitle').classList.remove('hidden');
  document.getElementById('logid').textContent='#'+id;
  const t=document.getElementById('logtable'); t.classList.remove('hidden');
  document.getElementById('logrows').innerHTML=log.map(l=>`<tr><td>${l.log_id}</td><td>${esc(l.old_status||'-')}</td><td>${pill(l.new_status)}</td><td>${esc(l.remarks||'')}</td><td>${esc(l.changed_by)}</td><td>${esc(l.changed_at)}</td></tr>`).join('');
}

async function submitReport(e){
  e.preventDefault();
  const body={reporter_id:document.getElementById('r_reporter').value,type_id:document.getElementById('r_type').value,
    location_id:document.getElementById('r_loc').value||null,address:document.getElementById('r_addr').value,
    purok:document.getElementById('r_purok').value,latitude:document.getElementById('r_lat').value,
    longitude:document.getElementById('r_lon').value,description:document.getElementById('r_desc').value};
  try{
    const r=await api('POST','/api/incidents',body);
    toast(`Report #${r.incident_id} saved as Reported.`,true);
    document.getElementById('r_desc').value='';
    await loadOptions(); show('inc');
  }catch(err){toast(err.message);}
}

async function loadDisp(){
  const list=await api('GET','/api/incidents');
  const open=list.filter(i=>!['Closed','False Alarm','Resolved'].includes(i.status));
  fill('d_inc',open,i=>i.incident_id,i=>`#${i.incident_id} ${i.type_name} - ${i.address} [${i.status}]`);
  const act=await api('GET','/api/dispatches');
  document.getElementById('dispbody').innerHTML=act.map(d=>`<tr><td>${d.dispatch_id}</td><td>#${d.incident_id}</td><td>${esc(d.type_name)}</td><td>${esc(d.responder)}</td><td>${esc(d.team_name)}</td><td>${esc(d.status)}</td><td>${esc(d.assigned_at)}</td><td><button class="btn" onclick="complete(${d.dispatch_id})">Mark completed</button></td></tr>`).join('')||'<tr><td colspan="8" class="muted">No active dispatches.</td></tr>';
}
async function assign(e){
  e.preventDefault();
  try{
    await api('POST','/api/dispatch',{incident_id:document.getElementById('d_inc').value,responder_id:document.getElementById('d_resp').value,dispatched_by:ACTOR});
    toast('Responder assigned. Notifications sent.',true); loadDisp(); loadOptions();
  }catch(err){toast(err.message);}
}
async function complete(id){
  try{await api('POST',`/api/dispatch/${id}/complete`,{user_id:ACTOR});toast('Dispatch completed.',true);loadDisp();}
  catch(err){toast(err.message);}
}

async function runTests(){
  const out=document.getElementById('testout'); out.textContent='Running tests...';
  try{const r=await api('GET','/api/tests'); out.textContent=(r.passed?'ALL PASSED\n\n':'SOME TESTS FAILED\n\n')+r.output;}
  catch(err){out.textContent=err.message;}
}
async function resetDb(){
  if(!confirm('Reset the database to the original demo data? Current changes will be lost.'))return;
  try{await api('POST','/api/reset',{});toast('Demo data restored.',true);await loadOptions();show('dash');}
  catch(err){toast(err.message);}
}

loadOptions().then(()=>loadDash()).catch(e=>toast(e.message));
</script>
</body></html>
"""


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    if not os.path.exists(DB):
        reset_database()
    server = HTTPServer(("0.0.0.0", port), Handler)
    print(f"Barangay system running at http://localhost:{port}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
