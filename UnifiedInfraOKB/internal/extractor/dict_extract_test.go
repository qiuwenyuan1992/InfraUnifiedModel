package extractor

// 字典 markdown 提取器测试（测试先行：本文件先于 dict_extract.go 编写，先红后绿）。
// 载体：三份真实字典（docs/kg/故障字典-*.md）——入口：docs/kg/README.md「观测族与判别要点」同目录。

import (
	"context"
	"fmt"
	"os"
	"strings"
	"testing"

	"UnifiedInfraOKB/internal/model"
)

// frags 就地按空行切块并记录偏移，模拟 ingest.createFragments/splitBlocks（FragmentID 回链用）。
func frags(t *testing.T, text string) []model.Fragment {
	t.Helper()
	var out []model.Fragment
	start := 0
	for i := 0; i+1 < len(text); i++ {
		if text[i] == '\n' && text[i+1] == '\n' {
			if b := strings.TrimSpace(text[start:i]); b != "" {
				out = append(out, model.Fragment{ID: fmt.Sprintf("frag-%d", len(out)), CharStart: start, CharEnd: start + len(b), Content: b})
			}
			start = i + 2
		}
	}
	if b := strings.TrimSpace(text[start:]); b != "" {
		out = append(out, model.Fragment{ID: fmt.Sprintf("frag-%d", len(out)), CharStart: start, CharEnd: start + len(b), Content: b})
	}
	return out
}

func candidates(t *testing.T, dictPath, domain string) map[string]AnomalyCandidate {
	t.Helper()
	text, err := os.ReadFile(dictPath)
	if err != nil {
		t.Fatalf("read %s: %v", dictPath, err)
	}
	d := &DictExtract{Domain: domain}
	res, err := d.Extract(context.Background(), string(text), frags(t, string(text)))
	if err != nil {
		t.Fatalf("extract: %v", err)
	}
	m := map[string]AnomalyCandidate{}
	for _, a := range res.Anomalies {
		if _, dup := m[a.StableCode]; dup {
			t.Errorf("%s 重复提取", a.StableCode)
		}
		m[a.StableCode] = a
	}
	return m
}

func TestDictExtractServer(t *testing.T) {
	m := candidates(t, "../../docs/kg/故障字典-服务器.md", "server")
	if len(m) != 151 {
		t.Errorf("服务器字典应提取 151 码，得 %d", len(m))
	}
	for _, code := range []string{"gpu.clock.throttled", "gpu.clock.limit.thermal", "gpu.clock.limit.power"} {
		a, ok := m[code]
		if !ok || a.Domain != "server" || a.FragmentID == "" || a.SeverityOnline != "" || a.SeverityDict != "" {
			t.Errorf("%s 应独立提取到服务器域、回链字典且不赋予等级，得 %+v", code, a)
		}
	}
	// 41 码（NPU 27 + mtgpu 14）线上等级无源留空（no_source_field）；
	// 字典等级 2026-11-23 LLM draft 已补（用户拍板"直接落字典"，[~] 人审待定）
	for _, code := range []string{"npu.ecc.hbm.dbe", "mtgpu.xid.16777220"} {
		if got := m[code]; got.SeverityOnline != "" {
			t.Errorf("%s 应线上留空（no_source_field），得 online=%q", code, got.SeverityOnline)
		}
	}
	if got := m["npu.ecc.hbm.dbe"]; got.SeverityDict != "P1" {
		t.Errorf("npu.ecc.hbm.dbe severity_dict 应 P1（LLM draft），得 %q", got.SeverityDict)
	}
	if got := m["mtgpu.xid.16777220"]; got.SeverityDict != "P2" {
		t.Errorf("mtgpu.xid.16777220 severity_dict 应 P2（LLM draft），得 %q", got.SeverityDict)
	}
	// Xid 43 停止处理应用工作；Xid 154 仅表示恢复动作要求变更，不按动作值定级。
	if got := m["gpu.xid.43"]; got.SeverityDict != "P3" {
		t.Errorf("gpu.xid.43 severity_dict 应 P3，得 %q", got.SeverityDict)
	}
	if got := m["gpu.xid.154"]; !strings.Contains(got.Name, "事件") || got.SeverityDict != "" {
		t.Errorf("gpu.xid.154 应为无固定等级的恢复要求变更事件，得 %+v", got)
	}
	if got := m["gpu.xid.48"]; !strings.Contains(got.Name, "ECC") || strings.Contains(got.Name, "显存") {
		t.Errorf("gpu.xid.48 应表示 ECC 错误，不限定显存，得 %q", got.Name)
	}
	// 服务器字典无线上等级列 → severity_online 全空；domain 显式 server；fragment 回链非空
	if got := m["gpu.xid.48"]; got.SeverityOnline != "" || got.Domain != "server" || got.FragmentID == "" {
		t.Errorf("gpu.xid.48 应 online 空/domain=server/fragment 非空，得 online=%q domain=%q frag=%q", got.SeverityOnline, got.Domain, got.FragmentID)
	}
}

