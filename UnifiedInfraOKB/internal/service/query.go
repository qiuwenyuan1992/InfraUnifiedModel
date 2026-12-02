// query.go S1 查询原语：lookup / trace / evidence。
// trace 为 BFS 遍历 + 受控条件求值（passed/failed/unknown）；
// 所有响应钉住 revision_id（F5）。fragment 级权限本期不启用（后置 S3）。
package service

import (
	"encoding/json"
	"fmt"
	"sort"
	"strings"
	"time"

	"UnifiedInfraOKB/internal/model"
	"UnifiedInfraOKB/internal/repository"
)

// LookupResult lookup 原语输出：告警 → 候选异常。
type LookupResult struct {
	AlertSignature string            `json:"alert_signature"`
	Candidates     []LookupCandidate `json:"candidates"`
}

// LookupCandidate 单个候选异常。
// v2.1 增 severity/node_kind/clock_hint 与非因果关联标注（same_event_peers/family_peers，
// 不进入候选因果链，供消费方证据聚合与对比诊断）。
type LookupCandidate struct {
	AnomalyID     string                `json:"anomaly_id"`
	StableCode    string                `json:"stable_code"`
	Name          string                `json:"name"`
	Confidence    float64               `json:"confidence"`
	EvidenceLevel model.EvidenceLevel   `json:"evidence_level"`
	RevisionID    string                `json:"revision_id"`
	Status        model.KnowledgeStatus `json:"status"`
	// v2.1 字段
	Domain         string         `json:"domain,omitempty"`
	SeverityOnline string         `json:"severity_online,omitempty"`
	SeverityDict   string         `json:"severity_dict,omitempty"`
	NodeKind       model.NodeKind `json:"node_kind,omitempty"`
	ClockHint      string         `json:"clock_hint,omitempty"`
	SameEventPeers []string       `json:"same_event_peers,omitempty"` // 同一物理事件对端 stable_code
	FamilyPeers    []string       `json:"family_peers,omitempty"`     // 同族对比候选 stable_code
}

// TraceResult trace 原语输出：候选因果链集合。
// v2.1 增 Relations：非因果关联（same_event/same_family）不参与遍历，以关联标注返回。
type TraceResult struct {
	StartAnomalyID string        `json:"start_anomaly_id"`
	MaxHops        int           `json:"max_hops"`
	Chains         []TraceChain  `json:"chains"`
	Relations      []RelationRow `json:"relations,omitempty"` // v2.1 非因果关联标注
}

// RelationRow trace 的非因果关联行：同事件对端 / 同族对端（带对方等级）。
type RelationRow struct {
	EdgeID        string                `json:"edge_id"`
	EdgeKind      model.EdgeKind        `json:"edge_kind"` // same_event / same_family
	OtherCode     string                `json:"other_stable_code"`
	OtherName     string                `json:"other_name"`
	OtherSeverity string                `json:"other_severity_online,omitempty"`
	EvidenceLevel model.EvidenceLevel   `json:"evidence_level"`
	Confidence    float64               `json:"confidence"`
	Status        model.KnowledgeStatus `json:"status"`
}

// TraceChain 一条候选根因链（多跳）。
type TraceChain struct {
	Hops          []TraceHop `json:"hops"`
	FullyCurated  bool       `json:"fully_curated"` // 逐跳全部 curated
	MinConfidence float64    `json:"min_confidence"`
	CombinedNote  string     `json:"combined_note,omitempty"` // 组合推导标注
}

// TraceHop 一跳：边 + 条件求值结果。
// v2.1 增 PropagationHint：目标节点的处置时钟档（seconds/minutes/hours），
// 供诊断紧迫性排序；告警到达顺序≠传播顺序，窗口判定只依赖 time_constraints。
type TraceHop struct {
	EdgeID          string                  `json:"edge_id"`
	EdgeKind        model.EdgeKind          `json:"edge_kind"` // 链内恒为 causal；显式携带便于消费方区分 relations
	TargetID        string                  `json:"target_anomaly_id"`
	TargetCode      string                  `json:"target_stable_code"`
	TargetName      string                  `json:"target_name"`
	Conditions      []model.ConditionClause `json:"conditions,omitempty"`
	Evaluations     []ConditionEval         `json:"evaluations,omitempty"`
	TimeConstraints string                  `json:"time_constraints,omitempty"`
	PropagationHint string                  `json:"propagation_hint,omitempty"` // v2.1 目标节点 clock_hint
	EvidenceLevel   model.EvidenceLevel     `json:"evidence_level"`
	Confidence      float64                 `json:"confidence"`
	Status          model.KnowledgeStatus   `json:"status"`
	RevisionID      string                  `json:"revision_id"`
}

// ConditionEval 单条条件求值：passed/failed/unknown。
// unknown 的条件作为待验证检查项交给调用方取证（evidence-driven）。
type ConditionEval struct {
	FactKey string `json:"fact_key"`
	Op      string `json:"op"`
	Result  string `json:"result"` // passed / failed / unknown
}

// EvidenceView evidence 原语输出：单条知识的证据回链。
type EvidenceView struct {
	EntityType model.EntityType `json:"entity_type"`
	EntityID   string           `json:"entity_id"`
	RevisionID string           `json:"revision_id"`
	Items      []EvidenceItem   `json:"items"`
}

// EvidenceItem 单条证据。
type EvidenceItem struct {
	EvidenceID string              `json:"evidence_id"`
	Kind       model.EvidenceKind  `json:"kind"`
	Level      model.EvidenceLevel `json:"level"`
	FragmentID string              `json:"fragment_id"`
	Summary    string              `json:"summary"` // 摘要：始终返回
	Content    string              `json:"content"` // 原文：权限分级后置 S3，本期直返
	SourceKind model.SourceKind    `json:"source_kind"`
	CreatedBy  model.CreatorKind   `json:"created_by"`
}

