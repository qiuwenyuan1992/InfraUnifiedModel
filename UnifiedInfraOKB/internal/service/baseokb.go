package service

import (
	"encoding/json"
	"fmt"
)

type BaseOKBTypeRow struct {
	ID                   string `json:"id"`
	L2Type               string `json:"l2_type"`
	L2Name               string `json:"l2_name"`
	Status               string `json:"status"`
	EvidenceBasis        string `json:"evidence_basis"`
	IncidentSupportCount int    `json:"incident_support_count"`
	CandidateCount       int    `json:"candidate_count"`
	RuleCount            int    `json:"rule_count"`
	EnabledCount         int    `json:"enabled_count"`
	Domains              string `json:"domains"`
}

type BaseOKBRuleRow struct {
	ID                 string `json:"id"`
	RecordUID          string `json:"record_uid"`
	SourceRuleID       string `json:"source_rule_id"`
	RuleName           string `json:"rule_name"`
	Domain             string `json:"domain"`
	Channel            string `json:"channel"`
	Enabled            bool   `json:"enabled"`
	CandidateFaultType string `json:"candidate_fault_type"`
	FamilyType         string `json:"family_type"`
	L2Type             string `json:"l2_type"`
	L2Name             string `json:"l2_name"`
	RawRef             string `json:"raw_ref"`
}

type BaseOKBScenarioRow struct {
	ID          string   `json:"id"`
	ScenarioID  string   `json:"scenario_id"`
	Name        string   `json:"name"`
	Domain      string   `json:"domain"`
	Description string   `json:"description"`
	RelationIDs []string `json:"relation_ids"`
}

type BaseOKBRelationRow struct {
	ID                     string   `json:"id"`
	RelationID             string   `json:"relation_id"`
	RelationType           string   `json:"relation_type"`
	Traversable            bool     `json:"traversable"`
	FromType               string   `json:"from_type"`
	ToType                 string   `json:"to_type"`
	Conditions             []string `json:"conditions"`
	PropagationKind        string   `json:"propagation_kind"`
	FromObjectDomain       string   `json:"from_object_domain"`
	ToObjectDomain         string   `json:"to_object_domain"`
	CrossDomainReviewBasis string   `json:"cross_domain_review_basis"`
	EvidenceBasis          string   `json:"evidence_basis"`
	IncidentSupportCount   int      `json:"incident_support_count"`
	ScenarioIDs            []string `json:"scenario_ids"`
}

type BaseOKBList[T any] struct {
	Rows  []T   `json:"rows"`
	Total int64 `json:"total"`
}

func (s *Service) BaseOKBTypes(domain, q string, limit, offset int) (*BaseOKBList[BaseOKBTypeRow], error) {
	rows, total, err := s.store.ListBaseOKBTypes(domain, q, limit, offset)
	if err != nil {
		return nil, fmt.Errorf("list BaseOKB types: %w", err)
	}
	out := make([]BaseOKBTypeRow, 0, len(rows))
	for _, row := range rows {
		out = append(out, BaseOKBTypeRow{
			ID: row.ID, L2Type: row.L2Type, L2Name: row.L2Name, Status: row.Status,
			EvidenceBasis: row.EvidenceBasis, IncidentSupportCount: row.IncidentSupportCount,
			CandidateCount: row.CandidateCount, RuleCount: row.RuleCount, EnabledCount: row.EnabledCount,
			Domains: row.Domains,
		})
	}
	return &BaseOKBList[BaseOKBTypeRow]{Rows: out, Total: total}, nil
}

func (s *Service) BaseOKBRules(domain, l2Type, q, enabled string, limit, offset int) (*BaseOKBList[BaseOKBRuleRow], error) {
	rows, total, err := s.store.ListBaseOKBRules(domain, l2Type, q, enabled, limit, offset)
	if err != nil {
		return nil, fmt.Errorf("list BaseOKB rules: %w", err)
	}
	typeNames := s.baseOKBTypeNames()
	out := make([]BaseOKBRuleRow, 0, len(rows))
	for _, row := range rows {
		out = append(out, BaseOKBRuleRow{
			ID: row.ID, RecordUID: row.RecordUID, SourceRuleID: row.SourceRuleID, RuleName: row.RuleName,
			Domain: row.Domain, Channel: row.Channel, Enabled: row.Enabled,
			CandidateFaultType: row.CandidateFaultType, FamilyType: row.FamilyType,
			L2Type: row.L2Type, L2Name: typeNames[row.L2Type], RawRef: row.RawRef,
		})
	}
	return &BaseOKBList[BaseOKBRuleRow]{Rows: out, Total: total}, nil
}

