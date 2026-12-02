# 观测族与判别要点（draft）

> 2026-11-23 立。**目的**：让字典自描述——adapter 换监控系统时不需要外部规范文档，凭本清单即可完成"新告警 → 候选码族 → 逐个比对判别要点 → 匹配/unmapped"的匹配闭环。
> **纪律**：
> 1. 本清单只描述**本体事实**（"这几个码是同一物理现象的不同变体"），不描述观测实现（表达式语法/阈值/机房前缀是 adapter 的事）
> 2. 判别要点能引用字典定义列的不重写（引用为主，补写为辅）；LLM 补写的判别要点一律标 [~]
> 3. 每族给**值域拆分规则**（同一观测面按什么维度拆成多个码）——这是 adapter 唯一需要的分派依据
> 4. 独立码（不成族）不进本清单

## 服务器域

### og:dcgm-xid（NVIDIA XID 值域族）
- **成员**：`gpu.xid.13/31/43/45/48/79/95/119(含120别名)/149/154`（10 码）
- **观测面**：按实际 Xid 编号匹配。43 表示 GPU 停止处理该应用的工作，与应用终止相关；154 表示驱动的恢复动作要求变更，不是动作执行结果或根因。应结合同卡同期的原始 Xid 与日志解释，不限于 48/79
- **判别要点**：见字典定义列（每行已写明）——如 48=DBE 不可纠正 / 95=ECC 反复不收敛 / 79=掉总线 / 149=SRAM ECC
- **值域拆分**：XID 十进制值 ∈ {13,31,43,45,48,79,95,119,120,149,154} → `gpu.xid.<值>`

### og:mtgpu-xid（摩尔线程 XID 复合值族）
- **成员**：`mtgpu.xid.16777220/16777222/16777223/16777224/33554439/83886081/83886082/83886083/83886084/100663297/117440513/117440515/167772161`（13 码）
- **观测面**：同一 XID 指标（摩尔线程 GPU），**码名即十进制复合值**（如 0x6000011=100663297）
- **判别要点**：见字典定义列（固件中断/硬件故障/kernel 超时/AXI 总线/温度离线/PCIe 掉卡/MTLink 断连…）
- **值域拆分**：表达式值直接匹配码名后缀（大数值域 ≥16777220 → mtgpu 族；小数值域 ≤154 → og:dcgm-xid 族）

### og:npu-ecc（寒武纪 MLU ECC 模块值域族）
- **成员**：`npu.ecc.hbm.dbe / hbm.sbe_agg / aicore.dbe / hbmc.dbe / sdma.dbe / roce.dbe / nic.dbe / pcie.dbe / ts.dbe / sram.l2t / vpc.dbe / dsa.dbe`（12 码）
- **观测面**：mlu ECC 指标族，按**出错模块**拆分（HBM/AICore/SDMA/RoCE/NIC/PCIe/…）
- **判别要点**：模块名即判别（对标 gpu.xid.48 的 HBM dbe；[~] 全族待真实样本）
- **值域拆分**：mlu 告警的模块字段 × 比特数（sbe 累积/dbe）→ 对应码

### og:smart（硬盘 SMART 值域族）
- **成员**：`storage.disk.predictive_failure`（SMART 5）/ `storage.disk.media_error`（SMART 184）等
- **观测面**：SMART 属性编号，按 SMART ID 拆分
- **值域拆分**：smart_info.<ID> → 对应码（5=预测失败、184=端到端纠错）

### og:mem-ras（内存 RAS 指标族）
- **成员**：`server.memory.ce`（可纠正）/ `server.memory.ue`（不可纠正）
- **判别要点**：ce=计数上升可纠正（趋势信号）、ue=不可纠正（立即故障）——判别在**比特可纠正性**
- **值域拆分**：mem_ce / mem_ue(sdrc) 指标 → 对应码

## 网络域

