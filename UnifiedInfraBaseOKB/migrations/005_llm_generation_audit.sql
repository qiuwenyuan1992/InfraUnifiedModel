CREATE TABLE baseokb_llm_generations (
  generation_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  snapshot_id VARCHAR(128) NOT NULL,
  actor VARCHAR(128) NOT NULL,
  prompt_version VARCHAR(64) NOT NULL,
  model VARCHAR(128) NOT NULL,
  context_sha256 CHAR(64) NOT NULL,
  output_sha256 CHAR(64) NOT NULL,
  prompt TEXT NOT NULL,
  output TEXT NOT NULL,
  proposal_id BIGINT UNSIGNED NULL,
  total_tokens INT UNSIGNED NULL,
  prompt_tokens INT UNSIGNED NULL,
  completion_tokens INT UNSIGNED NULL,
  error TEXT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_baseokb_llm_generations_proposal (proposal_id),
  CONSTRAINT fk_baseokb_llm_generations_snapshot
    FOREIGN KEY (snapshot_id) REFERENCES baseokb_import_snapshots(snapshot_id),
  CONSTRAINT fk_baseokb_llm_generations_proposal
    FOREIGN KEY (proposal_id) REFERENCES baseokb_scenario_proposals(proposal_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
