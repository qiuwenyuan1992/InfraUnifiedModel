package integration

import (
	"strings"
	"testing"

	"UnifiedInfraOKB/internal/model"
	"UnifiedInfraOKB/internal/seeder"
	"UnifiedInfraOKB/internal/service"
)

func TestGPUClockAndRecoveryAreIndependent(t *testing.T) {
	svc := pingConditionService(t)
	xid, err := svc.Store().GetAnomalyByCode("gpu.xid.154")
	if err != nil || xid.NodeKind != model.NodeKindEvent {
		t.Fatalf("Xid 154 应是驱动事件：%+v %v", xid, err)
	}
	d, err := svc.ScenarioDetailByCode("scenario.gpu.xid")
	if err != nil {
		t.Fatal(err)
	}
	for _, n := range d.Nodes {
		if n.StableCode == "gpu.clock.throttled" || n.StableCode == "gpu.perf.degrade" {
			t.Fatalf("Xid 恢复要求不能用 %s 代替", n.StableCode)
		}
	}
	for _, tc := range []struct {
		thermal, power string
		want           int
	}{{"yes", "no", 1}, {"no", "yes", 1}, {"yes", "yes", 2}, {"no", "no", 0}} {
		rows, err := svc.Indications("gpu.clock.throttled", "incoming", true, map[string]any{
			"gpu_clock_limit_same_card_window": "yes", "gpu_thermal_slowdown_active": tc.thermal, "gpu_sw_power_cap_active": tc.power,
		})
		if err != nil || len(rows) != tc.want {
			t.Fatalf("thermal=%s power=%s：%+v %v", tc.thermal, tc.power, rows, err)
		}
	}
}

func TestChillerScenarioShowsConditionalGPUImpact(t *testing.T) {
	svc := pingConditionService(t)
	const room, thermal, clock, perf = "cooling.it_room.temp_critical", "gpu.clock.limit.thermal", "gpu.clock.throttled", "gpu.perf.degrade"
	d, err := svc.ScenarioDetailByCode("scenario.cooling.chiller")
	if err != nil {
		t.Fatal(err)
	}
	want := map[[2]string]int{{room, thermal}: 0, {thermal, clock}: 0, {clock, perf}: 0}
	for _, e := range d.Edges {
		if _, ok := want[[2]string{e.SourceCode, e.TargetCode}]; ok {
			if e.EdgeType != model.EdgeIndicate || len(e.Conditions) == 0 {
				t.Fatalf("无条件或类型不对：%+v", e)
			}
			want[[2]string{e.SourceCode, e.TargetCode}]++
		}
		if e.TargetCode == perf && e.SourceCode != clock {
			t.Fatalf("不应从冷机或室温直接推定性能下降：%+v", e)
		}
	}
	for pair, n := range want {
		if n != 1 {
			t.Errorf("冷机场景关系 %s → %s：得到 %d 条，期望 1 条", pair[0], pair[1], n)
		}
	}
	for _, tc := range []struct{ name, zone, heat, active, result string }{
		{"只有机房告警", "", "", "", "unknown"}, {"同区热暴露先于限频且同卡热限频已激活", "yes", "yes", "yes", "passed"},
		{"不受该供冷区域影响", "no", "yes", "yes", "absent"}, {"进风与GPU温度没有对应上升", "yes", "no", "yes", "absent"}, {"仅功率封顶无热限频", "yes", "yes", "no", "absent"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			facts := map[string]any{}
			if tc.zone != "" {
				facts["gpu_in_affected_air_cooling_zone"] = tc.zone
				facts["gpu_inlet_heat_precedes_thermal_limit"] = tc.heat
				facts["gpu_thermal_slowdown_active"] = tc.active
			}
			rows, err := svc.Indications(thermal, "incoming", true, facts)
			if err != nil {
				t.Fatal(err)
			}
			for _, row := range rows {
				if row.OtherCode == room {
					if tc.result == "absent" || len(row.Evaluations) != 3 {
						t.Fatalf("候选未被正确过滤：%+v", row)
					}
					for _, ev := range row.Evaluations {
						if ev.Result != tc.result {
							t.Fatalf("期望 %s，得到 %+v", tc.result, ev)
						}
					}
					return
				}
			}
			if tc.result != "absent" {
				t.Fatal("缺少可反查的冷却侧候选")
			}
		})
	}
}

