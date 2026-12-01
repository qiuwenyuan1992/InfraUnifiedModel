// 全库 v2.1 重放验收：老 demo 数据（v2 合成工单演示，大概率错误，不保留）清空后，
// 全部数据按新种子（因果边清单-draft.md）走一遍：
// 1. 老 demo 码（rack.power.outage / net.link.degraded / gpu.ecc.error 等）不存在
// 2. 场景在新命名空间重建（scenario.power.rack 挂新掉电链成员）
// 3. 新图四原语行为与 TestSeedAcceptance 同源
package integration

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"reflect"
	"strings"
	"testing"

	"UnifiedInfraOKB/internal/handler"
	"UnifiedInfraOKB/internal/model"
	"UnifiedInfraOKB/internal/repository"
	"UnifiedInfraOKB/internal/seeder"
	"UnifiedInfraOKB/internal/service"
)

func TestFullResetRebuild(t *testing.T) {
	svc := newTestService(t)
	// 模拟老 demo 污染：灌入一份 v2 风格的合成工单（老码 + 假 case_verified 路径）
	if _, err := svc.Ingest(context.Background(), demoLegacyInput()); err != nil {
		t.Fatalf("demo ingest (setup): %v", err)
	}

	// 重置：清空全部知识表（保留表结构）
	if err := seeder.ResetAll(svc.Store()); err != nil {
		t.Fatalf("reset: %v", err)
	}
	// 已有的两探针场景必须能原地更新，页面不能继续展示旧标题或判别说明。
	prior := model.Scenario{Code: "scenario.net.device.reachability", Name: "设备探活失败", Domain: "network", Description: "仅比较带内和带外"}
	if err := svc.UpsertScenario(&prior); err != nil {
		t.Fatal(err)
	}
	// 按 cmd/seed 顺序重建。第二轮不清库，检查普通重跑不会重复分配成员。
	mux := http.NewServeMux()
	handler.New(svc).Routes(mux)
	get := func(path string, dst any) {
		t.Helper()
		rec := httptest.NewRecorder()
		mux.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, path, nil))
		if rec.Code != http.StatusOK {
			t.Fatalf("GET %s: %d %s", path, rec.Code, rec.Body.String())
		}
		if err := json.NewDecoder(rec.Body).Decode(dst); err != nil {
			t.Fatalf("GET %s: %v", path, err)
		}
	}
	var first []service.ScenarioCard
	for round := 1; round <= 2; round++ {
		if _, err := seeder.Seed(svc); err != nil {
			t.Fatalf("seed: %v", err)
		}
		if _, err := seeder.SeedDicts(svc.Store(), "../../docs/kg"); err != nil {
			t.Fatalf("seed dicts: %v", err)
		}
		if _, err := seeder.SeedAlertMappings(svc.Store(), "../../docs/kg"); err != nil {
			t.Fatalf("seed mappings: %v", err)
		}
		rep, err := seeder.RebuildScenarios(svc)
		if err != nil {
			t.Fatalf("rebuild scenarios: %v", err)
		}
		var list struct {
			Scenarios []service.ScenarioCard `json:"scenarios"`
		}
		get("/api/v1/scenarios", &list)
		if rep.Scenarios != 13 || len(list.Scenarios) != 13 {
			t.Fatalf("round %d: rebuilt %d, API returned %d; want 13", round, rep.Scenarios, len(list.Scenarios))
		}
		for _, card := range list.Scenarios {
			var d service.ScenarioDetail
			get("/api/v1/scenarios/"+card.Code, &d)
			if strings.TrimSpace(card.Description) == "" || card != d.Scenario || card.NodeCount == 0 || len(d.Nodes) != card.NodeCount {
				t.Fatalf("inconsistent or incomplete card/detail for %s: %+v / %+v", card.Code, card, d.Scenario)
			}
		}
		var reach service.ScenarioDetail
		get("/api/v1/scenarios/scenario.net.device.reachability", &reach)
		members := map[string]bool{}
		for _, n := range reach.Nodes {
			members[n.StableCode] = true
		}
		if reach.Scenario.Name != "网络设备 Ping 失败" || len(members) != 6 {
			t.Fatalf("unexpected reachability scenario: %+v", reach.Scenario)
		}
		for _, channel := range []string{"inband", "outband"} {
			symptom := "net.ping." + channel + ".fail"
			causes := map[string][]string{
				"net.port.down":                   {"port_on_probe_path", "no_alternate_probe_path"},
				"net.protocol.route.fault":        {"route_matches_probe_prefix_vrf", "no_alternate_probe_route"},
				"net.device.engine.switchover":    {"switchover_impairs_channel_response"},
				"power.rack.pdu.output_lost_dual": {"pdu_feeds_all_target_inputs", "no_redundant_power"},
			}
			if channel == "outband" {
				causes["power.rack.pdu.output_lost_dual"] = append(causes["power.rack.pdu.output_lost_dual"], "outband_shares_target_power_domain")
			}
			rows, err := svc.Indications(symptom, "incoming", true)
			if err != nil || len(rows) != len(causes) || !members[symptom] {
				t.Fatalf("round %d %s: missing or duplicate candidates: %+v, %v", round, symptom, rows, err)
			}
			for _, row := range rows {
				keys, ok := causes[row.OtherCode]
				if !ok || !members[row.OtherCode] || row.Status != model.StatusDraft || row.EvidenceLevel != model.EvidenceInferred {
					t.Fatalf("unexpected candidate for %s: %+v", symptom, row)
				}
				delete(causes, row.OtherCode)
				var rule model.CausalRule
				if err := svc.Store().DB.First(&rule, "id = ?", row.EdgeID).Error; err != nil {
					t.Fatal(err)
				}
				var clauses []model.ConditionClause
				if err := json.Unmarshal([]byte(rule.Conditions), &clauses); err != nil {
					t.Fatal(err)
				}
				want := map[string]any{"same_target_device_window": "yes", "failed_ping_channel": channel}
				for _, key := range keys {
					want[key] = "yes"
				}
				got := map[string]any{}
				for _, clause := range clauses {
					if clause.Op != "eq" {
						t.Fatalf("unexpected clause: %+v", clause)
					}
					got[clause.FactKey] = clause.Value
				}
				if !reflect.DeepEqual(got, want) {
					t.Fatalf("%s → %s conditions: %v, want %v", row.OtherCode, symptom, got, want)
				}
			}
			var triggers int64
			id := nodeID(t, svc, symptom)
			if err := svc.Store().DB.Model(&model.CausalRule{}).Where("edge_kind = ? AND edge_type = ? AND (source_anomaly_id = ? OR target_anomaly_id = ?)", model.EdgeKindCausal, model.EdgeTrigger, id, id).Count(&triggers).Error; err != nil || triggers != 0 {
				t.Fatalf("%s: unexpected triggers: %d, %v", symptom, triggers, err)
			}
		}
		var bgp service.ScenarioDetail
		get("/api/v1/scenarios/scenario.net.protocol", &bgp)
		if bgp.Scenario.Name != "BGP 邻居中断" {
			t.Fatalf("unexpected protocol scenario: %+v", bgp.Scenario)
		}
		if round == 1 {
			first = list.Scenarios
		} else if !reflect.DeepEqual(first, list.Scenarios) {
			t.Fatal("scenario cards changed after ordinary rerun")
		}
	}

	// --- 1. 老 demo 码全部消失 ---
	for _, legacy := range []string{"rack.power.outage", "net.link.degraded", "gpu.ecc.error", "server.power.off", "net.broadcast.storm", "rack.power.pdu.trip"} {
		if _, err := svc.Store().GetAnomalyByCode(legacy); err != repository.ErrNotFound {
			t.Fatalf("legacy demo code %s must be gone after reset, got err=%v", legacy, err)
		}
	}

	// --- 2. 场景挂新命名空间链 ---
	detail, err := svc.ScenarioDetailByCode("scenario.power.rack")
	if err != nil {
		t.Fatalf("scenario detail: %v", err)
	}
	members := map[string]bool{}
	for _, n := range detail.Nodes {
		members[n.StableCode] = true
	}
	for _, want := range []string{"power.grid.mains.abnormal", "power.ups.output_lost", "power.rack.pdu.output_lost_dual", "server.psu.input_lost", "server.sys.crash.unexpected"} {
		if !members[want] {
			t.Fatalf("scenario.power.rack must include new-chain member %s: %v", want, members)
		}
	}
	// 场景内边跨域连通（电力→服务器→网络放大）
	if detail.Scenario.EdgeCount < 8 {
		t.Fatalf("scenario edges must span cross-domain chain, got %d", detail.Scenario.EdgeCount)
	}

	// --- 3. 制冷场景同源验证（场景卡片含 5 跳级联成员）---
	cool, err := svc.ScenarioDetailByCode("scenario.cooling.chiller")
	if err != nil {
		t.Fatalf("cooling scenario: %v", err)
	}
	coolMembers := map[string]bool{}
	for _, n := range cool.Nodes {
		coolMembers[n.StableCode] = true
	}
	for _, want := range []string{"cooling.chilled_water.pump_fault", "cooling.chiller.fault", "cooling.it_room.temp_critical", "env.room.smoke"} {
		if !coolMembers[want] {
			t.Fatalf("cooling scenario must include %s: %v", want, coolMembers)
		}
	}
}

// demoLegacyInput v2 demo 合成工单（老码 + 假 case_verified 路径）。
func demoLegacyInput() service.IngestInput {
	return service.IngestInput{
		Kind: model.SourceInternalCase, Title: "v2 demo 合成工单（待清除）",
		Content: `{"anomaly": "gpu.ecc.error", "code": "gpu.ecc.error", "name": "GPU ECC 错误"}

{"anomaly": "gpu.link.degrade", "code": "gpu.link.degrade", "name": "GPU 链路降速"}

{"source": "gpu.ecc.error", "target": "gpu.link.degrade"}`,
		OperatorID: "demo",
	}
}
