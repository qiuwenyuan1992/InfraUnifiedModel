package seeder

import (
	"context"
	"encoding/json"
	"fmt"
	"strings"

	"UnifiedInfraOKB/internal/model"
	"UnifiedInfraOKB/internal/service"
)

// 条件描述待核验的前提，不代表 seeder 已观测到该事实；未提供的事实保持未知。
func prerequisite(key, label string) model.ConditionClause {
	return model.ConditionClause{FactKey: key, Op: "eq", Value: "yes", Label: label}
}

type indicationCandidate struct {
	cause      string
	conditions []model.ConditionClause
}

func candidate(cause string, conditions ...model.ConditionClause) indicationCandidate {
	return indicationCandidate{cause, conditions}
}

type scenarioIndications struct {
	symptom    string
	candidates []indicationCandidate
}

var (
	hostRedundancyLost = prerequisite("psu_host_redundancy_lost", "主机报告失冗余，或已按实际负载和剩余容量核实不再满足原冗余级别")
	secondDualOutage   = prerequisite("rack_second_dual_outage", "目标事件为同一 PDU 的 A/B 输出在首次失电并均已恢复后再次失电")
	ibLinkEndpoints    = prerequisite("ib_link_endpoints", "链路记录已核对中断链路双端的 GUID 和物理端口号")
	bgpTargetDown      = model.ConditionClause{FactKey: "bgp_target_session_state", Op: "eq", Value: "down", Label: "目标邻居在该事件时段的会话状态或退出 Established 的转换记录确认中断；泛称邻居异常不算"}
)

