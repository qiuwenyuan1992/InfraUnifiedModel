// candidate_test.go 新边候选与知识空白上报：真实失败测试先行。
// 覆盖：空白幂等上报、候选全生命周期（提案→队列→签发落 draft 边→空白闭环）、
// 悬空节点拒绝、退回不落边、同形态边幂等。
package service

import (
	"testing"

	"UnifiedInfraOKB/internal/model"
	"UnifiedInfraOKB/internal/repository"
	"github.com/glebarez/sqlite"
	"gorm.io/gorm"
	"path/filepath"
)

func newCandidateTestService(t *testing.T) *Service {
	t.Helper()
	db, err := gorm.Open(sqlite.Open(filepath.Join(t.TempDir(), "candidate.db")))
	if err != nil {
		t.Fatal(err)
	}
	store, err := repository.New(db, true)
	if err != nil {
		t.Fatal(err)
	}
	// 节点：源/目标各一（xid.154 场景形态）
	for _, a := range []model.AnomalyType{
		{ID: "src", StableCode: "gpu.xid.154", Name: "Xid154", Status: model.StatusCurated},
		{ID: "dst", StableCode: "server.action.gpu_replace", Name: "换卡", Status: model.StatusCurated},
	} {
		if err := db.Create(&a).Error; err != nil {
			t.Fatal(err)
		}
	}
	return New(store, nil, DefaultConfig())
}

func TestReportKnowledgeGapIdempotent(t *testing.T) {
	s := newCandidateTestService(t)
	in := ReportGapInput{AnomalyCode: "gpu.xid.154", DiagnosisRef: "diagnosis:SIM-004", Notes: "无恢复动作出边"}
	r1, err := s.ReportKnowledgeGap(in, "diag-agent")
	if err != nil || !r1.Recorded {
		t.Fatalf("首次上报: %+v %v", r1, err)
	}
	// 幂等：同 diagnosis_ref+anomaly_code 重复上报不重复计数
	r2, err := s.ReportKnowledgeGap(in, "diag-agent")
	if err != nil {
		t.Fatal(err)
	}
	if r2.Recorded {
		t.Fatal("重复上报必须幂等忽略")
	}
	// 不同诊断各记一条
	r3, err := s.ReportKnowledgeGap(ReportGapInput{AnomalyCode: "gpu.xid.154", DiagnosisRef: "diagnosis:OTHER"}, "diag-agent")
	if err != nil || !r3.Recorded {
		t.Fatalf("不同诊断上报: %+v %v", r3, err)
	}
	q, err := s.KnowledgeGaps("pending")
	if err != nil {
		t.Fatal(err)
	}
	if len(q.Items) != 2 {
		t.Fatalf("pending 空白应为 2 条: %+v", q.Items)
	}
}

func TestReportKnowledgeGapUnknownCode(t *testing.T) {
	s := newCandidateTestService(t)
	if _, err := s.ReportKnowledgeGap(ReportGapInput{AnomalyCode: "no.such.code", DiagnosisRef: "diagnosis:X"}, "diag-agent"); err == nil {
		t.Fatal("未知 stable_code 上报必须拒绝——不登记悬空空白")
	}
}

