DELIMITER $$

CREATE PROCEDURE baseokb_assert_review_transition(
  IN p_review_task_id BIGINT UNSIGNED,
  IN p_expected_state VARCHAR(32),
  IN p_expected_lock_version INT UNSIGNED
)
BEGIN
  DECLARE v_state VARCHAR(32);
  DECLARE v_lock_version INT UNSIGNED;

  SELECT state, lock_version INTO v_state, v_lock_version
  FROM baseokb_review_tasks
  WHERE review_task_id = p_review_task_id
  FOR UPDATE;

  IF v_state IS NULL OR v_state <> p_expected_state OR v_lock_version <> p_expected_lock_version THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'review task lock version mismatch';
  END IF;
END $$

CREATE PROCEDURE baseokb_assert_one_affected_row(IN p_affected_rows INT)
BEGIN
  IF p_affected_rows <> 1 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'review transition affected row count mismatch';
  END IF;
END $$

DELIMITER ;