func (s *Service) BaseOKBScenarios(q string, limit, offset int) (*BaseOKBList[BaseOKBScenarioRow], error) {
	rows, total, err := s.store.ListBaseOKBScenarios(q, limit, offset)
	if err != nil {
		return nil, fmt.Errorf("list BaseOKB scenarios: %w", err)
	}
	refs, err := s.store.BaseOKBScenarioRelations()
	if err != nil {
		return nil, fmt.Errorf("list BaseOKB scenario relations: %w", err)
	}
	relationIDsByScenario := map[string][]string{}
	for _, ref := range refs {
		relationIDsByScenario[ref.BaseOKBScenarioID] = append(relationIDsByScenario[ref.BaseOKBScenarioID], ref.BaseOKBRelationID)
	}
	out := make([]BaseOKBScenarioRow, 0, len(rows))
	for _, row := range rows {
		out = append(out, BaseOKBScenarioRow{
			ID: row.ID, ScenarioID: row.ScenarioID, Name: row.Name, Domain: row.Domain,
			Description: row.Description, RelationIDs: relationIDsByScenario[row.ID],
		})
	}
	return &BaseOKBList[BaseOKBScenarioRow]{Rows: out, Total: total}, nil
}

func (s *Service) BaseOKBRelations(q, relationType, propagationKind string, limit, offset int) (*BaseOKBList[BaseOKBRelationRow], error) {
	rows, total, err := s.store.ListBaseOKBRelations(q, relationType, propagationKind, limit, offset)
	if err != nil {
		return nil, fmt.Errorf("list BaseOKB relations: %w", err)
	}
	refs, err := s.store.BaseOKBScenarioRelations()
	if err != nil {
		return nil, fmt.Errorf("list BaseOKB scenario relations: %w", err)
	}
	scenarioIDsByRelation := map[string][]string{}
	for _, ref := range refs {
		scenarioIDsByRelation[ref.BaseOKBRelationID] = append(scenarioIDsByRelation[ref.BaseOKBRelationID], ref.BaseOKBScenarioID)
	}
	out := make([]BaseOKBRelationRow, 0, len(rows))
	for _, row := range rows {
		conditions, err := parseBaseOKBConditions(row.Conditions)
		if err != nil {
			return nil, fmt.Errorf("relation %s conditions: %w", row.RelationID, err)
		}
		out = append(out, BaseOKBRelationRow{
			ID: row.ID, RelationID: row.RelationID, RelationType: row.RelationType, Traversable: row.Traversable,
			FromType: row.FromType, ToType: row.ToType, Conditions: conditions,
			PropagationKind: row.PropagationKind, FromObjectDomain: row.FromObjectDomain,
			ToObjectDomain: row.ToObjectDomain, CrossDomainReviewBasis: row.CrossDomainReviewBasis,
			EvidenceBasis: row.EvidenceBasis, IncidentSupportCount: row.IncidentSupportCount,
			ScenarioIDs: scenarioIDsByRelation[row.ID],
		})
	}
	return &BaseOKBList[BaseOKBRelationRow]{Rows: out, Total: total}, nil
}

func (s *Service) baseOKBTypeNames() map[string]string {
	rows, _, err := s.store.ListBaseOKBTypes("", "", 200, 0)
	if err != nil {
		return map[string]string{}
	}
	out := make(map[string]string, len(rows))
	for _, row := range rows {
		out[row.L2Type] = row.L2Name
	}
	return out
}

func parseBaseOKBConditions(raw string) ([]string, error) {
	if raw == "" {
		return []string{}, nil
	}
	var conditions map[string]bool
	if err := json.Unmarshal([]byte(raw), &conditions); err != nil {
		return nil, err
	}
	out := make([]string, 0, len(conditions))
	for condition := range conditions {
		out = append(out, condition)
	}
	return out, nil
}