### og:port-state（端口状态语义族）
- **成员**：`net.port.down` / `net.port.flapping` / `net.port.crc_error` / `net.port.drop`（丢包近族细分：`queue_drop`/`qos_drop`，[?] 待判定是否合并——见网络字典）
- **判别要点**（[~] 新写）：
  - down=**持续**物理链路中断（对端失联）
  - flapping=**窗口内反复** up/down（非持续，与 down 的分界就在"反复/持续"）
  - crc_error=链路**通但错包**（CRC 计数超阈，链路质量问题非中断）
  - drop=链路通但**丢包**（出/入方向）
- **值域拆分**：策略名语义（表达式 path 为空，语义在策略名）；**机房/区域前缀（[托管区][专线接入区][商业化]）是实例维度，剥离后同族合并**

### og:device-liveness（设备探活族）
- **成员**：`net.ping.inband.fail` / `net.ping.outband.fail` / `net.line.probe.fail`（2026-11-23 校正：原 `net.device.unreachable` 字典无表行，删；真成员为探活三码）
- **判别要点**（[~] 新写）：inband=**业务通道**探活失败（设备可能活着，业务路径断）；outband=**管理通道**探活失败；line.probe=**专线连通性**失败（对象是线路非设备）——带内+带外组合可分辨"设备挂 vs 通道断"（net 字典 §七 探活三码），组合状态供诊断分叉，本层不合并；`net.device.snmp.fault` / `net.nqa.fault` 属采集通道自身故障（node_kind=monitoring），另归自监控语义，不进本族
- **值域拆分**：探活策略名（"设备探活[带内/带外]"→ 对应码；金融专线对象 → line.probe.fail）

## 动环域

### og:pdu-lost（PDU 掉电路数族）
- **成员**：`power.rack.pdu.output_lost_single` / `power.rack.pdu.output_lost_dual`
- **判别要点**：single=该 PDU 单路输出失电（L3）；dual=该 PDU 双路输出失电（L2）。主机冗余及整柜负载状态另行核实。
- **变体**（实例属性不进码）：4/6/8 条 PDU 条数、"改电机柜"前缀——同一物理事件按机柜 PDU 配置的实例维度
- **值域拆分**：策略名"PDU 单路/双路掉电（N条PDU）"→ 剥条数括注归 single/dual

### og:cab-current（机柜电流峰值族）
- **成员**：`power.rack.cabinet.over_tech`（超技术峰）/ `power.rack.cabinet.over_business`（超业务峰）
- **判别要点**：技术峰=**供电安全上限**（跳闸风险）；业务峰=**容量规划上限**（分配过载）
- **变体**：改电机柜 4/8 条加和、昌金路 24A 等——机房与条数均实例维度

### og:mains-power（市电输入连续性族）
- **成员**：`power.grid.mains.abnormal`（电压异常）/ `power.grid.mains.breaker_open`（分闸）/ `power.rack.busbar.input_lost`（列头柜中断）/ `power.rack.busbar.voltage_abnormal`
- **判别要点**：abnormal=市电**质量**问题（电压越限，电还在）；breaker_open=**开关分断**（物理断流）；busbar.input_lost=更靠近负载的**列头柜级中断**（机柜掉电源头事件）
- **值域拆分**：策略名（【电力】【机柜】【上海】前缀=观测面差异，剥离）

## 待补
- `net.wdm.*` 六码（是否成族待 WDM 字典细化）
- `server.nic.*` 光模块族（optical 收发族，[~]）
- `cooling.*` 制冷设备族（按设备实体组织，可能不构成观测族而是实体族——待定）

## 跨族邻接判别对（2026-11-23 立）

> 观测族回答"同通道怎么拆"；本节回答**最近邻在族外**的分界——因果链上紧邻、AI 映射时最容易混淆的概念对。靶子来源：same_event 边（§一去重后剩 5 对）、same_family 边、待定问题清单、同前缀近族。
> 硬性要求：写纯物理分界，不引用观测面（【电力】/【托管区】等前缀是 adapter 的事）。A 提 B 则 B 必提 A（互指，防单向描述）。

