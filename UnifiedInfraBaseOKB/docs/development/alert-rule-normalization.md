# 告警规则标准化（当前工作记录）

## 当前状态

本目录提供直接查询三个接口的抓取脚本和标准化脚本。接口原文保存到 `generated/raw/`，标准规则输出为 `generated/alert_rules.jsonl`。`generated/` 是本地运行产物，不进 Git；数据库入库尚未实施。

2026-12-02 直连抓取结果：CloudBee 932 条、NetOps 317 条、DCI 75 条，合计 1,324 条。DCI 查询必须携带 `category: ["dci_normal"]`、`strategyName: ""`、`level: []`、`strategyType: -1`；未加过滤时会返回跨域混合策略。

清洗输出为 `generated/alert_rules.jsonl`，每条记录使用 `baseokb.alert_rule.v1` 结构，身份为 `record_uid = source_system:source_rule_id`，并带 `content_hash` 供后续幂等入库。质量摘要输出为 `generated/alert_rules_summary.json`。

外部规则引用对账输出为 `generated/external_rule_refs.json`：当前 758 条源规则带 `external_rule_ref`，去重后 714 个外部规则，其中 CloudBee 672 个、NetOps 42 个。人工复核表导出到 `generated/review/server_rules.csv`、`network_rules.csv`、`dci_rules.csv`。

网络域候选故障类型草稿输出到 `generated/review/network_rule_type_draft.csv` 与 `generated/review/network_type_summary.csv`。该映射是规则名和 category 的确定性归纳，全部为 draft，不宣称词表定稿。每个类型附带 `fault_type_name`、`fault_description`、`discriminator` 和 `is_fault_state`，描述与判别要点由当前规则语料生成的草稿，后续须人工复核。名称含 `【测试】` 或 `【自监控勿删】` 的规则按测试数据处理，不进入正式分析和输出文件；原始数据仍在 `alert_rules.jsonl` 保留审计链。
网络明细与汇总已补充 `fault_state`。链路 CRC、丢包、误码、延迟和光模块 DOM 归 `degrade`；CPU、内存、会话和 ACL 资源归 `risk`；主控切换和波分保护倒换归 `protective`；端口 Up 归 `recovery`；厂商 OID、IB、泛化系统事件和 syslog 级别入口的 `fault_state` 为空值，等待外部规则解析。

第一轮人工审核使用 `generated/review/network_type_families.csv`。该文件把候选类型收敛为 27 个类型族，覆盖全部 287 条生产规则；端口 Down 与 Flapping 分开，端口 Up 标记为事件且 `is_fault_state=0`，光模块性能劣化与波分故障分开，路由协议与二层/冗余控制分开，转发表单列，主控切换移入冗余控制，IP 冲突移入软件/配置异常。端口组不是故障对象，仅是采集聚合维度，相关规则按真实对象归入端口、专线或出口流量。syslog、泛化端口状态、IB、硬件资源等外部依赖事件进入 `net.external_event.unclassified` 并标记 blocked。类型族是审核单位，不是最终词表。

服务器域候选故障类型草稿输出到 `generated/review/server_rule_type_draft.csv` 与 `generated/review/server_type_summary.csv`。每个候选类型同样附带 `fault_type_name`、`fault_description`、`discriminator`、`is_fault_state` 和 `fault_state`，描述与判别要点为基于服务器规则语料生成的草稿，后续须人工复核。`fault_state` 区分 fault/degrade/risk/protective/predictive/recovery，避免把预测性故障、热保护、容量风险、可纠正错误累计和恢复通知当成持续故障状态。系统级掉电单独使用 `server.system.power_loss`，不预判 PSU 部件故障。第一轮人工审核使用 `generated/review/server_type_families.csv`。当前 932 条服务器原始规则中，测试、debug、event 和明确标注测试观察的 14 条被剔除，正式分析 918 条，其中 870 条启用。66 个候选类型收敛为 17 个类型族，覆盖全部生产规则。规则名中可判定的厂商 trap 已归入内存、物理盘、RAID、供电、电压、冗余、存储柜等类型；仍不能确定故障本体的 60 条保留在 `server.external_event.unclassified`，主要依赖厂商 OID、临时通道和泛化推送，标记 blocked，等待外部 syslog/trap 规则库解析。类型族按故障本体审核，CE 与 UE、物理盘 I/O 与硬件故障、加速器健康与显存/HBM 错误、供电与冗余均保留诊断边界。CRC、SNR、互连光功率等链路质量劣化标记为 degrade，链路中断和光模块功能失效仍为 fault。MCE 作为机器检查入口进入主板/总线族，不预判 CPU 或内存归属；漏液单列；温度与热保护统一按测点归散热族；内存与磁盘容量风险归资源容量族；掉件按部件归入内存、物理盘、加速器、网卡或电源类型，`subtype=slot_or_part_loss` 保留现象追溯。
类型族是审核单位，不是最终词表。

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
python3 UnifiedInfraBaseOKB/tools/generate_fault_state_dictionary.py
```

只抓一个来源时使用 `--source cloudbee`、`--source netops` 或 `--source dci`。默认分页 50 条、页间等待 0.5 秒、超时 30 秒。

## 数据纪律

- 抓取脚本直接调用三个 `event-strategy-main/search` 接口，不读取旧 OKB 的 raw 快照。
- 各来源的查询过滤条件保存在 `fetch_alert_rules.py` 的 `SOURCES` 配置中，并写入 `fetch_meta.json` 的 `query_filters`，避免口头约定丢失。
- `fetch_meta.json` 记录抓取脚本 commit、原始文件 SHA-256、查询参数和抓取时间；`alert_rules.jsonl` 保留源 `createdAt/basicId`、`updatedAt` 和 `raw_ref`。
- DCI 的 75 条是 `category=["dci_normal"]` 范围，不宣称 DCI 全域全量；若需其他 category，必须另建批次并登记查询条件。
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
