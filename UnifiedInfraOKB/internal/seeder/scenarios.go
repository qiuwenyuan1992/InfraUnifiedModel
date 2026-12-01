// 场景由 seeder 显式定义与指派；共同成员不表示同一事件或因果传播。
package seeder

import (
	"UnifiedInfraOKB/internal/model"
	"UnifiedInfraOKB/internal/service"
)

// ScenarioRebuildReport 场景重建统计。
type ScenarioRebuildReport struct {
	Scenarios int `json:"scenarios"`
	Assigned  int `json:"assigned"`
}

type scenarioDef struct {
	Code        string
	Name        string
	Domain      string
	Description string
	Members     []string
}

var scenarioDefs = []scenarioDef{
	{
		Code: "scenario.power.rack", Name: "机柜掉电", Domain: "power",
		Description: "同柜多台设备是否失去共同供电？核对供电支路、PDU 输出和各设备失电时间；单台服务器失去电源冗余不足以判定整柜掉电。",
		Members: []string{
			"power.grid.mains.abnormal", "power.ups.input_lost", "power.battery.discharge",
			"power.genset.fuel_low", "power.genset.start_fail", "power.ups.output_lost",
			"power.rack.busbar.input_lost", "power.rack.pdu.output_lost_dual", "power.rack.pdu.output_lost_single",
			"power.rack.cabinet.over_tech",
			"server.psu.input_lost", "server.psu.redundancy_lost", "server.sys.crash.unexpected",
			"net.port.down", "net.device.psu.fault",
		},
	},
	{
		Code: "scenario.cooling.chiller", Name: "制冷失效", Domain: "dci",
		Description: "机房升温是否源于冷站制冷中断？对照服务区域内水泵、冷机状态与室温趋势；单台设备过温不能定位冷站故障。",
		Members: []string{
			"cooling.chilled_water.pump_fault", "cooling.cooling_water.pump_fault", "cooling.chiller.fault",
			"cooling.it_room.temp_mid", "cooling.it_room.temp_high", "cooling.it_room.temp_critical",
			"server.thermal.temp.critical", "net.device.thermal.alarm", "env.room.smoke",
			"gpu.perf.degrade", "server.fan.underspeed",
		},
	},
	{
		Code: "scenario.cooling.cdu", Name: "液冷 CDU 失效", Domain: "dci",
		Description: "液冷异常位于 CDU 还是服务器侧？核对同一回路的二次泵、供液温度与漏液位置；服务器漏液不能单独证明 CDU 失效。",
		Members: []string{
			"power.cdu.power.abnormal", "power.cdu.pump.fault_secondary", "power.cdu.supply_temp.abnormal_secondary",
			"power.cdu.leak", "server.liquid.leakage", "server.thermal.temp.critical",
		},
	},
	{
		Code: "scenario.net.link.port", Name: "网络链路与端口", Domain: "network",
		Description: "故障是否位于这条链路？对照两端端口状态、光功率与 CRC 增量；仅有流量下降不能判定物理链路中断。",
		Members: []string{
			"net.port.down", "net.port.flapping", "net.port.crc_error", "net.port.optical_power.abnormal",
			"server.nic.link_down", "server.nic.crc_error", "server.optical.rx_power.abnormal",
			"net.traffic.sudden_drop", "net.traffic.zero",
		},
	},
	{
		Code: "scenario.net.ib", Name: "IB 网络中断", Domain: "network",
		Description: "IB 异常是否涉及主机连接的链路？按端口核对主机与对端链路状态；单点告警不能推出整个 IB 网络中断。",
		Members:     []string{"server.nic.ib.fabric", "net.ib.link.down"},
	},
	{
		Code: "scenario.net.protocol", Name: "BGP 邻居中断", Domain: "network",
		Description: "该 BGP 邻居为何中断？核对邻居状态和承载端口；仅在确认该邻居启用 BFD 时对照其会话记录，缺少配置或记录即未知。单次 Down 不等于震荡。",
		Members:     []string{"net.protocol.bfd.down", "net.protocol.bgp.peer_down", "net.port.down"},
	},
	{
		Code: "scenario.server.thermal", Name: "服务器过温", Domain: "server",
		Description: "单机过温来自本机风扇还是环境升温？对照该机温度、风扇转速与同期机房温度；GPU 性能下降不能单独证明过温。",
		Members:     []string{"server.fan.underspeed", "server.thermal.temp.critical", "gpu.perf.degrade", "cooling.it_room.temp_critical"},
	},
	{
		Code: "scenario.gpu.xid", Name: "GPU Xid 故障", Domain: "gpu",
		Description: "Xid 154 与本次 GPU 异常是否相关？核对同一卡的驱动日志及主机重启时间；同时出现性能下降不能证明 Xid 导致重启。",
		Members:     []string{"gpu.xid.154", "server.sys.reboot.unexpected", "gpu.perf.degrade"},
	},
	{
		Code: "scenario.storage.vd", Name: "存储链故障", Domain: "server",
		Description: "虚拟盘降级涉及哪块成员盘或背板？核对阵列成员、槽位及控制器事件；仅凭虚拟盘状态不能定位故障部件。",
		Members:     []string{"server.board.backplane.fault", "storage.disk.fault", "storage.vd.degraded"},
	},
	{
		Code: "scenario.server.power", Name: "服务器电源冗余", Domain: "server",
		Description: "这台服务器是失去一路冗余，还是所有供电输入均中断？逐路核对 PSU 输入、对应 PDU 输出和主机电源状态；冗余丢失不等于主机或整柜掉电。",
		Members:     []string{"server.psu.input_lost", "server.psu.redundancy_lost", "server.sys.crash.unexpected", "power.rack.pdu.output_lost_dual", "power.rack.pdu.output_lost_single"},
	},
	{
		Code: "scenario.net.device.psu", Name: "交换机电源故障", Domain: "network",
		Description: "异常来自交换机 PSU 本体还是上游机柜 PDU？两者是竞争假设，分别核对该 PSU 状态与所接 PDU 输出；同期告警不代表同一事件。",
		Members:     []string{"net.device.psu.fault", "net.port.down", "power.rack.pdu.output_lost_dual", "server.sys.bmc.unreachable"},
	},
	{
		Code: "scenario.recovery.storm", Name: "上电风暴（恢复期）", Domain: "power",
		Description: "恢复供电后的再次失电是否与集中上电有关？核对送电顺序、支路电流与保护动作记录；重复掉电本身不能证明存在涌流。",
		// 涌流损伤对象是 IT 设备电源而非动环 PSU 告警（行业资料查证 2026-11-21），
		// power.psu.fault 不属于该链，移出；原始链为 pdu_dual↔over_tech 恢复涌流循环。
		Members: []string{"power.rack.pdu.output_lost_dual", "power.rack.cabinet.over_tech"},
	},
	{
		Code: "scenario.net.device.reachability", Name: "网络设备 Ping 失败", Domain: "network",
		Description: "同一设备同一时间窗内，按失败的带内或带外通道分别反查；缺一路仍可查已观测一侧，两路均失败也不能直接判因。核对实际探测端口、往返路径的目标前缀和 VRF、是否有可用替代，以及主控切换是否影响该通道响应。掉电假设须核实 PDU 覆盖全部实际输入且冗余不可用；带外还须同一受电域，单个 PSU 故障不足为据。排查探针自身或 ICMP 限速时，对照同源多目标、独立源复测、同期其他协议及策略计数。",
		Members:     []string{"net.ping.inband.fail", "net.ping.outband.fail", "net.port.down", "net.protocol.route.fault", "net.device.engine.switchover", "power.rack.pdu.output_lost_dual"},
	},
}

// RebuildScenarios 在种子和字典就绪后指派成员，再摄取独立的 Ping 结构推断来源。
// 成员码不存在会报错不静默跳过（与 service.AssignScenarioNodes 同语义）。
func RebuildScenarios(svc *service.Service) (*ScenarioRebuildReport, error) {
	for _, d := range scenarioDefs {
		if err := svc.UpsertScenario(&model.Scenario{Code: d.Code, Name: d.Name, Domain: d.Domain, Description: d.Description}); err != nil {
			return nil, err
		}
	}
	rep := &ScenarioRebuildReport{}
	for _, d := range scenarioDefs {
		n, err := svc.AssignScenarioNodes(d.Code, d.Members, "seeder")
		if err != nil {
			return nil, err
		}
		rep.Scenarios++
		rep.Assigned += n
	}
	if err := seedPingIndications(svc); err != nil {
		return nil, err
	}
	return rep, nil
}