func TestScenarioGPUConnectivityAndThermalImpact(t *testing.T) {
	svc := pingConditionService(t)
	const server, room = "server.thermal.temp.critical", "cooling.it_room.temp_critical"
	const thermal, clock, perf = "gpu.clock.limit.thermal", "gpu.clock.throttled", "gpu.perf.degrade"
	for round := 1; round <= 2; round++ {
		if round == 2 {
			if _, err := seeder.RebuildScenarios(svc); err != nil {
				t.Fatal(err)
			}
		}
		cards, err := svc.ScenarioCards()
		if err != nil {
			t.Fatal(err)
		}
		for _, card := range cards {
			d, err := svc.ScenarioDetailByCode(card.Code)
			if err != nil {
				t.Fatal(err)
			}
			if card.Code == "scenario.server.thermal" && (card.Name != "服务器温度临界：成因与可能的 GPU 影响" || d.Scenario.Name != card.Name) {
				t.Errorf("服务器场景列表与详情应区分成因和可能影响：%q / %q", card.Name, d.Scenario.Name)
			}
			connected := map[string]bool{}
			members := map[string]bool{}
			for _, n := range d.Nodes {
				members[n.StableCode] = true
			}
			for _, e := range d.Edges {
				if members[e.SourceCode] && members[e.TargetCode] && e.SourceCode != e.TargetCode {
					connected[e.SourceCode], connected[e.TargetCode] = true, true
				}
			}
			for code := range members {
				if strings.HasPrefix(code, "gpu.") && !connected[code] {
					t.Errorf("%s: GPU 节点 %s 在本场景内孤立", card.Code, code)
				}
			}
			if card.Code != "scenario.server.thermal" && card.Code != "scenario.cooling.chiller" {
				continue
			}
			want := map[[2]string]int{{server, thermal}: 0, {room, thermal}: 0, {thermal, clock}: 0, {clock, perf}: 0}
			for _, e := range d.Edges {
				if !strings.HasPrefix(e.SourceCode, "gpu.") && !strings.HasPrefix(e.TargetCode, "gpu.") {
					continue
				}
				pair := [2]string{e.SourceCode, e.TargetCode}
				if _, ok := want[pair]; !ok || e.EdgeType != model.EdgeIndicate || len(e.Conditions) == 0 || e.Status != model.StatusDraft {
					t.Errorf("%s: GPU 影响不能作为上游根因或跳过核验：%+v", card.Code, e)
				}
				want[pair]++
			}
			for pair, count := range want {
				if count != 1 {
					t.Errorf("第 %d 轮 %s：%v 有 %d 条，期望 1 条", round, card.Code, pair, count)
				}
			}
		}
	}
}

func TestGPUPerformanceIsConditionalClockImpact(t *testing.T) {
	svc := pingConditionService(t)
	const clock, perf = "gpu.clock.throttled", "gpu.perf.degrade"
	for round := 1; round <= 2; round++ {
		if round == 2 {
			if _, err := seeder.RebuildScenarios(svc); err != nil {
				t.Fatal(err)
			}
		}
		d, err := svc.ScenarioDetailByCode("scenario.gpu.clock.throttled")
		if err != nil {
			t.Fatal(err)
		}
		var matches int
		for _, e := range d.Edges {
			if e.SourceCode == clock && e.TargetCode == perf {
				if e.EdgeType != model.EdgeIndicate || e.Status != model.StatusDraft || len(e.Conditions) != 3 {
					t.Fatalf("意外的性能关系：%+v", e)
				}
				matches++
			}
		}
		if matches != 1 {
			t.Fatalf("第 %d 轮，降频场景内应有且仅有一条指向性能降级的表现边，实际 %d", round, matches)
		}
	}
	facts := map[string]any{"gpu_perf_below_comparable_baseline": "yes", "gpu_clock_reduced_on_job_card": "yes", "gpu_limited_clock_on_critical_path": "yes"}
	for _, tc := range []struct {
		name, reject string
		noFacts      bool
	}{
		{"无数据时仅保留待核验", "", true}, {"同卡降频且关键路径受影响", "", false}, {"可比负载下性能正常", "gpu_perf_below_comparable_baseline", false}, {"仅有另一张卡降频", "gpu_clock_reduced_on_job_card", false}, {"作业瓶颈在无关的 IO 等待", "gpu_limited_clock_on_critical_path", false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			observed := map[string]any{}
			if !tc.noFacts {
				for k, v := range facts {
					observed[k] = v
				}
			}
			if tc.reject != "" {
				observed[tc.reject] = "no"
			}
			rows, err := svc.Indications(perf, "incoming", true, observed)
			if err != nil {
				t.Fatal(err)
			}
			for _, row := range rows {
				if row.OtherCode != clock {
					continue
				}
				if tc.reject != "" {
					t.Fatalf("有反证不应保留：%+v", row)
				}
				want := "passed"
				if tc.noFacts {
					want = "unknown"
				}
				if len(row.Evaluations) != 3 {
					t.Fatalf("核验项数 %d", len(row.Evaluations))
				}
				for _, ev := range row.Evaluations {
					if ev.Result != want {
						t.Fatalf("期望 %s，得到 %+v", want, ev)
					}
				}
				return
			}
			if tc.reject == "" {
				t.Fatal("从性能降级未查到降频候选")
			}
		})
	}
}

