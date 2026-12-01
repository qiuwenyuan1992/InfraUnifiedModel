# 故障字典 → OKB 入库流程与库结构说明

> 版本：v2.1（2026-11-23）｜依据：`UnifiedInfraOKB/migrations/001_init_v2_1.sql`、`internal/service/ingest.go`、v2.1 存储模型设计与交付记录
> 用途：第三方评估。第五~九节为已实现现状；第十节字典全量入库为待实施方案（已标注）。

---

## 一、背景与问题

三份故障字典（动环 / 网络 / 服务器，`docs/kg/故障字典-*.md`）是各域监控的策略/字典声明，共 **266 个 stable_code**（2026-11-23 机器对账：动环 52 / 网络 66 / 服务器 148——闭卷考试补 2：`gpu.nvswitch.fatal`、`mlu.link.down`）。**266 码已全量入库**（2026-11-23，见 §十）：库内 268 码 = 字典全量 + 2 个演示专用合成码；另有 46 条因果边 + 12 场景来自 `因果边清单-draft.md` 演示场景子集。本说明描述字典数据的入库流程、字段映射与库内存储结构。

## 二、现状流程（已上线）

```
因果边清单-draft.md（人工编写的合成知识，12 个演示场景）
        │
        ▼ seeder 解析 JSON 行 → svc.Ingest() 摄取接口
┌──────────────────────────────────────────────┐
│ 摄取管线（ingest.go）                         │
│ 1. 建 source + source_versions（内容寻址幂等） │
│ 2. 解析 fragments                             │
│ 3. 提取 anomaly / causal_rule / alert_mapping │
│ 4. 等级仲裁（见第六节）                       │
│ 5. 写 anomaly_types + revisions（追加留痕）   │
└──────────────────────────────────────────────┘
        │
        ▼
MySQL：58 节点（draft）+ 48 边 + 12 场景
```

三份字典在现状中的角色是**人工参考资料**（severity 仲裁规则参考其 S/L/A 档体系），不是数据源。

## 三、字典数据形态

每个码一行表格，字段包括：

| 字典字段 | 示例 | 说明 |
|---|---|---|
| stable_code | `net.wdm.hw.fault` | 三段式 域.对象.现象，权威标识 |
| 名称 | 波分硬件故障 | 中文名 |
| 线上等级 | A9 / L2 / S1 | 域内分级（网络 A 档 / 动环 L 档 / 服务器 S 档） |
| 严重度 | P1-P3 | 人工判定后果（部分域有） |
| 处置/备注 | 文本 | 处置建议、收录状态（[✓]收录/[~]待定）、"（将调整）"标注 |

等级换算权威映射（用户提供，与《等级映射-三域汇总.md》一致）：

```
ServerLevel:  S1→P0  S2→P1  S3→P2  S4→P3
PowerLevel:   L1→P0  L2→P1  L3→P2  L4→P3
NetworkLevel: A1→P0  A3→P1  A5→P2  A7→P3  A9→P4
字典等级换算（§三）：P0→P1；P1/P2→P2；P3/P4→P3
```

## 四、字典 → OKB 字段映射

| 字典字段 | OKB 落点 | 说明 |
|---|---|---|
| 整本字典 | `sources`（kind=**alert_strategy**） | 一个字典一个 source |
| 字典改版 | `source_versions`（新 content_hash 行） | 内容寻址，不可变 |
| 每行表格 | `fragments`（summary=处置/备注） | 出处回链单元 |
| stable_code | `anomaly_types.stable_code` | 唯一标识 |
| 名称 | `anomaly_types.name` | 中文名 |
| 线上等级（A/L/S 档） | `anomaly_types.severity_online` | **声明值**（换算后） |
| 严重度 P1-P3 | `anomaly_types.severity_dict` | 服务器族直抄；动环/网络按换算推 |
| 判别要点（成族码） | `anomaly_types.discriminator`（**2026-11-23 拍板新增，唯一新列**） | 数据源：《观测族与判别要点》机器可读 YAML 块的 `discriminators`（跨族邻接对，互指纪律）；独立码留空；observation_group 不建表不加列（族结构由该文件承载） |
| 处置建议 | `fragments.summary` | 不进 anomaly_types |
| 因果关系 | **不落库** | 字典只定义类型不定义传播；边必须有实证源 |

