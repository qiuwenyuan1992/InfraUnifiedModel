package repository

import (
	"crypto/sha256"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"

	"UnifiedInfraOKB/internal/model"
	"github.com/go-sql-driver/mysql"
	"gorm.io/gorm"
	"gorm.io/gorm/clause"
)

var ErrGovernanceConflict = errors.New("edge review conflicts with current state")

func governanceTxError(err error) error {
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return ErrNotFound
	}
	var sq interface{ Code() int }
	var my *mysql.MySQLError
	if (errors.As(err, &sq) && (sq.Code()&255 == 5 || sq.Code()&255 == 6)) || (errors.As(err, &my) && (my.Number == 1213 || my.Number == 1205)) {
		return fmt.Errorf("concurrent review: %w", ErrGovernanceConflict)
	}
	return err
}

func lockedEdge(tx *gorm.DB, id string) (*model.CausalRule, error) {
	var e model.CausalRule
	err := tx.Clauses(clause.Locking{Strength: "UPDATE"}).First(&e, "id = ?", id).Error
	return &e, governanceTxError(err)
}

func edgeRevisionRows(tx *gorm.DB, id string) *gorm.DB {
	return tx.Model(&model.Revision{}).Where("entity_type = ? AND entity_id = ?", model.EntityCausalRule, id)
}

// MySQL 初版表的 created_at 仅精确到秒；同秒内应定位链尾，不能靠随机主键分胜负。
func edgeRevisionHeads(tx *gorm.DB, id string) *gorm.DB {
	return edgeRevisionRows(tx, id).Where(`NOT EXISTS (SELECT 1 FROM revisions child WHERE child.entity_id = revisions.entity_id AND child.entity_type = revisions.entity_type AND child.prev_revision_id = revisions.id)`).Order("created_at DESC, id ASC")
}

// 旧数据可能只有修订表，或完全没有修订。后一种基线取内容摘要；读取时绝不写库。
func effectiveEdgeRevision(tx *gorm.DB, e model.CausalRule) (string, error) {
	var latest model.Revision
	q := edgeRevisionHeads(tx, e.ID).Select("id").Limit(1).Find(&latest)
	if q.Error != nil {
		return "", q.Error
	}
	if q.RowsAffected > 0 {
		return latest.ID, nil
	}
	if e.CurrentRevisionID != "" {
		return e.CurrentRevisionID, nil
	}
	data, err := json.Marshal(e)
	if err != nil {
		return "", err
	}
	hash := sha256.Sum256(data)
	return "old-" + hex.EncodeToString(hash[:16]), nil
}

// 锁内只写审批动作允许的列，并将指针与前后快照放在同一事务；旧边只在首次签发时补前态。
func publishEdge(tx *gorm.DB, e *model.CausalRule, changes map[string]interface{}, actor, reason string) (string, error) {
	prev, err := effectiveEdgeRevision(tx, *e)
	if err != nil {
		return "", err
	}
	var n int64
	if err = edgeRevisionRows(tx, e.ID).Where("id = ?", prev).Count(&n).Error; err != nil {
		return "", err
	}
	if n == 0 {
		snapshot, err := json.Marshal(e)
		if err != nil {
			return "", err
		}
		r := model.Revision{ID: prev, EntityID: e.ID, EntityType: model.EntityCausalRule, ChangedBy: actor, Reason: "capture pre-review baseline", ContentSnapshot: string(snapshot), CreatedAt: now()}
		if err = tx.Create(&r).Error; err != nil {
			return "", err
		}
	}
	id := NewID()
	changes["current_revision_id"] = id
	q := tx.Model(&model.CausalRule{}).Where("id = ? AND status = ? AND COALESCE(current_revision_id, '') = ? AND review_flagged = ?", e.ID, e.Status, e.CurrentRevisionID, e.ReviewFlagged).Updates(changes)
	if q.Error != nil {
		return "", q.Error
	}
	if q.RowsAffected != 1 {
		return "", ErrGovernanceConflict
	}
	if err = tx.First(e, "id = ?", e.ID).Error; err != nil {
		return "", err
	}
	snapshot, err := json.Marshal(e)
	if err != nil {
		return "", err
	}
	r := model.Revision{ID: id, EntityID: e.ID, EntityType: model.EntityCausalRule, PrevRevisionID: &prev, ChangedBy: actor, Reason: reason, ContentSnapshot: string(snapshot), CreatedAt: now()}
	return id, tx.Create(&r).Error
}

