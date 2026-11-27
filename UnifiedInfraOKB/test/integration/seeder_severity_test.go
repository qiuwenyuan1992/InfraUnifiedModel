// 集成测试：种子等级回填（2026-11-23 用户切片）——字典等级 severity_dict 一直为空的根因
// 是 seeder 数据行没带等级字段。权威源：三份故障字典（docs/kg/
// 故障字典-{动环,网络,服务器}.md）+ S/L/A→P 权威映射（等级映射-三域汇总.md，用户提供的
// ServerLevel/PowerLevel/NetworkLevel 代码）。字典 P1-P3 换算：P0→P1、P1-P2→P2、P3-P4→P3。
// 纪律：无字典定级的码留空（宁缺勿错）；变体分级（gpu.xid.154 的 0x1→P2/0x2→P1）住条件边上不落节点单值。
package integration

import (
	"testing"

	"UnifiedInfraOKB/internal/seeder"
	"UnifiedInfraOKB/internal/service"
)

// seedAndList 跑完整种子后取全量故障类型行（stable_code 索引）。
func seedAndList(t *testing.T) map[string]service.AnomalyRow {
	t.Helper()
	svc := newTestService(t)
	if _, err := seeder.Seed(svc); err != nil {
		t.Fatalf("seed: %v", err)
	}
	res, err := svc.Anomalies("", "", "", 200, 0)
	if err != nil {
		t.Fatalf("anomalies: %v", err)
	}
	m := map[string]service.AnomalyRow{}
	for _, r := range res.Rows {
		m[r.StableCode] = r
	}
	return m
}

// TestSeederSeverityFromDictionaries 等级回填契约：线上等级（L/A→P）+ 字典等级（P1-P3）。
func TestSeederSeverityFromDictionaries(t *testing.T) {
	rows := seedAndList(t)

	cases := []struct {
		code   string
		online string
		dict   string
	}{
		// 动环：字典 L 档 × L→P（PowerLevel），dict 按 §三换算
		{"power.grid.mains.abnormal", "P0", "P1"},     // L1
		{"power.ups.output_lost", "P0", "P1"},        // L1
		{"power.ups.input_lost", "P1", "P2"},          // L2
		{"power.rack.busbar.input_lost", "P0", "P1"}, // L1
		{"power.rack.pdu.output_lost_dual", "P1", "P2"},   // L2
		{"power.rack.pdu.output_lost_single", "P2", "P2"}, // L3
		{"power.rack.cabinet.over_tech", "P2", "P2"},      // L3
		{"power.battery.discharge", "P0", "P1"},           // 字典修正：策略池 L4 不合理 → L1（样本优先仲裁）
		{"power.genset.start_fail", "P0", "P1"},          // 预留位，字典散文定级 L1（兜底失效）
		{"power.cdu.leak", "P1", "P2"},                   // L2
		{"cooling.it_room.temp_critical", "P0", "P1"},    // L1
		{"cooling.chiller.fault", "P1", "P2"},            // L2
		{"env.room.smoke", "P0", "P1"},                   // 预留位 L1
		// 网络：字典 A 档 × A→P（NetworkLevel）
		{"net.port.down", "P2", "P2"},          // A5
		{"net.port.flapping", "P1", "P2"},      // A3
		{"net.traffic.zero", "P0", "P1"},       // A1/A3 取严（业务中断级信号）
		{"net.device.psu.fault", "P3", "P3"},   // A7
		{"net.ib.link.down", "P3", "P3"},      // A7（字典实证）
		{"net.protocol.bgp.peer_down", "P2", "P2"}, // A5
		// 服务器族：字典严重度列（P1-P3）直抄 severity_dict；online 无 per-code 线上源不造值
		{"server.psu.input_lost", "P2", "P1"}, // online 为因果边清单策略声明值，保留
		{"server.psu.redundancy_lost", "", "P2"},
		{"server.nic.link_down", "", "P2"},
		{"server.liquid.leakage", "", "P1"},
		{"storage.disk.fault", "", "P1"},
		{"storage.vd.degraded", "", "P1"},
		{"server.fan.underspeed", "", "P2"},
		{"gpu.perf.degrade", "", "P3"},
		{"server.cpu.clock.switch.hpet", "", "P3"},
	}
	for _, c := range cases {
		row, ok := rows[c.code]
		if !ok {
			t.Errorf("%s: 不在种子节点中", c.code)
			continue
		}
		if row.SeverityOnline != c.online {
			t.Errorf("%s: severity_online=%q 期望 %q", c.code, row.SeverityOnline, c.online)
		}
		if row.SeverityDict != c.dict {
			t.Errorf("%s: severity_dict=%q 期望 %q", c.code, row.SeverityDict, c.dict)
		}
	}

	// 防造值：无字典定级的码必须留空（宁缺勿错）
	for _, code := range []string{"gpu.reset.fail", "server.sys.crash.unexpected", "net.ping.reachable_fail", "gpu.xid.154"} {
		if row, ok := rows[code]; ok && row.SeverityDict != "" {
			t.Errorf("%s: 无字典定级（或变体分级住边上），severity_dict 应为空，got %q", code, row.SeverityDict)
		}
	}
	// power.psu.fault：runtime 实测 P3 仲裁保留（P4 声明被覆盖），字典等级无源留空
	if row := rows["power.psu.fault"]; row.SeverityOnline != "P3" || row.SeverityDict != "" {
		t.Errorf("power.psu.fault: online=%q dict=%q，期望 P3/空（实测仲裁生效/无字典源）",
			row.SeverityOnline, row.SeverityDict)
	}
}

// TestSeederPingCodesFromDictionary 探活码对齐字典（2026-11-23 用户纠偏）：
// seeder 曾发明私码 net.ping.reachable_fail——字典第七节的权威码是带内/带外两级探活。
// 纪律：stable_code 只能来自故障字典，seeder 不发明码。
func TestSeederPingCodesFromDictionary(t *testing.T) {
	rows := seedAndList(t)

	// 字典权威码必须入库（§七：带内 A5 / 带外 A5/A9 / 金融专线 A1）
	pingCases := []struct {
		code                     string
		online, dict             string
	}{
		{"net.ping.inband.fail", "P2", "P2"},  // A5
		{"net.ping.outband.fail", "P3", "P3"}, // A5/A9 取严
		{"net.line.probe.fail", "P0", "P1"},   // A1 金融业务中断
	}
	for _, c := range pingCases {
		row, ok := rows[c.code]
		if !ok {
			t.Errorf("%s: 字典第七节权威码未入库", c.code)
			continue
		}
		if row.SeverityOnline != c.online || row.SeverityDict != c.dict {
			t.Errorf("%s: online=%q dict=%q，期望 %s/%s", c.code, row.SeverityOnline, row.SeverityDict, c.online, c.dict)
		}
	}

	// 私码必须消失
	if _, ok := rows["net.ping.reachable_fail"]; ok {
		t.Error("net.ping.reachable_fail: seeder 私码（字典无此码），必须删除")
	}
}
