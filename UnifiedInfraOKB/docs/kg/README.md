# KG 知识资产目录（唯一权威源）

> 2026-11-23 起立此目录：**全部知识数据与元数据归此处**，旧 `UnifiedInfrastructureModel/` 的知识资产已迁入。代码引用一律指向本目录。

## 目录结构与数据血缘

```
docs/kg/
├── raw/                          第一层：原始观测（不可变原件）
│   ├── server/  cloudbee_strategies.json（926 条，S1-S4 刻度）
│   │            告警规则映射表.json（232 条，S 刻度+表达式）
│   ├── network/ netops_strategies.json（312 条，A 奇数五档）
│   │            fetch_netops_strategies.py + fetch_meta.json（批次登记）+ 重抓批次文件
├── adapters/ 三域 adapter（本体是资产、策略是视图；机械规则+unmapped 三桶+excluded）
│   ├── cloudbee_adapter.py 服务器 232 条表达式→alert_mappings（72% mapped）
│   ├── netops_adapter.py   网络 312 条策略名→alert_mappings（83% mapped；探活无带内/外标记等 19 条真歧义留 LLM/业务判别）
│   ├── dci_adapter.py      动环 74 条策略名→alert_mappings（96% mapped；2 条 dict_gap=冷机运行百分比【压缩遗漏候选】/CDU 开关机【待定项】）
│   └── dict_exam.py        闭卷考试（回归工具：字典是考生唯一输入，判别 adapter_gap/dict_gap）
│   （各域产物：raw/<域>/alert_mappings.json——Git 事实源，3b 全量入库后落库）
│   ├── dci/     dci_strategies.json（74 条，L1-L4）
│   └── <域>/fetch_meta.json + 抓取脚本 + 分析报告   元数据（来源/时间/方式）
├── 故障字典-服务器.md            第二层：人工定稿的领域词汇表（264 码：动环 52 / 网络 66 / 服务器 146，2026-11-23 机器对账）
├── 故障字典-网络.md              stable_code + 名称 + 双等级 + 处置建议
├── 故障字典-动环.md
├── 等级映射-三域汇总.md          S/L/A→P 权威映射 + §三换算（勿改）
│
├── 因果边清单-draft.md           第三层：关系种子（12 演示场景，seeder 原料）
├── 观测族与判别要点-draft.md      观测族分组+值域拆分+判别要点（adapter 匹配的自描述依据）
├── 跨域关联全景.md                判定序叙述版（诊断 graphs/ 的知识出处）
└── 故障字典-OKB入库流程说明.md    字典→OKB 字段映射与库结构（评估用）
```

## 各层职责（谁进 OKB 什么）

| 层 | 性质 | 进 OKB |
|---|---|---|
| raw 策略池 | 机器可读原始观测，**不可变原件** | alert_strategy source 的 fragments（证据锚）；alert_mappings 真值源 |
| 故障字典 | 人工定稿词汇表（raw 的加工品） | anomaly_types 全量（draft）+ 双等级 |
| 因果边清单 | 关系种子（demo 用，等工单实证替换） | causal_rules（现状维持） |
| 工单/告警事件（未来） | 实证源 | 印证计数→curated 升级 + severity 仲裁 |

## 纪律

1. stable_code 只能来自故障字典（或新字典修订），不得发明码
2. 字典码的证据回链锚到 raw JSON 的策略行（raw 是原件，字典是加工品）
3. 等级换算以《等级映射-三域汇总.md》为权威（S1→P0…S4→P3；A1→P0…A9→P4；L1→P0…L4→P3；字典等级 P0→P1、P1/P2→P2、P3/P4→P3）
4. raw 目录不修改不删除；字典修订 = 新版本分析报告 + 字典更新，raw 重抓取走 fetch_meta 登记的新批次
