-- BaseOKB 管理投影表。权威源为 UnifiedInfraBaseOKB/model 与标准化规则数据；
-- 本表由 OKB_BASEOKB_DIR 指向的 BaseOKB 导入器幂等刷新，不手工编辑。

CREATE TABLE IF NOT EXISTS base_okb_types (
  id VARCHAR(128) NOT NULL PRIMARY KEY,
  l2_type VARCHAR(128) NOT NULL,
  l2_name VARCHAR(256) NOT NULL,
  status VARCHAR(16) NOT NULL,
  evidence_basis VARCHAR(32) NOT NULL,
  incident_support_count INT NOT NULL DEFAULT 0,
  candidate_count INT NOT NULL DEFAULT 0,
  rule_count INT NOT NULL DEFAULT 0,
  enabled_count INT NOT NULL DEFAULT 0,
  domains VARCHAR(64) NOT NULL,
  primary_domain VARCHAR(32) NOT NULL,
  source_row_id VARCHAR(128) NOT NULL,
  created_at DATETIME NOT NULL,
  updated_at DATETIME NOT NULL,
  UNIQUE KEY uk_baseokb_type_l2 (l2_type),
  KEY idx_baseokb_type_domain (primary_domain)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS base_okb_rule_mappings (
  id VARCHAR(128) NOT NULL PRIMARY KEY,
  record_uid VARCHAR(128) NOT NULL,
  source_rule_id VARCHAR(64) NOT NULL,
  rule_name VARCHAR(256) NOT NULL,
  domain VARCHAR(32) NOT NULL,
  channel VARCHAR(64) NOT NULL,
  enabled TINYINT(1) NOT NULL,
  candidate_fault_type VARCHAR(256) NOT NULL,
  family_type VARCHAR(256) NOT NULL,
  l2_type VARCHAR(128) NOT NULL,
  baseokb_type_id VARCHAR(128) NOT NULL,
  raw_ref VARCHAR(512) NOT NULL,
  source_row_id VARCHAR(128) NOT NULL,
  created_at DATETIME NOT NULL,
  updated_at DATETIME NOT NULL,
  UNIQUE KEY uk_baseokb_rule_uid (record_uid),
  KEY idx_baseokb_rule_domain (domain),
  KEY idx_baseokb_rule_l2 (l2_type)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS base_okb_relations (
  id VARCHAR(128) NOT NULL PRIMARY KEY,
  relation_id VARCHAR(128) NOT NULL,
  relation_type VARCHAR(16) NOT NULL,
  traversable TINYINT(1) NOT NULL,
  from_type VARCHAR(128) NOT NULL,
  to_type VARCHAR(128) NOT NULL,
  baseokb_from_type_id VARCHAR(128) NOT NULL,
  baseokb_to_type_id VARCHAR(128) NOT NULL,
  conditions TEXT NOT NULL,
  propagation_kind VARCHAR(32) NOT NULL,
  from_object_domain VARCHAR(64) NOT NULL,
  to_object_domain VARCHAR(64) NOT NULL,
  cross_domain_review_basis VARCHAR(512) NOT NULL,
  evidence_basis VARCHAR(32) NOT NULL,
  incident_support_count INT NOT NULL DEFAULT 0,
  source_row_id VARCHAR(128) NOT NULL,
  created_at DATETIME NOT NULL,
  updated_at DATETIME NOT NULL,
  UNIQUE KEY uk_baseokb_relation_id (relation_id),
  KEY idx_baseokb_relation_type (relation_type),
  KEY idx_baseokb_relation_from (from_type),
  KEY idx_baseokb_relation_to (to_type)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS base_okb_scenarios (
  id VARCHAR(128) NOT NULL PRIMARY KEY,
  scenario_id VARCHAR(128) NOT NULL,
  name VARCHAR(256) NOT NULL,
  domain VARCHAR(32) NOT NULL,
  description VARCHAR(512) NOT NULL,
  source_row_id VARCHAR(128) NOT NULL,
  created_at DATETIME NOT NULL,
  updated_at DATETIME NOT NULL,
  UNIQUE KEY uk_baseokb_scenario (scenario_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS base_okb_scenario_relations (
  id VARCHAR(36) NOT NULL PRIMARY KEY,
  baseokb_scenario_id VARCHAR(128) NOT NULL,
  baseokb_relation_id VARCHAR(128) NOT NULL,
  created_at DATETIME NOT NULL,
  UNIQUE KEY uk_baseokb_scenario_relation (baseokb_scenario_id, baseokb_relation_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
