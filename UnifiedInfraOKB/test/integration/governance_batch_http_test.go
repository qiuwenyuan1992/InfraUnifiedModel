package integration

import (
	"bytes"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"testing"

	"UnifiedInfraOKB/internal/handler"
	"UnifiedInfraOKB/internal/model"
	"UnifiedInfraOKB/internal/service"
)

// 复现用户的规模，不访问运行库，也不把原有数据、身份或凭据写进测试。
func TestReviewBulk75LeavesPreviouslySignedEdgeUntouched(t *testing.T) {
	svc := newTestService(t)
	var nodes []model.AnomalyType
	for i := 0; i <= 76; i++ {
		n := model.AnomalyType{StableCode: fmt.Sprintf("synthetic.review.%02d", i), Name: "合成故障"}
		if _, err := svc.Store().GetOrCreateAnomaly(&n); err != nil {
			t.Fatal(err)
		}
		nodes = append(nodes, n)
	}
	for i := 1; i < len(nodes); i++ {
		e := model.CausalRule{SourceAnomalyID: nodes[0].ID, TargetAnomalyID: nodes[i].ID, Status: model.StatusDraft, EvidenceLevel: model.EvidenceInferred, Confidence: 0.6}
		if _, err := svc.Store().GetOrCreateCausalRule(&e); err != nil {
			t.Fatal(err)
		}
	}
	secret := make([]byte, 32)
	if _, err := rand.Read(secret); err != nil {
		t.Fatal(err)
	}
	credential := hex.EncodeToString(secret)
	auth, err := handler.NewReviewAuth("fixture-reviewer", credential, "", "")
	if err != nil {
		t.Fatal(err)
	}
	mux := http.NewServeMux()
	handler.NewWithReviewAuth(svc, auth).Routes(mux)
	call := func(method, path string, in, out any) {
		t.Helper()
		payload, err := json.Marshal(in)
		if err != nil {
			t.Fatal(err)
		}
		req := httptest.NewRequest(method, "/api/v1/"+path, bytes.NewReader(payload))
		req.Header.Set("Authorization", "Bearer "+credential)
		w := httptest.NewRecorder()
		mux.ServeHTTP(w, req)
		if w.Code != http.StatusOK {
			t.Fatalf("%s %s: HTTP %d: %s", method, path, w.Code, w.Body.String())
		}
		if err := json.Unmarshal(w.Body.Bytes(), out); err != nil {
			t.Fatal(err)
		}
	}
	pending := func() []service.EdgeBatchItem {
		t.Helper()
		var out service.PendingEdgesResult
		call("GET", "review/edges/pending", nil, &out)
		items := make([]service.EdgeBatchItem, 0, len(out.Items))
		for _, e := range out.Items {
			items = append(items, service.EdgeBatchItem{EdgeID: e.EdgeID, RevisionID: e.RevisionID})
		}
		return items
	}
	all := pending()
	if len(all) != 76 {
		t.Fatalf("初始化应有 76 条关系，得到 %d", len(all))
	}
	pre := all[0]
	var signed map[string]string
	call("POST", "edges/"+pre.EdgeID+"/confirm", map[string]string{"revision_id": pre.RevisionID}, &signed)
	items := pending()
	if len(items) != 75 {
		t.Fatalf("应预览 75 条，得到 %d", len(items))
	}
	batch := service.ApproveEdgeBatchInput{BatchID: "fixture-75", Items: items}
	for _, want := range []service.ApproveEdgeBatchResult{{Approved: 75}, {AlreadyApproved: 75}} {
		var got service.ApproveEdgeBatchResult
		call("POST", "review/edges/approve-batch", batch, &got)
		if got != want {
			t.Fatalf("签发/重放：得到 %+v，预期 %+v", got, want)
		}
	}
	if left := pending(); len(left) != 0 {
		t.Fatalf("仍有 %d 条待审", len(left))
	}
	unchanged, err := svc.Store().GetCausalRule(pre.EdgeID)
	if err != nil {
		t.Fatal(err)
	}
	if signed["revision_id"] == "" || unchanged.CurrentRevisionID != signed["revision_id"] {
		t.Fatal("已签发关系被重复签发")
	}
	var rows int64
	if err := svc.Store().DB.Model(&model.CausalRule{}).Where("status = ? AND evidence_level = ? AND confidence = ?", model.StatusCurated, model.EvidenceInferred, 0.6).Count(&rows).Error; err != nil || rows != 76 {
		t.Fatalf("状态或证据被误改：%d %v", rows, err)
	}
	for _, item := range items {
		var rev model.Revision
		e, err := svc.Store().GetCausalRule(item.EdgeID)
		if err != nil {
			t.Fatal(err)
		}
		if err := svc.Store().DB.First(&rev, "id = ?", e.CurrentRevisionID).Error; err != nil {
			t.Fatal(err)
		}
		if rev.PrevRevisionID == nil || *rev.PrevRevisionID != item.RevisionID || rev.ChangedBy != "fixture-reviewer" {
			t.Fatalf("缺少有效签发链：%s", item.EdgeID)
		}
	}
}
