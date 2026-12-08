package model

import "time"

// BaseOKB 投影层：UnifiedInfraBaseOKB 是权威结构源，OKB 只保存可重复导入的管理投影。
// 这些表不参与 lookup/trace 主链路；导出与界面消费都从 BaseOKB 原始 ID 回链。

type BaseOKBType struct {
	ID                   string `gorm:"primaryKey;size:36"`
	L2Type               string `gorm:"size:128;uniqueIndex"`
	L2Name               string `gorm:"size:256"`
	Status               string `gorm:"size:16"`
	EvidenceBasis        string `gorm:"size:32"`
	IncidentSupportCount int
	CandidateCount       int
	RuleCount            int
	EnabledCount         int
	Domains              string `gorm:"size:64;index"`
	PrimaryDomain        string `gorm:"size:32;index"`
	SourceRowID          string `gorm:"size:128"`
	CreatedAt            time.Time
	UpdatedAt            time.Time
}

func (r *BaseOKBType) GetBaseOKBID() string { return r.L2Type }

type BaseOKBRuleMapping struct {
	ID                 string `gorm:"primaryKey;size:36"`
	RecordUID          string `gorm:"size:128;uniqueIndex"`
	SourceRuleID       string `gorm:"size:64;index"`
	RuleName           string `gorm:"size:256"`
	Domain             string `gorm:"size:32;index"`
	Channel            string `gorm:"size:64"`
	Enabled            bool
	CandidateFaultType string `gorm:"size:256"`
	FamilyType         string `gorm:"size:256"`
	L2Type             string `gorm:"size:128;index"`
	BaseOKBTypeID      string `gorm:"size:36;index"`
	RawRef             string `gorm:"size:512"`
	SourceRowID        string `gorm:"size:128"`
	CreatedAt          time.Time
	UpdatedAt          time.Time
}

func (r *BaseOKBRuleMapping) GetBaseOKBID() string { return r.RecordUID }

type BaseOKBRelation struct {
	ID                     string `gorm:"primaryKey;size:36"`
	RelationID             string `gorm:"size:128;uniqueIndex"`
	RelationType           string `gorm:"size:16;index"`
	Traversable            bool
	FromType               string `gorm:"size:128;index"`
	ToType                 string `gorm:"size:128;index"`
	BaseOKBFromTypeID      string `gorm:"size:36;index"`
	BaseOKBToTypeID        string `gorm:"size:36;index"`
	Conditions             string `gorm:"type:text"`
	PropagationKind        string `gorm:"size:32;index"`
	FromObjectDomain       string `gorm:"size:64"`
	ToObjectDomain         string `gorm:"size:64"`
	CrossDomainReviewBasis string `gorm:"size:512"`
	EvidenceBasis          string `gorm:"size:32"`
	IncidentSupportCount   int
	SourceRowID            string `gorm:"size:128"`
	CreatedAt              time.Time
	UpdatedAt              time.Time
}

func (r *BaseOKBRelation) GetBaseOKBID() string { return r.RelationID }

type BaseOKBScenario struct {
	ID          string `gorm:"primaryKey;size:36"`
	ScenarioID  string `gorm:"size:128;uniqueIndex"`
	Name        string `gorm:"size:256"`
	Domain      string `gorm:"size:32;index"`
	Description string `gorm:"size:512"`
	SourceRowID string `gorm:"size:128"`
	CreatedAt   time.Time
	UpdatedAt   time.Time
}

func (r *BaseOKBScenario) GetBaseOKBID() string { return r.ScenarioID }

type BaseOKBScenarioRelation struct {
	ID                string `gorm:"primaryKey;size:36"`
	BaseOKBScenarioID string `gorm:"size:36;uniqueIndex:idx_baseokb_scenario_relation"`
	BaseOKBRelationID string `gorm:"size:36;uniqueIndex:idx_baseokb_scenario_relation"`
	CreatedAt         time.Time
}