// GraphView 整图视图：全部节点与边（图谱可视化消费）。
type GraphView struct {
	Nodes []GraphNode `json:"nodes"`
	Edges []GraphEdge `json:"edges"`
}

// GraphNode 可视化节点。v2.1 增 severity/node_kind（前端区分节点形态用）。
type GraphNode struct {
	ID             string                `json:"id"`
	StableCode     string                `json:"stable_code"`
	Name           string                `json:"name"`
	Category       string                `json:"category"`
	Domain         string                `json:"domain,omitempty"`          // v2.1
	SeverityOnline string                `json:"severity_online,omitempty"` // v2.1
	NodeKind       model.NodeKind        `json:"node_kind,omitempty"`       // v2.1
	Status         model.KnowledgeStatus `json:"status"`
	RevisionID     string                `json:"revision_id"`
}

// MitigationRow 处置建议行。
type MitigationRow struct {
	MitigationCode string                `json:"mitigation_code"` // 处置手段（边源，如"更换光模块"）
	MitigationName string                `json:"mitigation_name"`
	EdgeID         string                `json:"edge_id"`
	ViaRootCause   string                `json:"via_root_cause,omitempty"` // 根因挂靠（stable_code）：非空时仅当诊断根因路径含此节点才建议
	EvidenceLevel  model.EvidenceLevel   `json:"evidence_level"`
	Confidence     float64               `json:"confidence"`
	Status         model.KnowledgeStatus `json:"status"`
	CaseSupport    int                   `json:"case_support_count"`
	FragmentRef    string                `json:"fragment_ref"` // 证据回链 ref
}

// Mitigations 处置查询：对某异常返回缓解手段（沿 mitigate 边入边）。
// rootCauseCode 非空时按根因挂靠过滤：无条件边 + 挂靠该根因的边（防张冠李戴）。
func (s *Service) Mitigations(anomalyCode, rootCauseCode string, includeDraft bool) ([]MitigationRow, error) {
	node, err := s.store.GetAnomalyByCode(anomalyCode)
	if err != nil {
		return nil, fmt.Errorf("anomaly: %w", err)
	}
	rootCauseID := ""
	if rootCauseCode != "" {
		rc, err := s.store.GetAnomalyByCode(rootCauseCode)
		if err != nil {
			return nil, fmt.Errorf("root cause: %w", err)
		}
		rootCauseID = rc.ID
	}
	status := model.StatusCurated
	if includeDraft {
		status = ""
	}
	rules, err := s.store.MitigationsFor(node.ID, rootCauseID, status)
	if err != nil {
		return nil, fmt.Errorf("list mitigations: %w", err)
	}
	rows := make([]MitigationRow, 0, len(rules))
	for _, r := range rules {
		src, err := s.store.GetAnomalyByID(r.SourceAnomalyID)
		if err != nil {
			continue
		}
		row := MitigationRow{
			MitigationCode: src.StableCode, MitigationName: src.Name,
			EdgeID: r.ID, EvidenceLevel: r.EvidenceLevel, Confidence: r.Confidence,
			Status: r.Status, CaseSupport: r.CaseSupportCount, FragmentRef: r.ID,
		}
		if r.MitigatedViaRootCause != nil {
			if via, err := s.store.GetAnomalyByID(*r.MitigatedViaRootCause); err == nil {
				row.ViaRootCause = via.StableCode
			}
		}
		rows = append(rows, row)
	}
	// 置信度降序；无根因挂靠的通用手段优先
	sort.SliceStable(rows, func(i, j int) bool {
		if (rows[i].ViaRootCause == "") != (rows[j].ViaRootCause == "") {
			return rows[i].ViaRootCause == ""
		}
		return rows[i].Confidence > rows[j].Confidence
	})
	return rows, nil
}

// IndicationRow 症状指示行（indicate 边双向查询的行）。
type IndicationRow struct {
	Conditions    []model.ConditionClause `json:"conditions"`
	Evaluations   []ConditionEval          `json:"evaluations"`
	EdgeID        string                   `json:"edge_id"`
	RevisionID    string                   `json:"revision_id"` // F5：读响应钉住修订版本
	OtherCode     string                   `json:"other_code"`  // 对端节点 stable_code
	OtherName     string                  `json:"other_name"`
	Direction     string                  `json:"direction"` // outgoing：我会表现为此症状 / incoming：此症状指示我
	EvidenceLevel model.EvidenceLevel     `json:"evidence_level"`
	Confidence    float64                 `json:"confidence"`
	Status        model.KnowledgeStatus   `json:"status"`
}

// Indications 症状查询（indicate 边）：
// direction=outgoing：根因异常 → 会表现哪些症状（正向解释）；
// direction=incoming：症状异常 ← 可能指示哪些根因（诊断反查，Agent 核心入口之一）。
func (s *Service) Indications(anomalyCode, direction string, includeDraft bool, optionalFacts ...map[string]interface{}) ([]IndicationRow, error) {
	var facts map[string]interface{}
	switch len(optionalFacts) {
	case 0:
	case 1:
		facts = optionalFacts[0]
	default:
		return nil, fmt.Errorf("expected at most one facts object")
	}
	node, err := s.store.GetAnomalyByCode(anomalyCode)
	if err != nil {
		return nil, fmt.Errorf("anomaly: %w", err)
	}
	if direction != "outgoing" && direction != "incoming" {
		return nil, fmt.Errorf("direction must be outgoing or incoming")
	}
	status := model.StatusCurated
	if includeDraft {
		status = ""
	}
	var rules []model.CausalRule
	if direction == "outgoing" {
		rules, err = s.store.IndicationsFrom(node.ID, status)
	} else {
		rules, err = s.store.IndicationsFor(node.ID, status)
	}
	if err != nil {
		return nil, fmt.Errorf("list indications: %w", err)
	}
	rows := make([]IndicationRow, 0, len(rules))
	for _, r := range rules {
		clauses, evaluations, viable := evaluateRuleConditions(r.Conditions, facts)
		if !viable {
			continue
		}
		otherID := r.TargetAnomalyID
		if direction == "incoming" {
			otherID = r.SourceAnomalyID
		}
		other, err := s.store.GetAnomalyByID(otherID)
		if err != nil {
			continue
		}
		rows = append(rows, IndicationRow{
			Conditions: clauses, Evaluations: evaluations,
			EdgeID: r.ID, RevisionID: r.CurrentRevisionID,
			OtherCode: other.StableCode, OtherName: other.Name,
			Direction: direction, EvidenceLevel: r.EvidenceLevel,
			Confidence: r.Confidence, Status: r.Status,
		})
	}
	sort.SliceStable(rows, func(i, j int) bool { return rows[i].Confidence > rows[j].Confidence })
	return rows, nil
}

