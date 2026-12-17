#!/usr/bin/env python3
"""
Minimal demo console for the Barangay Emergency Incident Reporting and Dispatch System.

Run:  python3 demo.py
It exercises the real database (barangay.db) and prints the results a class demo
would show: reporting, verification, dispatch, false alarm handling, and reporting.
"""
import sqlite3
import subprocess
import sys

DB = "barangay.db"


def con():
    c = sqlite3.connect(DB)
    c.execute("PRAGMA foreign_keys = ON")
    c.row_factory = sqlite3.Row
    return c


def act_as(c, user_id):
    c.execute("UPDATE APP_CONTEXT SET user_id = ? WHERE id = 1", (user_id,))


def line(title):
    print("\n" + "=" * 78)
    print(title)
    print("=" * 78)


def show(sql, args=()):
    for r in con().execute(sql, args):
        print("  " + " | ".join(str(r[k]) if r[k] is not None else "-" for k in r.keys()))


def main():
    c = con()
    line("1. INCIDENTS BY STATUS (stacked-bar data for the demo)")
    show("""SELECT status, COUNT(*) AS total FROM INCIDENT GROUP BY status ORDER BY total DESC""")

    line("2. INCIDENT QUEUE WITH TYPE, PRIORITY AND PUROK")
    show("""SELECT i.incident_id AS id, t.type_name AS type, t.priority_level AS prio,
                   l.purok AS purok, i.status, i.reported_at
            FROM INCIDENT i
            JOIN INCIDENT_TYPE t ON t.type_id = i.type_id
            JOIN LOCATION l ON l.location_id = i.location_id
            WHERE i.status NOT IN ('Closed','False Alarm')
            ORDER BY CASE t.priority_level WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END,
                     i.reported_at""")

    line("3. RESPONDER AVAILABILITY BOARD")
    show("""SELECT r.responder_id AS id, u.full_name AS responder, tm.team_name AS team,
                   r.availability,
                   (SELECT COUNT(*) FROM DISPATCH d WHERE d.responder_id = r.responder_id
                     AND d.status IN ('Assigned','Arrived')) AS active_dispatches
            FROM RESPONDER r
            JOIN USER u ON u.user_id = r.user_id
            JOIN RESPONDER_TEAM tm ON tm.team_id = r.team_id""")

    line("4. DISPATCH LOG WITH RESPONSE TIMES")
    show("""SELECT d.dispatch_id AS id, d.incident_id AS inc, u.full_name AS responder,
                   d.status,
                   ROUND((julianday(d.arrived_at) - julianday(d.assigned_at)) * 24 * 60) AS mins_to_arrive,
                   ROUND((julianday(d.completed_at) - julianday(d.assigned_at)) * 24 * 60) AS mins_to_complete
            FROM DISPATCH d
            JOIN RESPONDER r ON r.responder_id = d.responder_id
            JOIN USER u ON u.user_id = r.user_id
            ORDER BY d.dispatch_id""")

    line("5. AUDIT TRAIL FOR INCIDENT 3 (rule 12)")
    show("""SELECT l.log_id AS id, l.old_status, l.new_status, u.full_name AS changed_by,
                   l.remarks, l.changed_at
            FROM INCIDENT_LOG l JOIN USER u ON u.user_id = l.changed_by
            WHERE l.incident_id = 3 ORDER BY l.log_id""")

    line("6. NOTIFICATIONS SENT (rule 13)")
    show("""SELECT n.notification_id AS id, n.incident_id AS inc, u.full_name AS recipient,
                   n.channel, n.delivery_status, substr(n.message,1,48) AS message
            FROM NOTIFICATION n JOIN USER u ON u.user_id = n.recipient_id
            ORDER BY n.notification_id""")

    line("7. DATE-RANGE REPORT (rule 15): incidents from 2026-11-18 to 2026-11-20")
    show("""SELECT i.incident_id AS id, t.type_name AS type, i.status,
                   l.purok, date(i.reported_at) AS date
            FROM INCIDENT i
            JOIN INCIDENT_TYPE t ON t.type_id = i.type_id
            JOIN LOCATION l ON l.location_id = i.location_id
            WHERE date(i.reported_at) BETWEEN '2026-11-18' AND '2026-11-20'
            ORDER BY i.reported_at""")

    line("8. LIVE RULE DEMONSTRATIONS")
    print("  a) Resident tries to dispatch a responder:")
    try:
        act_as(c, 8)
        c.execute("""INSERT INTO DISPATCH (incident_id, responder_id, dispatched_by, status)
                     VALUES (1, 2, 8, 'Assigned')""")
        print("     ALLOWED (unexpected)")
    except sqlite3.Error as e:
        print("     BLOCKED ->", e)

    print("  b) Dispatcher dispatches an already-busy responder:")
    try:
        act_as(c, 2)
        c.execute("""INSERT INTO DISPATCH (incident_id, responder_id, dispatched_by, status)
                     VALUES (1, 1, 2, 'Assigned')""")
        print("     ALLOWED (unexpected)")
    except sqlite3.Error as e:
        print("     BLOCKED ->", e)

    print("  c) Dispatcher skips a status step (Reported -> Dispatched):")
    try:
        c.execute("UPDATE INCIDENT SET status='Dispatched' WHERE incident_id=1")
        print("     ALLOWED (unexpected)")
    except sqlite3.Error as e:
        print("     BLOCKED ->", e)

    print("  d) Admin deletes an incident record:")
    try:
        act_as(c, 1)
        c.execute("DELETE FROM INCIDENT WHERE incident_id=6")
        print("     ALLOWED (unexpected)")
    except sqlite3.Error as e:
        print("     BLOCKED ->", e)

    print("  e) Valid step: verify incident 1, which also logs the change automatically:")
    act_as(c, 2)
    c.execute("UPDATE INCIDENT SET status='Verified' WHERE incident_id=1")
    c.commit()
    r = c.execute("""SELECT old_status, new_status, changed_by FROM INCIDENT_LOG
                     WHERE incident_id=1 ORDER BY log_id DESC LIMIT 1""").fetchone()
    print(f"     DONE -> {r['old_status']} to {r['new_status']} by user {r['changed_by']}")
    c.close()

    line("9. BUSINESS-RULE TEST SUITE")
    res = subprocess.run([sys.executable, "tests.py"], capture_output=True, text=True)
    print(res.stdout.strip().splitlines()[-1])
    print("\nDemo finished. Rebuild the database with ./build_db.sh at any time.")


if __name__ == "__main__":
    main()