## 五、库存储结构（四层 13 表）

```
┌─ 不可变层（出处与原文）────────────────────────────┐
│ sources → source_versions → parsed_versions → fragments │
├─ 图谱层（知识本体）────────────────────────────────┤
│ anomaly_types（节点枢纽）                              │
│   ├─ anomaly_aliases   ├─ causal_rules                │
│   ├─ alert_mappings    ├─ scenarios / scenario_nodes   │
├─ 证据修订层（治理）──────────────────────────────┤
│ evidences / revisions / feedbacks                      │
└─────────────────────────────────────────────────────┘
```

### 层一：不可变层

| 表 | 关键字段 | 作用 |
|---|---|---|
| `sources` | kind（七类：internal_case / vendor_doc / expert_input / **alert_strategy** / alert_event / system_code / industry_report）、sensitivity_cleared、permission_level | 数据源登记；未过脱敏校验不得入图 |
| `source_versions` | source_id + content_hash（sha256 唯一） | 原件版本，不可变 |
| `parsed_versions` | source_version_id + parser_version | 固定版本解析，可重放 |
| `fragments` | parsed_version_id + char_start/end + summary + content + permission_level | 文本片段，出处回链最小单元 |

### 层二：图谱层

| 表 | 关键字段 | 说明 |
|---|---|---|
| `anomaly_types` | stable_code（唯一）、name、category、domain（server/network/dci）、severity_online（P0-P4）、severity_dict（P1-P3）、discriminator（成族码判别要点，2026-11-23 新增）、node_kind（atomic/aggregate/placeholder/event）、clock_hint、status（draft/curated） | 故障类型节点，字典入库落点 |
| `causal_rules` | source/target_anomaly_id、edge_kind（**causal / same_event / same_family**）、edge_type（trigger/indicate/mitigate/prevent）、conditions（JSON 条件子句）、time_constraints、evidence_level、confidence、case_support_count | 因果边；仅 causal 参与遍历 |
| `anomaly_aliases` | anomaly_id、alias、vendor、confirmed | 厂商别名，人工确认才生效 |
| `alert_mappings` | anomaly_id、signature 四域（domain/channel/sig_key） | 告警入口映射 |
| `scenarios` / `scenario_nodes` | code/name/domain + 成员指派 | 场景组织维度 |

### 层三：证据修订层

| 表 | 关键字段 | 说明 |
|---|---|---|
| `evidences` | entity_type+entity_id、source_id、fragment_id、created_by（model/expert） | 证据回链；独立来源计数 |
| `revisions` | entity_type+entity_id、content_snapshot、prev_revision_id | **追加式**修订历史，不覆盖 |
| `feedbacks` | diagnosis_ref+edge_id（唯一）、verdict（confirm/reject） | 运行时反馈，幂等；reject→复核队列 |

## 六、表间关系

```
sources 1─N source_versions 1─N parsed_versions 1─N fragments
                                                        │
                                                        ▼
evidences N────── entity（anomaly_types / causal_rules / alert_mappings）
    │                        ▲
    └─ created_by            │
                   revisions N┘（追加式，prev 链）

anomaly_types（stable_code 唯一枢纽）
    ├─1─N─ anomaly_aliases
    ├─1─N─ alert_mappings
    ├─1─N─ causal_rules（作为 source 或 target 端点）
    └─N─M─ scenarios（经 scenario_nodes）

causal_rules ──1─N── feedbacks
```

全部软引用，无数据库外键，完整性靠应用层。