// GraphEdge 可视化边（源/目标用 stable_code，便于前端直连）。
// v2.1 增 EdgeKind：same_event/same_family 需要不同的渲染（虚线关联，非因果箭头）。
type GraphEdge struct {
	ID            string                `json:"id"`
	Source        string                `json:"source"`
	Target        string                `json:"target"`
	EdgeKind      model.EdgeKind        `json:"edge_kind"`
	EdgeType      model.EdgeType        `json:"edge_type"`
	EvidenceLevel model.EvidenceLevel   `json:"evidence_level"`
	Confidence    float64               `json:"confidence"`
	Status        model.KnowledgeStatus `json:"status"`
	ReviewFlagged bool                  `json:"review_flagged"`
	CaseSupport   int                   `json:"case_support_count"`
}

// Graph 返回整图（节点 + 边），供前端力导向可视化。
func (s *Service) Graph() (*GraphView, error) {
	nodes, err := s.store.ListAllAnomalies(0)
	if err != nil {
		return nil, fmt.Errorf("list nodes: %w", err)
	}
	rules, err := s.store.ListAllCausalRules(0)
	if err != nil {
		return nil, fmt.Errorf("list edges: %w", err)
	}
	codeByID := make(map[string]string, len(nodes))
	view := &GraphView{Nodes: []GraphNode{}, Edges: []GraphEdge{}}
	for _, n := range nodes {
		codeByID[n.ID] = n.StableCode
		gn := GraphNode{ID: n.ID, StableCode: n.StableCode, Name: n.Name, Category: n.Category,
			Domain: n.Domain, SeverityOnline: n.SeverityOnline, NodeKind: n.NodeKind, Status: n.Status}
		if rev, err := s.store.LatestRevision(model.EntityAnomalyType, n.ID); err == nil {
			gn.RevisionID = rev.ID
		}
		view.Nodes = append(view.Nodes, gn)
	}
	for _, r := range rules {
		src, ok1 := codeByID[r.SourceAnomalyID]
		dst, ok2 := codeByID[r.TargetAnomalyID]
		if !ok1 || !ok2 {
			continue // 孤儿边跳过
		}
		view.Edges = append(view.Edges, GraphEdge{
			ID: r.ID, Source: src, Target: dst, EdgeKind: r.EdgeKind, EdgeType: r.EdgeType,
			EvidenceLevel: r.EvidenceLevel, Confidence: r.Confidence,
			Status: r.Status, ReviewFlagged: r.ReviewFlagged, CaseSupport: r.CaseSupportCount,
		})
	}
	return view, nil
}

// KnowledgeRow 知识清单行（三类统一视图，字段对齐展示需要）。
type KnowledgeRow struct {
	ID   string `json:"id"`
	Kind string `json:"kind"` // anomaly / rule / mapping
	// anomaly
	StableCode string `json:"stable_code,omitempty"`
	Name       string `json:"name,omitempty"`
	Category   string `json:"category,omitempty"`
	// v2.1 anomaly 字段（场景关系图着色与 tooltip 用）
	Domain         string         `json:"domain,omitempty"`
	SeverityOnline string         `json:"severity_online,omitempty"`
	NodeKind       model.NodeKind `json:"node_kind,omitempty"`
	ClockHint      string         `json:"clock_hint,omitempty"`
	// rule
	SourceCode string `json:"source_code,omitempty"`
	TargetCode string `json:"target_code,omitempty"`
	// mapping
	AlertSignature string `json:"alert_signature,omitempty"`
	// 通用
	EdgeKind      model.EdgeKind        `json:"edge_kind,omitempty"` // v2.1：rule 行携带（anomaly/mapping 行缺省）
	EdgeType      model.EdgeType        `json:"edge_type,omitempty"`
	EvidenceLevel model.EvidenceLevel   `json:"evidence_level,omitempty"`
	Confidence    float64               `json:"confidence,omitempty"`
	CaseSupport   int                   `json:"case_support_count,omitempty"`
	Status        model.KnowledgeStatus `json:"status"`
	ReviewFlagged bool                  `json:"review_flagged,omitempty"`
	RevisionID    string                `json:"revision_id"`
	UpdatedAt     string                `json:"updated_at"`
}

// KnowledgeList 知识清单查询结果。
type KnowledgeList struct {
	Kind  string         `json:"kind"`
	Total int64          `json:"total"`
	Rows  []KnowledgeRow `json:"rows"`
}