func TestDictExtractNetwork(t *testing.T) {
	m := candidates(t, "../../docs/kg/故障字典-网络.md", "network")
	if len(m) != 66 {
		t.Errorf("网络字典应提取 66 码，得 %d", len(m))
	}
	if got := m["net.port.down"]; got.SeverityOnline != "P2" || got.SeverityDict != "P2" {
		t.Errorf("net.port.down A5 应 online=P2/dict=P2，得 %q/%q", got.SeverityOnline, got.SeverityDict)
	}
	// WDM 六码 A9（将调整）：已知等级错配，宁缺勿错 → online 留空（等级映射文档：消费方勿按 P4 处理）
	if got := m["net.wdm.hw.fault"]; got.SeverityOnline != "" {
		t.Errorf("net.wdm.hw.fault A9（将调整）应留空，得 %q", got.SeverityOnline)
	}
	if got := m["net.ping.outband.fail"]; got.SeverityOnline != "P2" { // A5/A9 取首值 A5
		t.Errorf("net.ping.outband.fail A5/A9 应取首值 P2，得 %q", got.SeverityOnline)
	}
}

func TestDictExtractDci(t *testing.T) {
	m := candidates(t, "../../docs/kg/故障字典-动环.md", "dci")
	if len(m) != 52 {
		t.Errorf("动环字典应提取 52 码，得 %d", len(m))
	}
	if got := m["power.battery.discharge"]; got.SeverityOnline != "P0" {
		t.Errorf("power.battery.discharge L1 应 P0，得 %q", got.SeverityOnline)
	}
	if got := m["power.genset.start_fail"]; got.SeverityOnline != "P0" {
		t.Errorf("power.genset.start_fail L1 应 P0，得 %q", got.SeverityOnline)
	}
}

// TestLevelConvert 等级换算表驱动（权威：docs/kg/等级映射-三域汇总.md）
func TestLevelConvert(t *testing.T) {
	cases := map[string]string{
		"S1": "P0", "S2": "P1", "S3": "P2", "S4": "P3",
		"A1": "P0", "A3": "P1", "A5": "P2", "A7": "P3", "A9": "P4",
		"L1": "P0", "L2": "P1", "L3": "P2", "L4": "P3",
		// 字典刻度推导（等级映射-三域汇总.md §三：P0→P1；P1/P2→P2；P3/P4→P3）
		"P0": "P1", "P1": "P2", "P2": "P2", "P3": "P3", "P4": "P3",
	}
	for in, want := range cases {
		if got := levelToP(in); got != want {
			t.Errorf("levelToP(%q)=%q，应 %q", in, got, want)
		}
	}
	if got := levelToP("—"); got != "" {
		t.Errorf("levelToP(—) 应空，得 %q", got)
	}
}
