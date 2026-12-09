#!/usr/bin/env python3
"""生成服务器告警规则到候选故障类型的草稿映射。"""

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path


MODULE = Path(__file__).resolve().parents[1]

FAULT_TYPE_DRAFTS = {
    "server.accelerator.npu.health_event": ("NPU 健康事件入口", "泛化 NPU 健康入口，健康方向和具体器件语义依赖外部规则确认。", "以 NPU 芯片/卡号为对象；需核对健康状态字段、外部规则方向、器件错误和任务影响。"),
    "server.accelerator.npu.health.degrade": ("NPU 健康状态降级", "NPU/AI 处理器健康状态异常或降级，可能影响推理或训练任务。", "以 NPU 芯片/卡号为对象；需核对健康状态、器件错误、温度、功耗和任务运行状态。"),
    "server.accelerator.npu.hw.fault": ("NPU 硬件故障", "NPU/AI 处理器出现硬件级故障，可能影响推理或训练任务。", "以 NPU 芯片/卡号为对象；需核对健康状态、器件错误、温度、功耗和任务运行状态。"),
    "server.chassis.critical.abnormal": ("机箱进入严重状态", "机箱整体进入 critical 状态，通常是其他部件或供电异常的结果事件。", "以整机为对象；需关联电源、温度、风扇、主板和存储部件告警，不能把机箱状态当作根因。"),
    "server.cpu.fault": ("CPU 故障", "CPU 部件、处理器状态或厂商 CPU 告警异常，可能导致宕机或计算任务失败。", "以 CPU 插槽/核心为对象；需核对 CPU 状态、MCE、温度、微码/固件和厂商 trap 语义。"),
    "server.hardware.machine_check_event": ("机器检查事件", "系统记录 Machine Check Exception，可能指向 CPU、内存控制器、缓存或总线。", "以 MCE 事件为入口；需解析 MCE bank、错误类型、地址、原始 fault_part 和关联部件告警。归属未定，候选 CPU、memory、mainboard、bus。"),
    "server.external_event.unclassified": ("外部事件未归类", "依赖厂商 OID、MIB 或外部 syslog/trap 规则库才能确定故障本体的服务器事件。", "以外部规则引用为对象；必须核对 OID、厂商 MIB、trap 变量和外部表达式，不根据厂商缩写猜测。"),
    "server.fan.fault": ("风扇故障", "风扇故障、转速低于临界值或冗余丢失，散热能力下降。", "以风扇模块为对象；需核对风扇在位、转速、冗余状态、进风/出风温度和机柜风道。"),
    "server.gpu.hw.fault": ("GPU 硬件故障", "GPU/NPU/MLU 出现模块故障、健康异常、驱动异常、供电电压异常或复位失败。", "以加速器卡号/芯片为对象；需核对健康状态、驱动日志、温度、功耗、电压、复位记录和卡数变化。"),
    "server.gpu.interconnect.link.fail": ("加速器互连链路故障", "NVLink、HCCS 等加速器互连链路中断或诊断异常。", "以互连链路为对象；需核对 lane 状态、互连拓扑、光/电缆、相邻卡号和互联健康计数。"),
    "server.gpu.memory.ce.high": ("加速器显存可纠正错误过多", "GPU/NPU 显存、HBM、SRAM 或片上缓存出现可纠正 ECC/奇偶错误计数升高。", "以显存/缓存区域为对象；需核对 CE 计数、地址分布、增长速率、隔离/重映射记录和任务重启后的变化。"),
    "server.gpu.memory.hw_error": ("加速器显存硬件错误", "GPU/NPU 显存或缓存出现多比特错误、ECC 累积、重映射失败等硬件级错误。", "以显存/缓存区域为对象；需核对 ECC 类型、重映射行、错误累计、硬件隔离状态和复位结果。"),
    "server.gpu.memory.ue": ("加速器显存不可纠正错误", "GPU/NPU 显存或 SRAM 出现不可纠正奇偶/SECDED 错误，可能导致任务失败。", "以显存/缓存区域为对象；需核对 UE 位置、发生次数、是否可复现、任务影响和复位结果。"),
    "server.gpu.nvlink.optical.power.abnormal": ("加速器互连光功率异常", "NVLink 光互连通道接收或发送光功率、光功率抖动超过阈值。", "以互连通道为对象；需核对收发功率、抖动、通道 lane、光模块 DOM 和对端状态。"),
    "server.gpu.thermal.throttling": ("GPU 热降频", "GPU 温度过高或触发热降频，算力下降，严重时可能导致断电保护。", "以 GPU 卡号/温度测点为对象；需核对温度、降频原因、风扇/水冷状态、功耗和机柜散热。"),
    "server.gpu.xid.fault": ("GPU XID/SXID 故障", "GPU 驱动或硬件返回 XID/SXID 错误，错误码对应不同根因。", "以 GPU 实例为对象；需映射 XID/SXID 编码，核对驱动版本、复位记录、显存/互联/掉卡等关联证据。"),
    "server.hardware_addr.fault": ("硬件地址故障", "硬件地址或地址相关硬件状态异常，厂商语义依赖外部 MIB。", "以硬件地址/地址寄存器为对象；需解析厂商 OID 和变量，核对故障地址、部件归属和断言/恢复状态。"),
    "server.liquid.leakage": ("服务器漏液", "液冷系统漏液或漏液自检异常，存在短路和硬件损伤风险。", "以漏液测点/管路为对象；需核对测点位置、漏液量、自检结果、温控策略和现场处置记录。"),
    "server.mainboard.bus.fault": ("主板总线故障", "系统总线出现不可纠正中断或致命总线错误，可能影响 CPU、内存、PCIe 互通。", "以总线/总线域为对象；需核对总线错误类型、访问路径、涉及插槽/部件、MCE 记录和重启结果。"),
    "server.mainboard.fault": ("主板故障", "主板、基板或管理控制器报告主板级硬件故障。", "以主板/管理控制器为对象；需核对 BMC 告警、部件在位、电压温度、主板日志和关联部件告警。"),
    "server.mainboard.pcie.fault": ("PCIe 故障", "PCIe 设备、链路或插槽异常，可能导致外设掉卡、降速或不可用。", "以 PCIe 槽位/链路为对象；需核对链路宽度、代际、AER 错误、设备枚举、复位和挂载设备类型。"),
    "server.mainboard_cmos.fault": ("CMOS 故障", "主板 CMOS 状态异常，可能影响 BIOS 配置、时钟和启动参数。", "以 CMOS/BIOS 为对象；需核对 CMOS 电池、BIOS 时间、配置丢失记录和启动日志。"),
    "server.memory.capacity.high": ("内存容量超限", "系统内存资源超过阈值，可能导致进程异常、OOM 或服务退化。", "以内存资源水位为对象；需核对进程 RSS、NUMA 分布、页缓存、OOM 记录和业务增长。容量超限不默认等同内存硬件故障。"),
    "server.memory.ce.high": ("内存可纠正错误过多", "内存出现 CE ECC 错误或厂商 correctable ECC 告警，错误累积可能预示 DIMM 劣化。", "以 DIMM/Rank/地址为对象；需核对 CE 计数、地址分布、增长速率、scrubbing 记录和内存位置。"),
    "server.memory.hw.fault": ("内存硬件故障", "内存条故障、配置错误、接触不良、过温、隔离或厂商内存设备告警。", "以 DIMM/插槽为对象；需核对内存位置、厂商 trap 语义、在位状态、配置记录和隔离结果。"),
    "server.memory.ue": ("内存不可纠正错误", "内存出现不可纠正 ECC 错误，通常导致任务失败或系统崩溃。", "以 DIMM/Rank/地址为对象；需核对 UE 地址、MCE 记录、发生次数、可复现性和换件/隔离记录。"),
    "server.nic.hw_or_link.fault": ("服务器网卡或链路故障", "网卡、端口、线缆或链路状态异常，影响服务器网络连通性。", "以网卡端口为对象；需核对网卡在位、链路状态、驱动日志、对端端口、交换机端口和拓扑归属。"),
    "server.nic.link.crc_error": ("服务器网卡链路 CRC 错误", "服务器侧链路出现 CRC 错误，通常指向线缆、光模块、对端端口或信号质量劣化。", "以网卡端口为对象；需核对 CRC 计数、丢包、光模块 DOM、线缆类型、对端端口和链路速率。"),
    "server.nic.link.down": ("服务器网卡链路中断", "服务器网卡链路进入 Down 状态，端口承载业务不可达。", "以网卡端口为对象；需核对端口状态、对端交换机端口、管理性关断、线缆/光模块和链路事件时间。"),
    "server.nic.link.signal_quality.abnormal": ("服务器网卡链路质量异常", "网卡链路 CRC 错误率、SNR 等信号质量指标异常。", "以网卡端口为对象；需核对 CRC/SNR、链路速率、误码趋势、光/电缆状态和对端端口。"),
    "server.nic.link.topology.abnormal": ("服务器网卡链路拓扑异常", "网卡上联或链路拓扑认定异常，可能影响预期网络路径。", "以服务器网卡/上联端口为对象；需核对拓扑认定结果、上联口状态、bonding/聚合配置和交换机侧端口。"),
    "server.nic.optical_module.fail": ("服务器光模块故障", "服务器侧光模块故障或整体功能失效。", "以光模块端口为对象；需核对 DOM 指标、光功率、温度、厂商信息、对端模块和链路状态。"),
    "server.os.critical_stop": ("操作系统严重停止", "操作系统进入 critical stop 或崩溃停止，通常是软件、驱动或硬件异常的结果事件。", "以 OS 实例为对象；需核对崩溃转储、内核日志、驱动/硬件告警、重启时间和前后事件。"),
    "server.power.current_probe.abnormal": ("服务器电流探测异常", "电流探测器故障或电流读数异常，影响供电状态判断。", "以电流探测器/供电路径为对象；需核对电流读数、PSU 状态、探头故障、冗余和整机功耗。"),
    "server.power.voltage.abnormal": ("服务器电压异常", "服务器电压超过或低于临界阈值，可能导致部件异常或宕机。", "以电压测点/供电路径为对象；需核对电压值、PSU 状态、电源冗余、负载和主板供电路径。"),
    "server.psu.fault": ("服务器电源故障", "电源模块、输入电源或 PSU 状态异常，冗余不足时可能宕机。", "以 PSU 模块为对象；需核对 PSU 在位、输入/输出状态、电源线、冗余配置和机柜供电。"),
    "server.psu.warning": ("服务器电源预警", "电源模块出现 warning 状态，当前可能仍可用，但存在劣化或输入异常风险。", "以 PSU 模块为对象；需核对 warning 语义、输入输出状态、冗余状态和是否伴随输入丢失或故障。"),
    "server.psu.predictive_failure": ("服务器电源预测性故障", "厂商模型预测 PSU 可能故障，属于提前处置信号。", "以 PSU 模块为对象；需核对预测指标、厂商 MIB 语义、温度/电压/电流趋势和冗余状态。预测性故障不默认等同已故障。"),
    "server.psu.state_event": ("服务器电源状态事件", "电源恢复、输入恢复、告警解除或厂商电源状态变化事件，不表示持续故障态。", "以 PSU 模块为对象；需核对事件方向、恢复/解除语义、当前输入输出状态和关联故障是否仍存在。事件不参与因果传播。"),
    "server.storage.disk.state_event": ("物理盘状态恢复事件", "硬盘故障解除、状态恢复正常或相关告警清除，不表示持续故障态。", "以物理盘为对象；需核对恢复事件方向、当前 SMART/RAID 状态和原故障是否仍存在。事件不参与因果传播。"),
    "server.cpu.state_event": ("CPU 状态恢复事件", "CPU 热跳变解除或处理器状态恢复正常，不表示持续故障态。", "以 CPU 为对象；需核对恢复事件方向、当前温度和状态。事件不参与因果传播。"),
    "server.memory.state_event": ("内存状态恢复事件", "内存可纠正错误告警清除或状态恢复正常，不表示持续故障态。", "以内存 DIMM 为对象；需核对恢复事件方向、当前 ECC 计数和原告警是否仍存在。事件不参与因果传播。"),
    "server.nic.state_event": ("网卡状态恢复事件", "线缆或网卡相关告警解除、状态恢复正常，不表示持续故障态。", "以网卡端口/线缆为对象；需核对恢复事件方向、当前链路状态和原告警是否仍存在。事件不参与因果传播。"),
    "server.hardware_addr.state_event": ("硬件地址状态恢复事件", "硬件地址故障解除或状态恢复正常，不表示持续故障态。", "以硬件地址/地址寄存器为对象；需核对恢复事件方向和当前状态。事件不参与因果传播。"),
    "server.mainboard.pcie.state_event": ("PCIe 状态恢复事件", "PCIe 错误解除或状态恢复正常，不表示持续故障态。", "以 PCIe 槽位/链路为对象；需核对恢复事件方向、当前 AER 和链路状态。事件不参与因果传播。"),
    "server.thermal.state_event": ("温度状态恢复事件", "温度超限解除或状态恢复正常，不表示持续故障态。", "以温度测点为对象；需核对恢复事件方向、当前温度和散热状态。事件不参与因果传播。"),
    "server.psu.powergood.abnormal": ("PowerGood 信号异常", "服务器 PowerGood 信号无效或开机供电自检失败，可能导致无法上电或异常重启。", "以供电链路为对象；需核对 PowerGood 信号、PSU 输出、主板供电、开机日志和电源冗余。"),
    "server.redundancy.lost": ("服务器冗余丢失", "电源、风扇等冗余能力丢失，当前仍可运行但失去故障容忍能力。", "以冗余组为对象；需核对冗余成员状态、剩余可用成员、当前风险等级和恢复动作。"),
    "server.storage.disk.capacity.low": ("磁盘可用空间不足", "磁盘或文件系统可用空间低于阈值，可能导致写入失败或服务异常。", "以文件系统/磁盘为对象；需核对空间水位、增长来源、inode、清理策略和业务写入需求。"),
    "server.storage.disk.health.anomaly": ("磁盘健康状态异常", "磁盘健康指标或严重告警计数超过阈值。", "以物理盘为对象；需核对 SMART/NVMe health、介质错误、重映射、温度和厂商健康日志。"),
    "server.storage.disk.hw.fault": ("物理盘硬件故障", "HDD/SSD/NVMe 盘故障、离线、控制器不可用或厂商磁盘故障告警。", "以物理盘/槽位为对象；需核对盘在位、SMART/NVMe health、介质错误、RAID 状态和厂商 trap 语义。"),
    "server.storage.disk.io_error": ("磁盘 I/O 错误", "块设备或系统日志出现 I/O 错误、介质错误或关键块错误，可能影响数据读写。", "以块设备/文件系统为对象；需核对错误计数、设备节点、RAID 状态、dmesg 记录和业务读写影响。"),
    "server.storage.disk.lifetime.high": ("磁盘寿命高风险", "磁盘通电时间、磨损度或寿命指标接近或超过阈值。", "以物理盘为对象；需核对通电时间、磨损度、写入量、健康指标、厂商寿命模型和更换计划。"),
    "server.storage.disk.media_or_write.anomaly": ("磁盘介质或写入异常", "磁盘介质错误、写穿或写入路径异常，可能是盘体或缓存链路劣化。", "以物理盘为对象；需核对介质错误、写入失败、缓存策略、RAID 状态和 SMART 指标。"),
    "server.storage.disk.predictive_failure": ("磁盘预测性故障", "SMART、阵列卡或厂商模型预测磁盘即将故障。", "以物理盘为对象；需核对预测模型来源、SMART/RAID 预测指标、错误增长趋势和换件窗口。预测性故障不默认等同已故障。"),
    "server.storage.disk.smart.anomaly": ("磁盘 SMART 异常", "磁盘 SMART 自检或关键指标异常。", "以物理盘为对象；需核对 SMART ID、自检结果、重映射扇区、待映射扇区和错误增长趋势。"),
    "server.storage.enclosure.fault": ("存储扩展柜故障", "磁盘扩展柜、背板或柜级部件故障，可能影响柜内多块磁盘。", "以扩展柜/背板为对象；需核对柜状态、关联槽位、供电、管理链路和柜内磁盘告警。"),
    "server.storage.raid.bbu.abnormal": ("RAID BBU 异常", "RAID 卡缓存电池/BBU 故障或状态异常，可能影响写缓存策略和数据安全。", "以 RAID 卡/BBU 为对象；需核对 BBU 电量、充放电状态、缓存策略、温度和更换记录。"),
    "server.storage.raid.controller.fault": ("RAID 控制器故障", "RAID 卡、阵列控制器或其缓存/固件状态异常。", "以 RAID 控制器为对象；需核对控制器状态、固件、缓存、电池、物理盘/虚拟盘状态和系统日志。"),
    "server.storage.raid.pd_state.abnormal": ("RAID 物理盘或虚拟盘状态异常", "RAID 物理盘状态、虚拟盘状态、固件状态或厂商物理盘状态变化异常。", "以阵列/物理盘/虚拟盘为对象；需核对 PD/VD 状态、阵列降级情况、重建进度、固件状态和厂商语义。"),
    "server.system.hw_or_power.fault": ("系统硬件或供电故障", "系统级硬件或电源路径故障，语义较泛，需向具体部件追溯。", "以整机供电/硬件状态为对象；需核对 BMC 事件、PSU、主板、温度和关联部件告警。该类型不宜作为根因终态。"),
    "server.system.power_loss": ("服务器整机掉电", "系统级掉电或电源失败，可能是 PSU、市电/PDU、电源线、主板供电、过温保护或管理性下电导致。", "以整机为对象；需核对 BMC 掉电记录、市电/PDU、PSU 状态、电源线、温度、PowerGood、开关机日志和管理操作，先确认掉电事实再归因。"),
    "server.thermal.high": ("服务器温度过高", "服务器整机或部件温度超过阈值，可能触发降频、关机或硬件损伤。", "以温度测点为对象；需核对测点位置、温度趋势、风扇/液冷、进风温度、负载和机房环境。"),
    "server.thermal.cooling.fan.fault": ("服务器风扇故障", "风扇故障、转速低于临界值或冗余丢失，散热能力下降。", "以风扇模块为对象；需核对风扇在位、转速、冗余状态、进风/出风温度和机柜风道。"),
    "server.storage.disk.slot_loss": ("物理盘掉件", "物理盘从槽位消失或不再被系统识别，可能是盘体、槽位、背板或连接问题。", "以盘槽位为对象；需核对在位状态、NVMe 枚举、背板/线缆、同槽换盘测试和 RAID 状态。"),
    "server.memory.slot_loss": ("内存掉件", "内存 DIMM 从槽位消失或不再被系统识别，可能是内存、插槽或主板问题。", "以内存槽位为对象；需核对在位状态、SMBIOS/内存枚举、插槽信号、同槽换件测试和 BMC 记录。"),
    "server.gpu.slot_loss": ("加速器掉卡", "GPU/NPU 从 PCIe 槽位消失或不再被系统识别，可能是卡、插槽、PCIe 链路或供电问题。", "以加速器槽位为对象；需核对在位状态、PCIe 枚举、AER 记录、插槽信号、供电和重启前后变化。"),
    "server.hardware.slot_loss": ("部件掉件待判定", "部件从槽位或系统枚举中消失，但部件类型未明。", "以槽位/系统枚举为对象；需核对部件类型、槽位、PCIe/背板枚举、BMC 记录和外部规则语义。"),
    "server.mainboard.clock.abnormal": ("主板时钟或时钟源事件", "主板时钟源切换或时钟异常，原因可能来自时钟芯片、电池、BIOS 或固件。", "以时钟源/主板时钟为对象；需核对时钟源、BIOS 时间、CMOS 电池、固件日志和业务影响。"),
    "server.nic.optical_module.voltage.abnormal": ("光模块电压异常", "光模块 DOM 电压异常，可能影响光模块或链路质量。", "以光模块端口为对象；需核对 DOM 电压、光功率、温度、模块厂商信息和链路状态。"),
    "server.nic.slot_loss": ("网卡掉件", "网卡从 PCIe 槽位消失或不再被系统识别，可能是网卡、插槽或 PCIe 链路问题。", "以网卡槽位为对象；需核对在位状态、PCIe 枚举、驱动日志、AER 记录和对端链路状态。"),
    "server.psu.slot_loss": ("电源掉件", "电源模块从槽位消失或不再被系统识别，可能影响供电冗余。", "以 PSU 槽位为对象；需核对在位状态、电源线、冗余状态、BMC 记录和机柜供电。"),
}