// Knowledge 按类型分页列出知识（知识清单入口）。
// kind: anomaly / rule / mapping；status、q 可选；一次查一类，前端分区各取一次。
func (s *Service) Knowledge(kind string, status model.KnowledgeStatus, q string, limit, offset int) (*KnowledgeList, error) {
	if limit <= 0 || limit > 200 {
		limit = 50
	}
	if offset < 0 {
		offset = 0
	}
	out := &KnowledgeList{Kind: kind, Rows: []KnowledgeRow{}}

	switch kind {
	case "anomaly":
		list, total, err := s.store.ListAnomaliesPage(status, q, limit, offset)
		if err != nil {
			return nil, fmt.Errorf("list anomalies: %w", err)
		}
		out.Total = total
		for _, n := range list {
			row := KnowledgeRow{ID: n.ID, Kind: kind, StableCode: n.StableCode, Name: n.Name,
				Category: n.Category, Status: n.Status, UpdatedAt: n.UpdatedAt.UTC().Format(time.RFC3339)}
			if rev, err := s.store.LatestRevision(model.EntityAnomalyType, n.ID); err == nil {
				row.RevisionID = rev.ID
			}
			out.Rows = append(out.Rows, row)
		}
	case "rule":
		list, total, err := s.store.ListRulesPage(status, q, limit, offset)
		if err != nil {
			return nil, fmt.Errorf("list rules: %w", err)
		}
		out.Total = total
		rows, err := s.ruleRows(list)
		if err != nil {
			return nil, err
		}
		out.Rows = rows
	case "mapping":
		list, total, err := s.store.ListMappingsPage(status, q, limit, offset)
		if err != nil {
			return nil, fmt.Errorf("list mappings: %w", err)
		}
		out.Total = total
		nodes, err := s.store.ListAllAnomalies(0)
		if err != nil {
			return nil, fmt.Errorf("list nodes: %w", err)
		}
		byID := make(map[string]model.AnomalyType, len(nodes))
		for _, n := range nodes {
			byID[n.ID] = n
		}
		for _, m := range list {
			row := KnowledgeRow{ID: m.ID, Kind: kind, AlertSignature: m.AlertSignature,
				Confidence: m.Confidence, EvidenceLevel: m.EvidenceLevel, Status: m.Status,
				UpdatedAt: m.UpdatedAt.UTC().Format(time.RFC3339)}
			if n, ok := byID[m.AnomalyID]; ok {
				row.StableCode = n.StableCode
				row.Name = n.Name
			}
			if rev, err := s.store.LatestRevision(model.EntityAlertMapping, m.ID); err == nil {
				row.RevisionID = rev.ID
			}
			out.Rows = append(out.Rows, row)
		}
	default:
		return nil, fmt.Errorf("unknown kind %q (expect anomaly/rule/mapping)", kind)
	}
	return out, nil
}

// ruleRows 因果边 → 清单行；知识清单与复核队列共用（同构输出，字段 snake_case）。
func (s *Service) ruleRows(rules []model.CausalRule) ([]KnowledgeRow, error) {
	// id→code 映射（节点规模小，全量取一次）
	nodes, err := s.store.ListAllAnomalies(0)
	if err != nil {
		return nil, fmt.Errorf("list nodes: %w", err)
	}
	codeByID := make(map[string]string, len(nodes))
	for _, n := range nodes {
		codeByID[n.ID] = n.StableCode
	}
	rows := make([]KnowledgeRow, 0, len(rules))
	for _, r := range rules {
		row := KnowledgeRow{ID: r.ID, Kind: "rule",
			SourceCode: codeByID[r.SourceAnomalyID], TargetCode: codeByID[r.TargetAnomalyID],
			EdgeKind: r.EdgeKind, EdgeType: r.EdgeType, EvidenceLevel: r.EvidenceLevel, Confidence: r.Confidence, CaseSupport: r.CaseSupportCount,
			Status: r.Status, ReviewFlagged: r.ReviewFlagged,
			UpdatedAt: r.UpdatedAt.UTC().Format(time.RFC3339)}
		if rev, err := s.store.LatestRevision(model.EntityCausalRule, r.ID); err == nil {
			row.RevisionID = rev.ID
		}
		rows = append(rows, row)
	}
	return rows, nil
}

// ---------- 场景 ----------

// ScenarioCard 场景卡片：按场景聚合的统计视图（前端卡片墙用）。
type ScenarioCard struct {
	Code            string `json:"code"`
	Name            string `json:"name"`
	Domain          string `json:"domain"`
	Description     string `json:"description"`
	NodeCount       int    `json:"node_count"`
	EdgeCount       int    `json:"edge_count"` // 两端均在场景内的边
	CuratedEdges    int    `json:"curated_edges"`
	DraftEdges      int    `json:"draft_edges"`
	AlertCount      int    `json:"alert_count"`      // 场景内节点关联的 distinct 告警入口
	MitigationCount int    `json:"mitigation_count"` // 场景内 mitigate 边数
}

// ScenarioDetail 场景详情：成员节点与场景内边（行结构与知识清单同构）。
type ScenarioDetail struct {
	Scenario ScenarioCard   `json:"scenario"`
	Nodes    []KnowledgeRow `json:"nodes"`
	Edges    []ScenarioEdge `json:"edges"`
}

// ScenarioEdge 仅展示规则声明的条件，场景详情没有观测事实，不求值。
type ScenarioEdge struct {
	KnowledgeRow
	Conditions []model.ConditionClause `json:"conditions"`
}

