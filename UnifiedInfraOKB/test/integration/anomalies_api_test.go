// 集成测试：GET /api/v1/anomalies 故障类型暴露（用户 2026-11-23 要求：
// stable_code/category/domain/severity 等全字段出 API，界面显示字段含义）。
// 纯增量切片：不改动 knowledge/trace 等既有端点。
package integration

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"

	"UnifiedInfraOKB/internal/handler"
	"UnifiedInfraOKB/internal/model"
	"UnifiedInfraOKB/internal/service"
)

// newAnomaliesTestServer 内存库 + 摄取一个双异常案例 + 真实路由。
func newAnomaliesTestServer(t *testing.T) *httptest.Server {
	t.Helper()
	svc := newTestService(t)
	if _, err := svc.Ingest(context.Background(), service.IngestInput{
		Kind: model.SourceInternalCase, Title: "合成工单-anomalies",
		Content: caseContent("ALERT-AN1", "gpu.ecc.error", "GPU ECC 错误", "gpu.ecc.error", "gpu.link.degrade"),
		OperatorID: "tester",
	}); err != nil {
		t.Fatalf("ingest: %v", err)
	}
	mux := http.NewServeMux()
	handler.New(svc).Routes(mux)
	return httptest.NewServer(mux)
}

// getAnomalies 调端点并解码为通用 map（断 JSON 字段名，不依赖 Go 类型）。
func getAnomalies(t *testing.T, srv *httptest.Server, query string) (int, map[string]any) {
	t.Helper()
	resp, err := http.Get(srv.URL + "/api/v1/anomalies" + query)
	if err != nil {
		t.Fatalf("get anomalies: %v", err)
	}
	defer resp.Body.Close()
	var body map[string]any
	if err := json.NewDecoder(resp.Body).Decode(&body); err != nil {
		t.Fatalf("decode: %v", err)
	}
	return resp.StatusCode, body
}

func firstAnomalyRow(t *testing.T, body map[string]any) map[string]any {
	t.Helper()
	rows, _ := body["rows"].([]any)
	if len(rows) == 0 {
		t.Fatal("rows must not be empty")
	}
	row, _ := rows[0].(map[string]any)
	return row
}

// TestAnomaliesEndpointFields A8：全字段暴露（字段名对齐 v2.1 模型）。
func TestAnomaliesEndpointFields(t *testing.T) {
	srv := newAnomaliesTestServer(t)
	defer srv.Close()

	code, body := getAnomalies(t, srv, "")
	if code != http.StatusOK {
		t.Fatalf("status=%d body=%v", code, body)
	}
	if total, _ := body["total"].(float64); total < 2 {
		t.Fatalf("total must >= 2 (gpu.ecc.error + gpu.link.degrade), got %v", body["total"])
	}
	row := firstAnomalyRow(t, body)
	// v2.1 全字段：前端字段释义对照这些键名
	for _, key := range []string{
		"stable_code", "name", "category", "domain",
		"severity_online", "severity_dict", "node_kind", "clock_hint",
		"status", "revision_id", "updated_at",
	} {
		if _, ok := row[key]; !ok {
			t.Errorf("row missing field %q (v2.1 字段必须全暴露): %v", key, row)
		}
	}
	// 摄取路径产生的行：状态两态、节点类型合法、修订可追
	if row["status"] != string(model.StatusDraft) && row["status"] != string(model.StatusCurated) {
		t.Errorf("status must be draft/curated, got %v", row["status"])
	}
	if nk, _ := row["node_kind"].(string); nk == "" {
		t.Error("node_kind must default to atomic (non-empty)")
	}
	if rev, _ := row["revision_id"].(string); rev == "" {
		t.Error("anomaly row must pin revision_id (F5 全读 API 钉版本)")
	}
}

// TestAnomaliesEndpointFilters A8：status/domain 过滤与分页。
func TestAnomaliesEndpointFilters(t *testing.T) {
	srv := newAnomaliesTestServer(t)
	defer srv.Close()

	// status 过滤：新摄取为 draft，curated 应为 0
	_, body := getAnomalies(t, srv, "?status=curated")
	if total, _ := body["total"].(float64); total != 0 {
		t.Fatalf("curated total must be 0, got %v", body["total"])
	}
	_, body = getAnomalies(t, srv, "?status=draft")
	if total, _ := body["total"].(float64); total != 2 {
		t.Fatalf("draft total must be 2, got %v", body["total"])
	}

	// domain 过滤：不存在的域返回 0（过滤参数生效即可证，不断言具体域值）
	_, body = getAnomalies(t, srv, "?domain=nonexistent")
	if total, _ := body["total"].(float64); total != 0 {
		t.Fatalf("nonexistent domain total must be 0, got %v", body["total"])
	}

	// 非法 status：400
	resp, err := http.Get(srv.URL + "/api/v1/anomalies?status=banana")
	if err != nil {
		t.Fatalf("get: %v", err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusBadRequest {
		t.Fatalf("invalid status must be 400, got %d", resp.StatusCode)
	}

	// 分页：limit=1
	_, body = getAnomalies(t, srv, "?limit=1")
	if rows, _ := body["rows"].([]any); len(rows) != 1 {
		t.Fatalf("limit=1 must return 1 row, got %d", len(rows))
	}
	if total, _ := body["total"].(float64); total != 2 {
		t.Fatalf("total must be unaffected by limit, got %v", body["total"])
	}
}
