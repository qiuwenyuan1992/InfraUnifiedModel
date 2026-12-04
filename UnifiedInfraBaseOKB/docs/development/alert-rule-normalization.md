# 告警规则标准化（当前工作记录）

## 当前状态

本目录提供直接查询三个接口的抓取脚本和标准化脚本。接口原文保存到 `generated/raw/`，标准规则输出为 `generated/alert_rules.jsonl`。`generated/` 是本地运行产物，不进 Git；数据库入库尚未实施。

2026-12-02 直连抓取结果：CloudBee 932 条、NetOps 317 条、DCI 75 条，合计 1,324 条。DCI 查询必须携带 `category: ["dci_normal"]`、`strategyName: ""`、`level: []`、`strategyType: -1`；未加过滤时会返回跨域混合策略。

清洗输出为 `generated/alert_rules.jsonl`，每条记录使用 `baseokb.alert_rule.v1` 结构，身份为 `record_uid = source_system:source_rule_id`，并带 `content_hash` 供后续幂等入库。质量摘要输出为 `generated/alert_rules_summary.json`。

外部规则引用对账输出为 `generated/external_rule_refs.json`：当前 758 条源规则带 `external_rule_ref`，去重后 714 个外部规则，其中 CloudBee 672 个、NetOps 42 个。人工复核表导出到 `generated/review/server_rules.csv`、`network_rules.csv`、`dci_rules.csv`。

网络域候选故障类型草稿输出到 `generated/review/network_rule_type_draft.csv` 与 `generated/review/network_type_summary.csv`。该映射是规则名和 category 的确定性归纳，全部为 draft，不宣称词表定稿。每个类型附带 `fault_type_name`、`fault_description`、`discriminator` 和 `is_fault_state`，描述与判别要点由当前规则语料生成的草稿，后续须人工复核。名称含 `【测试】` 或 `【自监控勿删】` 的规则按测试数据处理，不进入正式分析和输出文件；原始数据仍在 `alert_rules.jsonl` 保留审计链。
网络明细与汇总已补充 `fault_state`。链路 CRC、丢包、误码、延迟、队列丢包、QoS 丢包和光模块 DOM 归 `degrade`；CPU、内存、会话、ACL、VPN 流量和流量阈值归 `risk`；主控切换和波分保护倒换归 `protective`；端口 Up 归 `recovery`；流量掉零/突降、板卡重启、ECC（未区分 CE/UE）和 NQA 探测失败暂记空值，等待原因或外部规则确认；厂商 OID、IB、泛化系统事件和 syslog 级别入口的 `fault_state` 为空值，等待外部规则解析。

第一轮人工审核使用 `generated/review/network_type_families.csv`。该文件当前为 36 个类型族，覆盖全部 287 条生产告警规则。网络设备硬件故障不再合并为拼盘族，已按板卡、风扇、电源、温度、内存 ECC 拆分。类型族是域内按共同对象或相邻机理组织的人工审核包，可以包含多个未来 L2 类型，本身不是故障本体，也不保证一一映射到一个 L2 type；`fault_state` 是独立状态轴。板卡重启事件并回板卡故障族，端口 Up 并回端口链路状态族（Down 为 fault、Up 为 recovery），NQA 探测失败并回设备探活族。防火墙会话资源、计算资源和温度族去掉 `.high` 严重度后缀。端口 Flapping 仍与链路状态族分开审核，光模块性能劣化与波分故障分开，路由协议与二层/冗余控制分开，转发表单列，主控切换移入冗余控制，IP 冲突移入软件/配置异常。端口组不是故障对象，仅是采集聚合维度，相关规则按真实对象归入端口、专线或出口流量。端口队列/QoS 丢包作为端口拥塞审核包保持 active，端口流量超限、掉零、突降、突增和微突发作为承载症状审核包标记 pending，待归因后再进入 L2 本体。5 个波分 active 候选合并为一个波分系统审核包，内部仍保留硬件、线路、端口、保护倒换和业务通道候选类型；`net.wdm.other.abnormal` 继续单独 blocked。syslog、泛化端口状态、IB、硬件资源等外部依赖事件进入 `net.external_event.unclassified` 并标记 blocked。当前 DCI 12 个类型族覆盖全部 74 条生产规则、55 条启用规则；水泵、冷却塔风机和精密空调等零启用族标记 inactive。类型族是审核单位，不是最终词表。

