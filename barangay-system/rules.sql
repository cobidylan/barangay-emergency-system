-- Triggers enforcing the business rules that a CHECK constraint cannot express.
PRAGMA foreign_keys = ON;

-- Rule 11: status must move in order Reported -> Verified -> Dispatched -> Resolved -> Closed,
-- with False Alarm allowed only as the closing state from Reported or Verified.
CREATE TRIGGER trg_incident_status_order
BEFORE UPDATE OF status ON INCIDENT
FOR EACH ROW
WHEN OLD.status <> NEW.status
BEGIN
  SELECT CASE
    WHEN OLD.status = 'Reported'   AND NEW.status NOT IN ('Verified','False Alarm')
      THEN RAISE(ABORT, 'Rule 11: Reported may only move to Verified or False Alarm')
    WHEN OLD.status = 'Verified'   AND NEW.status NOT IN ('Dispatched','False Alarm')
      THEN RAISE(ABORT, 'Rule 11: Verified may only move to Dispatched or False Alarm')
    WHEN OLD.status = 'Dispatched' AND NEW.status NOT IN ('Resolved')
      THEN RAISE(ABORT, 'Rule 11: Dispatched may only move to Resolved')
    WHEN OLD.status = 'Resolved'   AND NEW.status NOT IN ('Closed')
      THEN RAISE(ABORT, 'Rule 11: Resolved may only move to Closed')
    WHEN OLD.status IN ('Closed','False Alarm')
      THEN RAISE(ABORT, 'Rule 11: a closed incident is final and is never reopened (rule 14)')
  END;
END;

-- Rule 12: every status change writes an audit row automatically.
-- The acting user is supplied by the application in APP_CONTEXT before each write.
CREATE TABLE APP_CONTEXT (
  id       INTEGER PRIMARY KEY CHECK (id = 1),
  user_id  INTEGER
);
INSERT INTO APP_CONTEXT (id, user_id) VALUES (1, 1);  -- acting user; app updates this per request

CREATE TRIGGER trg_incident_log_status
AFTER UPDATE OF status ON INCIDENT
FOR EACH ROW
WHEN OLD.status <> NEW.status
BEGIN
  INSERT INTO INCIDENT_LOG (incident_id, changed_by, old_status, new_status, changed_at)
  VALUES (NEW.incident_id,
          (SELECT user_id FROM APP_CONTEXT WHERE id = 1),
          OLD.status, NEW.status, datetime('now'));
END;

-- Rule 14: incident records are never deleted.
CREATE TRIGGER trg_incident_no_delete
BEFORE DELETE ON INCIDENT
FOR EACH ROW
BEGIN
  SELECT RAISE(ABORT, 'Rule 14: incident records are never deleted; close invalid reports as False Alarm');
END;

-- Rules 6 and 8: only an Admin or Dispatcher may dispatch, and a responder who is
-- already dispatched cannot take another incident until the current one is completed.
CREATE TRIGGER trg_dispatch_rules
BEFORE INSERT ON DISPATCH
FOR EACH ROW
BEGIN
  SELECT CASE
    WHEN (SELECT r.role_name FROM USER u JOIN ROLE r ON r.role_id = u.role_id
          WHERE u.user_id = NEW.dispatched_by) NOT IN ('Admin','Dispatcher')
      THEN RAISE(ABORT, 'Rule 6: only an Admin or Dispatcher may assign responders')
    WHEN EXISTS (SELECT 1 FROM DISPATCH d
                 WHERE d.responder_id = NEW.responder_id
                   AND d.status IN ('Assigned','Arrived'))
      THEN RAISE(ABORT, 'Rule 8: responder is already dispatched and must complete the current incident first')
  END;
END;

-- Rules 6 and 8 also hold when a dispatch is moved back to an active state.
CREATE TRIGGER trg_dispatch_reactivate
BEFORE UPDATE OF status ON DISPATCH
FOR EACH ROW
WHEN NEW.status IN ('Assigned','Arrived') AND OLD.status IN ('Completed','Cancelled')
BEGIN
  SELECT CASE
    WHEN EXISTS (SELECT 1 FROM DISPATCH d
                 WHERE d.responder_id = NEW.responder_id
                   AND d.dispatch_id <> NEW.dispatch_id
                   AND d.status IN ('Assigned','Arrived'))
      THEN RAISE(ABORT, 'Rule 8: responder is already dispatched to another active incident')
  END;
END;

-- Rule 15: only an Admin or Dispatcher may generate a report.
CREATE TRIGGER trg_report_role
BEFORE INSERT ON REPORT
FOR EACH ROW
BEGIN
  SELECT CASE
    WHEN (SELECT r.role_name FROM USER u JOIN ROLE r ON r.role_id = u.role_id
          WHERE u.user_id = NEW.generated_by) NOT IN ('Admin','Dispatcher')
      THEN RAISE(ABORT, 'Rule 15: only an Admin or Dispatcher may generate reports')
  END;
END;

-- Rule 13: notifications go only to the reporter of that incident or to assigned responders.
CREATE TRIGGER trg_notification_recipient
BEFORE INSERT ON NOTIFICATION
FOR EACH ROW
BEGIN
  SELECT CASE
    WHEN NEW.recipient_id <> (SELECT reporter_id FROM INCIDENT WHERE incident_id = NEW.incident_id)
     AND NEW.recipient_id NOT IN (
           SELECT r.user_id FROM DISPATCH d JOIN RESPONDER r ON r.responder_id = d.responder_id
           WHERE d.incident_id = NEW.incident_id)
      THEN RAISE(ABORT, 'Rule 13: recipient must be the reporter or a responder assigned to this incident')
  END;
END;
