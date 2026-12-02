package service

import (
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"strconv"
	"strings"
	"time"
	"unicode/utf8"

	"UnifiedInfraOKB/internal/model"
	"UnifiedInfraOKB/internal/repository"
)

var ErrGovernanceConflict = repository.ErrGovernanceConflict
var ErrGovernanceInvalid = errors.New("invalid governance input")

type EdgeBatchItem = repository.BatchItem

type ApproveEdgeBatchInput struct {
	BatchID string          `json:"batch_id"`
	Items   []EdgeBatchItem `json:"items"`
}
type ApproveEdgeBatchResult struct {
	Approved        int `json:"approved"`
	AlreadyApproved int `json:"already_approved"`
}
type PendingEdge struct {
	EdgeID          string                `json:"edge_id"`
	RevisionID      string                `json:"revision_id"`
	SourceAnomalyID string                `json:"source_anomaly_id"`
	TargetAnomalyID string                `json:"target_anomaly_id"`
	EdgeKind        model.EdgeKind        `json:"edge_kind"`
	EdgeType        model.EdgeType        `json:"edge_type"`
	EvidenceLevel   model.EvidenceLevel   `json:"evidence_level"`
	Status          model.KnowledgeStatus `json:"status"`
}
type PendingEdgesResult struct {
	Items []PendingEdge `json:"items"`
}

type EdgeProposalInput struct {
	BaseRevisionID  string                  `json:"base_revision_id"`
	Conditions      []model.ConditionClause `json:"conditions"`
	TimeConstraints string                  `json:"time_constraints"`
	Reason          string                  `json:"reason"`
}
type EdgeProposalResult struct {
	ProposalID string `json:"proposal_id"`
	EdgeID     string `json:"edge_id"`
	EdgeProposalInput
	Status              string    `json:"status"`
	ChangedBy           string    `json:"changed_by"`
	ReviewedBy          string    `json:"reviewed_by"`
	ReviewReason        string    `json:"review_reason"`
	PublishedRevisionID string    `json:"published_revision_id"`
	CreatedAt           time.Time `json:"created_at"`
}
type GovernanceRevision struct {
	RevisionID      string    `json:"revision_id"`
	PrevRevisionID  *string   `json:"prev_revision_id"`
	ChangedBy       string    `json:"changed_by"`
	Reason          string    `json:"reason"`
	ContentSnapshot string    `json:"content_snapshot"`
	CreatedAt       time.Time `json:"created_at"`
}
type EdgeGovernanceResult struct {
	EdgeID          string                  `json:"edge_id"`
	RevisionID      string                  `json:"revision_id"`
	Conditions      []model.ConditionClause `json:"conditions"`
	TimeConstraints string                  `json:"time_constraints"`
	Proposals       []EdgeProposalResult    `json:"proposals"`
	History         []GovernanceRevision    `json:"history"`
}

func (s *Service) PendingEdges() (*PendingEdgesResult, error) {
	edges, err := s.store.PendingEdges()
	if err != nil {
		return nil, err
	}
	out := &PendingEdgesResult{Items: make([]PendingEdge, 0, len(edges))}
	for _, e := range edges {
		out.Items = append(out.Items, PendingEdge{EdgeID: e.ID, RevisionID: e.CurrentRevisionID, SourceAnomalyID: e.SourceAnomalyID, TargetAnomalyID: e.TargetAnomalyID, EdgeKind: e.EdgeKind, EdgeType: e.EdgeType, EvidenceLevel: e.EvidenceLevel, Status: e.Status})
	}
	return out, nil
}

// 标识符不裁剪：批次幂等摘要及授权主体使用同一原值。
func validKey(v string, limit int) bool {
	return v != "" && v == strings.TrimSpace(v) && utf8.RuneCountInString(v) <= limit
}
func invalidGov(field string) error { return fmt.Errorf("%w: %s", ErrGovernanceInvalid, field) }
func validateEdgeBatch(in ApproveEdgeBatchInput, actor string) error {
	if !validKey(actor, 128) {
		return invalidGov("actor")
	}
	if !validKey(in.BatchID, 128) {
		return invalidGov("batch_id")
	}
	if len(in.Items) == 0 {
		return invalidGov("items is empty")
	}
	seen := make(map[string]struct{}, len(in.Items))
	for _, i := range in.Items {
		if !validKey(i.EdgeID, 36) || !validKey(i.RevisionID, 36) {
			return invalidGov("edge_id or revision_id")
		}
		if _, ok := seen[i.EdgeID]; ok {
			return invalidGov("duplicate edge_id")
		}
		seen[i.EdgeID] = struct{}{}
	}
	return nil
}
func (s *Service) ApproveEdgeBatch(in ApproveEdgeBatchInput, actor string) (*ApproveEdgeBatchResult, error) {
	if err := validateEdgeBatch(in, actor); err != nil {
		return nil, err
	}
	n, a, err := s.store.ApproveEdgeBatch(in.BatchID, in.Items, actor)
	if err != nil {
		return nil, err
	}
	return &ApproveEdgeBatchResult{Approved: n, AlreadyApproved: a}, nil
}

