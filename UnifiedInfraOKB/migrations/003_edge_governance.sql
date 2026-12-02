-- MySQL：仅新增治理表，不扫描、回填或发布已有关系。
-- 恢复：回退应用即可保留审计记录，无需删除表。
CREATE TABLE IF NOT EXISTS edge_proposals (
  id VARCHAR(36) NOT NULL PRIMARY KEY,
  edge_id VARCHAR(36) NOT NULL,
  base_revision_id VARCHAR(36) NOT NULL,
  conditions TEXT NOT NULL,
  time_constraints TEXT NOT NULL,
  reason VARCHAR(512) NOT NULL,
  status VARCHAR(16) NOT NULL,
  changed_by VARCHAR(128) NOT NULL,
  reviewed_by VARCHAR(128),
  review_reason VARCHAR(512),
  published_revision_id VARCHAR(36),
  created_at DATETIME(3) NOT NULL,
  updated_at DATETIME(3) NOT NULL,
  KEY idx_edge_proposals_edge_id (edge_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS edge_approval_batches (
  id VARCHAR(128) NOT NULL PRIMARY KEY,
  request_hash VARCHAR(64) NOT NULL,
  changed_by VARCHAR(128) NOT NULL,
  item_count INT NOT NULL,
  created_at DATETIME(3) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
