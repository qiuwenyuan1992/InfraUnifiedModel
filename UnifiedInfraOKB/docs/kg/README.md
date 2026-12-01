# KG 知识资产目录（唯一权威源）

> 2026-11-23 起立此目录：**全部知识数据与元数据归此处**，旧 `UnifiedInfrastructureModel/` 的知识资产已迁入。代码引用一律指向本目录。

## 架构原则：本体是资产，策略是视图（2026-11-23 拍板，勿倒退）

- **本体**（`故障字典-*.md` 的 stable_code + `因果边清单` 的边）：描述"机房里什么会导致什么"的物理事实，跨监控系统稳定，人工 PR 精修，慢变量。
- **视图**（raw 策略池 + adapters 产出的 alert_mappings）：描述"某套系统恰好怎么观测它"，随监控系统更换而失效，机器生成可整表重灌，快变量。
- **换监控系统 = 换 adapter + 重灌映射表，本体不动。** 判断标准一句话：换一套监控系统，这句话还成立吗？成立→本体；不成立→视图。
- **据此裁定**（勿再翻烧饼）：
  - `observation_groups` **不建表、不加列**——族结构由《观测族与判别要点》文件承载（含机器可读 YAML 块，seeder/adapter 可解析）
  - `anomaly_types` 全量入库时落 **discriminator 一列**（成族码的判别要点，跨族邻接分界同住此列）——这是唯一新增列
  - 值域分派（如 XID 拆位）是 adapter 内部实现，不进库不进字典
  - strategy→code 生成期血缘不建二部图，docs 侧一次性审计
  - 监控通道自身故障（SNMP/NQA/syslog/BMC/CDU 通讯）标 node_kind=monitoring 语义，不进因果主图

## 目录结构与数据血缘

```
docs/kg/
├── raw/                          第一层：原始观测（不可变原件）
│   ├── server/  cloudbee_strategies.json（926 条，S1-S4 刻度）
│   │            告警规则映射表.json（232 条，S 刻度+表达式）
│   │            alert_mappings.json（cloudbee adapter 产物，Git 事实源）
│   ├── network/ netops_strategies.json（312 条，A 奇数五档）
│   │            fetch_netops_strategies.py + fetch_meta.json（批次登记）+ 重抓批次文件
│   │            alert_mappings.json（netops adapter 产物）
│   ├── dci/     dci_strategies.json（74 条，L1-L4）+ alert_mappings.json（dci adapter 产物）
│   └── <域>/fetch_meta.json + 抓取脚本 + 分析报告   元数据（来源/时间/方式）
├── adapters/ 三域 adapter（本体是资产、策略是视图；机械规则+unmapped 三桶+excluded）
│   ├── cloudbee_adapter.py 服务器 232 条表达式→alert_mappings（v3 93% mapped；补码 NVSwitch/MLUlink 转规则；寿命/盘保护态 14 条 excluded）
│   ├── netops_adapter.py   网络 312 条策略名→alert_mappings（84% mapped；探活 7+IB 1 真歧义留隔离，专线观察类 8 条 excluded——2026-12-01 拍板不建码）
│   ├── dci_adapter.py      动环 74 条策略名→alert_mappings（96% mapped；2 条 dict_gap=冷机运行百分比【压缩遗漏候选】/CDU 开关机【待定项】）
│   ├── dict_exam.py        闭卷考试（回归工具：字典是考生唯一输入，判别 adapter_gap/dict_gap；模型输出落 /tmp 不进 Git）
│   ├── 闭卷考试报告-2026-11-23.md  考试结论（46 条确认→规则 v2、18 条 dict_gap 人工复核清单）
│   └── 闭卷考试报告-网络域-2026-12-01.md  网络域考试结论（3 条确认→burst-surge 规则、16 条无补码建议）
├── 故障字典-服务器.md            第二层：人工定稿的领域词汇表（266 码：动环 52 / 网络 66 / 服务器 148，2026-11-23 机器对账+闭卷考试补 2）
├── 故障字典-网络.md              stable_code + 名称 + 双等级 + 处置建议
├── 故障字典-动环.md
├── 等级映射-三域汇总.md          S/L/A→P 权威映射 + §三换算（勿改）
│
├── 因果边清单-draft.md           第三层：关系种子（12 演示场景，seeder 原料）
├── 观测族与判别要点-draft.md      观测族分组+值域拆分+判别要点（adapter 匹配的自描述依据；含 YAML 块供 seeder 机器读取）
├── 跨域关联全景.md                判定序叙述版（诊断 graphs/ 的知识出处）
└── 故障字典-OKB入库流程说明.md    字典→OKB 字段映射与库结构（评估用）
```

## 各层职责（谁进 OKB 什么）

| 层 | 性质 | 进 OKB |
|---|---|---|
| raw 策略池 | 机器可读原始观测，**不可变原件** | alert_strategy source 的 fragments（证据锚）；alert_mappings 真值源 |
| 故障字典 | 人工定稿词汇表（raw 的加工品） | anomaly_types 全量（draft）+ 双等级 + discriminator（成族码） |
| 因果边清单 | 关系种子（demo 用，等工单实证替换） | causal_rules（现状维持） |
| alert_mappings.json | adapter 产物（视图，可整表重灌） | **已落地（2026-11-23 3b）**：548 映射挂 anomaly_id + adapter_version 落库；unmapped 三桶 14 条进隔离队列 `unmapped_signatures`（excluded 不入队；2026-12-01 拍板处置 24 条出队：补码转规则 2+寿命/保护态/专线观察 excluded 22，队列对账镜像产物）；私码硬约束整体报错 |
| 工单/告警事件（未来） | 实证源 | 印证计数→curated 升级 + severity 仲裁 |

## 纪律

1. stable_code 只能来自故障字典（或新字典修订），不得发明码
2. 字典码的证据回链锚到 raw JSON 的策略行（raw 是原件，字典是加工品）
3. 等级换算以《等级映射-三域汇总.md》为权威（S1→P0…S4→P3；A1→P0…A9→P4；L1→P0…L4→P3；字典等级 P0→P1、P1/P2→P2、P3/P4→P3）
4. raw 目录不修改不删除；字典修订 = 新版本分析报告 + 字典更新，raw 重抓取走 fetch_meta 登记的新批次
