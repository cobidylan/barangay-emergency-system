-- Barangay Emergency Incident Reporting and Dispatch System
-- SQLite schema matching the 13-table design (ROLE ... REPORT)
-- and the 15 business rules.

PRAGMA foreign_keys = ON;

CREATE TABLE ROLE (
  role_id   INTEGER PRIMARY KEY AUTOINCREMENT,
  role_name TEXT NOT NULL UNIQUE
);

CREATE TABLE USER (
  user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
  role_id       INTEGER NOT NULL REFERENCES ROLE(role_id),
  full_name     TEXT NOT NULL,
  contact_no    TEXT,
  email         TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  status        TEXT NOT NULL DEFAULT 'Active'
);

CREATE TABLE INCIDENT_TYPE (
  type_id        INTEGER PRIMARY KEY AUTOINCREMENT,
  type_name      TEXT NOT NULL UNIQUE,
  priority_level TEXT NOT NULL
);

CREATE TABLE LOCATION (
  location_id INTEGER PRIMARY KEY AUTOINCREMENT,
  latitude    REAL NOT NULL,
  longitude   REAL NOT NULL,
  address     TEXT NOT NULL,
  purok       TEXT
);

CREATE TABLE INCIDENT (
  incident_id INTEGER PRIMARY KEY AUTOINCREMENT,
  reporter_id INTEGER NOT NULL REFERENCES USER(user_id),
  type_id     INTEGER NOT NULL REFERENCES INCIDENT_TYPE(type_id),
  location_id INTEGER NOT NULL REFERENCES LOCATION(location_id),
  description TEXT,
  status      TEXT NOT NULL DEFAULT 'Reported'
               CHECK (status IN ('Reported','Verified','Dispatched','Resolved','Closed','False Alarm')),
  reported_at TEXT NOT NULL DEFAULT (datetime('now')),
  resolved_at TEXT
);

CREATE TABLE INCIDENT_MEDIA (
  media_id    INTEGER PRIMARY KEY AUTOINCREMENT,
  incident_id INTEGER NOT NULL REFERENCES INCIDENT(incident_id),
  file_url    TEXT NOT NULL,
  media_type  TEXT NOT NULL CHECK (media_type IN ('photo','video'))
);

CREATE TABLE INCIDENT_LOG (
  log_id      INTEGER PRIMARY KEY AUTOINCREMENT,
  incident_id INTEGER NOT NULL REFERENCES INCIDENT(incident_id),
  changed_by  INTEGER NOT NULL REFERENCES USER(user_id),
  old_status  TEXT,
  new_status  TEXT NOT NULL,
  remarks     TEXT,
  changed_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE RESPONDER_TEAM (
  team_id   INTEGER PRIMARY KEY AUTOINCREMENT,
  team_name TEXT NOT NULL UNIQUE,
  team_type TEXT NOT NULL
);

CREATE TABLE RESPONDER (
  responder_id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id      INTEGER NOT NULL UNIQUE REFERENCES USER(user_id),
  team_id      INTEGER NOT NULL REFERENCES RESPONDER_TEAM(team_id),
  availability TEXT NOT NULL DEFAULT 'Available'
               CHECK (availability IN ('Available','On Duty','Busy','Off Duty'))
);

CREATE TABLE RESPONDER_LOCATION (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  responder_id INTEGER NOT NULL REFERENCES RESPONDER(responder_id),
  latitude     REAL NOT NULL,
  longitude    REAL NOT NULL,
  recorded_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE DISPATCH (
  dispatch_id   INTEGER PRIMARY KEY AUTOINCREMENT,
  incident_id   INTEGER NOT NULL REFERENCES INCIDENT(incident_id),
  responder_id  INTEGER NOT NULL REFERENCES RESPONDER(responder_id),
  dispatched_by INTEGER NOT NULL REFERENCES USER(user_id),
  status        TEXT NOT NULL DEFAULT 'Assigned'
                CHECK (status IN ('Assigned','Arrived','Completed','Cancelled')),
  assigned_at   TEXT NOT NULL DEFAULT (datetime('now')),
  arrived_at    TEXT,
  completed_at  TEXT
);

CREATE TABLE NOTIFICATION (
  notification_id INTEGER PRIMARY KEY AUTOINCREMENT,
  incident_id     INTEGER NOT NULL REFERENCES INCIDENT(incident_id),
  recipient_id    INTEGER NOT NULL REFERENCES USER(user_id),
  channel         TEXT NOT NULL CHECK (channel IN ('SMS','Push')),
  message         TEXT NOT NULL,
  delivery_status TEXT NOT NULL DEFAULT 'Pending'
                  CHECK (delivery_status IN ('Pending','Sent','Failed')),
  sent_at         TEXT
);

CREATE TABLE REPORT (
  report_id    INTEGER PRIMARY KEY AUTOINCREMENT,
  generated_by INTEGER NOT NULL REFERENCES USER(user_id),
  report_type  TEXT NOT NULL,
  date_from    TEXT NOT NULL,
  date_to      TEXT NOT NULL,
  generated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX idx_incident_status   ON INCIDENT(status);
CREATE INDEX idx_incident_reporter ON INCIDENT(reporter_id);
CREATE INDEX idx_dispatch_incident ON DISPATCH(incident_id);
CREATE INDEX idx_dispatch_active   ON DISPATCH(responder_id, status);
CREATE INDEX idx_log_incident      ON INCIDENT_LOG(incident_id);
CREATE INDEX idx_rloc_responder    ON RESPONDER_LOCATION(responder_id, recorded_at);
