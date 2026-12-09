DROP TRIGGER IF EXISTS baseokb_scenario_proposals_draft_only_update;

DELIMITER $$

CREATE TRIGGER baseokb_scenario_proposals_state_update
BEFORE UPDATE ON baseokb_scenario_proposals
FOR EACH ROW
BEGIN
  IF NOT (OLD.status = 'draft' OR (OLD.status = 'approved' AND NEW.status = 'merged' AND NEW.merged_snapshot_id IS NOT NULL)) THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = 'scenario proposal state transition is not allowed';
  END IF;
END$$

DELIMITER ;
