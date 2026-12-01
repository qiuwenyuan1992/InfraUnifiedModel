// 场景由 seeder 显式定义与指派；共同成员不表示同一事件或因果传播。
package seeder

import (
	"slices"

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
	Members     []string // 除候选规则端点外保留的上下游；Ping 维持原成员清单。
}

var scenarioDefs = []scenarioDef{
	{
		Code: "scenario.power.rack", Name: "服务器 PSU 输入丢失：机柜供电", Domain: "power",
		Description: "从服务器 PSU 输入丢失反查机柜 PDU。按实际布线比对同柜多设备各路输入：失电是否仅限一路，还是两路输出均已中断？单路失电不能推为整柜掉电。",
		Members: []string{
			"power.grid.mains.abnormal", "power.ups.input_lost", "power.battery.discharge",
			"power.genset.fuel_low", "power.genset.start_fail", "power.ups.output_lost",
			"power.rack.busbar.input_lost", "power.rack.cabinet.over_tech", "server.psu.redundancy_lost",
			"server.sys.crash.unexpected", "net.port.down", "net.device.psu.fault",
		},
	},
	{
		Code: "scenario.cooling.chiller", Name: "冷机故障：冷冻侧与冷却侧", Domain: "dci",
		Description: "核对故障冷机的实际回路、流量和保护记录。冷冻侧查泵故障后的水流联锁；冷却侧失流可触发本侧水流联锁或相关高压保护。判断 GPU 影响须核对供冷区域、目标卡进风和卡温、热限频位，再按作业基线判断性能是否下降。",
		Members: []string{
			"gpu.clock.throttled", "gpu.perf.degrade",
			"cooling.it_room.temp_mid", "cooling.it_room.temp_high", "cooling.it_room.temp_critical",
			"server.thermal.temp.critical", "net.device.thermal.alarm", "env.room.smoke",
			"server.fan.underspeed",
		},
	},
	{
		Code: "scenario.cooling.cdu", Name: "CDU 二次供液温度异常", Domain: "dci",
		Description: "CDU 二次供液温度异常时，对照同回路二次泵和实测流量，或沿同一换热器核对一次供液温度是否先行偏离。服务器漏液不能单独证明 CDU 故障。",
		Members:     []string{"power.cdu.power.abnormal", "power.cdu.leak", "server.liquid.leakage", "server.thermal.temp.critical"},
	},
	{
		Code: "scenario.net.link.port", Name: "网络端口 Down：链路侧排查", Domain: "network",
		Description: "核对 CRC 越限是否触发端口保护关断。光路解释须有目标物理端口本端 RX LOS，并由在先时序或 PHY 原因记录支持；仅对端 LOS、本端功率预警或关断后失光都不足为据。",
		Members:     []string{"net.port.flapping", "server.nic.link_down", "server.nic.crc_error", "server.optical.rx_power.abnormal", "net.traffic.sudden_drop", "net.traffic.zero"},
	},
	{
		Code: "scenario.net.ib", Name: "IB 链路中断", Domain: "network",
		Description: "按双端 GUID 和端口号定位中断链路。端口或交换机故障须在中断前影响该端点，或有设备日志明确说明其导致端点退出服务；恢复期才出现的独立告警不是原因。",
		Members:     []string{"server.nic.ib.fabric"},
	},
	{
		Code: "scenario.net.protocol", Name: "BGP 邻居中断", Domain: "network",
		Description: "先由指定邻居会话的状态或转换记录确认中断，泛称邻居异常不算。端口中断可能是共同上游；绑定且已 Down 的 BFD 会话只提示可能后果，事后归因须由邻居记录确认该次 BFD Down 直接触发。",
	},
	{
		Code: "scenario.server.thermal", Name: "服务器温度临界：成因与可能的 GPU 影响", Domain: "server",
		Description: "先定位临界测点：芯片升温查同散热区风扇与剩余风量，进风升温查同期局部环境。判断下游 GPU 影响时，须核对该卡实际散热路径、器件温升时序与同期热限频原因位；仅机箱过温或功率封顶不足以判定。降频是否影响作业性能仍须独立核验。",
		Members:     []string{"gpu.clock.throttled", "gpu.perf.degrade"},
	},
	{
		Code: "scenario.gpu.xid", Name: "GPU 恢复要求变更（Xid 154）", Domain: "gpu",
		Description: "按同一卡、同一故障时段查驱动关联的其他 Xid，例如不可纠正 ECC（48）或 PCIe 不可达（79），不限于这两类。154 记录所需恢复动作的变化，不证明动作已执行。",
	},
	{
		Code: "scenario.gpu.clock.throttled", Name: "GPU 降频", Domain: "gpu",
		Description: "按同一卡同一时段核对热限频和功率封顶；二者可同时生效。降频是否影响作业，要看可比负载下的吞吐或时延，以及受限时钟是否影响关键路径。服务器过温、空闲低时钟或 Xid 43 不能证明降频。",
	},
	{
		Code: "scenario.storage.vd", Name: "虚拟盘降级", Domain: "server",
		Description: "从虚拟盘降级核对阵列成员：区分单盘自身故障与共享背板故障导致的成员不可达。多盘失联不能证明介质损坏，也不能代替背板故障记录。",
	},
	{
		Code: "scenario.server.power", Name: "服务器 PSU 冗余丢失", Domain: "server",
		Description: "先核实主机失冗余记录，或按实际负载验证剩余 PSU 不满足原冗余级别。核对槽位、接线和剩余容量，区分模块掉件与在位 PSU 的上游支路失电；同柜 PDU 告警不等于该机失冗余。",
		Members:     []string{"server.psu.input_lost", "server.sys.crash.unexpected", "power.rack.pdu.output_lost_dual"},
	},
	{
		Code: "scenario.net.device.psu", Name: "网络端口 Down：设备供电", Domain: "network",
		Description: "从端口 Down 反查所属交换机是否实际失电：上游正常但本机 PSU 故障且冗余不足，还是 PDU 双路失电覆盖全部实际输入？单个 PSU 告警不足以解释端口中断。",
	},
	{
		Code: "scenario.recovery.storm", Name: "PDU 双路失电：恢复期排查", Domain: "power",
		Description: "只解释同一 PDU 的 A/B 输出恢复后的第二次失电。核对集中上电、机柜实测总电流超技术限值、保护跳闸和两路再次失电的先后及接线；也可能是恢复后共同上游母线先断。总电流越限本身不证明涌流。",
	},
	{
		Code: "scenario.net.device.reachability", Name: "网络设备 Ping 失败", Domain: "network",
		Description: "同一设备同一时间窗内，按失败的带内或带外通道分别反查；缺一路仍可查已观测一侧，两路均失败也不能直接判因。核对实际探测端口、往返路径的目标前缀和 VRF、是否有可用替代，以及主控切换是否影响该通道响应。掉电假设须核实 PDU 覆盖全部实际输入且冗余不可用；带外还须同一受电域，单个 PSU 故障不足为据。排查探针自身或 ICMP 限速时，对照同源多目标、独立源复测、同期其他协议及策略计数。",
		Members:     []string{"net.ping.inband.fail", "net.ping.outband.fail", "net.port.down", "net.protocol.route.fault", "net.device.engine.switchover", "power.rack.pdu.output_lost_dual"},
	},
}

