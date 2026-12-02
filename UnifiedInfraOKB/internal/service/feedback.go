// feedback.go 运行时反馈飞轮：report 上报诊断使用的边与判定；
// 反馈只更新运行统计与争议标记，不签发或撤销关系；同一 diagnosis_ref+edge 幂等。
package service

import (
	"fmt"
	"math"

	"gorm.io/gorm"
	"gorm.io/gorm/clause"

	"UnifiedInfraOKB/internal/model"
	"UnifiedInfraOKB/internal/repository"
)

// ReportInput report 原语输入。
type ReportInput struct {
	DiagnosisRef string // 调用方诊断引用（幂等键之一）
	EdgeID       string // 使用的因果边
	Verdict      model.Verdict
	OperatorID   string // 服务端识别
	Notes        string
}

// ReportResult report 原语输出。
type ReportResult struct {
	Recorded      bool                  `json:"recorded"` // false = 重复上报（幂等忽略）
	NewConfidence float64               `json:"new_confidence"`
	NewStatus     model.KnowledgeStatus `json:"new_status"`
	ReviewFlagged bool                  `json:"review_flagged"`
}

// Report 处理一条反馈：
//  1. 幂等：diagnosis_ref+edge 唯一，重复上报不重复计数；
//  2. confirmed：置信度 +0.05（上限 1.0）；
//  3. rejected：置信度 -0.10（下限 0.0），标记争议但不撤销签发；
//  4. 反馈表保留审计，反馈和统计原子提交，不为反馈登记内容修订。
func (s *Service) Report(in ReportInput) (*ReportResult, error) {
	if in.DiagnosisRef == "" || in.EdgeID == "" {
		return nil, fmt.Errorf("diagnosis_ref and edge_id are required")
	}
	if in.Verdict != model.VerdictConfirmed && in.Verdict != model.VerdictRejected {
		return nil, fmt.Errorf("verdict must be confirmed or rejected")
	}
	var result ReportResult
	err := s.store.DB.Transaction(func(tx *gorm.DB) error {
		store := repository.Store{DB: tx.Clauses(clause.Locking{Strength: "UPDATE"})}
		edge, err := store.GetCausalRule(in.EdgeID)
		if err != nil {
			return fmt.Errorf("get edge: %w", err)
		}
		result = ReportResult{NewConfidence: edge.Confidence, NewStatus: edge.Status, ReviewFlagged: edge.ReviewFlagged}

		// 同一边的反馈串行登记。不依赖 MySQL 对幂等空更新的 RowsAffected 配置。
		var seen int64
		if err := tx.Model(&model.Feedback{}).Where("edge_id = ? AND diagnosis_ref = ?", in.EdgeID, in.DiagnosisRef).Count(&seen).Error; err != nil {
			return err
		}
		if seen != 0 {
			return nil
		}
		fb := &model.Feedback{DiagnosisRef: in.DiagnosisRef, EdgeID: in.EdgeID, Verdict: in.Verdict, OperatorID: in.OperatorID, Notes: in.Notes}
		if err := (&repository.Store{DB: tx}).AddFeedback(fb); err != nil {
			return fmt.Errorf("add feedback: %w", err)
		}
		updates := make(map[string]interface{})
		if in.Verdict == model.VerdictRejected {
			result.NewConfidence = math.Max(0, edge.Confidence-0.10)
			result.ReviewFlagged = true
			updates["review_flagged"] = true
		} else {
			result.NewConfidence = math.Min(1, edge.Confidence+0.05)
		}
		updates["confidence"] = result.NewConfidence
		result.Recorded = true
		return tx.Model(edge).UpdateColumns(updates).Error
	})
	if err != nil {
		return nil, err
	}
	return &result, nil
}

// ReviewQueue 复核队列：被否决降级后待人工复核的因果边（与知识清单同构的行）。
func (s *Service) ReviewQueue(limit int) ([]KnowledgeRow, error) {
	flagged, err := s.store.ListReviewFlagged(limit)
	if err != nil {
		return nil, fmt.Errorf("list review flagged: %w", err)
	}
	return s.ruleRows(flagged)
}

// ConfirmEdge 专家确认边（S2 治理操作）：升 curated、清复核标记、追加修订。
func (s *Service) ConfirmEdge(edgeID, operatorID string) error {
	edge, err := s.store.GetCausalRule(edgeID)
	if err != nil {
		return err
	}
	edge.Status = model.StatusCurated
	edge.ReviewFlagged = false
	if err := s.store.UpdateCausalRule(edge); err != nil {
		return err
	}
	return s.appendRevision(model.EntityCausalRule, edge.ID, edge, operatorID, "expert confirmed")
}

// RejectEdge 专家否决边（S2 治理操作）：降 draft、打复核标记、追加修订。
func (s *Service) RejectEdge(edgeID, operatorID string) error {
	edge, err := s.store.GetCausalRule(edgeID)
	if err != nil {
		return err
	}
	edge.Status = model.StatusDraft
	edge.ReviewFlagged = true
	if err := s.store.UpdateCausalRule(edge); err != nil {
		return err
	}
	return s.appendRevision(model.EntityCausalRule, edge.ID, edge, operatorID, "expert rejected")
}

// ConfirmAliasByID 专家确认别名归并建议（节点对齐：AI 建议、人确认）。
func (s *Service) ConfirmAliasByID(aliasID, operatorID string) error {
	if err := s.store.ConfirmAlias(aliasID); err != nil {
		return err
	}
	return s.appendRevision(model.EntityAnomalyType, aliasID, map[string]string{"alias_confirmed": aliasID}, operatorID, "alias confirmed")
}
