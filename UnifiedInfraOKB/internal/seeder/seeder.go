// Package seeder 把《docs/kg/因果边清单-draft.md》的结构化种子
// 经摄取接口灌入 OKB。产物初始为 draft，seed 尾部 PromoteApproved 将 PR 定稿
// 资产提升为 curated（ReviewFlagged 除外——复核队列只有专家确认可出队）；
// 证据级按清单 §八 映射：
// runtime → alert_event 源（runtime_verified）/ ind → industry_report 源（doc_explicit）/
// infer → 空 kind（inferred，结构推断无出处）。
// 摄取顺序：infer 组（全部节点定义，策略声明等级）→ runtime 组（实测等级，演示样本优先仲裁）
// → ind 组（行业案例级联）。内容寻址幂等：重复执行不虚增。
package seeder

import (
	"context"
	"encoding/json"
	"fmt"
	"strings"

	"UnifiedInfraOKB/internal/model"
	"UnifiedInfraOKB/internal/service"
)

// Report 灌库统计。
type Report struct {
	Sources   int `json:"sources"`
	Anomalies int `json:"anomalies"`
	Rules     int `json:"rules"`
	Mappings  int `json:"mappings"`
	// Discriminators 本次回填的判别要点条数（数据源：观测族 YAML 块；只补空位幂等）
	Discriminators int `json:"discriminators"`
	// Unmapped 本次新入隔离队列的条数（3b：adapter 三桶，excluded 不入队）
	Unmapped int `json:"unmapped"`
	// UnmappedPurged 队列对账清除的幽灵行（已映射或已离开策略池的 pending 行）
	UnmappedPurged int `json:"unmapped_purged"`
}

// Seed 灌入全部种子；返回新建统计（重复内容跳过）。
func Seed(svc *service.Service) (*Report, error) {
	rep := &Report{}
	groups := []struct {
		kind  model.SourceKind
		title string
		uri   string
		frags []string
	}{
		{kind: "", title: "种子-结构推断草稿（因果边清单：节点定义+电力/制冷/液冷/网络/服务器 infer 边）", frags: inferFragments()},
		{kind: model.SourceAlertEvent, title: "种子-真实告警实证（因果边清单 runtime 行+实测等级仲裁）", frags: runtimeFragments()},
		{kind: model.SourceIndustryReport, title: "种子-行业案例推导（蓄冷缓冲与温升次生火灾）", frags: industryFragments()},
		{kind: model.SourceVendorDoc, title: "种子-厂商文档明示（光模块收光功率异常→CRC，华为 CloudEngine 维护宝典）", uri: "https://support.huawei.com/enterprise/mind-database/", frags: vendorDocFragments()},
	}
	for _, g := range groups {
		out, err := svc.Ingest(context.Background(), service.IngestInput{
			Kind: g.kind, Title: g.title, StorageURI: g.uri,
			Content:    strings.Join(g.frags, "\n\n"),
			OperatorID: "seeder",
		})
		if err != nil {
			return nil, err
		}
		if out.DuplicateContent {
			continue
		}
		rep.Sources++
		rep.Anomalies += out.NewAnomalies
		rep.Rules += out.NewRules
		rep.Mappings += out.NewMappings
	}
	// 查证边的真实文档证据链（vendor_doc source 带标题/URL + 原文摘录 fragment）
	if err := SeedVendorDocEvidence(svc); err != nil {
		return nil, fmt.Errorf("vendor doc evidence: %w", err)
	}
	return rep, nil
}

