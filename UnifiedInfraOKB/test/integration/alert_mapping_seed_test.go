package integration

// 3b：adapter 产出的 alert_mappings 落库（Git 事实源 raw/<域>/alert_mappings.json → 库投影）。
// 硬约束（2026-11-23 拍板）：① adapter 只能映射到已存在码，违者报错列出全部私码；
// ② 映射带 adapter_version（换版可追溯）；③ unmapped 三桶（parse_fail/adapter_gap/dict_gap）
// 进隔离队列待人工裁决（补字典还是补 adapter）；excluded 不进队列——字典 :178 已裁决排除，非待复核项。

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"

	"UnifiedInfraOKB/internal/seeder"
)

func mappingFile(t *testing.T, kgDir, dom string) (mappings, unmapped int) {
	t.Helper()
	b, err := os.ReadFile(filepath.Join(kgDir, "raw", dom, "alert_mappings.json"))
	if err != nil {
		t.Fatalf("read %s mappings: %v", dom, err)
	}
	var data struct {
		Mappings []map[string]any        `json:"mappings"`
		Unmapped map[string][]map[string]any `json:"unmapped"`
	}
	if err := json.Unmarshal(b, &data); err != nil {
		t.Fatalf("parse %s mappings: %v", dom, err)
	}
	for _, bucket := range []string{"parse_fail", "adapter_gap", "dict_gap"} {
		unmapped += len(data.Unmapped[bucket])
	}
	return len(data.Mappings), unmapped
}

func TestSeedAlertMappings(t *testing.T) {
	store := newTestStore(t)
	if _, err := seeder.SeedDicts(store, "../../docs/kg"); err != nil {
		t.Fatalf("SeedDicts: %v", err)
	}
	rep, err := seeder.SeedAlertMappings(store, "../../docs/kg")
	if err != nil {
		t.Fatalf("SeedAlertMappings: %v", err)
	}
	wantMapped, wantUnmapped := 0, 0
	for _, dom := range []string{"server", "network", "dci"} {
		m, u := mappingFile(t, "../../docs/kg", dom)
		wantMapped += m
		wantUnmapped += u
	}
	if rep.Mappings != wantMapped {
		t.Errorf("落库映射 %d，Git 事实源合计 %d", rep.Mappings, wantMapped)
	}
	if rep.Unmapped != wantUnmapped {
		t.Errorf("隔离队列 %d，三桶合计（不含 excluded）%d", rep.Unmapped, wantUnmapped)
	}
	// 幂等：重跑 0 新增（映射按 signature+anomaly 去重；队列按 domain+strategy_ref 去重）
	rep2, err := seeder.SeedAlertMappings(store, "../../docs/kg")
	if err != nil {
		t.Fatalf("SeedAlertMappings 重跑: %v", err)
	}
	if rep2.Mappings != 0 || rep2.Unmapped != 0 {
		t.Errorf("幂等重跑应 0 新增，得 mappings=%d unmapped=%d", rep2.Mappings, rep2.Unmapped)
	}
}

// 私码硬约束：adapter 产出字典不存在的码必须整体报错（不得静默跳过、不得部分入库）
func TestSeedAlertMappingsRejectsInventedCode(t *testing.T) {
	store := newTestStore(t)
	if _, err := seeder.SeedDicts(store, "../../docs/kg"); err != nil {
		t.Fatalf("SeedDicts: %v", err)
	}
	dir := t.TempDir()
	for _, dom := range []string{"server", "network", "dci"} {
		if err := os.MkdirAll(filepath.Join(dir, "raw", dom), 0o755); err != nil {
			t.Fatal(err)
		}
	}
	mk := func(dom, code string) map[string]any {
		return map[string]any{
			"adapter": "fake", "adapter_version": "fake-v1:2026-11-23",
			"mappings": []map[string]any{
				{"strategy_id": 1, "signature": "FAKE_EXPR", "stable_code": code, "rule_id": "r1", "adapter_version": "fake-v1"},
			},
			"unmapped": map[string][]map[string]any{},
		}
	}
	write := func(dom string, m map[string]any) {
		b, _ := json.Marshal(m)
		if err := os.WriteFile(filepath.Join(dir, "raw", dom, "alert_mappings.json"), b, 0o644); err != nil {
			t.Fatal(err)
		}
	}
	write("server", mk("server", "not.in.dict"))
	write("network", mk("network", "net.port.down")) // 合法码在库（字典已入）
	write("dci", mk("dci", "also.not.in.dict"))
	_, err := seeder.SeedAlertMappings(store, dir)
	if err == nil {
		t.Fatal("私码应被硬约束拦下，实际成功")
	}
	for _, want := range []string{"not.in.dict", "also.not.in.dict"} {
		if !contains(err.Error(), want) {
			t.Errorf("报错应列出私码 %s，得 %v", want, err)
		}
	}
	// 整体失败：合法域也不得入库（不部分提交）
	if n := countMappings(t, store); n != 0 {
		t.Errorf("硬约束失败后不得部分入库，库内已有 %d 条映射", n)
	}
}

func contains(s, sub string) bool {
	return len(s) >= len(sub) && (func() bool {
		for i := 0; i+len(sub) <= len(s); i++ {
			if s[i:i+len(sub)] == sub {
				return true
			}
		}
		return false
	})()
}

func countMappings(t *testing.T, store interface{ MappingCount() (int64, error) }) int64 {
	t.Helper()
	n, err := store.MappingCount()
	if err != nil {
		t.Fatal(err)
	}
	return n
}
