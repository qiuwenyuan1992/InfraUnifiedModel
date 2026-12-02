package repository

import (
	"encoding/json"
	"errors"
	"path/filepath"
	"testing"

	"UnifiedInfraOKB/internal/model"
	"github.com/glebarez/sqlite"
	"gorm.io/gorm"
)

func TestGovernanceProposalLifecycle(t *testing.T) {
	db, err := gorm.Open(sqlite.Open(filepath.Join(t.TempDir(), "isolated.db")))
	if err != nil {
		t.Fatal(err)
	}
	s, err := New(db, true)
	if err != nil {
		t.Fatal(err)
	}
	edge := model.CausalRule{ID: "old-edge", Status: model.StatusCurated, Conditions: "[]", TimeConstraints: "old", Confidence: .42, EvidenceLevel: model.EvidenceDocExplicit}
	if err = db.Create(&edge).Error; err != nil {
		t.Fatal(err)
	}
	current, _, hist, err := s.EdgeGovernance(edge.ID)
	if err != nil || len(hist) != 0 || current.CurrentRevisionID == "" {
		t.Fatalf("read legacy: %+v %#v %v", current, hist, err)
	}
	input := model.EdgeProposal{EdgeID: edge.ID, BaseRevisionID: current.CurrentRevisionID, Conditions: `[{"fact_key":"k","op":"exists","value":null}]`, TimeConstraints: "new", ChangedBy: "author", Reason: "correct timing"}
	draft, err := s.CreateEdgeProposal(input)
	if err != nil {
		t.Fatal(err)
	}
	orig, err := s.GetCausalRule(edge.ID)
	if err != nil || orig.TimeConstraints != "old" || orig.CurrentRevisionID != "" {
		t.Fatalf("draft leaked: %+v %v", orig, err)
	}
	rejected, err := s.DecideEdgeProposal(edge.ID, draft.ID, "expert", "revise", false)
	if err != nil || rejected.Status != "rejected" || rejected.ReviewReason != "revise" {
		t.Fatalf("reject: %+v %v", rejected, err)
	}
	retry, err := s.CreateEdgeProposal(input)
	if err != nil {
		t.Fatal(err)
	}
	stale, err := s.CreateEdgeProposal(input)
	if err != nil {
		t.Fatal(err)
	}
	published, err := s.DecideEdgeProposal(edge.ID, retry.ID, "expert", "", true)
	if err != nil || published.Status != "approved" {
		t.Fatalf("approve: %+v %v", published, err)
	}
	if _, err = s.DecideEdgeProposal(edge.ID, stale.ID, "expert", "", true); !errors.Is(err, ErrGovernanceConflict) {
		t.Fatalf("stale decision: %v", err)
	}
	if _, err = s.CreateEdgeProposal(input); !errors.Is(err, ErrGovernanceConflict) {
		t.Fatalf("stale submit: %v", err)
	}
	cur, proposals, hist, err := s.EdgeGovernance(edge.ID)
	if err != nil || cur.TimeConstraints != "new" || cur.Confidence != .42 || cur.EvidenceLevel != model.EvidenceDocExplicit || len(proposals) != 3 || len(hist) != 2 {
		t.Fatalf("read: %+v %+v %+v %v", cur, proposals, hist, err)
	}
	if hist[0].ID != published.PublishedRevisionID || hist[0].PrevRevisionID == nil || *hist[0].PrevRevisionID != input.BaseRevisionID || hist[0].ChangedBy != "expert" {
		t.Fatalf("bad chain: %+v", hist)
	}
	// 模拟 MySQL 老迁移的秒精度：同秒的前后快照仍须读到链尾。
	if err := db.Model(&model.Revision{}).Where("entity_id = ?", edge.ID).Update("created_at", hist[1].CreatedAt).Error; err != nil {
		t.Fatal(err)
	}
	latest, err := s.LatestRevision(model.EntityCausalRule, edge.ID)
	if err != nil || latest.ID != published.PublishedRevisionID {
		t.Fatalf("same timestamp: %+v, %v", latest, err)
	}
	// 旧业务在签发前读、签发后写，不得以整行 Save 覆盖已发布修订。
	orig.Confidence = .47
	if err := s.UpdateCausalRule(orig); !errors.Is(err, ErrGovernanceConflict) {
		t.Fatalf("stale writer: %v", err)
	}
	// 单条复核也必须钉住预览的基线。
	if _, err := s.DecideEdge(edge.ID, input.BaseRevisionID, "expert", false); !errors.Is(err, ErrGovernanceConflict) {
		t.Fatalf("stale single reject: %v", err)
	}
	rejection, err := s.DecideEdge(edge.ID, published.PublishedRevisionID, "expert", false)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = s.DecideEdge(edge.ID, rejection, "expert", true); err != nil {
		t.Fatal(err)
	}
	var old model.CausalRule
	if err = json.Unmarshal([]byte(hist[1].ContentSnapshot), &old); err != nil || old.TimeConstraints != "old" {
		t.Fatalf("bad old snapshot: %+v %v", old, err)
	}
}