func readGovernanceConditions(raw string) ([]model.ConditionClause, error) {
	clauses := []model.ConditionClause{}
	switch strings.TrimSpace(raw) {
	case "", "null":
		return clauses, nil
	}
	if err := json.Unmarshal([]byte(raw), &clauses); err != nil {
		return nil, fmt.Errorf("decode stored edge conditions: %w", err)
	}
	return clauses, nil
}
func proposalView(p *model.EdgeProposal, err error) (*EdgeProposalResult, error) {
	if err != nil {
		return nil, err
	}
	conds, err := readGovernanceConditions(p.Conditions)
	if err != nil {
		return nil, err
	}
	return &EdgeProposalResult{ProposalID: p.ID, EdgeID: p.EdgeID, EdgeProposalInput: EdgeProposalInput{BaseRevisionID: p.BaseRevisionID, Conditions: conds, TimeConstraints: p.TimeConstraints, Reason: p.Reason}, Status: p.Status, ChangedBy: p.ChangedBy, ReviewedBy: p.ReviewedBy, ReviewReason: p.ReviewReason, PublishedRevisionID: p.PublishedRevisionID, CreatedAt: p.CreatedAt}, nil
}
func governanceView(e model.CausalRule, proposals []model.EdgeProposal, history []model.Revision) (*EdgeGovernanceResult, error) {
	conds, err := readGovernanceConditions(e.Conditions)
	if err != nil {
		return nil, err
	}
	out := &EdgeGovernanceResult{EdgeID: e.ID, RevisionID: e.CurrentRevisionID, Conditions: conds, TimeConstraints: e.TimeConstraints, Proposals: make([]EdgeProposalResult, 0, len(proposals)), History: make([]GovernanceRevision, 0, len(history))}
	for i := range proposals {
		p, err := proposalView(&proposals[i], nil)
		if err != nil {
			return nil, err
		}
		out.Proposals = append(out.Proposals, *p)
	}
	for _, r := range history {
		out.History = append(out.History, GovernanceRevision{RevisionID: r.ID, PrevRevisionID: r.PrevRevisionID, ChangedBy: r.ChangedBy, Reason: r.Reason, ContentSnapshot: r.ContentSnapshot, CreatedAt: r.CreatedAt})
	}
	return out, nil
}
func (s *Service) EdgeGovernance(edgeID string) (*EdgeGovernanceResult, error) {
	if !validKey(edgeID, 36) {
		return nil, invalidGov("edge_id")
	}
	e, p, h, err := s.store.EdgeGovernance(edgeID)
	if err != nil {
		return nil, err
	}
	return governanceView(*e, p, h)
}

func validCondition(c model.ConditionClause) bool {
	if !validKey(c.FactKey, 128) || utf8.RuneCountInString(c.Label) > 512 {
		return false
	}
	switch c.Op {
	case "exists":
		if c.Value == nil {
			return true
		}
	case "eq", "ne", "gt", "lt", "gte", "lte":
	default:
		return false
	}
	var number string
	switch v := c.Value.(type) {
	case string:
		if strings.TrimSpace(v) == "" || utf8.RuneCountInString(v) > 1024 {
			return false
		}
		number = v
	case bool:
		return c.Op == "eq" || c.Op == "ne" || c.Op == "exists"
	case float64, float32, int, int8, int16, int32, int64, uint, uint8, uint16, uint32, uint64, json.Number:
		number = fmt.Sprint(v)
	default:
		return false
	}
	if c.Op == "eq" || c.Op == "ne" || c.Op == "exists" {
		return true
	}
	n, err := strconv.ParseFloat(number, 64)
	return err == nil && !math.IsNaN(n) && !math.IsInf(n, 0)
}
func (s *Service) CreateEdgeProposal(edgeID string, in EdgeProposalInput, actor string) (*EdgeProposalResult, error) {
	if !validKey(edgeID, 36) || !validKey(in.BaseRevisionID, 36) || !validKey(actor, 128) {
		return nil, invalidGov("edge_id, base_revision_id or actor")
	}
	if strings.TrimSpace(in.Reason) == "" || utf8.RuneCountInString(in.Reason) > 512 {
		return nil, invalidGov("reason")
	}
	if len(in.TimeConstraints) > 65535 {
		return nil, invalidGov("time_constraints too large")
	}
	if len(in.Conditions) > 128 {
		return nil, invalidGov("too many conditions")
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
	return proposalView(s.store.CreateEdgeProposal(model.EdgeProposal{EdgeID: edgeID, BaseRevisionID: in.BaseRevisionID, Conditions: string(raw), TimeConstraints: in.TimeConstraints, Reason: in.Reason, ChangedBy: actor}))
}
func (s *Service) DecideEdge(edgeID, revisionID, actor string, approve bool) (string, error) {
	if !validKey(edgeID, 36) || !validKey(revisionID, 36) || !validKey(actor, 128) {
		return "", invalidGov("edge_id, revision_id or actor")
	}
	return s.store.DecideEdge(edgeID, revisionID, actor, approve)
}

func (s *Service) ApproveEdgeProposal(edgeID, proposalID, actor string) (*EdgeProposalResult, error) {
	return s.decideEdgeProposal(edgeID, proposalID, actor, "", true)
}
func (s *Service) RejectEdgeProposal(edgeID, proposalID, actor, reason string) (*EdgeProposalResult, error) {
	return s.decideEdgeProposal(edgeID, proposalID, actor, reason, false)
}
func (s *Service) decideEdgeProposal(edgeID, proposalID, actor, reason string, approve bool) (*EdgeProposalResult, error) {
	if !validKey(edgeID, 36) || !validKey(proposalID, 36) || !validKey(actor, 128) {
		return nil, invalidGov("edge_id, proposal_id or actor")
	}
	if utf8.RuneCountInString(reason) > 512 {
		return nil, invalidGov("review_reason")
	}
	return proposalView(s.store.DecideEdgeProposal(edgeID, proposalID, actor, reason, approve))
}
