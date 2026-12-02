package repository

import (
	"encoding/json"
	"errors"
	"path/filepath"
	"strings"
	"testing"

	"UnifiedInfraOKB/internal/model"
	"github.com/glebarez/sqlite"
	"gorm.io/gorm"
)

func newBatchTestStore(t *testing.T) *Store {
	t.Helper()
	db, err := gorm.Open(sqlite.Open(filepath.Join(t.TempDir(), "batch.sqlite")+"?_pragma=busy_timeout(5000)"), &gorm.Config{})
	if err != nil {
		t.Fatal(err)
	}
	pool, err := db.DB()
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { pool.Close() })
	if err := db.AutoMigrate(&model.CausalRule{}, &model.Revision{}, &model.EdgeApprovalBatch{}); err != nil {
		t.Fatal(err)
	}
	return &Store{DB: db}
}

func batchTestSeed(t *testing.T, s *Store, id string, status model.KnowledgeStatus, flagged bool) {
	t.Helper()
	if err := s.DB.Create(&model.CausalRule{ID: id, Status: status, ReviewFlagged: flagged}).Error; err != nil {
		t.Fatal(err)
	}
}

func batchTestPending(t *testing.T, s *Store) map[string]BatchItem {
	t.Helper()
	edges, err := s.PendingEdges()
	if err != nil {
		t.Fatal(err)
	}
	items := map[string]BatchItem{}
	for _, e := range edges {
		items[e.ID] = BatchItem{EdgeID: e.ID, RevisionID: e.CurrentRevisionID}
	}
	return items
}

func batchTestCounts(t *testing.T, s *Store, revisions, batches int64) {
	t.Helper()
	for _, tc := range []struct {
		model interface{}
		want  int64
	}{{&model.Revision{}, revisions}, {&model.EdgeApprovalBatch{}, batches}} {
		var n int64
		if err := s.DB.Model(tc.model).Count(&n).Error; err != nil || n != tc.want {
			t.Fatalf("%T count=%d want=%d err=%v", tc.model, n, tc.want, err)
		}
	}
}

func TestBatchPendingLegacyBaselines(t *testing.T) {
	s := newBatchTestStore(t)
	batchTestSeed(t, s, "seed", model.StatusDraft, false)
	batchTestSeed(t, s, "ingest", model.StatusDraft, false)
	batchTestSeed(t, s, "flagged", model.StatusDraft, true)
	batchTestSeed(t, s, "done", model.StatusCurated, false)
	if err := s.DB.Create(&model.Revision{ID: "r-ingest", EntityID: "ingest", EntityType: model.EntityCausalRule}).Error; err != nil {
		t.Fatal(err)
	}
	items := batchTestPending(t, s)
	if len(items) != 2 || items["ingest"].RevisionID != "r-ingest" || items["seed"].RevisionID == "" {
		t.Fatalf("pending=%+v", items)
	}
	if batchTestPending(t, s)["seed"] != items["seed"] {
		t.Fatal("unstable seed baseline")
	}
	var modified int64
	if err := s.DB.Model(&model.CausalRule{}).Where("current_revision_id <> ''").Count(&modified).Error; err != nil || modified != 0 {
		t.Fatalf("read changed current pointers: %d, %v", modified, err)
	}
	batchTestCounts(t, s, 1, 0)
	if err := s.DB.Model(&model.CausalRule{}).Where("id = ?", "seed").Update("confidence", 0.7).Error; err != nil {
		t.Fatal(err)
	}
	if _, _, err := s.ApproveEdgeBatch("stale", []BatchItem{items["seed"]}, "alice"); !errors.Is(err, ErrGovernanceConflict) {
		t.Fatalf("stale seed: %v", err)
	}
	batchTestCounts(t, s, 1, 0)
}