// seedPingIndications 在场景成员均已解析后摄取，不在 Seed 中重定义字典节点。
func seedPingIndications(svc *service.Service) error {
	var fragments []string
	for _, channel := range []string{"inband", "outband"} {
		for _, candidate := range []struct {
			cause string
			facts []string
		}{
			{"net.port.down", []string{"port_on_probe_path", "no_alternate_probe_path"}},
			{"net.protocol.route.fault", []string{"route_matches_probe_prefix_vrf", "no_alternate_probe_route"}},
			{"net.device.engine.switchover", []string{"switchover_impairs_channel_response"}},
			{"power.rack.pdu.output_lost_dual", []string{"pdu_feeds_all_target_inputs", "no_redundant_power"}},
		} {
			conditions := []model.ConditionClause{
				{FactKey: "same_target_device_window", Op: "eq", Value: "yes"},
				{FactKey: "failed_ping_channel", Op: "eq", Value: channel},
			}
			if candidate.cause == "power.rack.pdu.output_lost_dual" && channel == "outband" {
				candidate.facts = append(candidate.facts, "outband_shares_target_power_domain")
			}
			for _, key := range candidate.facts {
				conditions = append(conditions, model.ConditionClause{FactKey: key, Op: "eq", Value: "yes"})
			}
			fragment, err := json.Marshal(map[string]any{
				"source": candidate.cause, "target": "net.ping." + channel + ".fail",
				"rel": model.EdgeIndicate, "conditions": conditions,
			})
			if err != nil {
				return err
			}
			fragments = append(fragments, string(fragment))
		}
	}
	_, err := svc.Ingest(context.Background(), service.IngestInput{
		Title: "网络设备 Ping 失败：按通道区分的结构推断草稿", OperatorID: "seeder",
		Content: strings.Join(fragments, "\n\n"),
	})
	return err
}

// ---------- infer 组：节点定义 + 结构推断边（清单 §一 infer 行 + §三—§七 infer 行） ----------