// ScenarioCards 全部场景卡片：领域 → 场景 → 知识的组织维度。
func (s *Service) ScenarioCards() ([]ScenarioCard, error) {
	scenarios, err := s.store.ListScenarios()
	if err != nil {
		return nil, fmt.Errorf("list scenarios: %w", err)
	}
	allRules, err := s.store.ListAllCausalRules(0)
	if err != nil {
		return nil, fmt.Errorf("list rules: %w", err)
	}
	allMaps, _, err := s.store.ListMappingsPage("", "", 1000, 0)
	if err != nil {
		return nil, fmt.Errorf("list mappings: %w", err)
	}

	cards := make([]ScenarioCard, 0, len(scenarios))
	for _, sc := range scenarios {
		members, err := s.store.ListScenarioNodes(sc.ID)
		if err != nil {
			return nil, fmt.Errorf("list scenario nodes: %w", err)
		}
		card := ScenarioCard{Code: sc.Code, Name: sc.Name, Domain: sc.Domain, Description: sc.Description, NodeCount: len(members)}
		memberIDs := make(map[string]bool, len(members))
		for _, m := range members {
			memberIDs[m.AnomalyID] = true
		}
		for _, r := range allRules {
			if memberIDs[r.SourceAnomalyID] && memberIDs[r.TargetAnomalyID] {
				card.EdgeCount++
				if r.Status == model.StatusCurated {
					card.CuratedEdges++
				} else {
					card.DraftEdges++
				}
				if r.EdgeType == model.EdgeMitigate {
					card.MitigationCount++
				}
			}
		}
		alerts := map[string]bool{}
		for _, m := range allMaps {
			if memberIDs[m.AnomalyID] {
				alerts[m.AlertSignature] = true
			}
		}
		card.AlertCount = len(alerts)
		cards = append(cards, card)
	}
	return cards, nil
}

// ScenarioDetailByCode 单场景详情：成员节点行 + 场景内边行。
func (s *Service) ScenarioDetailByCode(code string) (*ScenarioDetail, error) {
	sc, err := s.store.GetScenarioByCode(code)
	if err != nil {
		return nil, err
	}
	members, err := s.store.ListScenarioNodes(sc.ID)
	if err != nil {
		return nil, fmt.Errorf("list scenario nodes: %w", err)
	}
	detail := &ScenarioDetail{Nodes: []KnowledgeRow{}, Edges: []ScenarioEdge{}}
	nodeRows := make([]model.AnomalyType, 0, len(members))
	for _, m := range members {
		if n, err := s.store.GetAnomalyByID(m.AnomalyID); err == nil {
			nodeRows = append(nodeRows, *n)
		}
	}
	// 节点行
	for _, n := range nodeRows {
		row := KnowledgeRow{ID: n.ID, Kind: "anomaly", StableCode: n.StableCode, Name: n.Name,
			Category: n.Category, Domain: n.Domain, SeverityOnline: n.SeverityOnline,
			NodeKind: n.NodeKind, ClockHint: n.ClockHint,
			Status: n.Status, UpdatedAt: n.UpdatedAt.UTC().Format(time.RFC3339)}
		if rev, err := s.store.LatestRevision(model.EntityAnomalyType, n.ID); err == nil {
			row.RevisionID = rev.ID
		}
		detail.Nodes = append(detail.Nodes, row)
	}
	// 场景内边行（复用 ruleRows 的行结构）
	memberIDs := make(map[string]bool, len(members))
	for _, m := range members {
		memberIDs[m.AnomalyID] = true
	}
	allRules, err := s.store.ListAllCausalRules(0)
	if err != nil {
		return nil, fmt.Errorf("list rules: %w", err)
	}
	inScenario := make([]model.CausalRule, 0)
	for _, r := range allRules {
		if memberIDs[r.SourceAnomalyID] && memberIDs[r.TargetAnomalyID] {
			inScenario = append(inScenario, r)
		}
	}
	edgeRows, err := s.ruleRows(inScenario)
	if err != nil {
		return nil, err
	}
	for i, row := range edgeRows {
		clauses, err := parseRuleConditions(inScenario[i].Conditions)
		if err != nil {
			return nil, fmt.Errorf("rule %s conditions: %w", row.ID, err)
		}
		detail.Edges = append(detail.Edges, ScenarioEdge{KnowledgeRow: row, Conditions: clauses})
	}
	// 卡片统计复用
	cards, err := s.ScenarioCards()
	if err != nil {
		return nil, err
	}
	for _, c := range cards {
		if c.Code == code {
			detail.Scenario = c
			break
		}
	}
	return detail, nil
}

// UpsertScenario 创建/更新场景（专家或管线显式定义；不做自动聚类）。
func (s *Service) UpsertScenario(sc *model.Scenario) error {
	if sc.Code == "" || sc.Name == "" {
		return fmt.Errorf("scenario code and name are required")
	}
	_, err := s.store.UpsertScenario(sc)
	return err
}

// AssignScenarioNodes 把异常节点指派进场景（幂等；不存在的 stable_code 报错不静默跳过）。
func (s *Service) AssignScenarioNodes(scenarioCode string, stableCodes []string, operator string) (int, error) {
	sc, err := s.store.GetScenarioByCode(scenarioCode)
	if err != nil {
		return 0, err
	}
	assigned := 0
	for _, code := range stableCodes {
		n, err := s.store.GetAnomalyByCode(code)
		if err != nil {
			return assigned, fmt.Errorf("anomaly %s: %w", code, err)
		}
		if err := s.store.AddScenarioNode(sc.ID, n.ID); err != nil {
			return assigned, fmt.Errorf("assign %s: %w", code, err)
		}
		assigned++
	}
	_ = operator // 审计记录后置 S3；先保持签名一致
	return assigned, nil
}

// Lookup 告警入口（旧式单串/拼接键）：signature → 候选异常。draft 默认排除，includeDraft 须审核权限（由 handler 校验）。
func (s *Service) Lookup(alertSignature string, includeDraft bool) (*LookupResult, error) {
	status := model.StatusCurated
	if includeDraft {
		status = ""
	}
	mappings, err := s.store.ListMappingsByAlert(alertSignature, status)
	if err != nil {
		return nil, fmt.Errorf("list mappings: %w", err)
	}
	return s.assembleLookup(alertSignature, mappings, includeDraft)
}