FAULT_STATES = {
    "server.storage.disk.predictive_failure": "predictive",
    "server.gpu.thermal.throttling": "protective",
    "server.memory.capacity.high": "risk",
    "server.storage.disk.capacity.low": "risk",
    "server.memory.ce.high": "degrade",
    "server.gpu.memory.ce.high": "degrade",
    "server.storage.disk.lifetime.high": "degrade",
    "server.storage.disk.smart.anomaly": "degrade",
    "server.storage.disk.health.anomaly": "degrade",
    "server.storage.disk.media_or_write.anomaly": "degrade",
    "server.nic.link.crc_error": "degrade",
    "server.nic.link.signal_quality.abnormal": "degrade",
    "server.gpu.nvlink.optical.power.abnormal": "degrade",
    "server.psu.warning": "risk",
    "server.psu.predictive_failure": "predictive",
    "server.psu.state_event": "recovery",
    "server.storage.disk.state_event": "recovery",
    "server.cpu.state_event": "recovery",
    "server.memory.state_event": "recovery",
    "server.nic.state_event": "recovery",
    "server.hardware_addr.state_event": "recovery",
    "server.mainboard.pcie.state_event": "recovery",
    "server.thermal.state_event": "recovery",
    "server.external_event.unclassified": None,
    "server.hardware.machine_check_event": None,
    "server.gpu.xid.fault": None,
    "server.accelerator.npu.health_event": None,
    "server.hardware.slot_loss": None,
    "server.mainboard.clock.abnormal": None,
    "server.nic.optical_module.voltage.abnormal": "degrade",
    "server.accelerator.npu.hw.fault": "fault",
    "server.raid.pd_state.unknown": None,
    "server.thermal.state_event.recovery": "recovery",
}

