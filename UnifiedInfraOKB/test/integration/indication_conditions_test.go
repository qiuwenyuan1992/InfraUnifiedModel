package integration

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"net/url"
	"reflect"
	"testing"

	"UnifiedInfraOKB/internal/handler"
	"UnifiedInfraOKB/internal/model"
	"UnifiedInfraOKB/internal/seeder"
	"UnifiedInfraOKB/internal/service"
)

func pingConditionService(t *testing.T) *service.Service {
	t.Helper()
	svc := newTestService(t)
	if _, err := seeder.Seed(svc); err != nil {
		t.Fatal(err)
	}
	if _, err := seeder.SeedDicts(svc.Store(), "../../docs/kg"); err != nil {
		t.Fatal(err)
	}
	if _, err := seeder.RebuildScenarios(svc); err != nil {
		t.Fatal(err)
	}
	return svc
}

func TestPingIndicationConditionsService(t *testing.T) {
	svc := pingConditionService(t)
	const cause = "power.rack.pdu.output_lost_dual"
	// 供电故障也可能表现为其他症状。这里仅比较两种 Ping 入口。
	pingRows := func(facts ...map[string]any) ([]service.IndicationRow, error) {
		all, err := svc.Indications(cause, "outgoing", true, facts...)
		var ping []service.IndicationRow
		for _, row := range all {
			if row.OtherCode == "net.ping.inband.fail" || row.OtherCode == "net.ping.outband.fail" {
				ping = append(ping, row)
			}
		}
		return ping, err
	}
	rows, err := pingRows()
	if err != nil || len(rows) != 2 {
		t.Fatalf("legacy three-argument lookup: rows=%v err=%v", rows, err)
	}
	var edgeID string
	for _, r := range rows {
		if r.OtherCode == "net.ping.outband.fail" {
			edgeID = r.EdgeID
		}
	}
	if edgeID == "" {
		t.Fatal("missing seeded outband PDU indication")
	}
	t.Run("optional-facts", func(t *testing.T) {
		rows, err := pingRows(map[string]any{"outband_shares_target_power_domain": "no"})
		if err != nil || len(rows) != 1 || rows[0].OtherCode != "net.ping.inband.fail" {
			t.Fatalf("independent power must exclude only outband: rows=%v err=%v", rows, err)
		}
	})
	t.Run("corrupt-storage", func(t *testing.T) {
		// 绕过摄取校验，仅损坏内存库中的带外边，保留带内边作对照。
		for _, bad := range []string{`[{`, `{"wrong_shape":true}`} {
			if err := svc.Store().DB.Model(&model.CausalRule{}).Where("id = ?", edgeID).Update("conditions", bad).Error; err != nil {
				t.Fatal(err)
			}
			rows, err := pingRows()
			if err != nil || len(rows) != 1 || rows[0].OtherCode != "net.ping.inband.fail" {
				t.Errorf("corrupt condition %q: rows=%v err=%v", bad, rows, err)
			}
		}
	})
}

