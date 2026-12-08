CREATE TABLE baseokb_review_tasks (
  review_task_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  snapshot_id VARCHAR(128) NOT NULL,
  subject_type ENUM('family','candidate','l2_type','relation','scenario','cross_domain_judgment') NOT NULL,
  subject_id VARCHAR(255) NOT NULL,
  title VARCHAR(255) NOT NULL,
  assigned_reviewer VARCHAR(128) NOT NULL,
  state ENUM('pending','in_review','approved','rejected','blocked','skipped') NOT NULL DEFAULT 'pending',
  lock_version INT UNSIGNED NOT NULL DEFAULT 1,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_baseokb_review_subject (snapshot_id, subject_type, subject_id),
  KEY idx_baseokb_review_tasks_queue (snapshot_id, state, assigned_reviewer),
  CONSTRAINT fk_baseokb_review_tasks_snapshot
    FOREIGN KEY (snapshot_id) REFERENCES baseokb_import_snapshots(snapshot_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE baseokb_review_events (
  review_event_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  review_task_id BIGINT UNSIGNED NOT NULL,
  event_type ENUM('created','started','approved','rejected','blocked','skipped','reopened','assigned') NOT NULL,
  old_state VARCHAR(32) NULL,
  new_state VARCHAR(32) NOT NULL,
  actor VARCHAR(128) NOT NULL,
  rationale TEXT NOT NULL,
  evidence_refs TEXT NOT NULL,
  idempotency_key VARCHAR(128) NOT NULL,
  previous_event_hash CHAR(64) NULL,
  event_hash CHAR(64) NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_baseokb_review_event_idempotency (idempotency_key),
  UNIQUE KEY uq_baseokb_review_event_hash (event_hash),
  KEY idx_baseokb_review_events_task (review_task_id, review_event_id),
  CONSTRAINT fk_baseokb_review_events_task
    FOREIGN KEY (review_task_id) REFERENCES baseokb_review_tasks(review_task_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE baseokb_review_states (
  review_state_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  snapshot_id VARCHAR(128) NOT NULL,
  subject_type ENUM('family','candidate','l2_type','relation','scenario','cross_domain_judgment') NOT NULL,
  subject_id VARCHAR(255) NOT NULL,
  current_state ENUM('pending','in_review','approved','rejected','blocked','skipped') NOT NULL,
  review_round INT UNSIGNED NOT NULL DEFAULT 1,
  initial_review_status VARCHAR(64) NOT NULL,
  reviewed_by VARCHAR(128) NULL,
  reviewed_at TIMESTAMP NULL,
  lock_version INT UNSIGNED NOT NULL DEFAULT 1,
  review_event_head BIGINT UNSIGNED NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_baseokb_review_state_subject (snapshot_id, subject_type, subject_id),
  CONSTRAINT fk_baseokb_review_states_snapshot
    FOREIGN KEY (snapshot_id) REFERENCES baseokb_import_snapshots(snapshot_id),
  CONSTRAINT fk_baseokb_review_states_head
    FOREIGN KEY (review_event_head) REFERENCES baseokb_review_events(review_event_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE baseokb_review_transitions (
  from_state ENUM('pending','in_review','approved','rejected','blocked','skipped') NOT NULL,
  event_type ENUM('created','started','approved','rejected','blocked','skipped','reopened','assigned') NOT NULL,
  to_state ENUM('pending','in_review','approved','rejected','blocked','skipped') NOT NULL,
  PRIMARY KEY (from_state, event_type)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

INSERT INTO baseokb_review_transitions (from_state, event_type, to_state) VALUES
  ('pending', 'started', 'in_review'),
  ('pending', 'created', 'pending'),
  ('pending', 'assigned', 'pending'),
  ('in_review', 'approved', 'approved'),
  ('in_review', 'rejected', 'rejected'),
  ('in_review', 'blocked', 'blocked'),
  ('in_review', 'skipped', 'skipped'),
  ('rejected', 'reopened', 'pending'),
  ('blocked', 'reopened', 'pending');

CREATE TRIGGER baseokb_review_events_no_update
BEFORE UPDATE ON baseokb_review_events
FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'baseokb_review_events is append-only';

CREATE TRIGGER baseokb_review_events_no_delete
BEFORE DELETE ON baseokb_review_events
FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'baseokb_review_events is append-only';
