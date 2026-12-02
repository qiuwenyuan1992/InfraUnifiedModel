package seeder

import (
	"errors"
	"testing"

	"gorm.io/gorm"
)

func TestSeedRuleSemantics(t *testing.T) {
	svc := newEdgeSeedService(t)
	if _, err := Seed(svc); err != nil {
		t.Fatal(err)
	}
	for _, pair := range [][2]string{
		{"server.psu.input_lost", "power.rack.pdu.output_lost_dual"},
		{"server.psu.redundancy_lost", "power.rack.pdu.output_lost_single"},
		{"server.nic.ib.fabric", "net.ib.link.down"},
		{"gpu.xid.154", "server.sys.reboot.unexpected"},
		{"server.board.backplane.fault", "storage.disk.fault"},
		{"power.cdu.pump.fault_secondary", "power.cdu.supply_temp.abnormal_secondary"},
	} {
		t.Run(pair[0]+"/"+pair[1], func(t *testing.T) {
			for _, code := range pair {
				if _, err := svc.Store().GetAnomalyByCode(code); err != nil {
					t.Fatal(err)
				}
			}
			if _, err := findRuleByCodes(svc, pair[0], pair[1]); !errors.Is(err, gorm.ErrRecordNotFound) {
				t.Fatalf("无依据的种子关系仍存在或查询失败: %v", err)
			}
		})
	}
	node, err := svc.Store().GetAnomalyByCode("power.cdu.supply_temp.abnormal_secondary")
	if err != nil {
		t.Fatal(err)
	}
	if node.Name != "CDU 二次侧供液温度异常" {
		t.Errorf("二次侧节点名称=%q", node.Name)
	}

	for _, tc := range []struct {
		source, target string
		required       map[string]string
	}{
		{"net.device.psu.fault", "net.port.down", map[string]string{"same_target_device_window": "yes", "no_redundant_power": "yes"}},
		{"power.rack.pdu.output_lost_dual", "net.port.down", map[string]string{"same_rack_tor_batch": "yes", "pdu_feeds_all_target_inputs": "yes", "no_redundant_power": "yes"}},
		{"power.rack.pdu.output_lost_dual", "power.rack.cabinet.over_tech", map[string]string{"power_restore_window": "yes", "same_cabinet_power_domain": "yes", "simultaneous_start_exceeds_cabinet_rating": "yes"}},
		{"cooling.cooling_water.pump_fault", "cooling.chiller.fault", map[string]string{"pump_serves_target_chiller": "yes", "cooling_water_interlock": "tripped"}},
		{"cooling.chilled_water.pump_fault", "cooling.chiller.fault", map[string]string{"pump_serves_target_chiller": "yes", "chilled_water_interlock": "tripped"}},
		{"cooling.it_room.temp_critical", "server.thermal.temp.critical", map[string]string{"device_in_affected_thermal_zone": "yes", "device_inlet_heat_sustained": "yes"}},
		{"cooling.it_room.temp_critical", "net.device.thermal.alarm", map[string]string{"device_in_affected_thermal_zone": "yes", "device_inlet_heat_sustained": "yes"}},
		{"server.fan.underspeed", "server.thermal.temp.critical", map[string]string{"same_target_device_window": "yes", "remaining_airflow_insufficient": "yes"}},
		{"storage.disk.fault", "storage.vd.degraded", map[string]string{"failed_disk_is_active_vd_member": "yes", "vd_within_fault_tolerance": "yes"}},
		{"net.port.down", "net.traffic.sudden_drop", map[string]string{"same_port_window": "yes", "port_carried_significant_traffic": "yes"}},
		{"net.port.crc_error", "net.port.down", map[string]string{"same_port_window": "yes", "crc_error_down_protection": "enabled", "crc_error_down_threshold_exceeded": "yes"}},
	} {
		t.Run(tc.source+"/"+tc.target, func(t *testing.T) {
			check := func(facts map[string]any, want string) {
				t.Helper()
				res, err := svc.Trace(tc.source, 1, 10, facts, true)
				if err != nil {
					t.Fatal(err)
				}
				for _, c := range res.Chains {
					for _, hop := range c.Hops {
						if hop.TargetCode != tc.target {
							continue
						}
						if want == "filtered" {
							t.Fatalf("有反证仍返回该边: %v", facts)
						}
						seen := map[string]string{}
						for _, ev := range hop.Evaluations {
							seen[ev.FactKey] = string(ev.Result)
						}
						for key := range tc.required {
							if seen[key] != want {
								t.Fatalf("条件 %s=%q，期望 %q；评估 %v", key, seen[key], want, seen)
							}
						}
						return
					}
				}
				if want != "filtered" {
					t.Fatal("应保留待核查或条件满足的因果边")
				}
			}
			check(nil, "unknown")
			facts := map[string]any{}
			for key, value := range tc.required {
				facts[key] = value
			}
			check(facts, "passed")
			for key, value := range tc.required {
				facts[key] = "no"
				check(facts, "filtered")
				facts[key] = value
			}
		})
	}
}