# 规则级跨域标注：故障本体属于其他域，但因来源通道和服务器覆盖守卫暂留本域审核。
CROSS_DOMAIN_OVERRIDES = {
    "cloudbee:2035": (
        "network",
        "net.port.down",
        "交换机端口Down误归服务器 external_event，待跨域迁移",
    ),
}


def classify(row):
    name = row["rule_name"]
    category = row["source_category"]
    subtype = ""
    ambiguity = ""
    state_override = ""

    source_fault_part = row["observed_features"].get("fault_part") or ""
    if source_fault_part == "CMOS电池":
        return "server.mainboard_cmos.fault", subtype, ambiguity, "production", "fault"

    if any(word in name for word in ("测试不推送", "新标准测试", "大数据测试观察", "【测试】", "【自监控勿删】", "[event]")):
        return "server.external_event.unclassified", subtype, ambiguity, "test", "fault"
    if any(word in name.lower() for word in ("debug", "ce_delta_test", "traptest", "inspurtraptest")):
        return "server.external_event.unclassified", subtype, ambiguity, "test", "fault"

    if category == "server_agent_disk":
        if "SMART" in name:
            fault_type = "server.storage.disk.smart.anomaly"
        elif "可用空间" in name:
            fault_type = "server.storage.disk.capacity.low"
        elif "power_on_hours" in name:
            fault_type = "server.storage.disk.lifetime.high"
        elif "严重告警" in name:
            fault_type = "server.storage.disk.health.anomaly"
        else:
            fault_type = "server.storage.disk.media_or_write.anomaly"
    elif category == "server_agent_gpu":
        if "NVLink" in name:
            fault_type = "server.gpu.interconnect.link.fail"
        elif "温度" in name or "热降频" in name:
            fault_type = "server.gpu.thermal.throttling"
        elif "不可纠正" in name:
            fault_type = "server.gpu.memory.ue"
        elif "可纠正错误" in name:
            fault_type = "server.gpu.memory.ce.high"
        elif "gpu_ue" in name:
            fault_type = "server.gpu.memory.ue"
        else:
            fault_type = "server.gpu.hw.fault"
    elif category == "server_gpu_exporter":
        if "XID" in name.upper() or "SXID" in name.upper():
            fault_type = "server.gpu.xid.fault"
            state_override = None
            ambiguity = "xid_code_mapping_pending"
        elif "掉卡" in name:
            fault_type = "server.gpu.slot_loss"
            state_override = None
            ambiguity = "slot_loss_reason_pending"
        elif "超温降频" in name:
            fault_type = "server.gpu.thermal.throttling"
        elif "PCIe链路" in name:
            fault_type = "server.mainboard.pcie.fault"
            state_override = "degrade"
        elif "HCCS" in name or "RoH" in name or "链路异常" in name or "链路断开" in name or "链路失效" in name:
            fault_type = "server.gpu.interconnect.link.fail"
        elif "重映射" in name or "ECC" in name or "多比特" in name:
            fault_type = "server.gpu.memory.hw_error"
        elif "功率" in name or "接收功率" in name or "发送功率" in name:
            fault_type = "server.gpu.nvlink.optical.power.abnormal"
        else:
            fault_type = "server.gpu.hw.fault"
    elif category == "server_agent_mec":
        fault_type = "server.memory.ue" if "UE" in name else "server.memory.ce.high"
    elif category == "server_agent_raid":
        if "Battery" in name:
            fault_type = "server.storage.raid.bbu.abnormal"
        elif "Predictive" in name:
            fault_type = "server.storage.disk.predictive_failure"
        elif "PD_state=Unknown" in name:
            fault_type = "server.storage.raid.pd_state.abnormal"
            state_override = None
            ambiguity = "state_unknown"
        else:
            fault_type = "server.storage.raid.pd_state.abnormal"
    elif category == "server_agent_network":
        fault_type = "server.nic.link.crc_error"
    elif category == "server_agent_syslog":
        fault_type, subtype, ambiguity, state_override = classify_agent_syslog(name)
    elif category == "server_bmc_syslog":
        fault_type, subtype, ambiguity, state_override = classify_bmc_syslog(name)
    elif category == "server_ccae_syslog":
        if "NPU" in name:
            fault_type = "server.accelerator.npu.health.degrade"
            state_override = "degrade"
        elif "光模块" in name:
            fault_type = "server.nic.optical_module.fail"
        elif "链路断开" in name:
            fault_type = "server.nic.link.down"
        elif "CRC" in name:
            fault_type = "server.nic.link.crc_error"
        else:
            fault_type = "server.nic.link.signal_quality.abnormal"
    elif category == "server_ipmi_syslog":
        fault_type, subtype, ambiguity, state_override = classify_ipmi_syslog(name)
    elif category == "server_loss_syslog":
        fault_type, subtype, ambiguity, state_override = classify_loss_syslog(name)
    elif category == "server_optical_modules":
        fault_type = "server.nic.optical_module.fail"
    elif category == "server_forecast_alarm":
        fault_type = "server.storage.disk.predictive_failure"
        ambiguity = "external_model_forecast"
    elif category == "server_snmp_syslog":
        fault_type, subtype, ambiguity, state_override = classify_snmp_syslog(name)
    else:
        fault_type = "server.external_event.unclassified"
        ambiguity = "unclassified"

    scope = "test" if any(word in name for word in ("【测试】", "【自监控勿删】", "debug", "ce_delta_test", "[event]")) else "production"
    if state_override == "":
        state_override = FAULT_STATES.get(fault_type, "fault")
    return fault_type, subtype, ambiguity, scope, state_override


