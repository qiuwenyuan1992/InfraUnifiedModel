// candidate.go 知识空白上报与新边候选提案：添加环入口。
// 纪律：AI/诊断只能上报空白与提案候选；落图（approve）与发布（confirm/curated）
// 都必须专家显式操作——本文件没有任何绕过签发的写路径。
package service

import (
	"encoding/json"
	"fmt"

	"UnifiedInfraOKB/internal/model"
	"UnifiedInfraOKB/internal/repository"
)

// ---------- 知识空白上报 ----------

// ReportGapInput 知识空白上报输入。
type ReportGapInput struct {
	AnomalyCode  string `json:"anomaly_code"`  // 空白所在节点 stable_code
	DiagnosisRef string `json:"diagnosis_ref"` // 诊断引用（幂等键之一）
	Notes        string `json:"notes"`         // 空白上下文（不含敏感信息）
}

// ReportGapResult 知识空白上报输出。
type ReportGapResult struct {
	Recorded bool   `json:"recorded"` // false = 重复上报（幂等忽略）
	GapID    string `json:"gap_id"`
}

// KnowledgeGapItem 空白队列条目。
type KnowledgeGapItem struct {
	GapID         string `json:"gap_id"`
	AnomalyCode   string `json:"anomaly_code"`
	DiagnosisRef  string `json:"diagnosis_ref"`
	Notes         string `json:"notes"`
	Status        string `json:"status"`
	CandidateID   string `json:"candidate_id"`
	OperatorID    string `json:"operator_id"`
	CreatedAt     string `json:"created_at"`
}

// KnowledgeGapsResult 空白队列输出。
type KnowledgeGapsResult struct {
	Items []KnowledgeGapItem `json:"items"`
}

// ReportKnowledgeGap 诊断上报知识空白：节点必须已归一存在（悬空空白不登记——
// 未登记告警走 unmapped 隔离队列，不混入空白通道）。同诊断同节点幂等。
func (s *Service) ReportKnowledgeGap(in ReportGapInput, operator string) (*ReportGapResult, error) {
	if !validKey(in.AnomalyCode, 128) || !validKey(in.DiagnosisRef, 128) {
		return nil, invalidGov("anomaly_code and diagnosis_ref are required")
	}
	if len([]rune(in.Notes)) > 512 {
		return nil, invalidGov("notes too long")
	}
	if _, err := s.store.GetAnomalyByCode(in.AnomalyCode); err != nil {
		return nil, fmt.Errorf("anomaly not found: %w", err)
	}
	gap := model.KnowledgeGap{AnomalyCode: in.AnomalyCode, DiagnosisRef: in.DiagnosisRef,
		Notes: in.Notes, OperatorID: operator}
	if err := s.store.GetOrCreateKnowledgeGap(&gap); err != nil {
		if err == repository.ErrDuplicate {
			return &ReportGapResult{Recorded: false, GapID: gap.ID}, nil
		}
		return nil, err
	}
	return &ReportGapResult{Recorded: true, GapID: gap.ID}, nil
}

// KnowledgeGaps 空白队列；status 取 pending/resolved，空串为全量。
func (s *Service) KnowledgeGaps(status string) (*KnowledgeGapsResult, error) {
	switch status {
	case "", "pending", "resolved":
	default:
		return nil, invalidGov("status must be pending or resolved")
	}
	rows, err := s.store.ListKnowledgeGaps(status, 0)
	if err != nil {
		return nil, err
	}
	out := &KnowledgeGapsResult{Items: make([]KnowledgeGapItem, 0, len(rows))}
	for _, g := range rows {
		out.Items = append(out.Items, KnowledgeGapItem{GapID: g.ID, AnomalyCode: g.AnomalyCode,
			DiagnosisRef: g.DiagnosisRef, Notes: g.Notes, Status: g.Status,
			CandidateID: g.CandidateID, OperatorID: g.OperatorID, CreatedAt: g.CreatedAt.Format("2006-01-02T15:04:05Z07:00")})
	}
	return out, nil
}

// ---------- 新边候选提案 ----------

// EdgeCandidateInput 新边候选提案输入（端点用 stable_code 表达，专家可读）。
type EdgeCandidateInput struct {
	SourceStableCode string                  `json:"source_stable_code"`
	TargetStableCode string                  `json:"target_stable_code"`
	EdgeKind         model.EdgeKind          `json:"edge_kind"` // causal / same_event / same_family
	EdgeType         model.EdgeType          `json:"edge_type"` // trigger / indicate / mitigate / prevent（仅 causal）
	Conditions       []model.ConditionClause `json:"conditions"`
	TimeConstraints  string                  `json:"time_constraints"`
	Reason           string                  `json:"reason"`
	GapID            string                  `json:"gap_id"` // 关联的知识空白（可空）
}

// EdgeCandidateResult 候选视图（创建/裁决共用）。
type EdgeCandidateResult struct {
	CandidateID         string         `json:"candidate_id"`
	SourceStableCode    string         `json:"source_stable_code"`
	TargetStableCode    string         `json:"target_stable_code"`
	EdgeKind            model.EdgeKind `json:"edge_kind"`
	EdgeType            model.EdgeType `json:"edge_type"`
	Reason              string         `json:"reason"`
	GapID               string         `json:"gap_id"`
	Status              string         `json:"status"`
	ProposedBy          string         `json:"proposed_by"`
	ReviewedBy          string         `json:"reviewed_by"`
	ReviewReason        string         `json:"review_reason"`
	PublishedEdgeID     string         `json:"published_edge_id"`
	PublishedRevisionID string         `json:"published_revision_id"`
}