// LookupStructured v2.1 结构化 signature 查询：域 + 采集通道 + 键值 → 候选异常。
// 四域四通道键形不同（正则/trap 名/指标阈值/监控点路径等），sig_key 按通道定形。
func (s *Service) LookupStructured(domain, channel, sigKey string, includeDraft bool) (*LookupResult, error) {
	if domain == "" || channel == "" || sigKey == "" {
		return nil, fmt.Errorf("domain, channel and sig_key are required")
	}
	mappings, err := s.store.ListMappingsByStructured(domain, channel, sigKey, statusFilter(includeDraft))
	if err != nil {
		return nil, fmt.Errorf("list mappings: %w", err)
	}
	return s.assembleLookup(domain+"|"+channel+"|"+sigKey, mappings, includeDraft)
}

// statusFilter 统一 draft 过滤策略。
func statusFilter(includeDraft bool) model.KnowledgeStatus {
	if includeDraft {
		return ""
	}
	return model.StatusCurated
}

// assembleLookup 映射行 → 候选列表（含 v2.1 severity/peers 标注）。
func (s *Service) assembleLookup(sig string, mappings []model.AlertMapping, includeDraft bool) (*LookupResult, error) {
	res := &LookupResult{AlertSignature: sig, Candidates: []LookupCandidate{}}
	for _, m := range mappings {
		node, err := s.store.GetAnomalyByID(m.AnomalyID)
		if err != nil {
			continue // 孤儿映射跳过，不中断查询
		}
		revID := ""
		if rev, err := s.store.LatestRevision(model.EntityAlertMapping, m.ID); err == nil {
			revID = rev.ID
		}
		cand := LookupCandidate{
			AnomalyID: node.ID, StableCode: node.StableCode, Name: node.Name,
			Confidence: m.Confidence, EvidenceLevel: m.EvidenceLevel,
			RevisionID: revID, Status: m.Status,
			Domain: node.Domain, SeverityOnline: node.SeverityOnline, SeverityDict: node.SeverityDict,
			NodeKind: node.NodeKind, ClockHint: node.ClockHint,
		}
		// v2.1 非因果关联标注：同事件对端 / 同族对比（不进入候选因果链）
		cand.SameEventPeers = s.peerCodes(node.ID, model.EdgeKindSameEvent, includeDraft)
		cand.FamilyPeers = s.peerCodes(node.ID, model.EdgeKindSameFamily, includeDraft)
		res.Candidates = append(res.Candidates, cand)
	}
	// 置信度降序，输出有界
	sort.Slice(res.Candidates, func(i, j int) bool {
		return res.Candidates[i].Confidence > res.Candidates[j].Confidence
	})
	return res, nil
}

// peerCodes 节点的非因果关联对端 stable_code 列表（去重）。
func (s *Service) peerCodes(anomalyID string, kind model.EdgeKind, includeDraft bool) []string {
	edges, err := s.store.ListRelations(anomalyID, kind, statusFilter(includeDraft))
	if err != nil || len(edges) == 0 {
		return nil
	}
	seen := map[string]bool{}
	var out []string
	for _, e := range edges {
		other := e.TargetAnomalyID
		if other == anomalyID {
			other = e.SourceAnomalyID
		}
		if seen[other] {
			continue
		}
		seen[other] = true
		if n, err := s.store.GetAnomalyByID(other); err == nil {
			out = append(out, n.StableCode)
		}
	}
	return out
}

// Trace 候选根因链遍历：从起始异常沿出边 BFS，条件求值，输出 top-k 链。
// facts 为调用方已知观测；求值失败的边不可走（防止可能性被放大成必然性）。
func (s *Service) Trace(startCode string, maxHops, topK int, facts map[string]interface{}, includeDraft bool) (*TraceResult, error) {
	if maxHops <= 0 {
		maxHops = s.cfg.MaxHops // 缺省取配置默认（3）；显式传值允许超过默认
	} else if maxHops > 10 {
		maxHops = 10 // 硬上限防滥用；cfg.MaxHops 是缺省值而非用户上限
	}
	if topK <= 0 || topK > 20 {
		topK = s.cfg.TopK
	}
	start, err := s.store.GetAnomalyByCode(startCode)
	if err != nil {
		return nil, fmt.Errorf("start anomaly: %w", err)
	}
	status := model.StatusCurated
	if includeDraft {
		status = ""
	}

	res := &TraceResult{StartAnomalyID: start.ID, MaxHops: maxHops, Chains: []TraceChain{}}
	// DFS 收集所有 ≤maxHops 的链（环检测：同链不重复访节点）
	var walk func(nodeID string, hops []TraceHop, visited map[string]bool)
	walk = func(nodeID string, hops []TraceHop, visited map[string]bool) {
		if len(hops) >= maxHops {
			return
		}
		// trace 语义 = 根因传播：只遍历 trigger 边，mitigate/indicate/prevent 不入根因链
		edges, err := s.store.ListEdgesFrom(nodeID, status, model.EdgeTrigger)
		if err != nil {
			return
		}
		for _, e := range edges {
			if visited[e.TargetAnomalyID] {
				continue // 环：跳过
			}
			hop, ok := s.buildHop(e, facts)
			if !ok {
				continue // 条件 failed 的边不可走
			}
			next := append(hops, hop)
			chain := TraceChain{Hops: append([]TraceHop(nil), next...)}
			chain.FullyCurated = true
			chain.MinConfidence = 1.0
			for _, h := range chain.Hops {
				if h.Status != model.StatusCurated {
					chain.FullyCurated = false
				}
				if h.Confidence < chain.MinConfidence {
					chain.MinConfidence = h.Confidence
				}
			}
			if !chain.FullyCurated {
				chain.CombinedNote = "组合推导，未逐链审核"
			}
			res.Chains = append(res.Chains, chain)
			nv := make(map[string]bool, len(visited)+1)
			for k := range visited {
				nv[k] = true
			}
			nv[e.TargetAnomalyID] = true
			walk(e.TargetAnomalyID, next, nv)
		}
	}
	seed := map[string]bool{start.ID: true}
	walk(start.ID, []TraceHop{}, seed)

	// v2.1：非因果关联（same_event/same_family）不参与遍历，在 relations 区返回。
	// 覆盖起点与链上节点（同事件对端常是跨域取证入口），按边去重。
	relNodes := map[string]bool{start.ID: true}
	for _, c := range res.Chains {
		for _, h := range c.Hops {
			relNodes[h.TargetID] = true
		}
	}
	seenEdge := map[string]bool{}
	res.Relations = []RelationRow{}
	for nodeID := range relNodes {
		for _, kind := range []model.EdgeKind{model.EdgeKindSameEvent, model.EdgeKindSameFamily} {
			edges, err := s.store.ListRelations(nodeID, kind, status)
			if err != nil {
				continue
			}
			for _, e := range edges {
				if seenEdge[e.ID] {
					continue
				}
				seenEdge[e.ID] = true
				otherID := e.TargetAnomalyID
				if otherID == nodeID {
					otherID = e.SourceAnomalyID
				}
				row := RelationRow{EdgeID: e.ID, EdgeKind: e.EdgeKind, EvidenceLevel: e.EvidenceLevel,
					Confidence: e.Confidence, Status: e.Status}
				if other, err := s.store.GetAnomalyByID(otherID); err == nil {
					row.OtherCode, row.OtherName, row.OtherSeverity = other.StableCode, other.Name, other.SeverityOnline
				}
				res.Relations = append(res.Relations, row)
			}
		}
	}

	// 排序：全 curated 优先，再按最小置信度降序；截断 top-k
	sort.SliceStable(res.Chains, func(i, j int) bool {
		if res.Chains[i].FullyCurated != res.Chains[j].FullyCurated {
			return res.Chains[i].FullyCurated
		}
		if len(res.Chains[i].Hops) != len(res.Chains[j].Hops) {
			return len(res.Chains[i].Hops) < len(res.Chains[j].Hops) // 短链（更直接根因）优先
		}
		return res.Chains[i].MinConfidence > res.Chains[j].MinConfidence
	})
	if len(res.Chains) > topK {
		res.Chains = res.Chains[:topK]
	}
	return res, nil
}