func inferFragments() []string {
	frags := []string{
		// 节点定义（severity 为策略/结构声明值；实测值由 runtime 组仲裁覆盖）。
		// 等级回填（2026-11-23）：权威源=三份故障字典 + S/L/A→P 映射（等级映射-三域汇总.md）。
		// severity_online=字典 L/A 档×PowerLevel/NetworkLevel 换算（服务器族无 per-code 线上源不造值）；
		// severity_dict=字典 P1-P3 人工判定（动环/网络按线上档换算：P0→P1、P1-P2→P2、P3-P4→P3，
		// 服务器族直抄严重度列）；无字典定级留空（宁缺勿错），变体分级（gpu.xid.154）住边上不落节点。
		`{"anomaly": "power.grid.mains.abnormal", "code": "power.grid.mains.abnormal", "name": "市电中断", "severity_online": "P0", "severity_dict": "P1"}`,
		`{"anomaly": "power.ups.input_lost", "code": "power.ups.input_lost", "name": "UPS 输入丢失", "severity_online": "P1", "severity_dict": "P2"}`,
		`{"anomaly": "power.battery.discharge", "code": "power.battery.discharge", "name": "电池放电", "node_kind": "event", "severity_dict": "P1"}`,
		`{"anomaly": "power.genset.start", "code": "power.genset.start", "name": "柴发启动", "node_kind": "event", "severity_online": "P1", "severity_dict": "P2"}`,
		`{"anomaly": "power.genset.fuel_low", "code": "power.genset.fuel_low", "name": "柴发燃油低", "severity_online": "P1", "severity_dict": "P2"}`,
		`{"anomaly": "power.genset.start_fail", "code": "power.genset.start_fail", "name": "柴发启机失败", "severity_online": "P0", "severity_dict": "P1"}`, // 2026-11-23 字典升表行（原 placeholder/预留）
		`{"anomaly": "power.ups.output_lost", "code": "power.ups.output_lost", "name": "UPS 输出丢失", "severity_online": "P0", "severity_dict": "P1"}`,
		`{"anomaly": "power.rack.busbar.input_lost", "code": "power.rack.busbar.input_lost", "name": "机柜母线掉电", "severity_online": "P0", "severity_dict": "P1"}`,
		`{"anomaly": "power.rack.pdu.output_lost_dual", "code": "power.rack.pdu.output_lost_dual", "name": "PDU 双路掉电", "severity_online": "P1", "severity_dict": "P2"}`,
		`{"anomaly": "power.rack.pdu.output_lost_single", "code": "power.rack.pdu.output_lost_single", "name": "PDU 单路掉电", "severity_online": "P2", "severity_dict": "P2"}`,
		`{"anomaly": "power.rack.cabinet.over_tech", "code": "power.rack.cabinet.over_tech", "name": "机柜总电流超过技术限值", "severity_online": "P2", "severity_dict": "P2"}`,
		`{"anomaly": "power.psu.fault", "code": "power.psu.fault", "name": "动环电源故障", "severity_online": "P4"}`,
		`{"anomaly": "server.psu.input_lost", "code": "server.psu.input_lost", "name": "服务器电源输入丢失", "severity_online": "P2", "severity_dict": "P1", "clock_hint": "seconds"}`,
		`{"anomaly": "server.psu.redundancy_lost", "code": "server.psu.redundancy_lost", "name": "服务器电源冗余丢失", "severity_dict": "P2"}`,
		`{"anomaly": "server.sys.crash.unexpected", "code": "server.sys.crash.unexpected", "name": "服务器异常宕机", "clock_hint": "seconds"}`,
		`{"anomaly": "net.port.down", "code": "net.port.down", "name": "交换机端口 Down", "severity_online": "P2", "severity_dict": "P2"}`,
		`{"anomaly": "server.nic.link_down", "code": "server.nic.link_down", "name": "网卡链路 Down", "severity_dict": "P2"}`,
		`{"anomaly": "server.nic.ib.fabric", "code": "server.nic.ib.fabric", "name": "IB Fabric 异常", "severity_dict": "P2"}`,
		`{"anomaly": "net.ib.link.down", "code": "net.ib.link.down", "name": "IB 链路 Down", "severity_online": "P3", "severity_dict": "P3"}`,
		`{"anomaly": "net.device.psu.fault", "code": "net.device.psu.fault", "name": "交换机电源故障", "severity_online": "P3", "severity_dict": "P3"}`,
		`{"anomaly": "server.optical.rx_power.abnormal", "code": "server.optical.rx_power.abnormal", "name": "光模块接收功率异常", "severity_dict": "P2"}`,
		`{"anomaly": "net.port.optical_power.abnormal", "code": "net.port.optical_power.abnormal", "name": "端口光功率异常"}`, // 2026-11-23 字典升表行（原 placeholder/预留）；线上/字典等级均"—"留空（宁缺勿错）
		`{"anomaly": "server.nic.crc_error", "code": "server.nic.crc_error", "name": "网卡 CRC 错误", "severity_dict": "P2"}`,
		`{"anomaly": "net.port.crc_error", "code": "net.port.crc_error", "name": "端口 CRC 错误", "severity_online": "P2", "severity_dict": "P2"}`,
		`{"anomaly": "power.cdu.leak", "code": "power.cdu.leak", "name": "CDU 漏液", "severity_online": "P1", "severity_dict": "P2"}`,
		`{"anomaly": "server.liquid.leakage", "code": "server.liquid.leakage", "name": "服务器漏液", "severity_dict": "P1"}`,
		`{"anomaly": "server.sys.heartbeat_lost", "code": "server.sys.heartbeat_lost", "name": "服务器失联（探活预留）", "node_kind": "placeholder"}`,
		`{"anomaly": "net.ping.inband.fail", "code": "net.ping.inband.fail", "name": "带内探活失败", "severity_online": "P2", "severity_dict": "P2"}`,
		`{"anomaly": "net.ping.outband.fail", "code": "net.ping.outband.fail", "name": "带外探活失败", "severity_online": "P3", "severity_dict": "P3"}`,
		`{"anomaly": "net.line.probe.fail", "code": "net.line.probe.fail", "name": "金融专线中断", "severity_online": "P0", "severity_dict": "P1"}`,
		`{"anomaly": "cooling.chilled_water.pump_fault", "code": "cooling.chilled_water.pump_fault", "name": "冷冻水泵故障", "severity_online": "P1", "severity_dict": "P2"}`,
		`{"anomaly": "cooling.cooling_water.pump_fault", "code": "cooling.cooling_water.pump_fault", "name": "冷却水泵故障", "severity_online": "P1", "severity_dict": "P2"}`,
		`{"anomaly": "cooling.chiller.fault", "code": "cooling.chiller.fault", "name": "冷机故障", "severity_online": "P1", "severity_dict": "P2"}`,
		`{"anomaly": "cooling.it_room.temp_mid", "code": "cooling.it_room.temp_mid", "name": "机房温度中限告警", "severity_online": "P2", "severity_dict": "P2"}`,
		`{"anomaly": "cooling.it_room.temp_high", "code": "cooling.it_room.temp_high", "name": "机房温度上限告警", "severity_online": "P1", "severity_dict": "P2"}`,
		`{"anomaly": "cooling.it_room.temp_critical", "code": "cooling.it_room.temp_critical", "name": "机房温度严重告警", "severity_online": "P0", "severity_dict": "P1", "clock_hint": "minutes"}`,
		`{"anomaly": "server.thermal.temp.critical", "code": "server.thermal.temp.critical", "name": "服务器过温严重告警", "severity_dict": "P2", "clock_hint": "seconds"}`,
		`{"anomaly": "env.room.smoke", "code": "env.room.smoke", "name": "机房烟雾（预留）", "node_kind": "placeholder", "severity_online": "P0", "severity_dict": "P1", "clock_hint": "hours"}`,
		`{"anomaly": "net.device.thermal.alarm", "code": "net.device.thermal.alarm", "name": "交换机温度告警", "severity_online": "P2", "severity_dict": "P2"}`,
		`{"anomaly": "gpu.perf.degrade", "code": "gpu.perf.degrade", "name": "GPU 性能降级", "severity_dict": "P3"}`,
		`{"anomaly": "power.cdu.power.abnormal", "code": "power.cdu.power.abnormal", "name": "CDU 供电异常", "severity_online": "P1", "severity_dict": "P2"}`,
		`{"anomaly": "power.cdu.pump.fault_secondary", "code": "power.cdu.pump.fault_secondary", "name": "CDU 二次泵故障", "severity_online": "P1", "severity_dict": "P2"}`,
		`{"anomaly": "power.cdu.supply_temp.abnormal_secondary", "code": "power.cdu.supply_temp.abnormal_secondary", "name": "CDU 二次侧供液温度异常", "severity_online": "P1", "severity_dict": "P2"}`,
		`{"anomaly": "net.protocol.bfd.down", "code": "net.protocol.bfd.down", "name": "BFD Down", "severity_online": "P2", "severity_dict": "P2"}`,
		`{"anomaly": "net.protocol.bgp.peer_down", "code": "net.protocol.bgp.peer_down", "name": "BGP 邻居 Down", "severity_online": "P2", "severity_dict": "P2"}`,
		`{"anomaly": "net.port.flapping", "code": "net.port.flapping", "name": "端口震荡", "severity_online": "P1", "severity_dict": "P2"}`,
		`{"anomaly": "net.traffic.sudden_drop", "code": "net.traffic.sudden_drop", "name": "流量突降", "severity_online": "P2", "severity_dict": "P2"}`,
		`{"anomaly": "net.traffic.zero", "code": "net.traffic.zero", "name": "流量归零", "severity_online": "P0", "severity_dict": "P1"}`, // 字典 A1/A3 取严（业务中断级）
		`{"anomaly": "server.sys.bmc.unreachable", "code": "server.sys.bmc.unreachable", "name": "BMC 失联（预留）", "node_kind": "placeholder"}`,
		`{"anomaly": "server.cpu.tsc", "code": "server.cpu.tsc", "name": "TSC 时钟源异常", "severity_dict": "P2"}`,
		`{"anomaly": "server.cpu.clock.switch.hpet", "code": "server.cpu.clock.switch.hpet", "name": "时钟源切换至 HPET", "severity_dict": "P3"}`,
		`{"anomaly": "storage.disk.fault", "code": "storage.disk.fault", "name": "硬盘故障", "severity_dict": "P1"}`,
		`{"anomaly": "storage.vd.degraded", "code": "storage.vd.degraded", "name": "虚拟盘降级", "severity_dict": "P1"}`,
		`{"anomaly": "server.board.backplane.fault", "code": "server.board.backplane.fault", "name": "背板故障", "severity_dict": "P1"}`,
		`{"anomaly": "server.fan.underspeed", "code": "server.fan.underspeed", "name": "风扇转速低", "severity_dict": "P2"}`,
		`{"anomaly": "gpu.xid.154", "code": "gpu.xid.154", "name": "GPU 恢复要求变更（Xid 154）", "node_kind": "event"}`,
		`{"anomaly": "server.sys.reboot.unexpected", "code": "server.sys.reboot.unexpected", "name": "服务器非计划重启"}`,

		// §一 same_event（infer 行）
		`{"source": "server.nic.link_down", "target": "net.port.down", "edge_kind": "same_event"}`,
		// 交换机 PSU 自身故障与上游 PDU 双路失电须分别鉴别，不能当作同一事件。
		// §二 same_family（infer 行）
		`{"source": "server.optical.rx_power.abnormal", "target": "net.port.optical_power.abnormal", "edge_kind": "same_family"}`,
		`{"source": "server.nic.crc_error", "target": "net.port.crc_error", "edge_kind": "same_family"}`,
		`{"source": "server.sys.heartbeat_lost", "target": "net.ping.inband.fail", "edge_kind": "same_family"}`,

		// §三 电力链（秒级）
		`{"source": "power.grid.mains.abnormal", "target": "power.ups.input_lost", "time_constraints": "{\"delay_tier\":\"seconds\"}"}`,
		`{"source": "power.ups.input_lost", "target": "power.battery.discharge", "conditions": [{"fact_key": "ups_all_phases_lost", "op": "eq", "value": "yes"}, {"fact_key": "ups_bypass_active", "op": "eq", "value": "no"}, {"fact_key": "battery_self_test", "op": "eq", "value": "no"}], "time_constraints": "{\"delay_tier\":\"seconds\"}"}`,
		`{"source": "power.grid.mains.abnormal", "target": "power.genset.start", "time_constraints": "{\"delay_tier\":\"seconds\"}"}`,
		`{"source": "power.battery.discharge", "target": "power.ups.output_lost", "conditions": [{"fact_key": "backup_power_available", "op": "eq", "value": "no"}], "time_constraints": "{\"delay_tier\":\"hours\"}"}`,
		`{"source": "power.genset.fuel_low", "target": "power.ups.output_lost", "conditions": [{"fact_key": "mains_abnormal", "op": "eq", "value": "yes"}], "time_constraints": "{\"delay_tier\":\"minutes\"}"}`,
		`{"source": "power.grid.mains.abnormal", "target": "power.ups.output_lost", "conditions": [{"fact_key": "ups_mode", "op": "eq", "value": "bypass"}], "time_constraints": "{\"delay_tier\":\"seconds\"}"}`,
		`{"source": "power.genset.start_fail", "target": "power.ups.output_lost", "conditions": [{"fact_key": "mains_abnormal", "op": "eq", "value": "yes"}], "time_constraints": "{\"delay_tier\":\"seconds\"}"}`,
		`{"source": "power.ups.output_lost", "target": "power.rack.busbar.input_lost", "time_constraints": "{\"delay_tier\":\"seconds\"}"}`,
		`{"source": "power.rack.busbar.input_lost", "target": "power.rack.pdu.output_lost_dual", "time_constraints": "{\"delay_tier\":\"seconds\"}"}`,
		`{"source": "power.rack.pdu.output_lost_dual", "target": "net.port.down", "conditions": [{"fact_key": "same_rack_tor_batch", "op": "eq", "value": "yes"}, {"fact_key": "pdu_feeds_all_target_inputs", "op": "eq", "value": "yes"}, {"fact_key": "no_redundant_power", "op": "eq", "value": "yes"}], "time_constraints": "{\"delay_tier\":\"seconds\"}"}`,
		`{"source": "power.rack.pdu.output_lost_dual", "target": "power.rack.cabinet.over_tech", "conditions": [{"fact_key": "power_restore_window", "op": "eq", "value": "yes"}, {"fact_key": "same_cabinet_power_domain", "op": "eq", "value": "yes"}, {"fact_key": "simultaneous_start_exceeds_cabinet_rating", "op": "eq", "value": "yes"}], "time_constraints": "{\"delay_tier\":\"seconds\"}"}`,
		// §四 制冷链（ind 行在 industryFragments；此处为 infer 行）
		`{"source": "cooling.chilled_water.pump_fault", "target": "cooling.chiller.fault", "conditions": [{"fact_key": "pump_serves_target_chiller", "op": "eq", "value": "yes"}, {"fact_key": "chilled_water_interlock", "op": "eq", "value": "tripped"}], "time_constraints": "{\"delay_tier\":\"seconds\"}"}`,
		`{"source": "cooling.cooling_water.pump_fault", "target": "cooling.chiller.fault", "conditions": [{"fact_key": "pump_serves_target_chiller", "op": "eq", "value": "yes"}, {"fact_key": "cooling_water_interlock", "op": "eq", "value": "tripped"}], "time_constraints": "{\"delay_tier\":\"minutes\"}"}`,
		`{"source": "cooling.it_room.temp_mid", "target": "cooling.it_room.temp_high", "conditions": [{"fact_key": "no_intervention", "op": "eq", "value": "yes"}], "time_constraints": "{\"delay_tier\":\"minutes\"}"}`,
		`{"source": "cooling.it_room.temp_high", "target": "cooling.it_room.temp_critical", "conditions": [{"fact_key": "no_intervention", "op": "eq", "value": "yes"}]}`,
		`{"source": "cooling.it_room.temp_critical", "target": "server.thermal.temp.critical", "conditions": [{"fact_key": "device_in_affected_thermal_zone", "op": "eq", "value": "yes"}, {"fact_key": "device_inlet_heat_sustained", "op": "eq", "value": "yes"}], "time_constraints": "{\"delay_tier\":\"minutes\"}"}`,
		`{"source": "cooling.it_room.temp_critical", "target": "net.device.thermal.alarm", "conditions": [{"fact_key": "device_in_affected_thermal_zone", "op": "eq", "value": "yes"}, {"fact_key": "device_inlet_heat_sustained", "op": "eq", "value": "yes"}], "time_constraints": "{\"delay_tier\":\"minutes\"}"}`,
		// §五 液冷链（分钟级）
		`{"source": "power.cdu.power.abnormal", "target": "power.cdu.pump.fault_secondary", "time_constraints": "{\"delay_tier\":\"seconds\"}"}`,
		`{"source": "power.cdu.supply_temp.abnormal_secondary", "target": "server.thermal.temp.critical", "conditions": [{"fact_key": "air_cooling_backup", "op": "eq", "value": "no"}], "time_constraints": "{\"delay_tier\":\"minutes\"}"}`,
		// §六 网络域（秒级）
		`{"source": "net.device.psu.fault", "target": "net.port.down", "conditions": [{"fact_key": "same_target_device_window", "op": "eq", "value": "yes"}, {"fact_key": "no_redundant_power", "op": "eq", "value": "yes"}], "time_constraints": "{\"delay_tier\":\"seconds\"}"}`,
		`{"source": "net.protocol.bfd.down", "target": "net.protocol.bgp.peer_down", "conditions": [{"fact_key": "bgp_peer_bfd", "op": "eq", "value": "enabled", "label": "目标邻居启用并绑定该 BFD 会话"}, {"fact_key": "bfd_session_down", "op": "eq", "value": "yes", "label": "绑定会话有实际 BFD Down 记录；仅预测可能后果，不证明 BGP 已中断"}], "time_constraints": "{\"delay_tier\":\"seconds\"}"}`,
		`{"source": "net.port.flapping", "target": "net.port.down", "time_constraints": "{\"delay_tier\":\"minutes\"}"}`,
		`{"source": "net.port.down", "target": "net.traffic.sudden_drop", "conditions": [{"fact_key": "same_port_window", "op": "eq", "value": "yes"}, {"fact_key": "port_carried_significant_traffic", "op": "eq", "value": "yes"}], "time_constraints": "{\"delay_tier\":\"seconds\"}"}`,
		`{"source": "net.port.down", "target": "net.traffic.zero", "conditions": [{"fact_key": "single_uplink", "op": "eq", "value": "yes"}], "time_constraints": "{\"delay_tier\":\"seconds\"}"}`,
		`{"source": "net.device.psu.fault", "target": "server.sys.bmc.unreachable", "conditions": [{"fact_key": "device_role", "op": "eq", "value": "MGT"}], "time_constraints": "{\"delay_tier\":\"seconds\"}"}`,
		// §七 服务器域（infer 行）
		`{"source": "server.fan.underspeed", "target": "server.thermal.temp.critical", "conditions": [{"fact_key": "same_target_device_window", "op": "eq", "value": "yes"}, {"fact_key": "remaining_airflow_insufficient", "op": "eq", "value": "yes"}], "time_constraints": "{\"delay_tier\":\"minutes\"}"}`,
		// 告警入口（infer 级）
		`{"anomaly": "net.port.down", "alert": "ALERT-LINK-DOWN"}`,
		`{"anomaly": "net.port.flapping", "alert": "ALERT-PORT-FLAPPING"}`,
		`{"anomaly": "net.port.crc_error", "alert": "ALERT-PORT-CRC-ERROR"}`,
		`{"anomaly": "power.rack.busbar.input_lost", "alert": "ALERT-BUSBAR-INPUT-LOST"}`,
		`{"anomaly": "cooling.chilled_water.pump_fault", "alert": "ALERT-CHWP-FAULT"}`,
		`{"anomaly": "server.optical.rx_power.abnormal", "alert": "ALERT-OPTICAL-RX-LOW"}`,
		`{"anomaly": "net.protocol.bgp.peer_down", "alert": "ALERT-BGP-PEER-DOWN"}`,
	}
	return frags
}

