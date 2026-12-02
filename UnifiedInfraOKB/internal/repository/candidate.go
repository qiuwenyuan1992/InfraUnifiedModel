// candidate.go 知识空白与新边候选仓储：空白幂等登记、候选去重创建、
// 专家裁决事务（approve 落 draft 边 + 修订留痕 + 空白闭环回填）。
package repository

import (
	"encoding/json"
	"errors"

	"gorm.io/gorm"
	"gorm.io/gorm/clause"

	"UnifiedInfraOKB/internal/model"
)

// GetKnowledgeGap 按 ID 读取知识空白。
func (s *Store) GetKnowledgeGap(id string) (*model.KnowledgeGap, error) {
	var g model.KnowledgeGap
	if err := s.DB.First(&g, "id = ?", id).Error; err != nil {
		if errors.Is(err, gorm.ErrRecordNotFound) {
			return nil, ErrNotFound
		}
		return nil, err
	}
	return &g, nil
}

// GetOrCreateKnowledgeGap 幂等登记：anomaly_code+diagnosis_ref 唯一索引 + 冲突忽略。
// 返回 ErrDuplicate 表示重复上报（幂等忽略），不重复计数。
func (s *Store) GetOrCreateKnowledgeGap(g *model.KnowledgeGap) error {
	g.ID = NewID()
	ts := now()
	g.CreatedAt, g.UpdatedAt = ts, ts
	if g.Status == "" {
		g.Status = "pending"
	}
	res := s.DB.Clauses(clause.OnConflict{DoNothing: true}).Create(g)
	if res.Error != nil {
		return res.Error
	}
	if res.RowsAffected == 0 {
		return ErrDuplicate
	}
	return nil
}

// ListKnowledgeGaps 空白队列；status 为空串时不过滤。
func (s *Store) ListKnowledgeGaps(status string, limit int) ([]model.KnowledgeGap, error) {
	if limit <= 0 {
		limit = 50
	}
	q := s.DB.Model(&model.KnowledgeGap{})
	if status != "" {
		q = q.Where("status = ?", status)
	}
	var list []model.KnowledgeGap
	err := q.Order("updated_at DESC").Limit(limit).Find(&list).Error
	return list, err
}

// GetOrCreateEdgeCandidate 候选去重：同一 pending 候选（源+目标+语义）重复提案
// 命中同一行（AI 反复演练不堆积队列）；已裁决候选不吸收新提案（新一轮提案走新行）。
func (s *Store) GetOrCreateEdgeCandidate(c *model.EdgeCandidate) (bool, error) {
	var exist model.EdgeCandidate
	err := s.DB.Where("source_code = ? AND target_code = ? AND edge_kind = ? AND COALESCE(edge_type, '') = ? AND status = ?",
		c.SourceCode, c.TargetCode, c.EdgeKind, string(c.EdgeType), "pending").First(&exist).Error
	if err == nil {
		*c = exist
		return false, nil
	}
	if !errors.Is(err, gorm.ErrRecordNotFound) {
		return false, err
	}
	c.ID = NewID()
	ts := now()
	c.CreatedAt, c.UpdatedAt = ts, ts
	if c.Status == "" {
		c.Status = "pending"
	}
	if err := s.DB.Create(c).Error; err != nil {
		return false, err
	}
	return true, nil
}

// ListEdgeCandidates 候选队列；status 为空串时不过滤。
func (s *Store) ListEdgeCandidates(status string, limit int) ([]model.EdgeCandidate, error) {
	if limit <= 0 {
		limit = 50
	}
	q := s.DB.Model(&model.EdgeCandidate{})
	if status != "" {
		q = q.Where("status = ?", status)
	}
	var list []model.EdgeCandidate
	err := q.Order("updated_at DESC").Limit(limit).Find(&list).Error
	return list, err
}

// DecideEdgeCandidate 专家裁决（事务）：
//  1. 锁行校验 pending，非 pending 一律冲突（重复裁决拒绝）；
//  2. approve：解析端点节点 → GetOrCreateCausalRule 幂等落 draft 边（同形态已存在则命中既有边）
//     → 边出生修订留痕并回填 current_revision_id → 候选 approved + 发布回填；
//  3. 空白闭环：带 GapID 的候选签发后，空白置 resolved 并回指候选；
//  4. reject：候选置 rejected 留痕，不落边、空白保持 pending。
func (s *Store) DecideEdgeCandidate(id, actor, reason string, approve bool) (*model.EdgeCandidate, error) {
	var out model.EdgeCandidate
	err := s.DB.Transaction(func(tx *gorm.DB) error {
		if err := tx.Clauses(clause.Locking{Strength: "UPDATE"}).First(&out, "id = ?", id).Error; err != nil {
			return governanceTxError(err)
		}
		if out.Status != "pending" {
			return ErrGovernanceConflict
		}
		out.Status = "rejected"
		out.ReviewedBy = actor
		out.ReviewReason = reason
		if approve {
			store := Store{DB: tx}
			src, err := store.GetAnomalyByCode(out.SourceCode)
			if err != nil {
				return err
			}
			dst, err := store.GetAnomalyByCode(out.TargetCode)
			if err != nil {
				return err
			}
			// 幂等落 draft 边：AI 提议 + 专家接纳 = expert_only 证据；升 curated 走既有签发流
			rule := model.CausalRule{
				SourceAnomalyID: src.ID, TargetAnomalyID: dst.ID,
				EdgeKind: out.EdgeKind, EdgeType: out.EdgeType,
				Conditions: out.Conditions, TimeConstraints: out.TimeConstraints,
				EvidenceLevel: model.EvidenceExpertOnly, Status: model.StatusDraft,
			}
			_, err = store.GetOrCreateCausalRule(&rule)
			if err != nil {
				return err
			}
			// 边出生修订：审计回链（谁在何时依据什么落图）
			snapshot, err := json.Marshal(rule)
			if err != nil {
				return err
			}
			rev := model.Revision{EntityType: model.EntityCausalRule, EntityID: rule.ID,
				ChangedBy: actor, Reason: "edge candidate approved: " + out.Reason, ContentSnapshot: string(snapshot)}
			rev.ID = NewID()
			rev.CreatedAt = now()
			if err := tx.Create(&rev).Error; err != nil {
				return err
			}
			if err := tx.Model(&model.CausalRule{}).Where("id = ?", rule.ID).
				Updates(map[string]interface{}{"current_revision_id": rev.ID, "updated_at": now()}).Error; err != nil {
				return err
			}
			out.Status = "approved"
			out.PublishedEdgeID = rule.ID
			out.PublishedRevisionID = rev.ID
			// 空白闭环：resolved + 回指候选
			if out.GapID != "" {
				if err := tx.Model(&model.KnowledgeGap{}).Where("id = ?", out.GapID).
					Updates(map[string]interface{}{"status": "resolved", "candidate_id": out.ID, "updated_at": now()}).Error; err != nil {
					return err
				}
			}
		}
		q := tx.Model(&out).Where("status = ?", "pending").
			Updates(map[string]interface{}{"status": out.Status, "reviewed_by": actor, "review_reason": reason,
				"published_edge_id": out.PublishedEdgeID, "published_revision_id": out.PublishedRevisionID, "updated_at": now()})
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
	return &out, nil
}
