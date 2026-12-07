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

第一版 L2 故障类型草案由 `export_l2_type_draft.py` 生成到 `generated/review/l2_candidate_mapping_draft.csv` 与 `generated/review/l2_type_draft.csv`。166 个 candidate 全覆盖：111 个映射到 L2，16 个 active 但待判，26 个 pending/blocked/inactive 待判，13 个 recovery/protective 状态事件。当前 84 个 L2 draft type，其中 83 个来自告警规则、覆盖 885 条生产规则，`infra.cooling.liquid_loop_degrade` 是明确标注的传播知识缺口（`evidence_basis=expert_hypothesis`、candidate_count=0）。链路层质量（端口/网卡 CRC、误码、丢包、信号质量）与通道层质量（金融专线丢包、延迟）已拆分；`server.thermal.high` 因包含【观察不推送】且规则级状态混合，保持 hold 不进入 L2。所有 L2 type 均为 `status=draft`、`incident_support_count=0`，不能转 curated。词表骨架冻结在当前版本，后续优先接入真实事故实例做首次支持计数与本体覆盖验证，再决定合并、拆分或降级为 discriminator。

场景关系骨架以 `model/scenarios.json`、`model/l2_relations.json` 与 `model/scenario_relations.json` 为规范源，版本为 `l2_draft_v0.1`。`l2_relations.json` 唯一定义共享直接边；`scenario_relations.json` 只保存 `{scenario_id, relation_id}` 引用，避免同一条边在多个场景中复制漂移；同一场景对同一关系重复引用会被校验拒绝。直接边的必要条件必须合并到同一条边并用 AND 表达；只有当每个条件都能独立支撑同一结果时，才允许保留同一对端点之间的平行边，避免把同一因果的条件变体误拆成多条传播路径。第一批扩展为 21 个场景、69 条唯一直接关系和 75 条场景引用，当前没有未分配到场景的共享边，覆盖供配电、UPS/PDU/PSU 冗余、制冷与液冷、网络设备电源、板卡、WDM、存储/RAID、加速器互连、管理观测缺口、路由/二层控制、转发表、端口拥塞和内存演进。UPS 输入中断到输出中断的共享边使用 `ups_no_bypass AND battery_runtime_exhausted`，不再保留仅含单个必要条件的平行 trigger；柴发启机失败与 UPS 直接馈电不再使用跨代 trigger 表达。根因传播只允许 `trigger`；`hierarchy/aggregation/same_event` 不进入根因链，`risk/indicate/protective/mitigation/recovery` 仅作标注。根因候选排除已成立 trigger 的下游以及解释性 risk 的下游；indicate 只是提示，不自动解释目标，因此不机械排除 indicate 目标；观测标注类型不作为根因。`node_reachability_failure` 只保留设备掉电与全路径不可达两类直接入口；路由协议、二层控制和转发表异常默认指向受影响的 `channel_reachability_failure`，不得把部分路径、前缀或网段影响实体化为节点不可达。`channel_reachability_failure` 定义为通道层可达性故障，可承载专线、WDM、链路、VPN、NAT、IP 冲突、路由、二层控制与转发表等成因；其入度需在覆盖表继续监控，防止成为新的默认终点。CDU 泵故障与过滤器压差已拆开：`infra.cooling.liquid_loop_degrade` 承接泵故障后的液冷能力下降，`infra.cooling.filter_pressure_drop_abnormal` 独立承接过滤器压差；CDU 到服务器热影响和设备风扇热影响均止于 `infra.observation.thermal_effect_pending` 观测标注。存储扩展柜故障直接指向 `io_path_abnormal`，不再把成员盘访问丢失写成物理盘故障。所有部件掉件（盘、内存、网卡）统一为 indicate 标注：掉件是可用性观测，不等于部件本体物理故障；主板故障到总线故障、加速器泛化健康劣化到互连劣化同样使用 indicate。9 个孤立类型的复核结论已落地：IP 冲突、VPN 服务、NAT 服务建立到通道不可达的条件 trigger；物理盘预测性故障对实际故障建立 risk；PowerGood 对设备掉电建立 indicate；CMOS、CPU、时钟和组播服务保持有意孤立，不为了图密度强行连边。组播不连单播 `channel_reachability_failure`，其业务影响另在类型缺口中登记。`infra.compute.node_unavailable`、`infra.compute.node_boot_abnormal`、`infra.network.multicast_service_unavailable`、`infra.storage.raid_array_state_abnormal` 登记在 `model/l2_type_gaps.json`，均要求明确证据边界，避免退化成泛化入口；关系引用 gap type 会被校验拒绝。fixture 的 `conditions` 按 passed/failed/unknown 三态求值，条件 failed 不参与匹配，unknown 输出待核验项，不再把缺失证据冒充为否定证据。`model/conditions.json` 是条件权威注册表，登记全部 80 个当前使用条件的类型、证据要求、求值模式和默认 `unevaluated`；关系引用未注册条件会被校验拒绝。管理面场景终点为 `infra.observation.visibility_loss` 标注类型，不再实体化为节点可达性故障；该标注类型不属于 84 个 L2 故障类型。`build_l2_scenario_skeleton.py` 校验共享关系、场景引用、条件注册、类型缺口并回放 `fixtures/*.json`，输出 `generated/review/scenario_replay_report.csv`，报告含 `condition_pass`、根因匹配、传播链匹配和综合 `fixture_pass`。当前 23 个正例 fixture 均通过，另有条件 failed 与条件 unknown 两个负例按预期失败。`export_l2_relation_coverage.py` 输出 84 个 type 的上下游覆盖表。XID、MCE、安全事件和流量症状仍不进入场景图。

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
python3 UnifiedInfraBaseOKB/tools/export_l2_type_draft.py
python3 UnifiedInfraBaseOKB/tools/build_l2_scenario_skeleton.py
python3 UnifiedInfraBaseOKB/tools/export_l2_human_overview.py
python3 UnifiedInfraBaseOKB/tools/export_l2_conclusions.py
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