func TestPingIndicationConditionsHTTP(t *testing.T) {
	svc := pingConditionService(t)
	mux := http.NewServeMux()
	handler.New(svc).Routes(mux)
	get := func(path string) *httptest.ResponseRecorder {
		rec := httptest.NewRecorder()
		mux.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, path, nil))
		return rec
	}
	const path = "/api/v1/indications?anomaly_code=net.ping.outband.fail&include_draft=true"
	for _, tc := range []struct {
		name, facts            string
		count                  int
		shared, channel, other string
	}{
		{"omitted", "", 4, "unknown", "unknown", "unknown"},
		{"partial", `{"failed_ping_channel":"outband"}`, 4, "unknown", "passed", "unknown"},
		{"corroborated", `{"same_target_device_window":"yes","failed_ping_channel":"outband","pdu_feeds_all_target_inputs":"yes","no_redundant_power":"yes","outband_shares_target_power_domain":"yes"}`, 4, "passed", "passed", "passed"},
		{"independent-power", `{"outband_shares_target_power_domain":"no"}`, 3, "", "", ""},
	} {
		t.Run(tc.name, func(t *testing.T) {
			endpoint := path
			if tc.facts != "" {
				endpoint += "&facts=" + url.QueryEscape(tc.facts)
			}
			rec := get(endpoint)
			if rec.Code != http.StatusOK {
				t.Fatalf("GET: %d %s", rec.Code, rec.Body.String())
			}
			var body struct {
				Indications []struct {
					OtherCode   string                  `json:"other_code"`
					Conditions  []model.ConditionClause `json:"conditions"`
					Evaluations []service.ConditionEval `json:"evaluations"`
				} `json:"indications"`
			}
			if err := json.Unmarshal(rec.Body.Bytes(), &body); err != nil {
				t.Fatal(err)
			}
			if len(body.Indications) != tc.count {
				t.Fatalf("candidates = %d, want %d", len(body.Indications), tc.count)
			}
			seen := false
			for _, r := range body.Indications {
				if r.OtherCode != "power.rack.pdu.output_lost_dual" {
					continue
				}
				seen = true
				want := map[string]any{"same_target_device_window": "yes", "failed_ping_channel": "outband", "pdu_feeds_all_target_inputs": "yes", "no_redundant_power": "yes", "outband_shares_target_power_domain": "yes"}
				clauses := map[string]any{}
				for _, c := range r.Conditions {
					if c.Op != "eq" {
						t.Errorf("unexpected op: %+v", c)
					}
					clauses[c.FactKey] = c.Value
				}
				if !reflect.DeepEqual(want, clauses) {
					t.Errorf("PDU conditions = %v, want %v", clauses, want)
				}
				states := map[string]string{}
				for _, e := range r.Evaluations {
					states[e.FactKey] = e.Result
				}
				wantStates := map[string]string{"same_target_device_window": tc.other, "failed_ping_channel": tc.channel, "pdu_feeds_all_target_inputs": tc.other, "no_redundant_power": tc.other, "outband_shares_target_power_domain": tc.shared}
				if !reflect.DeepEqual(wantStates, states) {
					t.Errorf("PDU evaluations = %v, want %v", states, wantStates)
				}
			}
			if seen != (tc.shared != "") {
				t.Errorf("PDU present = %t", seen)
			}
		})
	}
	for _, bad := range []string{`{`, `[]`, `null`, `42`} {
		if got := get(path + "&facts=" + url.QueryEscape(bad)).Code; got != http.StatusBadRequest {
			t.Errorf("facts=%s: status %d, want 400", bad, got)
		}
	}
	t.Run("scenario-static-edges", func(t *testing.T) {
		rec := get("/api/v1/scenarios/scenario.net.device.reachability")
		if rec.Code != http.StatusOK {
			t.Fatalf("scenario: %d %s", rec.Code, rec.Body.String())
		}
		var body struct {
			Edges []struct {
				Source      string `json:"source_code"`
				Target      string `json:"target_code"`
				Conditions  []model.ConditionClause
				Evaluations json.RawMessage
			}
		}
		if err := json.Unmarshal(rec.Body.Bytes(), &body); err != nil {
			t.Fatal(err)
		}
		found := false
		for _, e := range body.Edges {
			if e.Conditions == nil || e.Evaluations != nil {
				t.Fatalf("static edge needs conditions array and no evaluations: %+v", e)
			}
			if e.Source == "power.rack.pdu.output_lost_dual" && e.Target == "net.ping.outband.fail" {
				for _, c := range e.Conditions {
					if c.FactKey == "outband_shares_target_power_domain" && c.Op == "eq" && c.Value == "yes" {
						found = true
					}
				}
			}
		}
		if !found {
			t.Fatal("missing outband PDU power condition")
		}
	})
}