## 七、字典数据在库内的完整落点（示例）

```
故障字典行：| net.wdm.hw.fault | 波分硬件故障 | A9 | ... |
    ├→ sources（kind=alert_strategy，title=网络故障字典 vX）
    ├→ fragments（summary=处置建议/备注，回链到字典行）
    ├→ anomaly_types.stable_code     = net.wdm.hw.fault
    ├→ anomaly_types.name            = 波分硬件故障
    ├→ anomaly_types.severity_online = P4（A9→P4）
    ├→ anomaly_types.severity_dict   = P3（P4→P3）
    └→ evidences（实体↔fragment 回链）
```

## 八、核心治理纪律

1. **等级仲裁链**：`severity_online` 取值优先级 alert_event（实测）> alert_strategy（声明）> 空；runtime_verified 可覆盖任何已落值（走新修订留痕），声明只补空位
2. **draft/curated 两态**：字典/策略/AI 产 draft；case_support_count ≥2 独立来源才升 curated；被否决进复核队列，仅专家可出队
3. **宁缺勿错**：无等级源的码留空；变体分级（如 gpu.xid.154 的 0x1→P2 / 0x2→P1）住条件边不落节点单值
4. **字典修正优先**：如电池放电策略池记 L4、实证修正为 L1（放电中=系统靠电池续命）——样本实测 > 策略声明
5. **内容寻址幂等**：同哈希重复摄取不新增证据（防刷印证计数）
6. **码不发明**：stable_code 只能来自故障字典，seeder/提取器不得造码

## 九、读取 API（消费方视角）

| 端点 | 用途 |
|---|---|
| `GET /api/v1/anomalies?status=&domain=&q=&limit=&offset=` | 故障类型全字段清单（12 字段，含双等级/节点类型/状态/revision_id） |
| `GET /api/v1/lookup?alert_signature=` | 告警 → 异常候选（含 same_event_peers 归并提示） |
| `GET /api/v1/trace?anomaly_code=` | 因果链遍历（仅 causal 边）+ 关联标注（same_event/same_family） |
| `GET /api/v1/evidence?anomaly_code=` | 证据视图（fragment 回链原文） |
| `POST /api/v1/report` | 运行时反馈（confirm/reject，幂等） |

## 十、字典 266 码全量入库（2026-11-23 已落地）

- **路径**：字典提取 → `svc.Ingest` 正式通道（kind=alert_strategy），非 seeder 手编
- **实现**：`extractor.DictExtract`（markdown 正文表解析，按表头列名索引）+ `seeder.SeedDicts`（每域一个提取器实例）+ `cmd/seed` 接线（`OKB_KG_DIR` 可覆盖）
- **范围**：仅 anomaly_types + fragments + evidences；**不加因果边**（边需实证源）；全部 draft
- **入库结果**（MySQL，OKB_RESET 全量重灌）：268 码 = 266 字典全量（含闭卷考试补 2）+ 2 个演示专用合成码（与字典不重叠）；同码幂等合并 55（等级按仲裁链：声明只补空位）
- **等级纪律**（测试断言把守，`test/integration/dict_seed_test.go`）：WDM"（将调整）"留空；41 码（NPU 27+mtgpu 14）线上等级无源留空，**字典等级 2026-11-23 LLM draft 已补**（dbe/复位失败/掉卡→P1、趋势/降级/超时→P2、兜底/管理→P3，[~] 待人审，直接落字典走 Git PR 人审通道）；变体分级（P2/P1）不落节点单值；A/L/S 档换算按《等级映射-三域汇总》权威表
- ~~待评估问题~~（均已裁定）：kind=alert_strategy 维持（字典是策略池的声明源）；一次全入+前置修正生效；改版=新 content_hash 新版本，已升 curated 码由仲裁链保护（声明不覆盖实测）；双刻度并存维持（语义不同不可互校，API 文档标注跨域不可比）
