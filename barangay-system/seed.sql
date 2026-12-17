-- Seed data for the Barangay Emergency Incident Reporting and Dispatch System.
-- Passwords are stored as SHA-256 hashes (demo only; the real system should use bcrypt/Argon2).

INSERT INTO ROLE (role_name) VALUES ('Admin'), ('Dispatcher'), ('Responder'), ('Resident');

-- Users: 1 admin, 2 dispatchers, 4 responders, 3 residents
INSERT INTO USER (role_id, full_name, contact_no, email, password_hash) VALUES
 (1, 'Ana Reyes',        '09170000001', 'admin@brgy.test',       'demo_hash_admin'),
 (2, 'Ben Cruz',         '09170000002', 'dispatcher1@brgy.test', 'demo_hash_disp'),
 (2, 'Cara Lim',         '09170000003', 'dispatcher2@brgy.test', 'demo_hash_disp'),
 (3, 'Dino Santos',      '09170000004', 'resp1@brgy.test',       'demo_hash_resp'),
 (3, 'Ella Gomez',       '09170000005', 'resp2@brgy.test',       'demo_hash_resp'),
 (3, 'Ferdie Tan',       '09170000006', 'resp3@brgy.test',       'demo_hash_resp'),
 (3, 'Gina Uy',          '09170000007', 'resp4@brgy.test',       'demo_hash_resp'),
 (4, 'Hector Villanueva','09170000008', 'resident1@brgy.test',   'demo_hash_res'),
 (4, 'Ivy Ramos',        '09170000009', 'resident2@brgy.test',   'demo_hash_res'),
 (4, 'Jomar Diaz',       '09170000010', 'resident3@brgy.test',   'demo_hash_res');

INSERT INTO INCIDENT_TYPE (type_name, priority_level) VALUES
 ('Fire',                'High'),
 ('Medical Emergency',   'High'),
 ('Crime in Progress',   'High'),
 ('Vehicular Accident',  'Medium'),
 ('Public Disturbance',  'Medium'),
 ('Ordinance Violation', 'Low');

-- Barangay uses purok-level addressing
INSERT INTO LOCATION (latitude, longitude, address, purok) VALUES
 (14.6760, 121.0437, 'Purok 1, Mabini St., Barangay San Isidro', 'Purok 1'),
 (14.6771, 121.0452, 'Purok 2, Rizal Ave., Barangay San Isidro', 'Purok 2'),
 (14.6748, 121.0419, 'Purok 3, Bonifacio St., Barangay San Isidro', 'Purok 3'),
 (14.6783, 121.0468, 'Purok 4, Del Pilar St., Barangay San Isidro', 'Purok 4'),
 (14.6755, 121.0402, 'Purok 5, Luna St., Barangay San Isidro', 'Purok 5');

INSERT INTO RESPONDER_TEAM (team_name, team_type) VALUES
 ('Alpha Medical Team',  'Medical'),
 ('Bravo Fire Team',     'Fire'),
 ('Charlie Security Team','Security');

-- Responders map to user ids 4-7, one profile each (rule 9)
INSERT INTO RESPONDER (user_id, team_id, availability) VALUES
 (4, 1, 'Available'),
 (5, 1, 'Available'),
 (6, 2, 'Available'),
 (7, 3, 'Available');

-- Incidents covering each lifecycle state
INSERT INTO INCIDENT (reporter_id, type_id, location_id, description, status, reported_at) VALUES
 (8, 1, 1, 'Kitchen fire reported at a two-storey residence.', 'Reported',   '2026-11-20 08:15:00'),
 (9, 2, 2, 'Elderly resident collapsed and is unresponsive.', 'Verified',   '2026-11-20 09:40:00'),
 (10,4, 3, 'Motorcycle and tricycle collision, one injured.', 'Dispatched', '2026-11-20 10:05:00'),
 (8, 5, 4, 'Loud argument involving several individuals.',    'Resolved',   '2026-11-19 21:30:00'),
 (9, 6, 5, 'Curfew ordinance violation reported.',            'Closed',     '2026-11-18 23:10:00'),
 (10,5, 2, 'Report of shouting turned out to be a radio.',    'False Alarm','2026-11-19 19:00:00');

INSERT INTO INCIDENT_MEDIA (incident_id, file_url, media_type) VALUES
 (1, '/uploads/incident1_fire.jpg',   'photo'),
 (2, '/uploads/incident2_patient.jpg','photo'),
 (3, '/uploads/incident3_collision.mp4','video');