func TestEdgeCandidateLifecycle(t *testing.T) {
	s := newCandidateTestService(t)
	gap, err := s.ReportKnowledgeGap(ReportGapInput{AnomalyCode: "gpu.xid.154", DiagnosisRef: "diagnosis:SIM-004"}, "diag-agent")
	if err != nil {
		t.Fatal(err)
	}
	// 诊断侧提案：xid.154 无恢复动作知识 → 提议 mitigate 边（换卡 → xid.154 恢复）
	cand, err := s.CreateEdgeCandidate(EdgeCandidateInput{
		SourceStableCode: "server.action.gpu_replace", TargetStableCode: "gpu.xid.154",
		EdgeKind: model.EdgeKindCausal, EdgeType: model.EdgeMitigate,
		Reason: "SIM-004 演练：恢复动作建议补知识形态", GapID: gap.GapID,
	}, "diag-agent")
	if err != nil {
		t.Fatal(err)
	}
	if cand.Status != "pending" {
		t.Fatalf("新候选必须 pending: %+v", cand)
	}
	pending, err := s.PendingEdgeCandidates()
	if err != nil || len(pending.Items) != 1 {
		t.Fatalf("候选队列: %+v %v", pending, err)
	}
	// 重复提案幂等：同源同目标同语义命中同一候选
	cand2, err := s.CreateEdgeCandidate(EdgeCandidateInput{
		SourceStableCode: "server.action.gpu_replace", TargetStableCode: "gpu.xid.154",
		EdgeKind: model.EdgeKindCausal, EdgeType: model.EdgeMitigate,
		Reason: "重复提案", GapID: gap.GapID,
	}, "diag-agent")
	if err != nil {
		t.Fatal(err)
	}
	if cand2.CandidateID != cand.CandidateID {
		t.Fatalf("重复提案应命中同一候选: %s vs %s", cand2.CandidateID, cand.CandidateID)
	}
	// 专家签发：落 draft 边（不是 curated——两阶段签发纪律）
	approved, err := s.DecideEdgeCandidate(cand.CandidateID, "expert-1", true, "")
	if err != nil {
		t.Fatal(err)
	}
	if approved.Status != "approved" || approved.PublishedEdgeID == "" || approved.PublishedRevisionID == "" {
		t.Fatalf("签发结果: %+v", approved)
	}
	edge, err := s.store.GetCausalRule(approved.PublishedEdgeID)
	if err != nil {
		t.Fatal(err)
	}
	if edge.Status != model.StatusDraft {
		t.Fatalf("候选签发只能落 draft 边: %s", edge.Status)
	}
	if edge.EdgeType != model.EdgeMitigate || edge.SourceAnomalyID != "dst" || edge.TargetAnomalyID != "src" {
		t.Fatalf("边形态不符: %+v", edge)
	}
	// 空白闭环：resolved
	q, err := s.KnowledgeGaps("resolved")
	if err != nil {
		t.Fatal(err)
	}
	if len(q.Items) != 1 || q.Items[0].CandidateID != cand.CandidateID {
		t.Fatalf("空白应闭环回指候选: %+v", q.Items)
	}
	// 幂等重放：已裁决候选再裁决 → 冲突
	if _, err := s.DecideEdgeCandidate(cand.CandidateID, "expert-1", true, ""); err == nil {
		t.Fatal("重复裁决必须冲突")
	}
}

func TestEdgeCandidateApproveExistingEdgeIdempotent(t *testing.T) {
	s := newCandidateTestService(t)
	cand, err := s.CreateEdgeCandidate(EdgeCandidateInput{
		SourceStableCode: "server.action.gpu_replace", TargetStableCode: "gpu.xid.154",
		EdgeKind: model.EdgeKindCausal, EdgeType: model.EdgeMitigate, Reason: "先落一条",
	}, "diag-agent")
	if err != nil {
		t.Fatal(err)
	}
	a1, err := s.DecideEdgeCandidate(cand.CandidateID, "expert-1", true, "")
	if err != nil {
		t.Fatal(err)
	}
	// 同形态第二候选签发：GetOrCreate 幂等——命中同一条边，不重复建边
	cand2, err := s.CreateEdgeCandidate(EdgeCandidateInput{
		SourceStableCode: "server.action.gpu_replace", TargetStableCode: "gpu.xid.154",
		EdgeKind: model.EdgeKindCausal, EdgeType: model.EdgeMitigate, Reason: "换卡知识补充提案",
	}, "expert-2")
	if err != nil {
		t.Fatal(err)
	}
	if cand2.CandidateID == cand.CandidateID {
		t.Fatal("已裁决候选不吸收新提案")
	}
	a2, err := s.DecideEdgeCandidate(cand2.CandidateID, "expert-1", true, "")
	if err != nil {
		t.Fatal(err)
	}
	if a2.PublishedEdgeID != a1.PublishedEdgeID {
		t.Fatalf("同形态边必须幂等命中: %s vs %s", a2.PublishedEdgeID, a1.PublishedEdgeID)
	}
	var n int64
	if err := s.store.DB.Model(&model.CausalRule{}).Where("edge_type = ?", model.EdgeMitigate).Count(&n).Error; err != nil {
		t.Fatal(err)
	}
	if n != 1 {
		t.Fatalf("同形态边只允许一条: %d", n)
	}
}