// buildHop 构造一跳并求值条件；返回 ok=false 表示边不可走（条件 failed）。
func (s *Service) buildHop(e model.CausalRule, facts map[string]interface{}) (TraceHop, bool) {
	hop := TraceHop{
		EdgeID: e.ID, TargetID: e.TargetAnomalyID,
		EdgeKind:        e.EdgeKind,
		TimeConstraints: e.TimeConstraints,
		EvidenceLevel:   e.EvidenceLevel, Confidence: e.Confidence,
		Status: e.Status,
	}
	if node, err := s.store.GetAnomalyByID(e.TargetAnomalyID); err == nil {
		hop.TargetCode, hop.TargetName = node.StableCode, node.Name
		hop.PropagationHint = node.ClockHint // v2.1 处置时钟档：诊断紧迫性排序
	}
	if rev, err := s.store.LatestRevision(model.EntityCausalRule, e.ID); err == nil {
		hop.RevisionID = rev.ID
	}
	var viable bool
	hop.Conditions, hop.Evaluations, viable = evaluateRuleConditions(e.Conditions, facts)
	return hop, viable
}

func parseRuleConditions(raw string) ([]model.ConditionClause, error) {
	clauses := []model.ConditionClause{}
	if raw == "" {
		return clauses, nil // 旧规则用空串表示无条件
	}
	if err := json.Unmarshal([]byte(raw), &clauses); err != nil {
		return nil, err
	}
	if clauses == nil {
		return nil, fmt.Errorf("expected condition array")
	}
	for i, c := range clauses {
		if strings.TrimSpace(c.FactKey) == "" || c.Op == "" || (c.Op != "exists" && c.Value == nil) {
			return nil, fmt.Errorf("incomplete clause at index %d", i)
		}
	}
	return clauses, nil
}

func evaluateRuleConditions(raw string, facts map[string]interface{}) ([]model.ConditionClause, []ConditionEval, bool) {
	clauses, err := parseRuleConditions(raw)
	if err != nil {
		return nil, nil, false // 损坏的数据不能按无条件边处理
	}
	evals := make([]ConditionEval, len(clauses))
	for i, c := range clauses {
		result := "unknown"
		switch evalCondition(c, facts) {
		case evalFailed:
			return nil, nil, false
		case evalPassed:
			result = "passed"
		}
		evals[i] = ConditionEval{FactKey: c.FactKey, Op: c.Op, Result: result}
	}
	return clauses, evals, true
}

const (
	evalUnknown = iota
	evalPassed
	evalFailed
)

// evalCondition 受控条件求值：只支持受控算符，不执行任意脚本。
func evalCondition(c model.ConditionClause, facts map[string]interface{}) int {
	v, ok := facts[c.FactKey]
	if !ok || v == nil {
		return evalUnknown
	}
	switch c.Op {
	case "exists":
		return evalPassed
	case "eq":
		if fmt.Sprintf("%v", v) == fmt.Sprintf("%v", c.Value) {
			return evalPassed
		}
		return evalFailed
	case "ne":
		if fmt.Sprintf("%v", v) != fmt.Sprintf("%v", c.Value) {
			return evalPassed
		}
		return evalFailed
	case "gt", "lt", "gte", "lte":
		f, ok1 := toFloat(v)
		cv, ok2 := toFloat(c.Value)
		if !ok1 || !ok2 {
			return evalUnknown
		}
		switch c.Op {
		case "gt":
			return boolToEval(f > cv)
		case "lt":
			return boolToEval(f < cv)
		case "gte":
			return boolToEval(f >= cv)
		case "lte":
			return boolToEval(f <= cv)
		}
	}
	return evalUnknown
}

