package repository

import (
	"crypto/sha256"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"errors"
	"sort"

	"UnifiedInfraOKB/internal/model"
	"github.com/go-sql-driver/mysql"
	"gorm.io/gorm"
)

type BatchItem struct {
	EdgeID     string `json:"edge_id"`
	RevisionID string `json:"revision_id"`
}

// PendingEdges 在同一读事务中解析基线；不持久化旧边的虚拟修订指针。
func (s *Store) PendingEdges() ([]model.CausalRule, error) {
	var edges []model.CausalRule
	err := s.DB.Transaction(func(tx *gorm.DB) error {
		if err := tx.Where("status = ? AND review_flagged = ?", model.StatusDraft, false).Order("id ASC").Find(&edges).Error; err != nil {
			return err
		}
		for i := range edges {
			rev, err := effectiveEdgeRevision(tx, edges[i])
			if err != nil {
				return err
			}
			edges[i].CurrentRevisionID = rev
		}
		return nil
	}, &sql.TxOptions{Isolation: sql.LevelRepeatableRead, ReadOnly: true})
	if err != nil {
		return nil, governanceTxError(err)
	}
	return edges, nil
}

// 普通 INSERT 区分首占和重放；不能依赖 MySQL 空更新的 RowsAffected（受 clientFoundRows 影响）。
func batchKeyExists(err error) bool {
	if errors.Is(err, gorm.ErrDuplicatedKey) {
		return true
	}
	var my *mysql.MySQLError
	if errors.As(err, &my) {
		return my.Number == 1062
	}
	var sq interface{ Code() int }
	return errors.As(err, &sq) && (sq.Code() == 1555 || sq.Code() == 2067) // SQLITE_CONSTRAINT_PRIMARYKEY / UNIQUE
}

func (s *Store) ApproveEdgeBatch(batchID string, items []BatchItem, actor string) (approved, already int, err error) {
	ordered := append([]BatchItem(nil), items...)
	sort.Slice(ordered, func(i, j int) bool {
		if ordered[i].EdgeID != ordered[j].EdgeID {
			return ordered[i].EdgeID < ordered[j].EdgeID
		}
		return ordered[i].RevisionID < ordered[j].RevisionID
	})
	payload, err := json.Marshal(ordered)
	if err != nil {
		return 0, 0, err
	}
	digest := sha256.Sum256(payload)
	batch := model.EdgeApprovalBatch{ID: batchID, RequestHash: hex.EncodeToString(digest[:]), ChangedBy: actor, ItemCount: len(ordered), CreatedAt: now()}
	err = s.DB.Transaction(func(tx *gorm.DB) error {
		// 首条 SQL 即占据唯一键。相同批次的并发写入必须等待首次事务提交或回滚。
		if err := tx.Create(&batch).Error; err != nil {
			if !batchKeyExists(err) {
				return err
			}
			var prev model.EdgeApprovalBatch
			if err := tx.First(&prev, "id = ?", batchID).Error; err != nil {
				return err
			}
			if prev.RequestHash != batch.RequestHash || prev.ChangedBy != actor || prev.ItemCount != len(ordered) {
				return ErrGovernanceConflict
			}
			already = prev.ItemCount
			return nil
		}
		for _, item := range ordered {
			edge, err := lockedEdge(tx, item.EdgeID)
			if errors.Is(err, ErrNotFound) {
				return ErrGovernanceConflict
			} // 预览后被删除同样使批次失效
			if err != nil {
				return err
			}
			if edge.Status != model.StatusDraft || edge.ReviewFlagged || item.RevisionID == "" {
				return ErrGovernanceConflict
			}
			rev, err := effectiveEdgeRevision(tx, *edge)
			if err != nil {
				return err
			}
			if rev != item.RevisionID {
				return ErrGovernanceConflict
			}
			if _, err := publishEdge(tx, edge, map[string]interface{}{"status": model.StatusCurated}, actor, "batch approval: "+batchID); err != nil {
				return err
			}
		}
		approved = len(ordered)
		return nil
	})
	if err != nil {
		return 0, 0, governanceTxError(err)
	}
	return approved, already, nil
}