def classify_agent_syslog(name):
    if "端口Down" in name:
        return "server.external_event.unclassified", "network_port_down", "external_rule_only", "fault"
    if "磁盘寿命" in name:
        return "server.storage.disk.lifetime.high", "manual_lifetime", "external_rule_only", "degrade"
    if "media_err" in name.lower() or "medium-error" in name.lower():
        return "server.storage.disk.io_error", "", "external_rule_only", ""
    if "NVMe" in name:
        return "server.storage.disk.hw.fault", "", "external_rule_only", ""
    if "网卡" in name:
        return "server.nic.hw_or_link.fault", "", "external_rule_only", ""
    if "GPU" in name:
        if "XID" in name.upper():
            return "server.gpu.xid.fault", "", "xid_code_mapping_pending", None
        return "server.gpu.hw.fault", "", "external_rule_only", ""
    if "XID" in name.upper():
        return "server.gpu.xid.fault", "", "xid_code_mapping_pending", None
    if "主板" in name and "时钟切换" not in name:
        return "server.mainboard.fault", "", "external_rule_only", ""
    if "光模块" in name:
        return "server.nic.optical_module.fail", "", "external_rule_only", ""
    if "单上联接口认定" in name:
        return "server.nic.link.topology.abnormal", "", "external_rule_only", ""
    if "时钟切换" in name:
        return "server.mainboard.clock.abnormal", "", "clock_reason_pending", None
    if "资源超限" in name and "MEM" in name:
        return "server.memory.capacity.high", "", "external_rule_only", ""
    if "网线" in name and "Link_Down" in name:
        return "server.nic.link.down", "", "", ""
    if "硬盘" in name or "HDD" in name or "NVME" in name or "SSD" in name:
        return "server.storage.disk.hw.fault", "", "external_rule_only", ""
    if "GPU" in name:
        return "server.gpu.hw.fault", "", "external_rule_only", ""
    if "内存" in name:
        if "CE" in name:
            return "server.memory.ce.high", "", "external_rule_only", ""
        return "server.memory.hw.fault", "", "external_rule_only", ""
    if "阵列卡" in name:
        return "server.storage.raid.controller.fault", "", "external_rule_only", ""
    if "主板" in name and "pcie" in name.lower():
        return "server.mainboard.pcie.fault", "", "external_rule_only", ""
    if "电源" in name:
        return "server.psu.fault", "", "external_rule_only", ""
    if "风扇" in name:
        return "server.fan.fault", "", "external_rule_only", ""
    if "CPU" in name:
        return "server.cpu.fault", "", "external_rule_only", ""
    if "blk_update_request" in name or "superblock" in name or "I/O error" in name:
        return "server.storage.disk.io_error", "", "external_rule_only", ""
    if "掉卡" in name or "Card not present" in name:
        if "GPU" in name or "NPU" in name:
            return "server.gpu.slot_loss", "slot_or_part_loss", "external_rule_only", ""
        if "网卡" in name:
            return "server.nic.slot_loss", "slot_or_part_loss", "external_rule_only", ""
        if "内存" in name:
            return "server.memory.slot_loss", "slot_or_part_loss", "external_rule_only", ""
        if "电源" in name:
            return "server.psu.slot_loss", "slot_or_part_loss", "external_rule_only", ""
        return "server.hardware.slot_loss", "slot_or_part_loss", "external_rule_only", None
    if "Machine check" in name:
        return "server.hardware.machine_check_event", "", "external_rule_only", ""
    return "server.external_event.unclassified", "", "external_rule_only", ""