网络流量规则不再按名称缺词判定为 `non_alarm`。带比较表达式的流量策略均保留 production；显式“采集/Telemetry/1分钟/5分钟/10s”策略按阈值告警归 `risk`，其余无法从名称确认的阈值策略保留 production 并标 `traffic_rule_condition_review`。安全事件、泛化系统入口、加速器 XID/SXID 和系统级泛化入口均为 pending，不作为第一版故障本体直接放行。

`net.device.dataplane.integrity.anomaly` 当前 5 条规则全部未启用，标记 `review_status=inactive`，不参与第一版词表评审；`dci.cooling.auxiliary.fault` 同样标记 inactive。`review_status` 使用 active、pending、inactive、blocked 四个枚举；`confidence` 只使用 high、medium、low，仅表达证据置信度，不再混入 blocked 或 review_required。等待人工决策的族（专线/出口流量、机器检查）标 pending，依赖外部规则的族标 blocked。三个域的族生成脚本都校验 missing、dangling、重复归族和 review_status 枚举。

服务器域候选故障类型草稿输出到 `generated/review/server_rule_type_draft.csv` 与 `generated/review/server_type_summary.csv`。每个候选类型同样附带 `fault_type_name`、`fault_description`、`discriminator`、`is_fault_state` 和 `fault_state`，描述与判别要点为基于服务器规则语料生成的草稿，后续须人工复核。`fault_state` 区分 fault/degrade/risk/protective/predictive/recovery，避免把预测性故障、热保护、容量风险、可纠正错误累计和恢复通知当成持续故障状态。系统级掉电单独使用 `server.system.power_loss`，不预判 PSU 部件故障。第一轮人工审核使用 `generated/review/server_type_families.csv`。当前 932 条服务器原始规则中，测试、debug、event 和明确标注测试观察的 14 条被剔除，正式分析 918 条，其中 870 条启用。70 个候选类型收敛为 29 个类型族，覆盖全部生产规则。规则名中可判定的厂商 trap 已归入内存、物理盘、RAID、供电、电压、冗余、存储柜等类型；仍不能确定故障本体的规则保留在 `server.external_event.unclassified`，主要依赖厂商 OID、临时通道和泛化推送，标记 blocked，等待外部 syslog/trap 规则库解析。类型族按故障本体审核，CE 与 UE、物理盘 I/O 与硬件故障、加速器健康与显存/HBM 错误、供电与冗余均保留诊断边界。CRC、SNR、互连光功率等链路质量劣化标记为 degrade，链路中断和光模块功能失效仍为 fault。MCE 从主板/总线族移出，改为 `server.hardware.machine_check_event`，单独作为归属待判的机器检查入口，`fault_state` 为空，允许候选 CPU、memory、mainboard、bus，不预归任何一族；漏液单列；温度与热保护统一按测点归散热族；内存与磁盘容量风险归资源容量族；掉件按部件归入内存、物理盘、加速器、网卡或电源类型，`subtype=slot_or_part_loss` 保留现象追溯。
类型族是审核单位，不是最终词表。

三域 `is_fault_state` 当前均等价于 `fault_state == 'fault'`，属于审核视图列；后续入库模型只保存 `fault_state`，`is_fault_state` 应由视图派生。汇总表的 mixed 行 `fault_state` 为空值，`state_is_mixed=1`，状态分布以 `state_distribution` 为准；明细与汇总的空状态均使用空 CSV 字段，不写字面量 `null`。

`family_type` 与 `candidate_fault_type` 是两个 ID 空间：前者是第一轮人工审核单位，后者是规则候选类型。两者即使字符串相同，也不得互为外键或直接合并；正式 L2 建模时必须显式区分审核层与候选类型层。汇总中的 `unresolved` 仅是 `state_distribution` 的展示标签，表示明细 `fault_state` 为空值，不新增状态枚举。