func (d scenarioDef) memberCodes() []string {
	groups, ok := indicationsByScenario[d.Code]
	if !ok {
		return d.Members
	}
	codes := slices.Clone(d.Members)
	for _, s := range groups {
		codes = append(codes, s.symptom)
		for _, c := range s.candidates {
			codes = append(codes, c.cause)
		}
	}
	slices.Sort(codes)
	return slices.Compact(codes)
}

// RebuildScenarios 在种子和字典就绪后指派成员，再按场景摄取结构推断来源。
// 成员码不存在会报错不静默跳过（与 service.AssignScenarioNodes 同语义）。
func RebuildScenarios(svc *service.Service) (*ScenarioRebuildReport, error) {
	for _, d := range scenarioDefs {
		if err := svc.UpsertScenario(&model.Scenario{Code: d.Code, Name: d.Name, Domain: d.Domain, Description: d.Description}); err != nil {
			return nil, err
		}
	}
	rep := &ScenarioRebuildReport{}
	for _, d := range scenarioDefs {
		n, err := svc.AssignScenarioNodes(d.Code, d.memberCodes(), "seeder")
		if err != nil {
			return nil, err
		}
		rep.Scenarios++
		rep.Assigned += n
	}
	for _, d := range scenarioDefs {
		if groups, ok := indicationsByScenario[d.Code]; ok {
			if err := ingestScenarioIndications(svc, d, groups); err != nil {
				return nil, err
			}
		}
	}
	if err := seedPingIndications(svc); err != nil {
		return nil, err
	}
	return rep, nil
}
