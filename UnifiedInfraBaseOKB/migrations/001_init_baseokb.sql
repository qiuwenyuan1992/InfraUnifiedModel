CREATE TABLE baseokb_schema_migrations (
  version VARCHAR(64) PRIMARY KEY,
  name VARCHAR(255) NOT NULL,
  checksum CHAR(64) NOT NULL,
  applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE baseokb_model_versions (
  model_version VARCHAR(64) PRIMARY KEY,
  description VARCHAR(512) NOT NULL DEFAULT '',
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE baseokb_import_snapshots (
  snapshot_id VARCHAR(128) PRIMARY KEY,
  model_version VARCHAR(64) NOT NULL,
  source_manifest_hash CHAR(64) NOT NULL,
  status ENUM('ready','importing','imported','failed') NOT NULL DEFAULT 'ready',
  importer_version VARCHAR(64) NOT NULL,
  imported_at TIMESTAMP NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_baseokb_snapshot_model
    FOREIGN KEY (model_version) REFERENCES baseokb_model_versions(model_version),
  KEY idx_baseokb_snapshot_manifest (source_manifest_hash)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE baseokb_import_files (
  import_file_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  snapshot_id VARCHAR(128) NOT NULL,
  file_name VARCHAR(255) NOT NULL,
  sha256 CHAR(64) NOT NULL,
  row_count BIGINT UNSIGNED NOT NULL,
  UNIQUE KEY uq_baseokb_import_files (snapshot_id, file_name),
  CONSTRAINT fk_baseokb_import_files_snapshot
    FOREIGN KEY (snapshot_id) REFERENCES baseokb_import_snapshots(snapshot_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE baseokb_l2_types (
  l2_type_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  snapshot_id VARCHAR(128) NOT NULL,
  l2_type VARCHAR(255) NOT NULL,
  l2_name VARCHAR(255) NOT NULL,
  status VARCHAR(32) NOT NULL,
  evidence_basis VARCHAR(64) NOT NULL,
  incident_support_count INT UNSIGNED NOT NULL DEFAULT 0,
  candidate_count INT UNSIGNED NOT NULL DEFAULT 0,
  rule_count INT UNSIGNED NOT NULL DEFAULT 0,
  enabled_count INT UNSIGNED NOT NULL DEFAULT 0,
  domains VARCHAR(255) NOT NULL,
  candidate_types TEXT NOT NULL,
  candidate_fault_state_distribution TEXT NOT NULL,
  UNIQUE KEY uq_baseokb_l2_type (snapshot_id, l2_type),
  CONSTRAINT fk_baseokb_l2_types_snapshot
    FOREIGN KEY (snapshot_id) REFERENCES baseokb_import_snapshots(snapshot_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE baseokb_candidates (
  candidate_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  snapshot_id VARCHAR(128) NOT NULL,
  domain VARCHAR(64) NOT NULL,
  candidate_fault_type VARCHAR(255) NOT NULL,
  family_type VARCHAR(255) NOT NULL,
  candidate_fault_state VARCHAR(64) NOT NULL,
  rule_count INT UNSIGNED NOT NULL,
  enabled_count INT UNSIGNED NOT NULL,
  l2_decision VARCHAR(64) NOT NULL,
  l2_type VARCHAR(255) NULL,
  hold_reason TEXT NULL,
  status VARCHAR(64) NOT NULL,
  UNIQUE KEY uq_baseokb_candidate (snapshot_id, candidate_fault_type),
  KEY idx_baseokb_candidate_l2 (snapshot_id, l2_type),
  CONSTRAINT fk_baseokb_candidates_snapshot
    FOREIGN KEY (snapshot_id) REFERENCES baseokb_import_snapshots(snapshot_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE baseokb_families (
  family_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  snapshot_id VARCHAR(128) NOT NULL,
  domain VARCHAR(64) NOT NULL,
  family_type VARCHAR(255) NOT NULL,
  family_name VARCHAR(255) NOT NULL,
  fault_description TEXT NOT NULL,
  discriminator TEXT NOT NULL,
  rule_count INT UNSIGNED NOT NULL,
  enabled_count INT UNSIGNED NOT NULL,
  max_severity_normalized VARCHAR(32) NOT NULL,
  confidence VARCHAR(32) NOT NULL,
  review_status VARCHAR(32) NOT NULL,
  review_order INT UNSIGNED NOT NULL,
  fault_domain VARCHAR(64) NOT NULL DEFAULT '',
  cross_domain_refs TEXT NOT NULL,
  cross_domain_rule_count INT UNSIGNED NOT NULL DEFAULT 0,
  candidate_types TEXT NOT NULL,
  example_rules TEXT NOT NULL,
  UNIQUE KEY uq_baseokb_family (snapshot_id, family_type),
  CONSTRAINT fk_baseokb_families_snapshot
    FOREIGN KEY (snapshot_id) REFERENCES baseokb_import_snapshots(snapshot_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE baseokb_family_candidates (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  snapshot_id VARCHAR(128) NOT NULL,
  family_type VARCHAR(255) NOT NULL,
  candidate_fault_type VARCHAR(255) NOT NULL,
  UNIQUE KEY uq_baseokb_family_candidate (snapshot_id, family_type, candidate_fault_type),
  CONSTRAINT fk_baseokb_family_candidates_snapshot
    FOREIGN KEY (snapshot_id) REFERENCES baseokb_import_snapshots(snapshot_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE baseokb_alert_rules (
  alert_rule_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  snapshot_id VARCHAR(128) NOT NULL,
  record_uid VARCHAR(255) NOT NULL,
  source_rule_id VARCHAR(128) NOT NULL,
  rule_name VARCHAR(512) NOT NULL,
  domain VARCHAR(64) NOT NULL,
  channel VARCHAR(128) NOT NULL,
  enabled BOOLEAN NOT NULL,
  candidate_fault_type VARCHAR(255) NOT NULL,
  family_type VARCHAR(255) NOT NULL,
  l2_type VARCHAR(255) NOT NULL,
  semantic_role VARCHAR(64) NOT NULL,
  scenario_ids TEXT NOT NULL,
  relation_ids TEXT NOT NULL,
  relation_conditions TEXT NOT NULL,
  evidence_basis VARCHAR(64) NOT NULL,
  incident_support_count INT UNSIGNED NOT NULL DEFAULT 0,
  raw_ref TEXT NOT NULL,
  UNIQUE KEY uq_baseokb_alert_rule (snapshot_id, record_uid),
  KEY idx_baseokb_alert_rules_l2 (snapshot_id, l2_type),
  CONSTRAINT fk_baseokb_alert_rules_snapshot
    FOREIGN KEY (snapshot_id) REFERENCES baseokb_import_snapshots(snapshot_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE baseokb_conditions (
  condition_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  snapshot_id VARCHAR(128) NOT NULL,
  condition_key VARCHAR(255) NOT NULL,
  condition_type VARCHAR(64) NOT NULL,
  evidence_required TEXT NOT NULL,
  evaluation_mode VARCHAR(64) NOT NULL,
  default_evaluation VARCHAR(64) NOT NULL,
  UNIQUE KEY uq_baseokb_condition (snapshot_id, condition_key),
  CONSTRAINT fk_baseokb_conditions_snapshot
    FOREIGN KEY (snapshot_id) REFERENCES baseokb_import_snapshots(snapshot_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE baseokb_relations (
  relation_db_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  snapshot_id VARCHAR(128) NOT NULL,
  relation_id VARCHAR(255) NOT NULL,
  relation_type VARCHAR(32) NOT NULL,
  from_type VARCHAR(255) NOT NULL,
  to_type VARCHAR(255) NOT NULL,
  traversable BOOLEAN NOT NULL,
  evidence_basis VARCHAR(64) NOT NULL,
  incident_support_count INT UNSIGNED NOT NULL DEFAULT 0,
  UNIQUE KEY uq_baseokb_relation (snapshot_id, relation_id),
  CONSTRAINT fk_baseokb_relations_snapshot
    FOREIGN KEY (snapshot_id) REFERENCES baseokb_import_snapshots(snapshot_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE baseokb_relation_conditions (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  snapshot_id VARCHAR(128) NOT NULL,
  relation_id VARCHAR(255) NOT NULL,
  condition_key VARCHAR(255) NOT NULL,
  expected_result TEXT NOT NULL,
  UNIQUE KEY uq_baseokb_relation_condition (snapshot_id, relation_id, condition_key),
  CONSTRAINT fk_baseokb_relation_conditions_snapshot
    FOREIGN KEY (snapshot_id) REFERENCES baseokb_import_snapshots(snapshot_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE baseokb_scenarios (
  scenario_db_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  snapshot_id VARCHAR(128) NOT NULL,
  scenario_id VARCHAR(255) NOT NULL,
  name VARCHAR(255) NOT NULL,
  description TEXT NOT NULL,
  UNIQUE KEY uq_baseokb_scenario (snapshot_id, scenario_id),
  CONSTRAINT fk_baseokb_scenarios_snapshot
    FOREIGN KEY (snapshot_id) REFERENCES baseokb_import_snapshots(snapshot_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE baseokb_scenario_types (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  snapshot_id VARCHAR(128) NOT NULL,
  scenario_id VARCHAR(255) NOT NULL,
  l2_type VARCHAR(255) NOT NULL,
  UNIQUE KEY uq_baseokb_scenario_type (snapshot_id, scenario_id, l2_type),
  CONSTRAINT fk_baseokb_scenario_types_snapshot
    FOREIGN KEY (snapshot_id) REFERENCES baseokb_import_snapshots(snapshot_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE baseokb_scenario_relations (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  snapshot_id VARCHAR(128) NOT NULL,
  scenario_id VARCHAR(255) NOT NULL,
  relation_id VARCHAR(255) NOT NULL,
  UNIQUE KEY uq_baseokb_scenario_relation (snapshot_id, scenario_id, relation_id),
  CONSTRAINT fk_baseokb_scenario_relations_snapshot
    FOREIGN KEY (snapshot_id) REFERENCES baseokb_import_snapshots(snapshot_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE baseokb_cross_domain_judgments (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  snapshot_id VARCHAR(128) NOT NULL,
  relation_id VARCHAR(255) NOT NULL,
  propagation_kind VARCHAR(64) NOT NULL,
  from_object_domain VARCHAR(128) NOT NULL,
  to_object_domain VARCHAR(128) NOT NULL,
  scope_judgment TEXT NOT NULL,
  review_basis TEXT NOT NULL,
  UNIQUE KEY uq_baseokb_cross_domain (snapshot_id, relation_id),
  CONSTRAINT fk_baseokb_cross_domain_snapshot
    FOREIGN KEY (snapshot_id) REFERENCES baseokb_import_snapshots(snapshot_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
