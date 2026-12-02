package service

import (
	"encoding/json"
	"errors"
	"fmt"
	"strings"
	"testing"

	"UnifiedInfraOKB/internal/model"
	"UnifiedInfraOKB/internal/repository"
	"github.com/glebarez/sqlite"
	"gorm.io/gorm"
	"path/filepath"
)

func TestGovernanceServiceLifecycle(t *testing.T) {
	db, err := gorm.Open(sqlite.Open(filepath.Join(t.TempDir(), "governance.db")))
	if err != nil {
		t.Fatal(err)
	}
	store, err := repository.New(db, true)
	if err != nil {
		t.Fatal(err)
	}
	s := New(store, nil, DefaultConfig())
	e := model.CausalRule{ID: "edge", SourceAnomalyID: "s", TargetAnomalyID: "t", Status: model.StatusDraft}
	if err := db.Create(&e).Error; err != nil {
		t.Fatal(err)
	}
	queue, err := s.PendingEdges()
	if err != nil || len(queue.Items) != 1 {
		t.Fatalf("pending: %+v %v", queue, err)
	}
	item := queue.Items[0]
	if item.SourceAnomalyID != "s" || item.TargetAnomalyID != "t" || item.EdgeID != e.ID || item.RevisionID == "" {
		t.Fatal(item)
	}
	in := ApproveEdgeBatchInput{BatchID: "batch", Items: []EdgeBatchItem{{EdgeID: e.ID, RevisionID: item.RevisionID}}}
	b, err := s.ApproveEdgeBatch(in, "reviewer")
	if err != nil || b.Approved != 1 {
		t.Fatalf("approve: %+v %v", b, err)
	}
	b, err = s.ApproveEdgeBatch(in, "reviewer")
	if err != nil || b.AlreadyApproved != 1 {
		t.Fatalf("replay: %+v %v", b, err)
	}
	view, err := s.EdgeGovernance(e.ID)
	if err != nil {
		t.Fatal(err)
	}
	pIn := EdgeProposalInput{BaseRevisionID: view.RevisionID, Reason: "fix condition", Conditions: []model.ConditionClause{{FactKey: "x", Label: "X", Op: "exists"}}, TimeConstraints: "seconds"}
	p, err := s.CreateEdgeProposal(e.ID, pIn, "author")
	if err != nil || p.ProposalID == "" || p.ChangedBy != "author" || len(p.Conditions) != 1 {
		t.Fatalf("create: %+v %v", p, err)
	}
	p, err = s.RejectEdgeProposal(e.ID, p.ProposalID, "reviewer", "")
	if err != nil || p.Status != "rejected" || p.ReviewedBy != "reviewer" {
		t.Fatalf("reject: %+v %v", p, err)
	}
	p, err = s.CreateEdgeProposal(e.ID, pIn, "author")
	if err != nil {
		t.Fatal(err)
	}
	p, err = s.ApproveEdgeProposal(e.ID, p.ProposalID, "reviewer")
	if err != nil || p.Status != "approved" || p.PublishedRevisionID == "" {
		t.Fatalf("publish: %+v %v", p, err)
	}
	view, err = s.EdgeGovernance(e.ID)
	if err != nil || view.RevisionID != p.PublishedRevisionID || view.TimeConstraints != "seconds" || len(view.Proposals) != 2 || len(view.History) == 0 {
		t.Fatalf("view: %+v %v", view, err)
	}
}

func TestGovernanceInvalidProposal(t *testing.T) {
	for _, clause := range []model.ConditionClause{
		{FactKey: " ", Op: "exists"}, {FactKey: "a", Op: "script", Value: "1"}, {FactKey: "a", Op: "eq"}, {FactKey: "a", Op: "eq", Value: " "}, {FactKey: "a", Op: "lt", Value: "3 seconds"}, {FactKey: "a", Op: "ne", Value: map[string]any{"x": 1}},
	} {
		_, err := new(Service).CreateEdgeProposal("edge", EdgeProposalInput{BaseRevisionID: "revision", Conditions: []model.ConditionClause{clause}, Reason: "update"}, "author")
		if !errors.Is(err, ErrGovernanceInvalid) {
			t.Errorf("%+v: %v", clause, err)
		}
	}
}

func TestGovernanceBatchValidation(t *testing.T) {
	items := make([]EdgeBatchItem, 5000)
	for i := range items {
		items[i] = EdgeBatchItem{EdgeID: fmt.Sprint(i), RevisionID: "revision"}
	}
	if err := validateEdgeBatch(ApproveEdgeBatchInput{BatchID: "all", Items: items}, "reviewer"); err != nil {
		t.Fatal(err)
	}
	for _, bad := range [][]EdgeBatchItem{nil, {{EdgeID: "x"}}, {{RevisionID: "r"}}, {items[0], {EdgeID: items[0].EdgeID, RevisionID: "another"}}} {
		_, err := new(Service).ApproveEdgeBatch(ApproveEdgeBatchInput{BatchID: "all", Items: bad}, "reviewer")
		if !errors.Is(err, ErrGovernanceInvalid) {
			t.Fatalf("%+v: %v", bad, err)
		}
	}
}

func TestGovernanceReadLegacy(t *testing.T) {
	for _, empty := range []string{"", "  ", "null", "[]"} {
		v, err := governanceView(model.CausalRule{ID: "edge", CurrentRevisionID: "rev", Conditions: empty, TimeConstraints: "legacy"}, nil, []model.Revision{{ID: "rev", ContentSnapshot: "legacy text"}})
		if err != nil {
			t.Fatal(err)
		}
		b, err := json.Marshal(v)
		if err != nil {
			t.Fatal(err)
		}
		for _, want := range []string{`"edge_id":"edge"`, `"revision_id":"rev"`, `"conditions":[]`, `"time_constraints":"legacy"`, `"proposals":[]`, `"prev_revision_id":null`, `"content_snapshot":"legacy text"`} {
			if !strings.Contains(string(b), want) {
				t.Errorf("missing %s in %s", want, b)
			}
		}
	}
}

func TestGovernanceProposalLimits(t *testing.T) {
	for _, in := range []EdgeProposalInput{{Reason: "x"}, {BaseRevisionID: "r", Reason: " "}, {BaseRevisionID: "r", Reason: strings.Repeat("a", 513)}, {BaseRevisionID: "r", Reason: "x", TimeConstraints: strings.Repeat("a", 1<<17)}} {
		_, err := new(Service).CreateEdgeProposal("edge", in, "alice")
		if !errors.Is(err, ErrGovernanceInvalid) {
			t.Errorf("expected validation error: %v", err)
		}
	}
}
