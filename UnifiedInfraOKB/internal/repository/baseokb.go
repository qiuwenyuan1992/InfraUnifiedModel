package repository

import (
	"errors"

	"gorm.io/gorm"
	"gorm.io/gorm/clause"

	"UnifiedInfraOKB/internal/model"
)

func upsertBaseOKBRow[T any](db *gorm.DB, key string, keyField string, row *T, equal func(existing T) bool) (created, changed bool, err error) {
	var existing T
	err = db.Where(keyField+" = ?", key).First(&existing).Error
	if err == nil {
		if equal(existing) {
			*row = existing
			return false, false, nil
		}
		update := *row
		if err = db.Model(&existing).Select("*").Updates(&update).Error; err != nil {
			return false, false, err
		}
		*row = existing
		return false, true, nil
	}
	if !errors.Is(err, gorm.ErrRecordNotFound) {
		return false, false, err
	}
	if err = db.Create(row).Error; err != nil {
		return false, false, err
	}
	return true, false, nil
}

func (s *Store) UpsertBaseOKBType(row *model.BaseOKBType) (created, changed bool, err error) {
	return upsertBaseOKBRow(s.DB, row.L2Type, "l2_type", row, func(existing model.BaseOKBType) bool {
		return existing.ID == row.ID
	})
}

func (s *Store) UpsertBaseOKBRuleMapping(row *model.BaseOKBRuleMapping) (created, changed bool, err error) {
	return upsertBaseOKBRow(s.DB, row.RecordUID, "record_uid", row, func(existing model.BaseOKBRuleMapping) bool {
		return existing.ID == row.ID
	})
}

func (s *Store) UpsertBaseOKBRelation(row *model.BaseOKBRelation) (created, changed bool, err error) {
	return upsertBaseOKBRow(s.DB, row.RelationID, "relation_id", row, func(existing model.BaseOKBRelation) bool {
		return existing.ID == row.ID
	})
}

func (s *Store) UpsertBaseOKBScenario(row *model.BaseOKBScenario) (created, changed bool, err error) {
	return upsertBaseOKBRow(s.DB, row.ScenarioID, "scenario_id", row, func(existing model.BaseOKBScenario) bool {
		return existing.ID == row.ID
	})
}

func (s *Store) AddBaseOKBScenarioRelation(row *model.BaseOKBScenarioRelation) error {
	row.ID = NewID()
	row.CreatedAt = now()
	return s.DB.Clauses(clause.OnConflict{DoNothing: true}).Create(row).Error
}

func (s *Store) ListBaseOKBTypes(domain, q string, limit, offset int) ([]model.BaseOKBType, int64, error) {
	tx := s.DB.Model(&model.BaseOKBType{})
	if domain != "" {
		tx = tx.Where("domains LIKE ?", "%"+domain+"%")
	}
	if q != "" {
		tx = tx.Where("l2_type LIKE ? OR l2_name LIKE ?", "%"+q+"%", "%"+q+"%")
	}
	var total int64
	if err := tx.Count(&total).Error; err != nil {
		return nil, 0, err
	}
	var rows []model.BaseOKBType
	err := tx.Order("l2_type ASC").Limit(normalizeLimit(limit)).Offset(normalizeOffset(offset)).Find(&rows).Error
	return rows, total, err
}

func (s *Store) ListBaseOKBRules(domain, l2Type, q string, enabled string, limit, offset int) ([]model.BaseOKBRuleMapping, int64, error) {
	tx := s.DB.Model(&model.BaseOKBRuleMapping{})
	if domain != "" {
		tx = tx.Where("domain = ?", domain)
	}
	if l2Type != "" {
		tx = tx.Where("l2_type = ?", l2Type)
	}
	if enabled == "true" || enabled == "false" {
		tx = tx.Where("enabled = ?", enabled == "true")
	}
	if q != "" {
		tx = tx.Where("record_uid LIKE ? OR rule_name LIKE ? OR candidate_fault_type LIKE ? OR family_type LIKE ?", "%"+q+"%", "%"+q+"%", "%"+q+"%", "%"+q+"%")
	}
	var total int64
	if err := tx.Count(&total).Error; err != nil {
		return nil, 0, err
	}
	var rows []model.BaseOKBRuleMapping
	err := tx.Order("domain ASC, rule_name ASC").Limit(normalizeLimit(limit)).Offset(normalizeOffset(offset)).Find(&rows).Error
	return rows, total, err
}

func (s *Store) ListBaseOKBScenarios(q string, limit, offset int) ([]model.BaseOKBScenario, int64, error) {
	tx := s.DB.Model(&model.BaseOKBScenario{})
	if q != "" {
		tx = tx.Where("scenario_id LIKE ? OR name LIKE ? OR description LIKE ?", "%"+q+"%", "%"+q+"%", "%"+q+"%")
	}
	var total int64
	if err := tx.Count(&total).Error; err != nil {
		return nil, 0, err
	}
	var rows []model.BaseOKBScenario
	err := tx.Order("scenario_id ASC").Limit(normalizeLimit(limit)).Offset(normalizeOffset(offset)).Find(&rows).Error
	return rows, total, err
}

func (s *Store) ListBaseOKBRelations(q, relationType, propagationKind string, limit, offset int) ([]model.BaseOKBRelation, int64, error) {
	tx := s.DB.Model(&model.BaseOKBRelation{})
	if relationType != "" {
		tx = tx.Where("relation_type = ?", relationType)
	}
	if propagationKind != "" {
		tx = tx.Where("propagation_kind = ?", propagationKind)
	}
	if q != "" {
		tx = tx.Where("relation_id LIKE ? OR from_type LIKE ? OR to_type LIKE ?", "%"+q+"%", "%"+q+"%", "%"+q+"%")
	}
	var total int64
	if err := tx.Count(&total).Error; err != nil {
		return nil, 0, err
	}
	var rows []model.BaseOKBRelation
	err := tx.Order("relation_id ASC").Limit(normalizeLimit(limit)).Offset(normalizeOffset(offset)).Find(&rows).Error
	return rows, total, err
}

func (s *Store) BaseOKBScenarioRelations() ([]model.BaseOKBScenarioRelation, error) {
	var rows []model.BaseOKBScenarioRelation
	err := s.DB.Find(&rows).Error
	return rows, err
}

func normalizeLimit(limit int) int {
	if limit <= 0 {
		return 50
	}
	if limit > 200 {
		return 200
	}
	return limit
}

func normalizeOffset(offset int) int {
	if offset < 0 {
		return 0
	}
	return offset
}
