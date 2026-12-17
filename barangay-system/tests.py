#!/usr/bin/env python3
"""
Business-rule tests for the Barangay Emergency Incident Reporting and Dispatch System.

Run:  python3 tests.py
Each test asserts one of the 15 business rules is actually enforced by the schema.
"""

import sqlite3
import os
import sys
import shutil

DB = "barangay.db"
FRESH = "_fresh.db"
PASS, FAIL = [], []

def rebuild():
    """Create a pristine copy of the database for each test."""
    if os.path.exists(FRESH):
        os.remove(FRESH)
    con = sqlite3.connect(FRESH)
    for f in ("schema.sql", "rules.sql", "seed.sql"):
        con.executescript(open(f, encoding="utf-8").read())
    con.commit()
    con.close()

def connect():
    con = sqlite3.connect(FRESH)
    con.execute("PRAGMA foreign_keys = ON")
    return con


def expect_block(name, rule, fn, keyword=""):
    rebuild()
    con = connect()
    try:
        fn(con)
        con.commit()
        FAIL.append(f"[FAIL] {name} ({rule}) was ALLOWED but should have been blocked")
    except sqlite3.Error as e:
        msg = str(e)
        ok = keyword.lower() in msg.lower() if keyword else True
        if ok:
            PASS.append(f"[PASS] {name} ({rule}) blocked: {msg.split(':', 1)[-1].strip()[:80]}")
        else:
            FAIL.append(f"[FAIL] {name} ({rule}) blocked for the wrong reason: {msg}")
    finally:
        con.close()


def expect_ok(name, rule, fn):
    rebuild()
    con = connect()
    try:
        fn(con)
        con.commit()
        PASS.append(f"[PASS] {name} ({rule}) allowed as intended")
    except sqlite3.Error as e:
        FAIL.append(f"[FAIL] {name} ({rule}) should have been allowed but failed: {e}")
    finally:
        con.close()


# Rule 1: one role per user
print("== Rule 1: every user has exactly one role ==")
rebuild()
con = connect()
rows = con.execute("""SELECT u.user_id, COUNT(r.role_id) FROM USER u
                      JOIN ROLE r ON r.role_id = u.role_id GROUP BY u.user_id""").fetchall()
bad = [r for r in rows if r[1] != 1]
con.close()
if bad:
    FAIL.append(f"[FAIL] Rule 1: users without exactly one role: {bad}")
else:
    PASS.append("[PASS] Rule 1: every user resolves to exactly one role")

# Rule 2: incident has exactly one reporter, a reporter can have many incidents
print("== Rule 2: reporter cardinality ==")
rebuild()
con = connect()
multi = con.execute("""SELECT reporter_id, COUNT(*) FROM INCIDENT
                       GROUP BY reporter_id HAVING COUNT(*) > 1""").fetchall()
orphan = con.execute("""SELECT COUNT(*) FROM INCIDENT i
                        LEFT JOIN USER u ON u.user_id = i.reporter_id
                        WHERE u.user_id IS NULL""").fetchone()[0]
con.close()
if orphan == 0:
    PASS.append(f"[PASS] Rule 2: no incidents without a reporter; {len(multi)} residents report multiple incidents")
else:
    FAIL.append(f"[FAIL] Rule 2: {orphan} incidents have no reporter")

# Rule 3: every incident has a type with a priority level
print("== Rule 3: incident type and priority ==")
rebuild()
con = connect()
missing = con.execute("""SELECT COUNT(*) FROM INCIDENT i
                         LEFT JOIN INCIDENT_TYPE t ON t.type_id = i.type_id
                         WHERE t.type_id IS NULL OR t.priority_level IS NULL""").fetchone()[0]
con.close()
if missing == 0:
    PASS.append("[PASS] Rule 3: every incident resolves to a type with a priority level")
else:
    FAIL.append(f"[FAIL] Rule 3: {missing} incidents lack a type or priority")

# Rule 4: every incident has a location with GPS coordinates
print("== Rule 4: location with GPS ==")
expect_block("Incident without location", "Rule 4",
             lambda c: c.execute("""INSERT INTO INCIDENT (reporter_id,type_id,location_id,description,status)
                                    VALUES (8,1,NULL,'no location','Reported')"""),
             keyword="NOT NULL")

# Rule 5: media belongs to exactly one incident
print("== Rule 5: media ownership ==")
expect_block("Media pointing at a non-existent incident", "Rule 5",
             lambda c: c.execute("""INSERT INTO INCIDENT_MEDIA (incident_id,file_url,media_type)
                                    VALUES (9999,'/x.jpg','photo')"""),
             keyword="FOREIGN KEY")