-- Audit trail for the incidents above (who changed what, and when)
INSERT INTO INCIDENT_LOG (incident_id, changed_by, old_status, new_status, remarks, changed_at) VALUES
 (1, 8, NULL,         'Reported',   'Report submitted by resident.',        '2026-11-20 08:15:00'),
 (2, 8, NULL,         'Reported',   'Report submitted by resident.',        '2026-11-20 09:40:00'),
 (2, 2, 'Reported',   'Verified',   'Verified by phone with the household.','2026-11-20 09:48:00'),
 (3, 10, NULL,        'Reported',   'Report submitted by resident.',        '2026-11-20 10:05:00'),
 (3, 2, 'Reported',   'Verified',   'Verified through barangay tanod.',     '2026-11-20 10:09:00'),
 (3, 2, 'Verified',   'Dispatched', 'Alpha Medical Team dispatched.',        '2026-11-20 10:12:00'),
 (4, 8, NULL,         'Reported',   'Report submitted by resident.',        '2026-11-19 21:30:00'),
 (4, 2, 'Reported',   'Verified',   'Verified by patrol.',                  '2026-11-19 21:40:00'),
 (4, 2, 'Verified',   'Dispatched', 'Charlie Security Team dispatched.',     '2026-11-19 21:44:00'),
 (4, 7, 'Dispatched', 'Resolved',   'Parties separated and advised.',       '2026-11-19 22:20:00'),
 (4, 2, 'Resolved',   'Closed',     'No further action required.',          '2026-11-19 22:30:00'),
 (5, 9, NULL,         'Reported',   'Report submitted by resident.',        '2026-11-18 23:10:00'),
 (5, 2, 'Reported',   'Verified',   'Verified by tanod.',                   '2026-11-18 23:20:00'),
 (5, 2, 'Verified',   'Dispatched', 'Charlie Security Team dispatched.',     '2026-11-18 23:25:00'),
 (5, 7, 'Dispatched', 'Resolved',   'Minors sent home.',                    '2026-11-19 00:05:00'),
 (5, 2, 'Resolved',   'Closed',     'Ordinance case recorded.',             '2026-11-19 00:15:00'),
 (6, 8, NULL,         'Reported',   'Report submitted by resident.',        '2026-11-19 19:00:00'),
 (6, 2, 'Reported',   'False Alarm','Checked the area; noise came from a radio.','2026-11-19 19:20:00');

INSERT INTO DISPATCH (incident_id, responder_id, dispatched_by, status, assigned_at, arrived_at, completed_at) VALUES
 (3, 1, 2, 'Assigned',  '2026-11-20 10:12:00', NULL,                  NULL),
 (4, 4, 2, 'Completed', '2026-11-19 21:44:00', '2026-11-19 21:52:00','2026-11-19 22:20:00'),
 (5, 4, 2, 'Completed', '2026-11-18 23:25:00', '2026-11-18 23:31:00','2026-11-19 00:05:00');

-- Responder GPS pings while on duty
INSERT INTO NOTIFICATION (incident_id, recipient_id, channel, message, delivery_status, sent_at) VALUES
 (1, 8, 'SMS',  'Your report has been received and is awaiting verification.', 'Sent',   '2026-11-20 08:16:00'),
 (2, 9, 'SMS',  'Your report has been verified. A medical team is being assigned.', 'Sent','2026-11-20 09:49:00'),
 (3, 4, 'Push', 'You have been dispatched to incident 3: vehicular accident.', 'Sent',  '2026-11-20 10:12:30'),
 (3, 10,'SMS',  'A responder has been dispatched to your reported incident.', 'Sent',   '2026-11-20 10:13:00'),
 (6, 10, 'SMS', 'Your report was verified as a false alarm. No responders were sent.', 'Sent','2026-11-19 19:21:00');

INSERT INTO RESPONDER_LOCATION (responder_id, latitude, longitude, recorded_at) VALUES
 (1, 14.6752, 121.0421, '2026-11-20 10:10:00'),
 (1, 14.6749, 121.0415, '2026-11-20 10:14:00'),
 (2, 14.6766, 121.0440, '2026-11-20 10:10:00'),
 (3, 14.6779, 121.0460, '2026-11-20 10:10:00'),
 (4, 14.6755, 121.0405, '2026-11-19 21:45:00');

INSERT INTO REPORT (generated_by, report_type, date_from, date_to, generated_at) VALUES
 (2, 'Incident Summary', '2026-11-18', '2026-11-20', '2026-11-20 18:00:00'),
 (1, 'Responder Performance', '2026-11-01', '2026-11-20', '2026-11-20 18:05:00');