// EdgeCandidatesResult 候选队列输出。
type EdgeCandidatesResult struct {
	Items []EdgeCandidateResult `json:"items"`
}

func candidateView(c model.EdgeCandidate) *EdgeCandidateResult {
	return &EdgeCandidateResult{CandidateID: c.ID, SourceStableCode: c.SourceCode, TargetStableCode: c.TargetCode,
		EdgeKind: c.EdgeKind, EdgeType: c.EdgeType, Reason: c.Reason, GapID: c.GapID, Status: c.Status,
		ProposedBy: c.ProposedBy, ReviewedBy: c.ReviewedBy, ReviewReason: c.ReviewReason,
		PublishedEdgeID: c.PublishedEdgeID, PublishedRevisionID: c.PublishedRevisionID}
}

// CreateEdgeCandidate AI/诊断/专家提案新边候选。校验纪律：
//   - 端点必须已存在（悬空提案拒绝——节点级空白先走知识团队建节点）；
//   - 非因果边（same_event/same_family）不得携带因果语义；
//   - 条件子句受 Schema 约束（validCondition）；
//   - 提案人与依据必填——测试/匿名身份不得成为生产默认。
func (s *Service) CreateEdgeCandidate(in EdgeCandidateInput, actor string) (*EdgeCandidateResult, error) {
	if !validKey(actor, 128) {
		return nil, invalidGov("actor is required")
	}
	if !validKey(in.SourceStableCode, 128) || !validKey(in.TargetStableCode, 128) {
		return nil, invalidGov("source_stable_code and target_stable_code are required")
	}
	if in.SourceStableCode == in.TargetStableCode {
		return nil, invalidGov("self loop is not allowed")
	}
	switch in.EdgeKind {
	case model.EdgeKindCausal:
		switch in.EdgeType {
		case model.EdgeTrigger, model.EdgeIndicate, model.EdgeMitigate, model.EdgePrevent:
		default:
			return nil, invalidGov("causal edge_type must be trigger/indicate/mitigate/prevent")
		}
	case model.EdgeKindSameEvent, model.EdgeKindSameFamily:
		if in.EdgeType != "" {
			return nil, invalidGov("non-causal edge must not carry edge_type")
		}
	default:
		return nil, invalidGov("edge_kind must be causal/same_event/same_family")
	}
	if in.Reason == "" || len([]rune(in.Reason)) > 512 {
		return nil, invalidGov("reason is required (<=512)")
	}
	if len(in.TimeConstraints) > 65535 || len(in.Conditions) > 128 {
		return nil, invalidGov("time_constraints or conditions too large")
	}
	for _, c := range in.Conditions {
		if !validCondition(c) {
			return nil, invalidGov("invalid condition")
		}
	}
	if in.Conditions == nil {
		in.Conditions = []model.ConditionClause{}
	}
	raw, err := json.Marshal(in.Conditions)
	if err != nil || len(raw) > 65535 {
		return nil, invalidGov("invalid or oversized conditions")
	}
	// 悬空提案拒绝：端点节点必须已归一存在
	if _, err := s.store.GetAnomalyByCode(in.SourceStableCode); err != nil {
		return nil, fmt.Errorf("source anomaly not found: %w", err)
	}
	if _, err := s.store.GetAnomalyByCode(in.TargetStableCode); err != nil {
		return nil, fmt.Errorf("target anomaly not found: %w", err)
	}
	if in.GapID != "" {
		if !validKey(in.GapID, 36) {
			return nil, invalidGov("invalid gap_id")
		}
		if _, err := s.store.GetKnowledgeGap(in.GapID); err != nil {
			return nil, fmt.Errorf("gap not found: %w", err)
		}
	}
	cand := model.EdgeCandidate{SourceCode: in.SourceStableCode, TargetCode: in.TargetStableCode,
		EdgeKind: in.EdgeKind, EdgeType: in.EdgeType, Conditions: string(raw),
		TimeConstraints: in.TimeConstraints, Reason: in.Reason, GapID: in.GapID, ProposedBy: actor}
	if _, err := s.store.GetOrCreateEdgeCandidate(&cand); err != nil {
		return nil, err
	}
	return candidateView(cand), nil
}

// PendingEdgeCandidates 待裁决候选队列。
func (s *Service) PendingEdgeCandidates() (*EdgeCandidatesResult, error) {
	return s.EdgeCandidates("pending")
}

// EdgeCandidates 候选队列；status 取 pending/approved/rejected，空串为全量。
func (s *Service) EdgeCandidates(status string) (*EdgeCandidatesResult, error) {
	switch status {
	case "", "pending", "approved", "rejected":
	default:
		return nil, invalidGov("status must be pending, approved or rejected")
	}
	rows, err := s.store.ListEdgeCandidates(status, 0)
	if err != nil {
		return nil, err
	}
	out := &EdgeCandidatesResult{Items: make([]EdgeCandidateResult, 0, len(rows))}
	for _, c := range rows {
		out.Items = append(out.Items, *candidateView(c))
	}
	return out, nil
}

// DecideEdgeCandidate 专家裁决：approve 落 draft 边入图（升 curated 仍走既有签发流），
// reject 留痕不落边。非 pending 候选重复裁决 → 冲突。
func (s *Service) DecideEdgeCandidate(id, actor string, approve bool, reason string) (*EdgeCandidateResult, error) {
	if !validKey(id, 36) || !validKey(actor, 128) {
		return nil, invalidGov("candidate_id and actor are required")
	}
	if len([]rune(reason)) > 512 {
		return nil, invalidGov("review_reason too long")
	}
	c, err := s.store.DecideEdgeCandidate(id, actor, reason, approve)
	if err != nil {
		return nil, err
	}
	return candidateView(*c), nil
}
