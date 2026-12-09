ALTER TABLE baseokb_review_tasks
  MODIFY subject_type ENUM('family','candidate','l2_type','relation','scenario','scenario_proposal','cross_domain_judgment') NOT NULL;

ALTER TABLE baseokb_review_states
  MODIFY subject_type ENUM('family','candidate','l2_type','relation','scenario','scenario_proposal','cross_domain_judgment') NOT NULL;

CREATE TABLE baseokb_scenario_proposals (
  proposal_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  source_snapshot_id VARCHAR(128) NOT NULL,
  base_scenario_id VARCHAR(255) NULL,
  scenario_id VARCHAR(255) NOT NULL,
  name VARCHAR(255) NOT NULL,
  description TEXT NOT NULL,
  involved_types TEXT NOT NULL,
  relation_ids TEXT NOT NULL,
  origin ENUM('expert','ai') NOT NULL DEFAULT 'expert',
  status ENUM('draft','in_review','approved','rejected','merged') NOT NULL DEFAULT 'draft',
  validation_status ENUM('pass','warning','fail') NOT NULL DEFAULT 'fail',
  validation_errors TEXT NOT NULL,
  created_by VARCHAR(128) NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_by VARCHAR(128) NULL,
  updated_at TIMESTAMP NULL ON UPDATE CURRENT_TIMESTAMP,
  submitted_by VARCHAR(128) NULL,
  submitted_at TIMESTAMP NULL,
  merged_snapshot_id VARCHAR(128) NULL,
  lock_version INT UNSIGNED NOT NULL DEFAULT 1,
  UNIQUE KEY uq_baseokb_scenario_proposal_live (source_snapshot_id, scenario_id, status, proposal_id),
  KEY idx_baseokb_scenario_proposals_base (source_snapshot_id, base_scenario_id, status),
  KEY idx_baseokb_scenario_proposals_status (source_snapshot_id, status, proposal_id),
  KEY idx_baseokb_scenario_proposals_lock (proposal_id, lock_version),
  CONSTRAINT fk_baseokb_scenario_proposals_snapshot
    FOREIGN KEY (source_snapshot_id) REFERENCES baseokb_import_snapshots(snapshot_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

DELIMITER $$

CREATE TRIGGER baseokb_scenario_proposals_draft_only_update
BEFORE UPDATE ON baseokb_scenario_proposals
FOR EACH ROW
BEGIN
  IF OLD.status <> 'draft' THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = 'only draft scenario proposals can be modified';
  END IF;
END$$
DELIMITER ;