func (s *Store) EdgeGovernance(id string) (edge *model.CausalRule, proposals []model.EdgeProposal, history []model.Revision, err error) {
	err = s.DB.Transaction(func(tx *gorm.DB) error {
		edge = new(model.CausalRule)
		if err := tx.First(edge, "id = ?", id).Error; err != nil {
			return err
		}
		rev, err := effectiveEdgeRevision(tx, *edge)
		if err != nil {
			return err
		}
		edge.CurrentRevisionID = rev
		if err := tx.Where("edge_id = ?", id).Order("created_at DESC,id DESC").Find(&proposals).Error; err != nil {
			return err
		}
		if err := edgeRevisionRows(tx, id).Order("created_at DESC,id ASC").Find(&history).Error; err != nil {
			return err
		}
		// MySQL 老表时间精度为秒；同秒签发不能依赖随机 ID 排序，还原前驱指针链。
		byID := make(map[string]model.Revision, len(history))
		for _, r := range history {
			byID[r.ID] = r
		}
		ordered := make([]model.Revision, 0, len(history))
		for {
			r, ok := byID[rev]
			if !ok {
				break
			}
			ordered = append(ordered, r)
			delete(byID, rev)
			if r.PrevRevisionID == nil {
				break
			}
			rev = *r.PrevRevisionID
		}
		for _, r := range history {
			if _, ok := byID[r.ID]; ok {
				ordered = append(ordered, r)
			}
		}
		history = ordered
		return nil
	}, &sql.TxOptions{Isolation: sql.LevelRepeatableRead, ReadOnly: true})
	if err != nil {
		return nil, nil, nil, governanceTxError(err)
	}
	return
}

// DecideEdge 对专家直接签发/退回同样使用基线，不修改置信度或证据。
func (s *Store) DecideEdge(edgeID, revisionID, actor string, approve bool) (string, error) {
	var published string
	err := s.DB.Transaction(func(tx *gorm.DB) error {
		e, err := lockedEdge(tx, edgeID)
		if err != nil {
			return err
		}
		base, err := effectiveEdgeRevision(tx, *e)
		if err != nil {
			return err
		}
		if base != revisionID {
			return ErrGovernanceConflict
		}
		status, reason := model.StatusDraft, "expert rejected"
		if approve {
			status, reason = model.StatusCurated, "expert confirmed"
		}
		if e.Status == status && e.ReviewFlagged == !approve {
			return ErrGovernanceConflict
		}
		published, err = publishEdge(tx, e, map[string]interface{}{"status": status, "review_flagged": !approve}, actor, reason)
		return err
	})
	if err != nil {
		return "", governanceTxError(err)
	}
	return published, nil
}

func (s *Store) CreateEdgeProposal(p model.EdgeProposal) (*model.EdgeProposal, error) {
	err := s.DB.Transaction(func(tx *gorm.DB) error {
		e, err := lockedEdge(tx, p.EdgeID)
		if err != nil {
			return err
		}
		base, err := effectiveEdgeRevision(tx, *e)
		if err != nil {
			return err
		}
		if e.Status != model.StatusCurated || e.ReviewFlagged || base != p.BaseRevisionID {
			return ErrGovernanceConflict
		}
		p.ID = NewID()
		p.Status = "pending"
		return tx.Create(&p).Error
	})
	if err != nil {
		return nil, governanceTxError(err)
	}
	return &p, nil
}

func (s *Store) DecideEdgeProposal(edgeID, proposalID, actor, reason string, approve bool) (*model.EdgeProposal, error) {
	var p model.EdgeProposal
	err := s.DB.Transaction(func(tx *gorm.DB) error {
		e, err := lockedEdge(tx, edgeID)
		if err != nil {
			return err
		}
		if err = tx.Clauses(clause.Locking{Strength: "UPDATE"}).First(&p, "id = ? AND edge_id = ?", proposalID, edgeID).Error; err != nil {
			return err
		}
		if p.Status != "pending" {
			return ErrGovernanceConflict
		}
		p.Status = "rejected"
		p.ReviewedBy = actor
		p.ReviewReason = reason
		if approve {
			base, err := effectiveEdgeRevision(tx, *e)
			if err != nil {
				return err
			}
			if e.Status != model.StatusCurated || e.ReviewFlagged || base != p.BaseRevisionID {
				return ErrGovernanceConflict
			}
			p.Status = "approved"
			p.PublishedRevisionID, err = publishEdge(tx, e, map[string]interface{}{"conditions": p.Conditions, "time_constraints": p.TimeConstraints}, actor, p.Reason)
			if err != nil {
				return err
			}
		}
		q := tx.Model(&p).Where("status = ?", "pending").Updates(map[string]interface{}{"status": p.Status, "reviewed_by": actor, "review_reason": reason, "published_revision_id": p.PublishedRevisionID})
		if q.Error != nil {
			return q.Error
		}
		if q.RowsAffected != 1 {
			return ErrGovernanceConflict
		}
		return nil
	})
	if err != nil {
		return nil, governanceTxError(err)
	}
	return &p, nil
}