明细增加 `fault_domain`、`cross_domain_ref`，汇总增加 `fault_domain`、`cross_domain_refs`、`cross_domain_rule_count`，用于标注故障本体属于其他域的规则。当前唯一显式跨域规则是 `cloudbee:2035 交换机端口Down`：本体属网络域 `net.port.down`，暂留在服务器 `server.external_event.unclassified` 审核，`fault_domain=network`、`cross_domain_ref=net.port.down`，未移动行、未改变 918/287 计数和来源链路。原始 `observed_features.fault_type` / `fault_part` 已保留为 `source_fault_type` / `source_fault_part` 列，服务器域分别为 916 条和 917 条有值，MCE 的“内存”归属证据不再只存在于 raw JSONL。

跨域状态规范见 [fault-state-dictionary.md](fault-state-dictionary.md)。`fault_state` 使用 fault、degrade、risk、protective、predictive、recovery 六个枚举；状态无法判定时使用空值并保留 ambiguity，不引入 `unknown` 枚举。判定顺序为 protective、recovery、predictive、risk、degrade、fault、空值。保护动作必须按后果判断，不能按启机、分闸、放电等动作词批量归类。

## 命令

```bash
python3 UnifiedInfraBaseOKB/tools/fetch_alert_rules.py
python3 UnifiedInfraBaseOKB/tools/normalize_rules.py
python3 UnifiedInfraBaseOKB/tools/export_rule_sheets.py
python3 UnifiedInfraBaseOKB/tools/classify_network_rules.py
python3 UnifiedInfraBaseOKB/tools/network_type_families.py
python3 UnifiedInfraBaseOKB/tools/classify_server_rules.py
python3 UnifiedInfraBaseOKB/tools/server_type_families.py
python3 UnifiedInfraBaseOKB/tools/classify_dci_rules.py
python3 UnifiedInfraBaseOKB/tools/dci_type_families.py
python3 UnifiedInfraBaseOKB/tools/export_cross_domain_mapping.py
python3 UnifiedInfraBaseOKB/tools/generate_fault_state_dictionary.py
```

只抓一个来源时使用 `--source cloudbee`、`--source netops` 或 `--source dci`。默认分页 50 条、页间等待 0.5 秒、超时 30 秒。

## 数据纪律

- 抓取脚本直接调用三个 `event-strategy-main/search` 接口，不读取旧 OKB 的 raw 快照。
- 各来源的查询过滤条件保存在 `fetch_alert_rules.py` 的 `SOURCES` 配置中，并写入 `fetch_meta.json` 的 `query_filters`，避免口头约定丢失。
- `fetch_meta.json` 记录抓取脚本 commit、原始文件 SHA-256、查询参数和抓取时间；`alert_rules.jsonl` 保留源 `createdAt/basicId`、`updatedAt` 和 `raw_ref`。
- DCI 的 75 条是 `category=["dci_normal"]` 范围，不宣称 DCI 全域全量；若需其他 category，必须另建批次并登记查询条件。
- 测试排除台账：DCI 75 条中 `dci:1883 测试【电力】UPS输入电流为0，供电中断` 因规则名以“测试”开头被排除，生产分析 74 条；网络域排除 30 条测试规则，服务器域排除 14 条测试/debug/event 规则，合计排除 45 条。三域 `generated/review/*_rules.csv` 只保留生产规则，原始记录仍保留在 `alert_rules.jsonl` 与 raw 批次审计链中。
- 每个来源校验 `data.count`、分页行数、策略 ID 唯一性和批次登记行数。
- 保留等级为 `-` 的策略，`severity_normalized` 记为 `null`，不得假设或提升等级。
- 标准字段保留来源系统、业务域、规则 ID、规则名、触发/恢复条件、原始等级、归一 P 等级、可观测特征、启停状态、源更新时间和原始批次回链。
- 触发/恢复条件不能从表达式或测点提取信号时，按来源拆分质量标记：有 `external_rule_ref` 的记 `condition_in_external_rule`，无引用的记 `condition_unavailable`。记录保留，不静默丢弃。
- 原始批次与标准 JSONL 均为本地产物，尚未进数据库。

## 未决项

1. 三个内部域名的当前可达性依赖办公网络或 VPN。
2. CloudBee 独立 syslog/trap 规则库仍没有接口入口和抓取方案。
3. `channel` 目前只从明确可判定的 category 推导，部分策略保持 `null`，待逐类核对。
4. `observed_features` 依赖 `alarm_expressions` 与 `alarm_point_list`；两者都为空时只能保留策略名与监控对象特征。