// 合成事故：每行给出独立于规则定义的观测，然后改变其中一项，比较同一候选。
func TestNonStorageIncidentEvidence(t *testing.T) {
	svc := pingConditionService(t)
	const dual = "power.rack.pdu.output_lost_dual"
	const bgp = "net.protocol.bgp.peer_down"
	const psu = "server.psu.redundancy_lost"
	const thermal, server = "gpu.clock.limit.thermal", "server.thermal.temp.critical"
	for _, tc := range []struct {
		name, target, cause string
		observed            map[string]any
		key                 string // 已知正证；删除表示未取证，替换表示有反证。
		positive, negative  string
	}{
		{"机箱其他测点不在目标卡散热路径", thermal, server, map[string]any{"gpu_temp_tracks_server_sensor": "yes", "gpu_thermal_slowdown_active": "yes"}, "server_sensor_on_target_gpu_path", "yes", "no"},
		{"仅另一张卡温升或目标卡温升时序不符", thermal, server, map[string]any{"server_sensor_on_target_gpu_path": "yes", "gpu_thermal_slowdown_active": "yes"}, "gpu_temp_tracks_server_sensor", "yes", "no"},
		{"目标卡仅功率封顶", thermal, server, map[string]any{"server_sensor_on_target_gpu_path": "yes", "gpu_temp_tracks_server_sensor": "yes", "gpu_sw_power_cap_active": "yes"}, "gpu_thermal_slowdown_active", "yes", "no"},
		{"柜电流越限和跳闸不能解释首次失电", dual, "power.rack.cabinet.over_tech", map[string]any{"rack_restore_order": "yes", "rack_current_over_limit": "yes", "rack_trip_supplies_ab": "yes", "rack_restore_trip": "yes"}, "rack_second_dual_outage", "yes", "no"},
		{"单支路涌流不是机柜实测总电流", dual, "power.rack.cabinet.over_tech", map[string]any{"rack_second_dual_outage": "yes", "rack_restore_order": "yes", "rack_restore_surge": "yes", "rack_trip_supplies_ab": "yes", "rack_restore_trip": "yes"}, "rack_current_over_limit", "yes", "no"},
		{"保护只供给目标A路", dual, "power.rack.cabinet.over_tech", map[string]any{"rack_second_dual_outage": "yes", "rack_restore_order": "yes", "rack_current_over_limit": "yes", "rack_restore_trip": "yes"}, "rack_trip_supplies_ab", "yes", "no"},
		{"母线失电发生在首次断电", dual, "power.rack.busbar.input_lost", map[string]any{"busbar_dual_wiring": "yes", "busbar_loss_order": "yes", "busbar_no_transfer": "yes"}, "rack_second_dual_outage", "yes", "no"},
		{"对端失光但本端仍有光", "net.port.down", "net.port.optical_power.abnormal", map[string]any{"port_optic_path": "yes", "port_rx_los": "yes", "peer_rx_los": "yes", "port_los_causal_order": "yes"}, "port_local_rx_los", "yes", "no"},
		{"关断后才出现本端失光", "net.port.down", "net.port.optical_power.abnormal", map[string]any{"port_optic_path": "yes", "port_local_rx_los": "yes"}, "port_los_causal_order", "yes", "no"},
		{"IB端口故障仅见于恢复后", "net.ib.link.down", "net.ib.port.fault", map[string]any{"ib_link_endpoints": "yes", "ib_link_port": "yes", "ib_port_error": "yes"}, "ib_port_fault_order", "yes", "no"},
		{"IB交换机故障仅见于恢复后", "net.ib.link.down", "net.ib.switch.fault", map[string]any{"ib_link_endpoints": "yes", "ib_link_switch": "yes", "ib_switch_error": "yes", "ib_switch_impact": "yes"}, "ib_switch_fault_order", "yes", "no"},
		{"冷却侧失流联锁且没有高压跳闸", "cooling.chiller.fault", "cooling.cooling_water.pump_fault", map[string]any{"cw_pump_loop": "yes", "cw_low_flow": "yes", "cw_pressure_trip": "no", "chilled_water_interlock": "tripped"}, "cooling_water_interlock", "tripped", "not_tripped"},
		{"冷却侧失流后高压保护需绑定本机实际回路", "cooling.chiller.fault", "cooling.cooling_water.pump_fault", map[string]any{"cw_low_flow": "yes", "cw_pressure_trip": "yes", "cooling_water_interlock": "tripped"}, "cw_pump_loop", "yes", "no"},
		{"IB故障关联到另一对端", "net.ib.link.down", "net.ib.port.fault", map[string]any{"ib_link_port": "yes", "ib_port_error": "yes", "ib_port_fault_order": "yes"}, "ib_link_endpoints", "yes", "no"},
		{"主机失冗余但掉电支路未接到该机", psu, "power.rack.pdu.output_lost_single", map[string]any{"psu_host_redundancy_lost": "yes", "psu_feed_input_loss": "yes", "psu_feed_capacity": "yes"}, "psu_feed_wiring", "yes", "no"},
		{"端口先断但会话保持Established", bgp, "net.port.down", map[string]any{"bgp_port_path": "yes", "bgp_path_lost": "yes", "bgp_port_order": "yes", "generic_peer_alert": "yes"}, "bgp_target_session_state", "down", "established"},
		{"BFD事件不能代替目标会话状态", bgp, "net.protocol.bfd.down", map[string]any{"bgp_bfd_binding": "yes", "bgp_bfd_trigger": "yes", "bfd_session_down": "yes"}, "bgp_target_session_state", "down", "established"},
		{"已绑定且两会话都断但BGP由其他原因触发", bgp, "net.protocol.bfd.down", map[string]any{"bgp_bfd_binding": "yes", "bgp_target_session_state": "down", "bfd_session_down": "yes"}, "bgp_bfd_trigger", "yes", "no"},
		{"同柜支路停电不能证明主机失冗余", psu, "power.rack.pdu.output_lost_single", map[string]any{"psu_feed_wiring": "yes", "psu_feed_input_loss": "yes", "psu_feed_capacity": "yes"}, "psu_host_redundancy_lost", "yes", "no"},
		{"模块掉件但实际冗余未失", psu, "server.psu.slot.drop", map[string]any{"psu_slot_absent": "yes", "psu_slot_feed_live": "yes", "psu_slot_capacity": "yes", "psu_slot_wiring": "yes"}, "psu_host_redundancy_lost", "yes", "no"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			for _, state := range []struct{ value, want string }{{"", "pending"}, {tc.positive, "supported"}, {tc.negative, "excluded"}} {
				if state.value != "" {
					tc.observed[tc.key] = state.value
				}
				rows, err := svc.Indications(tc.target, "incoming", true, tc.observed)
				if err != nil {
					t.Fatal(err)
				}
				got := "excluded"
				for _, row := range rows {
					if row.OtherCode != tc.cause {
						continue
					}
					got = "supported"
					for _, ev := range row.Evaluations {
						if ev.Result != "passed" {
							got = "pending"
						}
					}
				}
				if got != state.want {
					t.Errorf("%s=%q: got %s, want %s", tc.key, state.value, got, state.want)
				}
			}
		})
	}
}