func boolToEval(b bool) int {
	if b {
		return evalPassed
	}
	return evalFailed
}

func toFloat(v interface{}) (float64, bool) {
	switch n := v.(type) {
	case float64:
		return n, true
	case float32:
		return float64(n), true
	case int:
		return float64(n), true
	case int64:
		return float64(n), true
	case json.Number:
		f, err := n.Float64()
		return f, err == nil
	case string:
		var f float64
		if _, err := fmt.Sscanf(n, "%g", &f); err == nil {
			return f, true
		}
	}
	return 0, false
}

// Evidence 出处回链：实体的全部证据。权限分级本期不启用（2026-11-16 决定后置 S3），原文直返。
// entityRef 接受异常 stable_code 或边 ID。
func (s *Service) Evidence(entityRef string) (*EvidenceView, error) {
	// 先按边 ID，再按异常 stable_code 解析
	et := model.EntityCausalRule
	var entityID string
	if rule, err := s.store.GetCausalRule(entityRef); err == nil {
		entityID = rule.ID
	} else if node, err := s.store.GetAnomalyByCode(entityRef); err == nil {
		et, entityID = model.EntityAnomalyType, node.ID
	} else if !strings.Contains(entityRef, "/") && strings.HasPrefix(entityRef, "map_") {
		et = model.EntityAlertMapping
		entityID = strings.TrimPrefix(entityRef, "map_")
	} else {
		return nil, repository.ErrNotFound
	}
	evList, err := s.store.ListEvidenceByEntity(et, entityID)
	if err != nil {
		return nil, fmt.Errorf("list evidence: %w", err)
	}
	view := &EvidenceView{EntityType: et, EntityID: entityID, Items: []EvidenceItem{}}
	if rev, err := s.store.LatestRevision(et, entityID); err == nil {
		view.RevisionID = rev.ID
	}
	for _, ev := range evList {
		item := EvidenceItem{
			EvidenceID: ev.ID, Kind: ev.Kind, FragmentID: ev.FragmentID,
			CreatedBy: ev.CreatedBy,
		}
		switch ev.Kind {
		case model.EvidenceKindCase:
			item.Level = model.EvidenceCaseVerified
		case model.EvidenceKindRuntime:
			item.Level = model.EvidenceRuntimeVerified // v2.1 运行实证：真实告警样本
		case model.EvidenceKindDoc:
			item.Level = model.EvidenceDocExplicit
		case model.EvidenceKindExpert:
			item.Level = model.EvidenceExpertOnly
		default:
			item.Level = model.EvidenceInferred
		}
		if src, err := s.store.GetSource(ev.SourceID); err == nil {
			item.SourceKind = src.Kind
		}
		if frag, err := s.store.GetFragment(ev.FragmentID); err == nil {
			item.Summary = frag.Summary
			item.Content = frag.Content // 权限分级后置：原文直返
		}
		view.Items = append(view.Items, item)
	}
	return view, nil
}

// AnomalyRow 故障类型行（GET /api/v1/anomalies）：v2.1 全字段暴露。
// 字段空值照常输出（无 omitempty）：前端"—"占位与字段释义对照，契约稳定。
type AnomalyRow struct {
	ID             string                `json:"id"`
	StableCode     string                `json:"stable_code"`
	Name           string                `json:"name"`
	Category       string                `json:"category"`
	Domain         string                `json:"domain"`
	SeverityOnline string                `json:"severity_online"`
	SeverityDict   string                `json:"severity_dict"`
	Discriminator  string                `json:"discriminator"` // v2.1 成族码判别要点（独立码空值照常输出）
	NodeKind       model.NodeKind        `json:"node_kind"`
	ClockHint      string                `json:"clock_hint"`
	Status         model.KnowledgeStatus `json:"status"`
	RevisionID     string                `json:"revision_id"`
	UpdatedAt      string                `json:"updated_at"`
}

// AnomaliesList /api/v1/anomalies 响应。
type AnomaliesList struct {
	Total int64        `json:"total"`
	Rows  []AnomalyRow `json:"rows"`
}

// Anomalies 故障类型分页列表（2026-11-23 用户切片：全字段暴露供界面展示）。
// status（两态校验在 handler）/domain/q 可选过滤；node_kind 空→atomic（DDL 默认）。
func (s *Service) Anomalies(status model.KnowledgeStatus, domain, q string, limit, offset int) (*AnomaliesList, error) {
	if limit <= 0 || limit > 200 {
		limit = 50
	}
	if offset < 0 {
		offset = 0
	}
	list, total, err := s.store.ListAnomaliesFiltered(status, domain, q, limit, offset)
	if err != nil {
		return nil, fmt.Errorf("list anomalies: %w", err)
	}
	out := &AnomaliesList{Total: total, Rows: []AnomalyRow{}}
	for _, n := range list {
		nodeKind := n.NodeKind
		if nodeKind == "" {
			nodeKind = model.NodeKindAtomic
		}
		row := AnomalyRow{
			ID: n.ID, StableCode: n.StableCode, Name: n.Name, Category: n.Category,
			Domain: n.Domain, SeverityOnline: n.SeverityOnline, SeverityDict: n.SeverityDict,
			Discriminator: n.Discriminator,
			NodeKind:      nodeKind, ClockHint: n.ClockHint, Status: n.Status,
			UpdatedAt: n.UpdatedAt.UTC().Format(time.RFC3339),
		}
		if rev, err := s.store.LatestRevision(model.EntityAnomalyType, n.ID); err == nil {
			row.RevisionID = rev.ID
		}
		out.Rows = append(out.Rows, row)
	}
	return out, nil
}