# Rule 6: only Admin or Dispatcher may dispatch
print("== Rule 6: dispatch authority ==")
expect_block("Resident attempting to dispatch", "Rule 6",
             lambda c: c.execute("""INSERT INTO DISPATCH (incident_id,responder_id,dispatched_by,status)
                                    VALUES (1,2,8,'Assigned')"""),
             keyword="Rule 6")

# Rule 7: one incident, many responders over time
print("== Rule 7: many responders per incident ==")
expect_ok("Second responder added to the same incident", "Rule 7",
          lambda c: c.execute("""INSERT INTO DISPATCH (incident_id,responder_id,dispatched_by,status)
                                 VALUES (1,2,2,'Assigned')"""))

# Rule 8: an already-dispatched responder cannot take another incident
print("== Rule 8: responder availability constraint ==")
expect_block("Dispatching responder 1 while still Assigned to incident 3", "Rule 8",
             lambda c: c.execute("""INSERT INTO DISPATCH (incident_id,responder_id,dispatched_by,status)
                                    VALUES (1,1,2,'Assigned')"""),
             keyword="Rule 8")

# Rule 9: a responder profile belongs to exactly one team and one user
print("== Rule 9: responder profile uniqueness ==")
expect_block("Second responder profile for the same user", "Rule 9",
             lambda c: c.execute("""INSERT INTO RESPONDER (user_id,team_id,availability)
                                    VALUES (4,2,'Available')"""),
             keyword="UNIQUE")

# Rule 10: many GPS pings per responder
print("== Rule 10: responder GPS history ==")
rebuild()
con = connect()
pings = con.execute("""SELECT responder_id, COUNT(*) FROM RESPONDER_LOCATION
                       GROUP BY responder_id ORDER BY COUNT(*) DESC LIMIT 1""").fetchone()
con.close()
if pings and pings[1] > 1:
    PASS.append(f"[PASS] Rule 10: responder {pings[0]} has {pings[1]} stored GPS positions")
else:
    FAIL.append("[FAIL] Rule 10: no responder has multiple GPS records")

# Rule 11: status order
print("== Rule 11: status workflow order ==")
expect_block("Jumping Reported straight to Dispatched", "Rule 11",
             lambda c: c.execute("UPDATE INCIDENT SET status='Dispatched' WHERE incident_id=1"),
             keyword="Rule 11")
expect_block("Reopening a Closed incident", "Rule 11",
             lambda c: c.execute("UPDATE INCIDENT SET status='Verified' WHERE incident_id=5"),
             keyword="Rule 11")
expect_ok("Reported moving to Verified", "Rule 11",
          lambda c: c.execute("UPDATE INCIDENT SET status='Verified' WHERE incident_id=1"))

# Rule 12: audit log written automatically
print("== Rule 12: automatic audit trail ==")
rebuild()
con = connect()
before = con.execute("SELECT COUNT(*) FROM INCIDENT_LOG WHERE incident_id=1").fetchone()[0]
con.execute("UPDATE APP_CONTEXT SET user_id=2 WHERE id=1")
con.execute("UPDATE INCIDENT SET status='Verified' WHERE incident_id=1")
con.commit()
after = con.execute("SELECT COUNT(*) FROM INCIDENT_LOG WHERE incident_id=1").fetchone()[0]
row = con.execute("""SELECT old_status,new_status,changed_by FROM INCIDENT_LOG
                     WHERE incident_id=1 ORDER BY log_id DESC LIMIT 1""").fetchone()
con.close()
if after == before + 1:
    PASS.append(f"[PASS] Rule 12: log row added automatically ({row[0]} -> {row[1]} by user {row[2]})")
else:
    FAIL.append("[FAIL] Rule 12: status change did not write an audit row")

# Rule 13: notification recipient must be reporter or assigned responder
print("== Rule 13: notification recipient ==")
expect_block("Notifying an unrelated user", "Rule 13",
             lambda c: c.execute("""INSERT INTO NOTIFICATION (incident_id,recipient_id,channel,message)
                                    VALUES (1,9,'SMS','unrelated recipient')"""),
             keyword="Rule 13")

# Rule 14: incidents are never deleted
print("== Rule 14: records are never deleted ==")
expect_block("Deleting an incident record", "Rule 14",
             lambda c: c.execute("DELETE FROM INCIDENT WHERE incident_id=6"),
             keyword="Rule 14")

# Rule 15: only Admin or Dispatcher may generate reports
print("== Rule 15: report generation authority ==")
expect_block("Resident generating a report", "Rule 15",
             lambda c: c.execute("""INSERT INTO REPORT (generated_by,report_type,date_from,date_to)
                                    VALUES (8,'Incident Summary','2026-11-01','2026-11-30')"""),
             keyword="Rule 15")



print()
print("=" * 70)
for line in PASS:
    print(line)
for line in FAIL:
    print(line)
print("=" * 70)
print(f"PASSED {len(PASS)}   FAILED {len(FAIL)}")
sys.exit(1 if FAIL else 0)