// 从用户能看到的场景和症状反查验收，不直接读取种子定义。
func TestScenarioDifferentials(t *testing.T) {
	svc := pingConditionService(t)
	cases := []struct{ code, symptom, first, second string }{
		{"power.rack", "server.psu.input_lost", "power.rack.pdu.output_lost_dual", "power.rack.pdu.output_lost_single"},
		{"server.power", "server.psu.redundancy_lost", "server.psu.slot.drop", "power.rack.pdu.output_lost_single"},
		{"net.device.psu", "net.port.down", "net.device.psu.fault", "power.rack.pdu.output_lost_dual"},
		{"recovery.storm", "power.rack.pdu.output_lost_dual", "power.rack.cabinet.over_tech", "power.rack.busbar.input_lost"},
		{"cooling.chiller", "cooling.chiller.fault", "cooling.chilled_water.pump_fault", "cooling.cooling_water.pump_fault"},
		{"cooling.cdu", "power.cdu.supply_temp.abnormal_secondary", "power.cdu.pump.fault_secondary", "power.cdu.supply_temp.abnormal_primary"},
		{"net.link.port", "net.port.down", "net.port.crc_error", "net.port.optical_power.abnormal"},
		{"net.ib", "net.ib.link.down", "net.ib.port.fault", "net.ib.switch.fault"},
		{"net.protocol", "net.protocol.bgp.peer_down", "net.port.down", "net.protocol.bfd.down"},
		{"server.thermal", "server.thermal.temp.critical", "server.fan.underspeed", "cooling.it_room.temp_critical"},
		{"gpu.xid", "gpu.xid.154", "gpu.xid.48", "gpu.xid.79"},
		{"gpu.clock.throttled", "gpu.clock.throttled", "gpu.clock.limit.thermal", "gpu.clock.limit.power"},
		{"storage.vd", "storage.vd.degraded", "storage.disk.fault", "server.board.backplane.fault"},
	}
	for _, tc := range cases {
		t.Run(tc.code, func(t *testing.T) {
			detail, err := svc.ScenarioDetailByCode("scenario." + tc.code)
			if err != nil {
				t.Fatal(err)
			}
			visible := map[string]string{}
			for _, edge := range detail.Edges {
				if edge.EdgeType == model.EdgeIndicate && edge.TargetCode == tc.symptom {
					visible[edge.SourceCode] = edge.ID
				}
			}
			for _, cause := range []string{tc.first, tc.second} {
				id := visible[cause]
				if id == "" {
					t.Fatalf("场景缺少可见候选：%s → %s", cause, tc.symptom)
				}
				lookup := func(draft bool, facts map[string]any) *service.IndicationRow {
					t.Helper()
					rows, err := svc.Indications(tc.symptom, "incoming", draft, facts)
					if err != nil {
						t.Fatal(err)
					}
					for i := range rows {
						if rows[i].EdgeID == id {
							return &rows[i]
						}
					}
					return nil
				}
				row := lookup(true, nil)
				if row == nil || row.Status != model.StatusDraft || row.EvidenceLevel != model.EvidenceInferred || len(row.Conditions) == 0 || len(row.Conditions) != len(row.Evaluations) {
					t.Fatalf("无事实时应返回有依据说明的草稿候选：%+v", row)
				}
				if lookup(false, nil) != nil {
					t.Fatal("正式查询不应返回推断草稿")
				}
				facts := map[string]any{}
				for i, cond := range row.Conditions {
					if cond.Label == "" || cond.FactKey == "" || cond.Op != "eq" || row.Evaluations[i].Result != "unknown" {
						t.Fatalf("条件没有核验说明或将未观测当作事实：%+v", row)
					}
					facts[cond.FactKey] = cond.Value
				}
				supported := lookup(true, facts)
				if supported == nil {
					t.Fatal("完整支持证据被排除")
				}
				for _, ev := range supported.Evaluations {
					if ev.Result != "passed" {
						t.Fatalf("已提供全部事实：%+v", ev)
					}
				}
				facts[row.Conditions[0].FactKey] = "contradicted"
				if lookup(true, facts) != nil {
					t.Fatal("存在反证时仍返回该解释")
				}
			}
		})
	}
	var before, after int64
	count := func(dst *int64) {
		t.Helper()
		if err := svc.Store().DB.Model(&model.CausalRule{}).Where("edge_kind = ? AND edge_type = ?", model.EdgeKindCausal, model.EdgeIndicate).Count(dst).Error; err != nil {
			t.Fatal(err)
		}
	}
	count(&before)
	if _, err := seeder.RebuildScenarios(svc); err != nil {
		t.Fatal(err)
	}
	count(&after)
	if before != after {
		t.Fatalf("重复重建增加了候选规则：%d → %d", before, after)
	}
}