### 1. GPU 时钟受限与相邻观测
- `gpu.clock.throttled`：GPU 明确报告有效限频原因。DCGM 原因按位判别：`0x04` 功率封顶，`0x08` 通用硬件减速（不能定位热或供电），`0x20` / `0x40` 分别为软件 / 硬件热减速，`0x80` 外部电源制动。无上述位时，不能仅凭零值、空闲或应用时钟设置映射限频。
- `server.thermal.temp.critical` 是机箱或进风温度达到临界值；`gpu.temp.limit` 是 GPU 自身温度越限。两者都不是时钟受限的证据，反之亦然。
- `gpu.perf.degrade` 是同等负载下性能低于基线，但缺少具体机制证据；低吞吐本身既不能证明限频，也不能证明发生 Xid 43。
- `gpu.xid.43` 要求实际 Xid 43 上报：GPU 停止处理该应用的工作，与应用终止相关，不是降频。

### 2. `power.ups.input_lost` ↔ `power.battery.discharge`
- input_lost 区别于 discharge：**UPS 输入侧市电中断**（事件源点；触发条件=全部输入相中断 AND 未切旁路/ECO AND 无自检放电——因果边清单 §二）
- discharge 区别于 input_lost：**电池放电**是市电中断的下游信号（放电≠必然市电断：电池自检也放电）

### 3. `power.rack.pdu.output_lost_single` ↔ `power.rack.pdu.output_lost_dual`
- single 与 dual 按失电输出路数判别；主机是否失冗余、整柜是否掉电不参与此码判定。

### 4. `power.rack.cabinet.over_tech` ↔ `power.rack.cabinet.over_business`
- 技术峰=供电安全上限（跳闸风险）；业务峰=容量规划上限（分配过载）

### 5. `server.psu.input_lost` ↔ `server.psu.redundancy_lost`
- input_lost：电源输入全断（服务器断电风险）；redundancy_lost：冗余丢失但仍在供电（单路故障）

### 6. `net.ping.inband.fail` ↔ `net.ping.outband.fail`
- inband：业务通道探活失败；outband：管理通道探活失败——组合可分辨"设备挂 vs 通道断"（net 字典 §七 探活三码），单码不合并

### 7. `net.port.down` ↔ `net.port.flapping`
- down：持续中断；flapping：窗口内反复 up/down（分界在"持续 vs 反复"）

### 8. `net.port.crc_error` ↔ `net.port.drop`
- crc_error：链路通但错包（CRC 计数超阈）；drop：链路通但丢包（出/入方向队列）

### 9. `storage.disk.predictive_failure` ↔ `storage.disk.media_error`
- predictive：SMART 5 预测失败（趋势信号，盘未坏）；media_error：SMART 184 端到端纠错（介质已在错）

### 10. `server.memory.ce` ↔ `server.memory.ue`
- ce：可纠正累积（趋势信号）；ue：不可纠正（立即故障）——分界在比特可纠正性

### 11. `gpu.xid.48` ↔ `gpu.xid.95`
- 48：DBE 不可纠正单次；95：ECC 反复不收敛（持续性差异）

### 12. `npu.ecc.hbm.dbe` ↔ `npu.ecc.hbm.sbe_agg`
- dbe：多比特不可纠正单事件；sbe_agg：单比特累积超阈（趋势信号）——对标 gpu.xid.48 与 server.memory.ce 的关系

## 机器可读块（seeder/adapter 只读本块；正文为人类解释）

> 纪律：改成员/判别要点必须同步本块与正文，单改一处视为未改。
> 用途：`anomaly_types.discriminator` 落库的数据源（跨族邻接对）；adapter 候选收窄与值域分派的依据（观测族）。