func TestEdgeCandidateReject(t *testing.T) {
	s := newCandidateTestService(t)
	gap, err := s.ReportKnowledgeGap(ReportGapInput{AnomalyCode: "gpu.xid.154", DiagnosisRef: "diagnosis:SIM-004"}, "diag-agent")
	if err != nil {
		t.Fatal(err)
	}
	cand, err := s.CreateEdgeCandidate(EdgeCandidateInput{
		SourceStableCode: "server.action.gpu_replace", TargetStableCode: "gpu.xid.154",
		EdgeKind: model.EdgeKindCausal, EdgeType: model.EdgeMitigate, Reason: "x", GapID: gap.GapID,
	}, "diag-agent")
	if err != nil {
		t.Fatal(err)
	}
	rejected, err := s.DecideEdgeCandidate(cand.CandidateID, "expert-1", false, "证据不足")
	if err != nil || rejected.Status != "rejected" {
		t.Fatalf("退回: %+v %v", rejected, err)
	}
	var n int64
	if err := s.store.DB.Model(&model.CausalRule{}).Count(&n).Error; err != nil {
		t.Fatal(err)
	}
	if n != 0 {
		t.Fatal("退回不得落边")
	}
	// 退回后空白仍 pending，可提新候选
	q, _ := s.KnowledgeGaps("pending")
	if len(q.Items) != 1 {
		t.Fatal("退回后空白必须仍开放")
	}
}

func TestEdgeCandidateValidation(t *testing.T) {
	s := newCandidateTestService(t)
	src, dst := "server.action.gpu_replace", "gpu.xid.154"
	mk := func(mut func(*EdgeCandidateInput)) EdgeCandidateInput {
		in := EdgeCandidateInput{SourceStableCode: src, TargetStableCode: dst, EdgeKind: model.EdgeKindCausal, EdgeType: model.EdgeTrigger, Reason: "r"}
		if mut != nil {
			mut(&in)
		}
		return in
	}
	// 悬空节点：不登记悬空边
	if _, err := s.CreateEdgeCandidate(mk(func(in *EdgeCandidateInput) { in.TargetStableCode = "no.such.node" }), "a"); err == nil {
		t.Fatal("悬空目标必须拒绝")
	}
	if _, err := s.CreateEdgeCandidate(mk(func(in *EdgeCandidateInput) { in.SourceStableCode = "no.such.node" }), "a"); err == nil {
		t.Fatal("悬空源必须拒绝")
	}
	// 非法语义
	if _, err := s.CreateEdgeCandidate(mk(func(in *EdgeCandidateInput) { in.EdgeType = model.EdgeType("bogus") }), "a"); err == nil {
		t.Fatal("非法 edge_type 必须拒绝")
	}
	if _, err := s.CreateEdgeCandidate(mk(func(in *EdgeCandidateInput) { in.EdgeKind = model.EdgeKind("bogus") }), "a"); err == nil {
		t.Fatal("非法 edge_kind 必须拒绝")
	}
	// 缺 reason
	if _, err := s.CreateEdgeCandidate(EdgeCandidateInput{SourceStableCode: "server.action.gpu_replace", TargetStableCode: "gpu.xid.154", EdgeType: model.EdgeTrigger}, "a"); err == nil {
		t.Fatal("缺 reason 必须拒绝")
	}
	// 提案人身份必填（测试身份不得成为生产默认）
	if _, err := s.CreateEdgeCandidate(EdgeCandidateInput{SourceStableCode: "server.action.gpu_replace", TargetStableCode: "gpu.xid.154", EdgeType: model.EdgeTrigger, Reason: "r"}, ""); err == nil {
		t.Fatal("缺提案人必须拒绝")
	}
	// 非因果边不允许 edge_type 语义
	if _, err := s.CreateEdgeCandidate(EdgeCandidateInput{SourceStableCode: "server.action.gpu_replace", TargetStableCode: "gpu.xid.154", EdgeKind: model.EdgeKindSameEvent, EdgeType: model.EdgeTrigger, Reason: "r"}, "a"); err == nil {
		t.Fatal("same_event 边不得携带因果语义")
	}
}