// ---------- runtime 组：真实告警实证（清单 runtime 行 + 实测等级仲裁） ----------

func runtimeFragments() []string {
	return []string{
		// 实测等级覆盖策略声明：P4 → P3（样本优先仲裁，仲裁走新修订留痕）
		`{"anomaly": "power.psu.fault", "code": "power.psu.fault", "name": "动环电源故障", "severity_online": "P3", "clock_hint": "minutes", "alert": "T30alertPsuFault"}`,
		// 电池放电：字典实证修正（策略池记 L4 不合理——放电中=系统靠电池续命）→ L1/P0；样本优先仲裁
		`{"anomaly": "power.battery.discharge", "code": "power.battery.discharge", "name": "电池放电", "severity_online": "P0", "clock_hint": "minutes", "alert": "T30alertUpsBatteryDischarge"}`,
		// §二 same_family（runtime 行）：CDU 漏液样本
		`{"source": "power.cdu.leak", "target": "server.liquid.leakage", "edge_kind": "same_family"}`,
		// 掉电聚合实证：双路失 → 宕机（秒级）
		`{"source": "server.psu.input_lost", "target": "server.sys.crash.unexpected", "conditions": [{"fact_key": "psu_redundancy", "op": "eq", "value": "lost"}], "time_constraints": "{\"delay_tier\":\"seconds\"}"}`,
		// 服务器掉电告警入口（金路径起点：诊断编排消费）
		`{"anomaly": "server.psu.input_lost", "alert": "SERVER-PSU-INPUT-LOST"}`,
		// GPU Xid 154 的恢复动作是建议，不表示节点已经重启。
		`{"anomaly": "gpu.xid.154", "code": "gpu.xid.154", "name": "GPU 恢复要求变更（Xid 154）", "node_kind": "event", "alert": "GPU_XID_154"}`,
		// CPU 字典因果对（秒级）
		`{"source": "server.cpu.tsc", "target": "server.cpu.clock.switch.hpet", "time_constraints": "{\"delay_tier\":\"seconds\"}"}`,
		// 存储状态机实证：PD → VD（秒级）
		`{"source": "storage.disk.fault", "target": "storage.vd.degraded", "conditions": [{"fact_key": "failed_disk_is_active_vd_member", "op": "eq", "value": "yes"}, {"fact_key": "vd_within_fault_tolerance", "op": "eq", "value": "yes"}], "time_constraints": "{\"delay_tier\":\"seconds\"}"}`,
	}
}

