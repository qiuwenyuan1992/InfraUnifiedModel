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
- **观测面**：同一 XID 指标，按 XID 编号拆分；`gpu.xid.154` 进一步按 recovery_action（0x1/0x2）分 severity（纪律：变体分级住条件边）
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
- **判别要点**（[~] 新写）：inband=**业务通道**探活失败（设备可能活着，业务路径断）；outband=**管理通道**探活失败；line.probe=**专线连通性**失败（对象是线路非设备）——带内+带外组合可分辨"设备挂 vs 通道断"（net 字典 :118-119），组合状态供诊断分叉，本层不合并；`net.device.snmp.fault` / `net.nqa.fault` 属采集通道自身故障（node_kind=monitoring），另归自监控语义，不进本族
- **值域拆分**：探活策略名（"设备探活[带内/带外]"→ 对应码；金融专线对象 → line.probe.fail）

## 动环域

### og:pdu-lost（PDU 掉电路数族）
- **成员**：`power.rack.pdu.output_lost_single` / `power.rack.pdu.output_lost_dual`
- **判别要点**：single=**单路**掉电（负载仍在、冗余丢失，L3）；dual=**双路**（整柜断电，L2）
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

### 1. `gpu.perf.degrade` ↔ `gpu.xid.43`（2026-11-23 裁定不合并）
- perf.degrade 区别于 xid.43：**未达预期性能**（真降级，需外部干预排查）
- xid.43 区别于 perf.degrade：**温度/功耗触发的主动降频保护**（设计内行为、可自恢复，收录排除用——正常保护动作不是故障）

### 2. `power.ups.input_lost` ↔ `power.battery.discharge`
- input_lost 区别于 discharge：**UPS 输入侧市电中断**（事件源点；触发条件=全部输入相中断 AND 未切旁路/ECO AND 无自检放电——因果边清单 §二）
- discharge 区别于 input_lost：**电池放电**是市电中断的下游信号（放电≠必然市电断：电池自检也放电）

### 3. `power.rack.pdu.output_lost_single` ↔ `power.rack.pdu.output_lost_dual`
- single：单路掉电，负载仍在、冗余丢失；dual：双路=整柜断电（判别在电路数，处置分级不同）

### 4. `power.rack.cabinet.over_tech` ↔ `power.rack.cabinet.over_business`
- 技术峰=供电安全上限（跳闸风险）；业务峰=容量规划上限（分配过载）

### 5. `server.psu.input_lost` ↔ `server.psu.redundancy_lost`
- input_lost：电源输入全断（服务器断电风险）；redundancy_lost：冗余丢失但仍在供电（单路故障）

### 6. `net.ping.inband.fail` ↔ `net.ping.outband.fail`
- inband：业务通道探活失败；outband：管理通道探活失败——组合可分辨"设备挂 vs 通道断"（net 字典 :118-119），单码不合并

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
