package handler

import (
	"UnifiedInfraOKB/internal/repository"
	"UnifiedInfraOKB/internal/service"
	"crypto/rand"
	"encoding/hex"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func randomToken(t *testing.T) string {
	t.Helper()
	var b [32]byte
	if _, err := rand.Read(b[:]); err != nil {
		t.Fatal(err)
	}
	return hex.EncodeToString(b[:])
}

func reviewRequest(mux *http.ServeMux, method, path, token, body string) *httptest.ResponseRecorder {
	r := httptest.NewRequest(method, "/api/v1/"+path, strings.NewReader(body))
	if token != "" {
		r.Header.Set("Authorization", "Bearer "+token)
	}
	w := httptest.NewRecorder()
	mux.ServeHTTP(w, r)
	return w
}

func TestReviewDeniesUnverifiedIdentity(t *testing.T) {
	expert, contributor := randomToken(t), randomToken(t)
	auth, err := NewReviewAuth("operator-e", expert, "model-c", contributor)
	if err != nil {
		t.Fatal(err)
	}
	h := New(nil)
	h.auth = auth
	mux := http.NewServeMux()
	h.Routes(mux)
	for _, path := range []string{"GET review/edges/pending", "GET review/queue", "GET edges/e/governance", "POST review/edges/approve-batch", "POST edges/e/proposals", "POST edges/e/proposals/p/approve", "POST edges/e/proposals/p/reject", "POST edges/e/confirm", "POST edges/e/reject"} {
		method, route, _ := strings.Cut(path, " ")
		for _, tok := range []string{"", "operator-e"} {
			if got := reviewRequest(mux, method, route, tok, "").Code; got != 401 {
				t.Errorf("%s: got %d want 401", path, got)
			}
		}
		if method == "POST" && route != "edges/e/proposals" {
			if got := reviewRequest(mux, method, route, contributor, "").Code; got != 403 {
				t.Errorf("%s contributor: got %d want 403", path, got)
			}
		}
	}
	disabled := http.NewServeMux()
	New(nil).Routes(disabled)
	if got := reviewRequest(disabled, "GET", "review/edges/pending", expert, "").Code; got != 401 {
		t.Errorf("unconfigured: got %d", got)
	}
}

type stubReview struct {
	reviewService
	err               error
	gotActor, gotBase string
	approved          bool
}

func (s *stubReview) EdgeGovernance(_ string) (*service.EdgeGovernanceResult, error) {
	return &service.EdgeGovernanceResult{}, s.err
}
func (s *stubReview) CreateEdgeProposal(_ string, in service.EdgeProposalInput, actor string) (*service.EdgeProposalResult, error) {
	s.gotActor, s.gotBase = actor, in.BaseRevisionID
	return &service.EdgeProposalResult{EdgeProposalInput: in}, s.err
}
func (s *stubReview) DecideEdge(_, rev, actor string, approve bool) (string, error) {
	s.gotBase, s.gotActor, s.approved = rev, actor, approve
	return "revision-new", s.err
}
func (s *stubReview) ApproveEdgeBatch(_ service.ApproveEdgeBatchInput, actor string) (*service.ApproveEdgeBatchResult, error) {
	s.gotActor = actor
	return &service.ApproveEdgeBatchResult{}, s.err
}

func TestReviewHTTPDecisions(t *testing.T) {
	expert, contributor := randomToken(t), randomToken(t)
	a, err := NewReviewAuth("operator-e", expert, "model-c", contributor)
	if err != nil {
		t.Fatal(err)
	}
	s := &stubReview{}
	h := NewWithReviewAuth(nil, a)
	h.review = s
	mux := http.NewServeMux()
	h.Routes(mux)
	for _, tc := range []struct {
		err  error
		want int
	}{{nil, 200}, {fmt.Errorf("wrapped: %w", service.ErrGovernanceConflict), 409}, {service.ErrGovernanceInvalid, 400}, {repository.ErrNotFound, 404}, {errors.New("internal detail"), 500}} {
		s.err = tc.err
		w := reviewRequest(mux, "POST", "review/edges/approve-batch", expert, `{"batch_id":"b","items":[{"edge_id":"e","revision_id":"v"}]}`)
		if w.Code != tc.want || strings.Contains(w.Body.String(), "internal detail") || s.gotActor != "operator-e" {
			t.Errorf("batch: got %d, want %d", w.Code, tc.want)
		}
	}
	s.err = nil
	for _, action := range []string{"confirm", "reject"} {
		w := reviewRequest(mux, "POST", "edges/e/"+action, expert, `{"revision_id":"rev"}`)
		if w.Code != 200 || s.gotBase != "rev" || s.gotActor != "operator-e" || s.approved != (action == "confirm") {
			t.Errorf("%s failed: %d", action, w.Code)
		}
	}
	if w := reviewRequest(mux, "GET", "edges/e/governance", contributor, ""); w.Code != 200 || w.Header().Get("Cache-Control") != "no-store" {
		t.Fatalf("governance: %d", w.Code)
	}
	if w := reviewRequest(mux, "POST", "edges/e/proposals", contributor, `{"base_revision_id":"rev","conditions":[],"time_constraints":"text","reason":"change"}`); w.Code != 201 || s.gotActor != "model-c" || s.gotBase != "rev" || !strings.Contains(w.Body.String(), `"time_constraints":"text"`) {
		t.Fatalf("proposal: %d", w.Code)
	}
	for _, body := range []string{`{}`, `null`, `{} {}`, `{"actor":"expert"}`, `{"conditions":null,"time_constraints":""}`} {
		if w := reviewRequest(mux, "POST", "edges/e/proposals", contributor, body); w.Code != 400 {
			t.Errorf("invalid proposal got %d", w.Code)
		}
	}
}

func TestReviewRejectsAmbiguousCredentials(t *testing.T) {
	secret := randomToken(t)
	for _, cfg := range [][4]string{{"operator-e", "", "", ""}, {"", secret, "", ""}, {"e", secret, "c", secret}, {secret, secret, "", ""}, {"e", secret, "e", randomToken(t)}} {
		if _, err := NewReviewAuth(cfg[0], cfg[1], cfg[2], cfg[3]); err == nil {
			t.Error("ambiguous identity accepted")
		}
	}
}