var indicationsByScenario = map[string][]scenarioIndications{
	"scenario.power.rack": {{"server.psu.input_lost", []indicationCandidate{
		candidate("power.rack.pdu.output_lost_single",
			prerequisite("rack_single_feed", "失电输入实际接在该柜失电支路"),
			prerequisite("rack_other_feed_live", "同期另一路 PDU 输出有电"),
			prerequisite("rack_single_multi", "同柜多台该路设备在支路失电后丢失对应输入")),
		candidate("power.rack.pdu.output_lost_dual",
			prerequisite("rack_dual_wiring", "实际布线将目标的失电输入映射到两条失电支路"),
			prerequisite("rack_dual_multi", "同柜多设备在两路输出失电后丢失相应输入")),
	}}},
	"scenario.server.power": {{"server.psu.redundancy_lost", []indicationCandidate{
		candidate("server.psu.slot.drop", hostRedundancyLost,
			prerequisite("psu_slot_wiring", "已核对该主机掉件槽位和剩余在位 PSU 的实际供电接线"),
			prerequisite("psu_slot_absent", "该机在用冗余槽位有电源掉件记录"),
			prerequisite("psu_slot_feed_live", "掉件槽位上游同期供电正常"),
			prerequisite("psu_slot_capacity", "掉件后剩余电源维持主机但不满足冗余要求")),
		candidate("power.rack.pdu.output_lost_single", hostRedundancyLost,
			prerequisite("psu_feed_wiring", "该机冗余输入之一实际接在失电支路"),
			prerequisite("psu_feed_input_loss", "支路失电后对应在位电源丢失输入"),
			prerequisite("psu_feed_capacity", "另一路仍供电但不足以维持冗余")),
	}}},
	"scenario.net.device.psu": {{"net.port.down", []indicationCandidate{
		candidate("net.device.psu.fault",
			prerequisite("sw_psu_local_fault", "目标端口所属交换机有独立 PSU 故障记录"),
			prerequisite("sw_psu_feed_live", "异常 PSU 上游输出同期正常"),
			prerequisite("sw_psu_no_backup", "剩余 PSU 不足以维持交换机供电"),
			prerequisite("sw_power_loss_down", "设备失电记录与该端口中断时序一致")),
		candidate("power.rack.pdu.output_lost_dual",
			prerequisite("sw_all_feed_wiring", "两路 PDU 覆盖该交换机全部实际电源输入"),
			prerequisite("sw_all_inputs_lost", "两路输出失电后设备所有输入均失电"),
			prerequisite("sw_power_loss_down", "设备失电记录与该端口中断时序一致")),
	}}},
	"scenario.recovery.storm": {{"power.rack.pdu.output_lost_dual", []indicationCandidate{
		candidate("power.rack.cabinet.over_tech", secondDualOutage,
			prerequisite("rack_restore_order", "送电记录显示该柜负载集中恢复供电"),
			prerequisite("rack_current_over_limit", "集中上电后该柜实测总电流超过该柜技术限值"),
			prerequisite("rack_trip_supplies_ab", "实际接线确认动作保护切断目标 PDU 的 A/B 两路供电"),
			prerequisite("rack_restore_trip", "动作记录显示该次总电流越限触发跳闸，随后目标 A/B 输出均再次失电")),
		candidate("power.rack.busbar.input_lost", secondDualOutage,
			prerequisite("busbar_dual_wiring", "失电母线实际供给该柜两路 PDU"),
			prerequisite("busbar_loss_order", "恢复供电后该母线输入先失电，随后目标 PDU 的 A/B 输出再次失电"),
			prerequisite("busbar_no_transfer", "期间无其他电源接替两路供电")),
	}}},
	"scenario.cooling.chiller": {{"cooling.chiller.fault", []indicationCandidate{
		candidate("cooling.chilled_water.pump_fault",
			prerequisite("chw_pump_loop", "异常泵位于该冷机实际冷冻水回路"),
			prerequisite("chw_low_flow", "泵故障后该冷机冷冻侧实测流量不足"),
			prerequisite("chw_flow_trip", "冷机记录显示冷冻侧水流联锁动作")),
		candidate("cooling.cooling_water.pump_fault",
			prerequisite("cw_pump_loop", "异常泵位于该冷机实际冷却水回路"),
			prerequisite("cw_low_flow", "泵故障后该冷机冷却侧实测流量不足"),
			model.ConditionClause{FactKey: "cooling_water_interlock", Op: "eq", Value: "tripped", Label: "由调用方按该冷机保护记录归一：冷却侧失流引起水流联锁或相关高压保护停机；冷冻侧联锁不算"}),
	}}, {"gpu.clock.limit.thermal", []indicationCandidate{
		candidate("cooling.it_room.temp_critical",
			prerequisite("gpu_in_affected_air_cooling_zone", "实际供冷路径将目标 GPU 的进风与该异常区域关联"),
			prerequisite("gpu_inlet_heat_precedes_thermal_limit", "区域升温后目标设备进风及该卡温度随之升高，先于该卡热限频"),
			prerequisite("gpu_thermal_slowdown_active", "该卡同一时段热限频原因位已激活；仅功率封顶不算")),
	}}},
	"scenario.cooling.cdu": {{"power.cdu.supply_temp.abnormal_secondary", []indicationCandidate{
		candidate("power.cdu.pump.fault_secondary",
			prerequisite("cdu_pump_loop", "异常泵服务该 CDU 的二次供液测点"),
			prerequisite("cdu_flow_temp", "二次泵失效后实测循环流量不足且供液温度偏离")),
		candidate("power.cdu.supply_temp.abnormal_primary",
			prerequisite("cdu_exchanger", "一二次测点对应同一在用换热器"),
			prerequisite("cdu_temp_order", "一次供液温度先偏离随后二次侧同向偏离"),
			prerequisite("cdu_flow_ok", "同期二次循环流量正常")),
	}}},
	"scenario.net.link.port": {{"net.port.down", []indicationCandidate{
		candidate("net.port.crc_error",
			prerequisite("port_crc_rise", "该端口中断前有 CRC 错误增量"),
			prerequisite("port_crc_shutdown", "该端口保护记录明确因 CRC 超限而关断")),
		candidate("net.port.optical_power.abnormal",
			prerequisite("port_optic_path", "光功率测点属于该光端口的接收链路"),
			prerequisite("port_local_rx_los", "目标物理端口本端 RX 实测 LOS；仅对端 LOS 或本端功率预警不算"),
			prerequisite("port_los_causal_order", "本端失光在 Down 前发生，或该端口 PHY 明确记录因 RX LOS 而 Down；不是关断后才失光")),
	}}},
	"scenario.net.ib": {{"net.ib.link.down", []indicationCandidate{
		candidate("net.ib.port.fault", ibLinkEndpoints,
			prerequisite("ib_link_port", "故障端口的 GUID 和端口号匹配中断链路的一个端点"),
			prerequisite("ib_port_error", "该端口有独立于链路 Down 的故障观测"),
			prerequisite("ib_port_fault_order", "该端点故障在链路中断前已发生，或设备记录明确该故障使该端点退出服务")),
		candidate("net.ib.switch.fault", ibLinkEndpoints,
			prerequisite("ib_link_switch", "该 IB 交换机承载中断链路的端点"),
			prerequisite("ib_switch_error", "交换机有独立于链路 Down 的设备故障观测"),
			prerequisite("ib_switch_impact", "该交换机故障实际影响该链路的匹配端点"),
			prerequisite("ib_switch_fault_order", "交换机故障在中断前已影响该端点，或设备日志明确记录因此退出服务")),
	}}},
	"scenario.net.protocol": {{"net.protocol.bgp.peer_down", []indicationCandidate{
		candidate("net.port.down", bgpTargetDown,
			prerequisite("bgp_port_path", "中断端口承载该 BGP 邻居会话"),
			prerequisite("bgp_path_lost", "端口中断后该邻居无可用替代路径"),
			prerequisite("bgp_port_order", "承载端口先于邻居中断")),
		candidate("net.protocol.bfd.down", bgpTargetDown,
			prerequisite("bgp_bfd_binding", "该邻居启用并绑定此 BFD 会话"),
			prerequisite("bfd_session_down", "绑定的 BFD 会话有实际 Down 状态或转换记录"),
			prerequisite("bgp_bfd_trigger", "邻居事件记录明确是该次在先的 BFD Down 触发本次 BGP 中断")),
	}}},
	"scenario.server.thermal": {{"server.thermal.temp.critical", []indicationCandidate{
		candidate("server.fan.underspeed",
			prerequisite("thermal_chip_zone", "超温测点位于降速风扇负责的芯片散热区"),
			prerequisite("thermal_airflow_low", "降速后剩余风扇不足以维持该区风量"),
			prerequisite("thermal_chip_order", "对应芯片温度在风扇降速后升至临界")),
		candidate("cooling.it_room.temp_critical",
			prerequisite("thermal_inlet_zone", "服务器进风测点位于该机房超温区域"),
			prerequisite("thermal_inlet_order", "局部环境升温后该机进风测点达到临界")),
	}}, {"gpu.clock.limit.thermal", []indicationCandidate{
		candidate("server.thermal.temp.critical",
			prerequisite("server_sensor_on_target_gpu_path", "已定位临界测点，确认它是目标 GPU 的器件测点或位于该卡实际散热路径上；仅在同一机箱不算"),
			prerequisite("gpu_temp_tracks_server_sensor", "热限频发生前或同时，目标 GPU 器件温度随关联测点升高，或临界读数本身即来自该 GPU 器件；不能用另一张卡的温度替代"),
			prerequisite("gpu_thermal_slowdown_active", "目标 GPU 支持对应原因位，且同期 SW 或 HW Thermal Slowdown 已激活；温度告警或单独的 SW Power Cap 均不足")),
	}}},
	"scenario.gpu.clock.throttled": {
		{"gpu.clock.throttled", []indicationCandidate{
			candidate("gpu.clock.limit.thermal",
				prerequisite("gpu_clock_limit_same_card_window", "同一卡同一时段有活跃的时钟限制记录"),
				prerequisite("gpu_thermal_slowdown_active", "GPU 的 SW 或 HW Thermal Slowdown 原因位已激活")),
			candidate("gpu.clock.limit.power",
				prerequisite("gpu_clock_limit_same_card_window", "同一卡同一时段有活跃的时钟限制记录"),
				prerequisite("gpu_sw_power_cap_active", "GPU 的 SW Power Cap 原因位已激活，不是功耗读数或 HW Power Brake")),
		}},
		{"gpu.perf.degrade", []indicationCandidate{
			candidate("gpu.clock.throttled",
				prerequisite("gpu_perf_below_comparable_baseline", "同一作业阶段在可比负载下，实测吞吐下降或时延上升"),
				prerequisite("gpu_clock_reduced_on_job_card", "作业实际使用的 GPU 在该阶段有效时钟因限频而下降；其他卡或空闲时的数据不算"),
				prerequisite("gpu_limited_clock_on_critical_path", "性能剖析或对照测量表明，受限时钟影响的是作业关键路径，而非无关的 I/O 等待")),
		}},
	},
	"scenario.gpu.xid": {{"gpu.xid.154", []indicationCandidate{
		candidate("gpu.xid.48",
			prerequisite("xid48_card_window", "Xid 48 与 154 来自同一卡同一事件时段"),
			prerequisite("xid48_driver_link", "驱动明确将该次 154 动作提示关联至该次 48")),
		candidate("gpu.xid.79",
			prerequisite("xid79_card_window", "Xid 79 与 154 来自同一卡同一事件时段"),
			prerequisite("xid79_driver_link", "驱动明确将该次 154 动作提示关联至该次 79")),
	}}},
	"scenario.storage.vd": {{"storage.vd.degraded", []indicationCandidate{
		candidate("storage.disk.fault",
			prerequisite("vd_disk_member", "该盘是降级虚拟盘的实际成员"),
			prerequisite("vd_disk_error", "该盘有独立于失联的盘自身故障记录"),
			prerequisite("vd_disk_excluded", "控制器记录显示该成员失效后阵列降级")),
		candidate("server.board.backplane.fault",
			prerequisite("vd_shared_plane", "失联成员盘的槽位实际共用该背板"),
			prerequisite("vd_plane_error", "该背板同期有独立于成员盘失联的故障记录"),
			prerequisite("vd_plane_order", "控制器记录显示这些成员失联后阵列降级")),
	}}},
}

// 只生成关系片段。成员须先通过 AssignScenarioNodes 的字典解析，再允许摄取。
func ingestScenarioIndications(svc *service.Service, d scenarioDef, groups []scenarioIndications) error {
	var fragments []string
	for _, s := range groups {
		for _, c := range s.candidates {
			b, err := json.Marshal(map[string]any{
				"source": c.cause, "target": s.symptom, "rel": model.EdgeIndicate, "conditions": c.conditions,
			})
			if err != nil {
				return err
			}
			fragments = append(fragments, string(b))
		}
	}
	_, err := svc.Ingest(context.Background(), service.IngestInput{
		Title: d.Name + "：条件性症状解释草稿", OperatorID: "seeder", Content: strings.Join(fragments, "\n\n"),
	})
	if err != nil {
		return fmt.Errorf("%s: %w", d.Code, err)
	}
	return nil
}
