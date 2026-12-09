# UnifiedInfraBaseOKB — 基础故障知识库（重构基线 v0.1）

> 2026-12-02 立项。本目录是 `UnifiedInfraOKB` 的**重新设计**，不是它的下一个版本。
> 两者并存：OKB 保留既有资产与审计历史，BaseOKB 用于验证"抛开包袱"的建模结论。
> **BaseOKB 当前状态：L2 结构基线、规则标准化与只读管理服务已实现；无数据库，尚无真实事故验证。**

## 为什么重开一个目录

`UnifiedInfraOKB` 的 v2.1 模型在复现 XiHe（SIGCOMM '26，DOI 10.1145/3789240.3829145）时积累了四个建模错误。它们不是 bug，是**建模层面的错误**，打补丁只会让补丁本身成为新包袱：

| # | 错误 | 现状表现 | 本库的做法 |
|---|---|---|---|
| 1 | 单值函数用边表达 | 归属关系若做成 `edge_kind=rollup`，唯一性要靠额外检查维护 | 归属是**外键列**，唯一性由数据库保证 |
| 2 | 一张表装多种实体 | `anomaly_types` 靠 `node_kind` 区分 atomic/aggregate/placeholder/event；`causal_rules` 靠 `edge_kind` 装三种边 | 按**生命周期**分表：观测/知识/实例物理隔离 |
| 3 | 派生值落库 | `severity_online`+`severity_dict` 双刻度人工维护；`confidence` 与 `evidence_level` 语义重叠 | 派生值**不存储**，消费时计算 |
| 4 | 实例维度当知识维度 | `domain` 是节点属性 + 写进 code 命名；导致 8 组跨域同族标注 | type **无 domain**；作用域属实例层 |

第五个问题是**缺层**而非错层：现有模型没有实例层，导致印证计数只能人工记、可解释性三指标（SC/TC/KC）无数据可算。**压缩效果无法度量**是本库优先补齐实例层的原因。

## 四层模型

```
L0 观测层  observations           可变 · 高频 · 机器生成 · 可整表重灌
L1 映射层  observation_candidates 唯一允许歧义处（1:N，N≤4）
L2 知识层  anomaly_types          有界词表 · 低频 · PR 治理 · 无 domain 无 severity
           causal_edges           只有因果，别的语义不混进来
           type_discriminators    判别要点（原细码降为属性）
L3 实例层  incidents              运行时创建 · 可丢弃 · 不进 PR 治理
```

分层判据沿用 OKB 已拍板的一句话：**换一套监控系统，这句话还成立吗？** 成立 → L2；不成立 → L0/L1。
新增一条：**这个值能从别的值算出来吗？** 能 → 不建列。

## 与 UnifiedInfraOKB 的关系

- **不共享数据库**，不改 OKB 的迁移、表、代码。
- **复用 OKB 的知识原料**：`UnifiedInfraOKB/docs/kg/` 的 raw 策略池、三域故障字典、因果边清单是本库的输入，按只读方式引用，不修改。
- **继承 OKB 的证据纪律**：证据分级不事后提升、出处回链不可省略、AI 产出只能是 draft、印证按内容寻址去重。见 [AGENTS.md](AGENTS.md)。
- **不继承 OKB 的 schema**。

## BaseOKB 独立管理服务

在模块目录启动零依赖只读管理服务：

```bash
cd UnifiedInfraBaseOKB
python3 service/manage.py
```

打开 `http://127.0.0.1:18091`，可查看告警类型、故障场景与传播关系。服务直接读取本模块权威模型与规则 lineage，不依赖 UnifiedInfraOKB，也不写数据库。

API：

- `GET /healthz`
- `GET /api/baseokb/v1/types`
- `GET /api/baseokb/v1/rules`
- `GET /api/baseokb/v1/families`
- `GET /api/baseokb/v1/scenarios`
- `GET /api/baseokb/v1/relations`
- `GET /api/baseokb/v1/overview`

## MySQL snapshot 导入

创建或迁移独立 `baseokb` schema：

```bash
python3 tools/baseokb_mysql.py
```

固化当前结构基线为不可变 snapshot 并校验：

```bash
python3 tools/baseokb_snapshot_import.py --dry-run
```

导入 snapshot：

```bash
python3 tools/baseokb_snapshot_import.py --reuse-snapshot
```

当前使用独立 MySQL 数据库 `baseokb`，不复用 UnifiedInfraOKB。`snapshots/` 保存本地不可变导入快照和 manifest，不进 Git。

## 文档导航

| 文档 | 内容 |
|---|---|
| [00-设计总览](docs/design/00-设计总览.md) | 四条分层原则、压缩论据、度量口径 |
| [01-数据模型](docs/design/01-数据模型.md) | 四层表结构 DDL 草案与建列取舍 |
| [02-关系语义](docs/design/02-关系语义.md) | 三种一对多、邻居等价判据、一致性检查 |
| [03-对照迁移](docs/design/03-对照迁移.md) | 与 OKB 逐表对照、资产迁移路径、不迁清单 |
| [告警规则标准化](docs/development/alert-rule-normalization.md) | 三源接口直连抓取、规则标准化字段与运行方式 |
| [可视化](docs/diagrams/) | 分层架构图、实体关系图（独立 HTML） |
| [AGENTS.md](AGENTS.md) | 协作纪律、当前真实状态、推进顺序 |

## 边界（与 OKB 一致，不放宽）

- 不做诊断编排：L3 实例层只存事故图，不存会话状态、假设队列、编排进度。
- 不访问 CMDB / 拓扑接口，不修改 `UnifiedInfraTopology` 任何代码或 Schema。
- 不保存真实工单正文、生产数据、凭据。
- 知识概念不是具体资产：L2 不出现机柜号、IP、设备序列号。