def classify_bmc_syslog(name):
    if "NPU" in name:
        return "server.accelerator.npu.health_event", "generic_npu_health_entry", "external_rule_only", None
    if "PowerGood" in name:
        return "server.psu.powergood.abnormal", "", "external_rule_only", ""
    if "Tlimit" in name:
        return "server.gpu.thermal.throttling", "", "external_rule_only", ""
    if "PCIe" in name or "PCI" in name.upper():
        return "server.mainboard.pcie.fault", "", "external_rule_only", ""
    if "PSU" in name.upper():
        return "server.psu.fault", "", "external_rule_only", ""
    if "风扇" in name:
        return "server.fan.fault", "", "external_rule_only", ""
    if "电源" in name:
        return "server.psu.fault", "", "external_rule_only", ""
    if "硬盘" in name:
        return "server.storage.disk.hw.fault", "", "external_rule_only", ""
    if "内存" in name:
        return "server.memory.hw.fault", "", "external_rule_only", ""
    if "CPU" in name:
        return "server.cpu.fault", "", "external_rule_only", ""
    if "GPU" in name and "HCCS" in name:
        return "server.gpu.interconnect.link.fail", "", "external_rule_only", ""
    if "网卡" in name or "网线" in name:
        return "server.nic.hw_or_link.fault", "", "external_rule_only", ""
    if "阵列" in name or "RAID" in name.upper():
        return "server.storage.raid.controller.fault", "", "external_rule_only", ""
    if "BBU" in name.upper() or "电池" in name:
        return "server.storage.raid.bbu.abnormal", "", "external_rule_only", ""
    if "disk" in name.lower() or "磁盘" in name or "SSD" in name or "NVMe" in name.upper():
        return "server.storage.disk.hw.fault", "", "external_rule_only", ""
    if "PCIe" in name or "PCI" in name:
        return "server.mainboard.pcie.fault", "", "external_rule_only", ""
    if "主板" in name:
        return "server.mainboard.fault", "", "external_rule_only", ""
    if "温度" in name:
        return "server.thermal.high", "", "external_rule_only", ""
    if "BUS" in name.upper():
        return "server.mainboard.bus.fault", "", "external_rule_only", ""
    if "mem" in name.lower():
        return "server.memory.hw.fault", "", "external_rule_only", ""
    if "cpu" in name.lower():
        return "server.cpu.fault", "", "external_rule_only", ""
    if "fan" in name.lower():
        return "server.fan.fault", "", "external_rule_only", ""
    if "mb" in name.lower():
        return "server.mainboard.fault", "", "external_rule_only", ""
    if "nic" in name.lower():
        return "server.nic.hw_or_link.fault", "", "external_rule_only", ""
    return "server.external_event.unclassified", "", "external_rule_only", ""


