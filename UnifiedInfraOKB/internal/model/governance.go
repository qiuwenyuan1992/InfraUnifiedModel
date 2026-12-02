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
