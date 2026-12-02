package model

import "time"

// EdgeProposal 是线上关系之外的修订草稿；退回后重新提交创建新行，保留原审批记录。
type EdgeProposal struct {
	ID                  string `gorm:"primaryKey;size:36"`
	EdgeID              string `gorm:"size:36;not null;index"`
	BaseRevisionID      string `gorm:"size:36;not null"`
	Conditions          string `gorm:"type:text;not null"`
	TimeConstraints     string `gorm:"type:text;not null"`
	Reason              string `gorm:"size:512;not null"`
	Status              string `gorm:"size:16;not null"`
	ChangedBy           string `gorm:"size:128;not null"`
	ReviewedBy          string `gorm:"size:128"`
	ReviewReason        string `gorm:"size:512"`
	PublishedRevisionID string `gorm:"size:36"`
	CreatedAt           time.Time
	UpdatedAt           time.Time
}

// EdgeApprovalBatch 只在整批签发成功时存在；摘要绑定所审关系和基线。
type EdgeApprovalBatch struct {
	ID          string `gorm:"primaryKey;size:128"`
	RequestHash string `gorm:"size:64;not null"`
	ChangedBy   string `gorm:"size:128;not null"`
	ItemCount   int    `gorm:"not null"`
	CreatedAt   time.Time
}

// KnowledgeGap 知识空白上报：诊断运行发现"归一命中但无可用知识"（无因果出边等）
// 时登记的图覆盖缺口。AI/诊断只能上报与提案；闭环（补边入图）只能由专家签发完成。
// 幂等键：anomaly_code + diagnosis_ref（同一诊断对同一节点只记一条，不同诊断各记一条）。
type KnowledgeGap struct {
	ID          string `gorm:"primaryKey;size:36"`
	AnomalyCode string `gorm:"size:128;uniqueIndex:idx_knowledge_gap_unique"` // 空白所在节点 stable_code
	DiagnosisRef string `gorm:"size:128;uniqueIndex:idx_knowledge_gap_unique"` // 上报诊断引用（幂等键之一）
	Notes       string `gorm:"size:512"`              // 空白上下文说明（不含敏感信息）
	Status      string `gorm:"size:16;default:pending;index"` // pending / resolved（候选签发后自动闭环）
	CandidateID string `gorm:"size:36"`               // 解决该空白的新边候选（resolved 后回填）
	OperatorID  string `gorm:"size:128"`              // 服务端识别的上报主体
	CreatedAt   time.Time
	UpdatedAt   time.Time
}

// EdgeCandidate 新边候选：AI/诊断提议的"图中尚不存在的关系"完整草案。
// 候选不是边：专家 approve 后落 draft 边入图（revision 留痕），升 curated 仍走既有签发流
// ——两阶段签发，AI 提议永不停留在可发布状态。端点用 stable_code 表达（专家可读）。
// 悬空提案拒绝：源/目标节点必须已存在（节点级空白先走知识团队建节点，不在此通道）。
type EdgeCandidate struct {
	ID                  string    `gorm:"primaryKey;size:36"`
	SourceCode          string    `gorm:"size:128;index"` // 源节点 stable_code
	TargetCode          string    `gorm:"size:128;index"` // 目标节点 stable_code
	EdgeKind            EdgeKind  `gorm:"size:16;default:causal"`
	EdgeType            EdgeType  `gorm:"size:16"` // 仅 causal 边携带语义；same_event/same_family 留空
	Conditions          string    `gorm:"type:text"` // JSON []ConditionClause，可为空（无条件边）
	TimeConstraints     string    `gorm:"type:text"`
	Reason              string    `gorm:"size:512;not null"` // 提案依据（工单/运行实证出处说明）
	GapID               string    `gorm:"size:36;index"`     // 回指解决的知识空白（可空：非空白驱动的提案）
	Status              string    `gorm:"size:16;default:pending;index"` // pending / approved / rejected
	ProposedBy          string    `gorm:"size:128;not null"` // 服务端识别的提案主体
	ReviewedBy          string    `gorm:"size:128"`
	ReviewReason        string    `gorm:"size:512"`
	PublishedEdgeID     string    `gorm:"size:36"` // 签发后回填落图的 draft 边
	PublishedRevisionID string    `gorm:"size:36"` // 边出生修订（审计回链）
	CreatedAt           time.Time
	UpdatedAt           time.Time
}