def classify_ipmi_syslog(name):
    pairs = (
        ("内存", "server.memory.hw.fault"),
        ("硬盘", "server.storage.disk.hw.fault"),
        ("电源", "server.psu.fault"),
        ("CPU", "server.cpu.fault"),
        ("主板", "server.mainboard.fault"),
        ("CMOS", "server.mainboard_cmos.fault"),
        ("阵列卡", "server.storage.raid.controller.fault"),
        ("网卡", "server.nic.hw_or_link.fault"),
        ("风扇", "server.fan.fault"),
        ("OS_Critical_Stop", "server.os.critical_stop"),
    )
    for keyword, fault_type in pairs:
        if keyword in name:
            return fault_type, "", "external_rule_only", ""
    return "server.external_event.unclassified", "", "external_rule_only", ""


def classify_snmp_syslog(name):
    lower_name = name.lower()
    if name == "带外-snmptrap-NPU":
        return "server.accelerator.npu.health_event", "generic_npu_health_entry", "external_rule_only", None
    if "uncorrectable" in lower_name or "不可纠正" in name:
        if "gpu" in lower_name:
            return "server.gpu.memory.ue", "uncorrectable_memory_error", "external_rule_only", "fault"
        if "memory" in lower_name:
            return "server.memory.ue", "uncorrectable_memory_error", "external_rule_only", "fault"
        return "server.memory.ue", "uncorrectable_memory_error", "external_rule_only", "fault"
    if "singlebitecc" in lower_name or ("single-bit" in lower_name and "ecc" in lower_name):
        return "server.memory.ce.high", "single_bit_ecc", "external_rule_only", "degrade"
    if "poh" in lower_name:
        return "server.storage.disk.lifetime.high", "power_on_hours", "external_rule_only", "degrade"
    if "temperatureok" in lower_name:
        return "server.thermal.state_event", "temperature_recovered", "external_rule_only", "recovery"
    if "temperaturedegraded" in lower_name:
        return "server.thermal.high", "", "external_rule_only", "degrade"
    if "powerfailureerror" in lower_name or "systempowerfailure" in lower_name or "powermajorfault" in lower_name:
        return "server.system.power_loss", "system_power_failure", "external_rule_only", ""
    if "powerminorfault" in lower_name:
        return "server.system.hw_or_power.fault", "power_minor_fault", "external_rule_only", ""
    if "virtualdiskisabnormal" in lower_name:
        return "server.storage.raid.pd_state.abnormal", "virtual_disk_state_abnormal", "external_rule_only", ""
    if "psufanfault" in lower_name:
        return "server.fan.fault", "psu_fan_fault", "external_rule_only", ""
    if "boardpoweredonfailure" in lower_name:
        return "server.mainboard.fault", "powered_on_failure", "external_rule_only", ""
    if "harddiskfaultdeassert" in lower_name:
        return "server.storage.disk.state_event", "disk_fault_recovered", "external_rule_only", ""
    if "cputhermaltripdeassert" in lower_name or "processordevicestatusnormal" in lower_name:
        return "server.cpu.state_event", "cpu_status_recovered", "external_rule_only", ""
    if "memorycorrectableecccleared" in lower_name or "trapmemorycorrectableeccerrorcleared" in lower_name:
        return "server.memory.state_event", "memory_ce_cleared", "external_rule_only", ""
    if "cablestatusdeassert" in lower_name:
        return "server.nic.state_event", "cable_status_recovered", "external_rule_only", ""
    if "hardwareaddrfaultdeassert" in lower_name:
        return "server.hardware_addr.state_event", "hardware_addr_fault_recovered", "external_rule_only", ""
    if "pcieerrordeassert" in lower_name:
        return "server.mainboard.pcie.state_event", "pcie_error_recovered", "external_rule_only", ""
    if "tempuppercriticalgoinghighdeassert" in lower_name:
        return "server.thermal.state_event", "temperature_threshold_recovered", "external_rule_only", ""
    if any(word in lower_name for word in (
        "powersupplynormal", "amperageprobenormal", "powersupplyfaultdeassert",
        "powersupplyinputlostdeassert", "powersupplyfailurecleared",
        "powersupplywarningcleared", "powersupplyacback", "powersupplyinputback",
        "psuinputlostdeassert",
    )):
        return "server.psu.state_event", "power_recovery_or_state_change", "external_rule_only", ""
    if "powersupplypredictivefailure" in lower_name:
        return "server.psu.predictive_failure", "", "external_rule_only", ""
    if "powersupplywarning" in lower_name or "电源-warning" in name.lower():
        return "server.psu.warning", "", "external_rule_only", ""
    if "memory" in lower_name or "内存" in name:
        if "correctable" in lower_name or "ce_" in lower_name or "correctableecc" in lower_name:
            return "server.memory.ce.high", "", "external_rule_only", ""
        if "uncorrectable" in lower_name or "ue_" in lower_name:
            return "server.memory.ue", "", "external_rule_only", ""
        return "server.memory.hw.fault", "", "external_rule_only", ""
    if any(word in lower_name for word in ("disk", "harddisk", "physicaldisk", "driveslot", "storagedevice")) or any(word in name for word in ("硬盘", "磁盘")):
        if "predictive" in lower_name or "预测" in name:
            return "server.storage.disk.predictive_failure", "", "external_rule_only", ""
        return "server.storage.disk.hw.fault", "", "external_rule_only", ""
    if any(word in lower_name for word in ("powersupply", "psu", "power")) or "电源" in name:
        return "server.psu.fault", "", "external_rule_only", ""
    if "cpu" in lower_name or "processor" in lower_name or "CPU" in name:
        return "server.cpu.fault", "", "external_rule_only", ""
    if "fan" in lower_name or "风扇" in name:
        return "server.fan.fault", "", "external_rule_only", ""
    if "gpu" in lower_name or "GPU" in name:
        return "server.gpu.hw.fault", "", "external_rule_only", ""
    if "nic" in lower_name or "网卡" in name:
        return "server.nic.hw_or_link.fault", "", "external_rule_only", ""
    if any(word in lower_name for word in ("mainboard", "board", "moduleorboard")) or "主板" in name:
        return "server.mainboard.fault", "", "external_rule_only", ""
    if any(word in lower_name for word in ("raid", "array", "virtualdisk")) or "阵列" in name:
        if "virtualdisk" in lower_name:
            return "server.storage.raid.pd_state.abnormal", "virtual_disk_state_abnormal", "external_rule_only", ""
        return "server.storage.raid.controller.fault", "", "external_rule_only", ""
    if any(word in lower_name for word in ("pcie", "pci")) or "PCI" in name:
        return "server.mainboard.pcie.fault", "", "external_rule_only", ""
    if any(word in lower_name for word in ("thermal", "temperature", "temp")) or "温度" in name:
        return "server.thermal.high", "", "external_rule_only", ""
    if "battery" in lower_name or "bbu" in lower_name or "电池" in name:
        return "server.storage.raid.bbu.abnormal", "", "external_rule_only", ""
    if "voltage" in lower_name or "电压" in name:
        if "opticalmodule" in lower_name or "光模块" in name:
            return "server.nic.optical_module.voltage.abnormal", "", "external_rule_only", "degrade"
        return "server.power.voltage.abnormal", "", "external_rule_only", ""
    if "cable" in lower_name or "网线" in name:
        return "server.nic.hw_or_link.fault", "", "external_rule_only", ""
    if "liquid" in lower_name or "漏液" in name:
        return "server.liquid.leakage", "", "external_rule_only", ""
    if "systemerror" in lower_name or "systempowerfailure" in lower_name:
        return "server.system.hw_or_power.fault", "", "external_rule_only", ""
    if "correctableecc" in lower_name:
        return "server.memory.ce.high", "", "external_rule_only", ""
    if "uncorrectableecc" in lower_name:
        return "server.memory.ue", "", "external_rule_only", ""
    if "storagecontroller" in lower_name:
        return "server.storage.raid.controller.fault", "", "external_rule_only", ""
    if "storageenclosure" in lower_name:
        return "server.storage.enclosure.fault", "", "external_rule_only", ""
    if "phydrvstatuschange" in lower_name:
        return "server.storage.raid.pd_state.abnormal", "", "external_rule_only", ""
    if "ssdwearstatuschange" in lower_name:
        return "server.storage.disk.predictive_failure", "", "external_rule_only", ""
    if "redundancylost" in lower_name:
        return "server.redundancy.lost", "", "external_rule_only", ""
    if "hardwareaddrfault" in lower_name:
        return "server.hardware_addr.fault", "", "external_rule_only", ""
    if "criticalinterruptbusuncorrect" in lower_name or "fatalbuserror" in lower_name:
        return "server.mainboard.bus.fault", "", "external_rule_only", ""
    if "poweredonfailure" in lower_name or "powergood" in lower_name:
        return "server.psu.powergood.abnormal", "", "external_rule_only", ""
    if "amperageprobefailure" in lower_name:
        return "server.power.current_probe.abnormal", "", "external_rule_only", ""
    if "corrmemreplacememmodule" in lower_name:
        return "server.memory.hw.fault", "", "external_rule_only", ""
    if "npu" in lower_name:
        return "server.accelerator.npu.health.degrade", "", "external_rule_only", ""
    if "chassistransitiontocritical" in lower_name:
        return "server.chassis.critical.abnormal", "", "external_rule_only", ""
    if "undeterminedsystemhardwarefailure" in lower_name:
        return "server.system.hw_or_power.fault", "", "external_rule_only", ""
    if "singlebitecc" in lower_name or ("single-bit" in lower_name and "ecc" in lower_name):
        return "server.memory.ce.high", "", "external_rule_only", ""
    if "poh" in lower_name:
        return "server.storage.disk.lifetime.high", "", "external_rule_only", ""
    if "volt" in lower_name:
        return "server.power.voltage.abnormal", "", "external_rule_only", ""
    if "cardstatus" in lower_name or "slot" in lower_name:
        if "cardstatusfault" in lower_name:
            return "server.storage.disk.hw.fault", "card_status_fault", "external_rule_only", ""
        if "slotorconnector" in lower_name:
            return "server.mainboard.fault", "slot_or_connector_fault", "external_rule_only", ""
        if "gpu" in lower_name or "npu" in name:
            return "server.gpu.slot_loss", "slot_or_part_loss", "external_rule_only", ""
        if "nic" in lower_name or "网卡" in name:
            return "server.nic.slot_loss", "slot_or_part_loss", "external_rule_only", ""
        if "memory" in lower_name or "内存" in name:
            return "server.memory.slot_loss", "slot_or_part_loss", "external_rule_only", ""
        if "power" in lower_name or "电源" in name:
            return "server.psu.slot_loss", "slot_or_part_loss", "external_rule_only", ""
        return "server.storage.disk.slot_loss", "slot_or_part_loss", "external_rule_only", ""
    return "server.external_event.unclassified", "", "external_rule_only", ""


