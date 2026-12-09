CREATE TABLE IF NOT EXISTS baseokb_llm_generation_messages (
  message_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  generation_id BIGINT UNSIGNED NOT NULL,
  role ENUM('system', 'user', 'assistant') NOT NULL,
  content TEXT NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_baseokb_llm_messages_generation (generation_id),
  CONSTRAINT fk_baseokb_llm_messages_generation
    FOREIGN KEY (generation_id) REFERENCES baseokb_llm_generations(generation_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