```yaml
# 观测族（本体事实：同观测面的不同变体；split_axis: value|prefix|region_copy|variant_sum）
observation_groups:
  - group_code: og:dcgm-xid
    domain: server
    shared_source: GPU XID 上报通道（DCGM_FI_DEV_XID_ERRORS，NVIDIA 值域）
    split_axis: value
    split_note: XID 十进制值 → gpu.xid.<值>；119 含别名 120；43 为 GPU 停止处理应用；154 为 GPU_RECOVERY_ACTION_CHANGED 事件，非根因或动作结果，须结合同卡同期原始日志，不限 48/79
    members: [gpu.xid.13, gpu.xid.31, gpu.xid.43, gpu.xid.45, gpu.xid.48, gpu.xid.79, gpu.xid.95, gpu.xid.119, gpu.xid.149, gpu.xid.154]
  - group_code: og:mtgpu-xid
    domain: server
    shared_source: 摩尔线程 GPU XID 上报通道（复用 DCGM 字段，错误值域与 NVIDIA 不同，不混编）
    split_axis: value
    split_note: 码名即十进制复合值；真值验证待摩尔线程官方错误码文档（勿按 NVIDIA 码表改名）
    members: [mtgpu.xid.16777220, mtgpu.xid.16777222, mtgpu.xid.16777223, mtgpu.xid.16777224, mtgpu.xid.33554439, mtgpu.xid.83886081, mtgpu.xid.83886082, mtgpu.xid.83886083, mtgpu.xid.83886084, mtgpu.xid.100663297, mtgpu.xid.117440513, mtgpu.xid.117440515, mtgpu.xid.167772161]
  - group_code: og:npu-ecc
    domain: server
    shared_source: 昇腾 MLU ECC 指标族
    split_axis: prefix
    split_note: 按出错模块拆分（HBM/AICore/HBMC/SDMA/RoCE/NIC/PCIe/TS/SRAM/VPC/DSA）× 比特形态（dbe/sbe_agg）
    members: [npu.ecc.hbm.dbe, npu.ecc.hbm.sbe_agg, npu.ecc.aicore.dbe, npu.ecc.hbmc.dbe, npu.ecc.sdma.dbe, npu.ecc.roce.dbe, npu.ecc.nic.dbe, npu.ecc.pcie.dbe, npu.ecc.ts.dbe, npu.ecc.sram.l2t, npu.ecc.vpc.dbe, npu.ecc.dsa.dbe]
  - group_code: og:smart
    domain: server
    shared_source: 硬盘 SMART 属性遥测
    split_axis: value
    split_note: SMART 属性编号 → 对应码（5=预测失败、184=端到端纠错）
    members: [storage.disk.predictive_failure, storage.disk.media_error]
  - group_code: og:mem-ras
    domain: server
    shared_source: 内存 RAS 指标（mem_ce/mem_ue）
    split_axis: prefix
    split_note: 按比特可纠正性拆分：ce=可纠正累积（趋势）/ ue=不可纠正（立即故障）
    members: [server.memory.ce, server.memory.ue]
  - group_code: og:port-state
    domain: network
    shared_source: 端口状态类策略（语义在策略名；机房/区域前缀是实例维度）
    split_axis: prefix
    split_note: down=持续中断 / flapping=窗口内反复 / crc_error=通但错包 / drop=通但丢包；queue_drop、qos_drop 为丢包近族细分（合并与否 [?] 待评审）
    members: [net.port.down, net.port.flapping, net.port.crc_error, net.port.drop, net.port.queue_drop, net.port.qos_drop]
  - group_code: og:device-liveness
    domain: network
    shared_source: 探活策略族（ping/NQA 探测）
    split_axis: prefix
    split_note: inband=业务通道 / outband=管理通道 / line.probe=专线连通性（对象是线路非设备）；带内+带外组合分辨"设备挂 vs 通道断"，本层不合并；snmp/nqa 自监控故障不进本族（node_kind=monitoring 语义，不进因果主图）
    members: [net.ping.inband.fail, net.ping.outband.fail, net.line.probe.fail]
  - group_code: og:pdu-lost
    domain: dci
    shared_source: PDU 掉电类策略（N 条 PDU 加和为变体，条数进实例属性）
    split_axis: value
    split_note: single=该 PDU 单路输出失电 / dual=该 PDU 双路输出失电
    members: [power.rack.pdu.output_lost_single, power.rack.pdu.output_lost_dual]
  - group_code: og:cab-current
    domain: dci
    shared_source: 机柜电流峰值类策略（机房/条数/相序为实例维度）
    split_axis: prefix
    split_note: over_tech=供电安全上限（跳闸风险）/ over_business=容量规划上限（分配过载）
    members: [power.rack.cabinet.over_tech, power.rack.cabinet.over_business]
  - group_code: og:mains-power
    domain: dci
    shared_source: 市电输入连续性类策略
    split_axis: prefix
    split_note: abnormal=市电质量（电压越限，电还在）/ breaker_open=开关分断（物理断流）/ busbar.input_lost=列头柜级中断 / busbar.voltage_abnormal=列头柜电压异常
    members: [power.grid.mains.abnormal, power.grid.mains.breaker_open, power.rack.busbar.input_lost, power.rack.busbar.voltage_abnormal]

# 跨族邻接判别对（落 anomaly_types.discriminator 的数据源；互指纪律：A 提 B 则 B 必提 A）
discriminators:
  - {code: gpu.perf.degrade, against: gpu.clock.throttled, text: "同负载性能低于基线，但缺少具体机制证据；低吞吐不证明时钟受限"}
  - {code: gpu.clock.throttled, against: gpu.perf.degrade, text: "按有效原因掩码逐位匹配：0x04 软件功率封顶，0x08 通用硬件减速（原因未分），0x20/0x40 软件/硬件热减速，0x80 外部电源制动；0、仅 0x01 或仅 0x02 均不足"}
  - {code: server.thermal.temp.critical, against: gpu.clock.throttled, text: "机箱或进风温度达到临界值，不表示 GPU 时钟已受限"}
  - {code: gpu.clock.throttled, against: server.thermal.temp.critical, text: "GPU 明确报告限频，不能反推机箱或进风温度超限"}
  - {code: gpu.temp.limit, against: gpu.clock.throttled, text: "GPU 自身温度越限，不证明已经限频"}
  - {code: gpu.clock.throttled, against: gpu.temp.limit, text: "时钟受限也可由功率封顶等非热原因触发，不等于 GPU 温度越限"}
  - {code: gpu.xid.43, against: gpu.clock.throttled, text: "实际 Xid 43 表示 GPU 停止处理该应用的工作，与应用终止相关，不是限频"}
  - {code: gpu.clock.throttled, against: gpu.xid.43, text: "限频依据是 GPU 时钟限制原因，而非应用终止或 Xid 43"}
  - {code: power.ups.input_lost, against: power.battery.discharge, text: "UPS 输入侧市电中断（事件源点；触发条件=全部输入相中断 AND 未切旁路/ECO AND 无自检放电）"}
  - {code: power.battery.discharge, against: power.ups.input_lost, text: "电池放电是市电中断的下游信号（放电≠必然市电断：电池自检也放电）"}
  - {code: power.rack.pdu.output_lost_single, against: power.rack.pdu.output_lost_dual, text: "单路输出失电；主机是否失去冗余，须核对接线、主机输入和剩余容量"}
  - {code: power.rack.pdu.output_lost_dual, against: power.rack.pdu.output_lost_single, text: "双路输出失电；是否覆盖整柜，须核对实际供电范围及备用支路"}
  - {code: power.rack.cabinet.over_tech, against: power.rack.cabinet.over_business, text: "超技术峰=供电安全上限（跳闸风险）"}
  - {code: power.rack.cabinet.over_business, against: power.rack.cabinet.over_tech, text: "超业务峰=容量规划上限（分配过载）"}
  - {code: server.psu.input_lost, against: server.psu.redundancy_lost, text: "电源输入全断（服务器断电风险）"}
  - {code: server.psu.redundancy_lost, against: server.psu.input_lost, text: "冗余丢失但仍在供电（单路故障）"}
  - {code: net.ping.inband.fail, against: net.ping.outband.fail, text: "业务通道探活失败；与带外组合可分辨设备挂 vs 通道断"}
  - {code: net.ping.outband.fail, against: net.ping.inband.fail, text: "管理通道探活失败；与带内组合可分辨设备挂 vs 通道断"}
  - {code: net.port.down, against: net.port.flapping, text: "持续物理链路中断（对端失联）；分界在持续 vs 反复"}
  - {code: net.port.flapping, against: net.port.down, text: "窗口内反复 up/down（非持续、多因汇总态）；分界在反复 vs 持续"}
  - {code: net.port.crc_error, against: net.port.drop, text: "链路通但错包（CRC 计数超阈，链路质量问题非中断）"}
  - {code: net.port.drop, against: net.port.crc_error, text: "链路通但丢包（出/入方向队列）"}
  - {code: storage.disk.predictive_failure, against: storage.disk.media_error, text: "SMART 5 预测失败（趋势信号，盘未坏）"}
  - {code: storage.disk.media_error, against: storage.disk.predictive_failure, text: "SMART 184 端到端纠错（介质已在错）"}
  - {code: server.memory.ce, against: server.memory.ue, text: "可纠正累积（趋势信号）；分界在比特可纠正性"}
  - {code: server.memory.ue, against: server.memory.ce, text: "不可纠正（立即故障）；分界在比特可纠正性"}
  - {code: gpu.xid.48, against: gpu.xid.95, text: "DBE 不可纠正单次；持续性差异"}
  - {code: gpu.xid.95, against: gpu.xid.48, text: "ECC 反复不收敛（持续性）；与 48 的分界在是否反复出现"}
  - {code: npu.ecc.hbm.dbe, against: npu.ecc.hbm.sbe_agg, text: "多比特不可纠正单事件；对标 gpu.xid.48"}
  - {code: npu.ecc.hbm.sbe_agg, against: npu.ecc.hbm.dbe, text: "单比特累积超阈（趋势信号）；对标 server.memory.ce"}
  # 族内判别要点（2026-11-23 补全：正文有分界依据的族内对，不硬凑）
  - {code: net.line.probe.fail, against: net.ping.inband.fail, text: "专线连通性失败——对象是线路（金融专线），非设备；设备探活失败不归本码"}
  - {code: net.ping.inband.fail, against: net.line.probe.fail, text: "设备业务通道探活失败——对象是设备；专线线路中断不归本码"}
  - {code: power.grid.mains.abnormal, against: power.grid.mains.breaker_open, text: "市电电压越限（质量问题，电还在）——开关未分断"}
  - {code: power.grid.mains.breaker_open, against: power.grid.mains.abnormal, text: "市电进线开关分闸（物理断流）——电已断，非电压越限"}
  - {code: power.rack.busbar.input_lost, against: power.grid.mains.abnormal, text: "列头柜级输入中断——靠近负载的下游断点；市电质量正常时仍可发生"}
  - {code: net.port.drop, against: net.port.queue_drop, text: "端口总丢包（出/入方向）——含队列外丢弃（如尾部丢弃汇总态）"}
  - {code: net.port.queue_drop, against: net.port.drop, text: "队列溢出丢弃——拥塞丢弃子集，总丢包的构成项之一"}
  - {code: net.port.queue_drop, against: net.port.qos_drop, text: "队列溢出丢弃（被动，拥塞所致）——非策略性丢弃"}
  - {code: net.port.qos_drop, against: net.port.queue_drop, text: "QoS 策略限速丢弃（主动，策略所致）——拥塞无关；与 queue_drop 合并与否 [?] 待评审"}
```