// ---------- ind 组：公开行业案例推导（doc_explicit） ----------

// ---------- vendor_doc 组：厂商维护文档明示（doc_explicit，2026-11-21 查证补充） ----------
// 华为 CloudEngine 系列交换机维护宝典：接口发光功率正常但存在 CRC 等丢包——
// 可能原因"光模块收光功率异常"；中兴真实案例：100G 光模块 CRC 误码超限致业务闪断。
// 光衰→link_down 未获文档支持（严重劣化走 LOS 告警），不补该边。

func vendorDocFragments() []string {
	return []string{
		// 交换机侧（文档直接结论）：端口收光功率异常 → 端口 CRC 误码
		`{"source": "net.port.optical_power.abnormal", "target": "net.port.crc_error", "time_constraints": "{\"delay_tier\":\"seconds\"}"}`,
		// 服务器侧对称（同机理推断）：网卡接收光功率劣化 → 该侧 CRC
		`{"source": "server.optical.rx_power.abnormal", "target": "server.nic.crc_error", "time_constraints": "{\"delay_tier\":\"seconds\"}"}`,
		// CRC 错包超阈值触发 Error-Down（华为 CloudEngine 配置指南：
		// trap-threshold crc-statistics 缺省 3 个/10 秒 + port crc-statistics trigger error-down，
		// 该保护缺省未使能——条件边：配置了保护时才成立，防止可能性被放大成必然性）
		`{"source": "net.port.crc_error", "target": "net.port.down", "conditions": [{"fact_key": "same_port_window", "op": "eq", "value": "yes"}, {"fact_key": "crc_error_down_protection", "op": "eq", "value": "enabled"}, {"fact_key": "crc_error_down_threshold_exceeded", "op": "eq", "value": "yes"}], "time_constraints": "{\"delay_tier\":\"minutes\"}"}`,
	}
}

func industryFragments() []string {
	return []string{
		// 蓄冷缓冲消耗：集中制冷失效后温升呈小时级（行业案例：蓄冷 10 小时级）
		`{"source": "cooling.chiller.fault", "target": "cooling.it_room.temp_mid", "time_constraints": "{\"delay_tier\":\"hours\"}"}`,
		// 温升失控次生火灾（行业案例实证：漏液→冷机停→温升→火灾）
		`{"source": "cooling.it_room.temp_critical", "target": "env.room.smoke", "conditions": [{"fact_key": "temp_extreme_sustained", "op": "eq", "value": "yes"}], "time_constraints": "{\"delay_tier\":\"hours\"}"}`,
	}
}