def classify_loss_syslog(name):
    if "GPU" in name or "NPU" in name:
        return "server.gpu.slot_loss", "slot_or_part_loss", "external_rule_only", ""
    if "网卡" in name:
        return "server.nic.slot_loss", "slot_or_part_loss", "external_rule_only", ""
    if "内存" in name:
        return "server.memory.slot_loss", "slot_or_part_loss", "external_rule_only", ""
    if "电源" in name:
        return "server.psu.slot_loss", "slot_or_part_loss", "external_rule_only", ""
    return "server.storage.disk.slot_loss", "slot_or_part_loss", "external_rule_only", ""


def signal_text(row):
    return "; ".join(
        f"{item['path'] or '<missing path>'} {item['operator'] or ''} {item['value']}".strip()
        for item in row["observed_features"]["signals"]
    )


def main():
    rows = [
        json.loads(line)
        for line in (MODULE / "generated/alert_rules.jsonl").read_text().splitlines()
        if json.loads(line)["domain"] == "server"
    ]
    output_dir = MODULE / "generated/review"
    output_dir.mkdir(parents=True, exist_ok=True)
    detail_path = output_dir / "server_rule_type_draft.csv"
    summary_path = output_dir / "server_type_summary.csv"
    fields = [
        "record_uid", "source_rule_id", "rule_name", "source_category", "channel",
        "enabled", "severity_source", "severity_normalized", "candidate_fault_type",
        "fault_type_name", "fault_description", "discriminator", "is_fault_state",
        "fault_state", "fault_domain", "cross_domain_ref",
        "source_fault_type", "source_fault_part",
        "subtype", "ambiguity", "analysis_scope", "trigger_signal", "raw_ref",
    ]
    with detail_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            fault_type, subtype, ambiguity, scope, fault_state = classify(row)
            if scope == "test":
                continue
            fault_domain, cross_domain_ref, cross_ambiguity = CROSS_DOMAIN_OVERRIDES.get(
                row["record_uid"], ("server", "", "")
            )
            if cross_ambiguity and not ambiguity:
                ambiguity = cross_ambiguity
            if not fault_state and not ambiguity:
                ambiguity = "state_pending_review"
            observed = row["observed_features"]
            writer.writerow({
                "record_uid": row["record_uid"],
                "source_rule_id": row["source_rule_id"],
                "rule_name": row["rule_name"],
                "source_category": row["source_category"],
                "channel": row["channel"],
                "enabled": row["status"]["enabled"],
                "severity_source": row["severity"]["source_value"],
                "severity_normalized": row["severity"]["normalized"] or "",
                "candidate_fault_type": fault_type,
                "fault_type_name": FAULT_TYPE_DRAFTS[fault_type][0],
                "fault_description": FAULT_TYPE_DRAFTS[fault_type][1],
                "discriminator": FAULT_TYPE_DRAFTS[fault_type][2],
                "is_fault_state": int((fault_state or "") == "fault"),
                "fault_state": fault_state or "",
                "fault_domain": fault_domain,
                "cross_domain_ref": cross_domain_ref,
                "source_fault_type": observed.get("fault_type") or "",
                "source_fault_part": observed.get("fault_part") or "",
                "subtype": subtype,
                "ambiguity": ambiguity,
                "analysis_scope": scope,
                "trigger_signal": signal_text(row),
                "raw_ref": row["raw_ref"],
            })

    grouped = defaultdict(list)
    for row in rows:
        fault_type, subtype, ambiguity, scope, fault_state = classify(row)
        fault_domain, cross_domain_ref, cross_ambiguity = CROSS_DOMAIN_OVERRIDES.get(
            row["record_uid"], ("server", "", "")
        )
        if cross_ambiguity and not ambiguity:
            ambiguity = cross_ambiguity
        if not fault_state and not ambiguity:
            ambiguity = "state_pending_review"
        if scope == "production":
            grouped[fault_type].append(
                (row, subtype, ambiguity, fault_state, fault_domain, cross_domain_ref)
            )
    summary_fields = [
        "domain", "candidate_fault_type", "rule_count", "enabled_count",
        "fault_type_name", "fault_description", "discriminator", "is_fault_state",
        "fault_rule_count", "enabled_fault_rule_count", "fault_state",
        "state_is_mixed", "state_distribution", "state_distribution_in_domain",
        "cross_domain_state_distribution", "fault_domain", "cross_domain_refs",
        "cross_domain_rule_count",
        "source_categories", "max_severity_normalized", "example_rules", "ambiguity_count",
    ]
    with summary_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=summary_fields)
        writer.writeheader()
        for fault_type, items in sorted(grouped.items()):
            state_counts = Counter(item[3] or "" for item in items)
            in_domain_items = [item for item in items if item[4] == "server"]
            in_domain_counts = Counter(item[3] or "" for item in in_domain_items)
            fault_state = (
                sorted(in_domain_counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
                if in_domain_counts
                else ""
            )
            state_distribution = "|".join(
                f"{state or 'unresolved'}:{count}" for state, count in sorted(
                    state_counts.items(),
                    key=lambda item: (item[0] == "", item[0]),
                )
            )
            in_domain_distribution = "|".join(
                f"{state or 'unresolved'}:{count}" for state, count in sorted(
                    in_domain_counts.items(),
                    key=lambda item: (item[0] == "", item[0]),
                )
            )
            cross_state = Counter(
                (item[5], item[3] or "unresolved") for item in items if item[4] != "server"
            )
            cross_state_distribution = "|".join(
                f"{ref}:{state}:{count}" for (ref, state), count in sorted(cross_state.items())
            )
            mixed = len(state_counts) > 1
            cross_refs = sorted({item[5] for item in items if item[5]})
            writer.writerow({
                "domain": "server",
                "candidate_fault_type": fault_type,
                "rule_count": len(items),
                "enabled_count": sum(item[0]["status"]["enabled"] for item in items),
                "fault_type_name": FAULT_TYPE_DRAFTS[fault_type][0],
                "fault_description": FAULT_TYPE_DRAFTS[fault_type][1],
                "discriminator": FAULT_TYPE_DRAFTS[fault_type][2],
                "is_fault_state": "" if mixed else int((fault_state or "") == "fault"),
                "fault_rule_count": in_domain_counts.get("fault", 0),
                "enabled_fault_rule_count": sum(
                    item[0]["status"]["enabled"] and item[3] == "fault"
                    for item in in_domain_items
                ),
                "fault_state": "" if mixed else fault_state,
                "state_is_mixed": int(mixed),
                "state_distribution": state_distribution,
                "state_distribution_in_domain": in_domain_distribution,
                "cross_domain_state_distribution": cross_state_distribution,
                "fault_domain": "server",
                "cross_domain_refs": "|".join(cross_refs),
                "cross_domain_rule_count": sum(1 for item in items if item[5]),
                "source_categories": "|".join(sorted({item[0]["source_category"] for item in items})),
                "max_severity_normalized": min(item[0]["severity"]["normalized"] or "P9" for item in items),
                "example_rules": " | ".join(item[0]["rule_name"] for item in items[:3]),
                "ambiguity_count": sum(bool(item[2]) for item in items),
            })
    production_count = sum(classify(row)[3] == "production" for row in rows)
    print(f"服务器生产规则草稿 {production_count} 条写入 {detail_path}")
    print(f"服务器候选类型统计 {len(grouped)} 个写入 {summary_path}")


if __name__ == "__main__":
    main()