func TestBatchCanonicalReplayAndHistory(t *testing.T) {
	s := newBatchTestStore(t)
	for _, id := range []string{"a", "b"} {
		batchTestSeed(t, s, id, model.StatusDraft, false)
	}
	pending := batchTestPending(t, s)
	items := []BatchItem{pending["b"], pending["a"]}
	if n, already, err := s.ApproveEdgeBatch("batch-one", items, "alice"); n != 2 || already != 0 || err != nil {
		t.Fatalf("approve=%d,%d,%v", n, already, err)
	}
	for _, item := range items {
		var edge model.CausalRule
		if err := s.DB.First(&edge, "id = ?", item.EdgeID).Error; err != nil {
			t.Fatal(err)
		}
		var revision, prev model.Revision
		if err := s.DB.First(&revision, "id = ?", edge.CurrentRevisionID).Error; err != nil {
			t.Fatal(err)
		}
		if revision.PrevRevisionID == nil || revision.ChangedBy != "alice" || !strings.Contains(revision.Reason, "batch-one") || edge.Status != model.StatusCurated {
			t.Fatalf("bad history: %+v, %+v", edge, revision)
		}
		if err := s.DB.First(&prev, "id = ?", *revision.PrevRevisionID).Error; err != nil {
			t.Fatal(err)
		}
		if !json.Valid([]byte(prev.ContentSnapshot)) || !json.Valid([]byte(revision.ContentSnapshot)) || prev.EntityID != edge.ID || prev.ContentSnapshot == revision.ContentSnapshot {
			t.Fatalf("bad snapshots: %+v, %+v", prev, revision)
		}
	}
	if n, already, err := s.ApproveEdgeBatch("batch-one", []BatchItem{pending["a"], pending["b"]}, "alice"); n != 0 || already != 2 || err != nil {
		t.Fatalf("replay=%d,%d,%v", n, already, err)
	}
	for _, tc := range []struct {
		actor string
		items []BatchItem
	}{{"bob", items}, {"alice", items[:1]}, {"alice", []BatchItem{pending["b"], {EdgeID: "a", RevisionID: "other"}}}} {
		if n, a, err := s.ApproveEdgeBatch("batch-one", tc.items, tc.actor); n != 0 || a != 0 || !errors.Is(err, ErrGovernanceConflict) {
			t.Fatalf("changed replay=%d,%d,%v", n, a, err)
		}
	}
	batchTestCounts(t, s, 4, 1)
}

func TestBatchRollbackIncludesEarlierItems(t *testing.T) {
	for _, mode := range []string{"approved", "flagged", "empty-baseline"} {
		t.Run(mode, func(t *testing.T) {
			s := newBatchTestStore(t)
			for _, id := range []string{"a", "z"} {
				batchTestSeed(t, s, id, model.StatusDraft, false)
			}
			p := batchTestPending(t, s)
			z := p["z"]
			var revisions, batches int64
			switch mode {
			case "approved":
				if _, _, err := s.ApproveEdgeBatch("prior", []BatchItem{z}, "alice"); err != nil {
					t.Fatal(err)
				}
				revisions, batches = 2, 1
			case "flagged":
				if err := s.DB.Model(&model.CausalRule{}).Where("id = ?", "z").Update("review_flagged", true).Error; err != nil {
					t.Fatal(err)
				}
			case "empty-baseline":
				z.RevisionID = ""
			}
			if n, a, err := s.ApproveEdgeBatch("next", []BatchItem{p["a"], z}, "alice"); n != 0 || a != 0 || !errors.Is(err, ErrGovernanceConflict) {
				t.Fatalf("approve=%d,%d,%v", n, a, err)
			}
			batchTestCounts(t, s, revisions, batches)
			if batchTestPending(t, s)["a"] != p["a"] {
				t.Fatal("earlier item changed despite rollback")
			}
		})
	}
}

func TestBatchConcurrentSameKey(t *testing.T) {
	s := newBatchTestStore(t)
	batchTestSeed(t, s, "a", model.StatusDraft, false)
	items := []BatchItem{batchTestPending(t, s)["a"]}
	type result struct {
		n, a int
		err  error
	}
	out := make(chan result, 2)
	start := make(chan struct{})
	for i := 0; i < 2; i++ {
		go func() { <-start; n, a, err := s.ApproveEdgeBatch("key", items, "alice"); out <- result{n, a, err} }()
	}
	close(start)
	var approved, already int
	for i := 0; i < 2; i++ {
		r := <-out
		if r.err != nil {
			t.Fatal(r.err)
		}
		approved += r.n
		already += r.a
	}
	if approved != 1 || already != 1 {
		t.Fatalf("approved=%d already=%d", approved, already)
	}
	batchTestCounts(t, s, 2, 1)
}
