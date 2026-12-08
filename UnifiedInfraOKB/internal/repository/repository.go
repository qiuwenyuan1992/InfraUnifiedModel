// Package repository 管数据一致性：ID 生成、建表与各实体读写。
// 独立知识库连接（MySQL 生产 / 纯 Go SQLite 测试），不与拓扑库共享。
package repository

import (
	"crypto/rand"
	"encoding/hex"
	"errors"
	"fmt"
	"time"

	"gorm.io/gorm"
	"gorm.io/gorm/clause"

	"UnifiedInfraOKB/internal/model"
)

// ErrNotFound 实体不存在。
var ErrNotFound = errors.New("entity not found")

// ErrDuplicate 唯一键冲突（幂等场景由调用方区分）。
var ErrDuplicate = errors.New("duplicate entity")

// Store 仓储门面；所有方法均在调用方提供的事务或连接上执行。
type Store struct {
	DB *gorm.DB
}

// New 建表并返回仓储。AutoMigrate 仅用于开发与测试；生产 MySQL 使用 migrations 脚本后可跳过。
func New(db *gorm.DB, migrate bool) (*Store, error) {
	if migrate {
		if err := db.AutoMigrate(
			&model.Source{}, &model.SourceVersion{}, &model.ParsedVersion{}, &model.Fragment{},
			&model.AnomalyType{}, &model.AnomalyAlias{}, &model.CausalRule{}, &model.AlertMapping{},
			&model.UnmappedSignature{},
			&model.Evidence{}, &model.Revision{}, &model.Feedback{},
			&model.Scenario{}, &model.ScenarioNode{},
			&model.EdgeProposal{}, &model.EdgeApprovalBatch{},
			&model.BaseOKBType{}, &model.BaseOKBRuleMapping{}, &model.BaseOKBRelation{},
			&model.BaseOKBScenario{}, &model.BaseOKBScenarioRelation{},
		); err != nil {
			return nil, fmt.Errorf("automigrate: %w", err)
		}
	}
	return &Store{DB: db}, nil
}

// NewID 生成 16 字节随机 ID（32 位 hex）。
func NewID() string {
	b := make([]byte, 16)
	if _, err := rand.Read(b); err != nil {
		// crypto/rand 失败属系统级异常，直接 panic 由进程兜底
		panic(err)
	}
	return hex.EncodeToString(b)
}

func now() time.Time { return time.Now().UTC() }

// ---------- 不可变层 ----------

// CreateSource 登记数据源；internal_case 未过脱敏校验不得置 SensitivityCleared。
func (s *Store) CreateSource(src *model.Source) error {
	src.ID = NewID()
	src.CreatedAt = now()
	return s.DB.Create(src).Error
}

// GetSource 按 ID 读取来源。
func (s *Store) GetSource(id string) (*model.Source, error) {
	var src model.Source
	if err := s.DB.First(&src, "id = ?", id).Error; err != nil {
		if errors.Is(err, gorm.ErrRecordNotFound) {
			return nil, ErrNotFound
		}
		return nil, err
	}
	return &src, nil
}

// CreateSourceVersion 原件版本：内容寻址；同哈希幂等返回既有版本。
func (s *Store) CreateSourceVersion(sv *model.SourceVersion) error {
	var exist model.SourceVersion
	err := s.DB.Where("content_hash = ?", sv.ContentHash).First(&exist).Error
	if err == nil {
		*sv = exist
		return nil
	}
	if !errors.Is(err, gorm.ErrRecordNotFound) {
		return err
	}
	sv.ID = NewID()
	sv.CreatedAt = now()
	return s.DB.Create(sv).Error
}

// SourceVersionByHash 内容寻址查重：同哈希原件版本是否已存在。
// 印证的"独立性"以内容为准——同内容重复提交不得虚增印证计数。
func (s *Store) SourceVersionByHash(hash string) (*model.SourceVersion, error) {
	var sv model.SourceVersion
	err := s.DB.First(&sv, "content_hash = ?", hash).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	return &sv, nil
}

// CreateParsedVersion 解析版本：绑定固定原件版本。
func (s *Store) CreateParsedVersion(pv *model.ParsedVersion) error {
	pv.ID = NewID()
	pv.CreatedAt = now()
	return s.DB.Create(pv).Error
}

// CreateFragment 片段：绑定固定解析版本。
func (s *Store) CreateFragment(f *model.Fragment) error {
	f.ID = NewID()
	f.CreatedAt = now()
	return s.DB.Create(f).Error
}

// GetFragment 读取片段（evidence 回链用）。
func (s *Store) GetFragment(id string) (*model.Fragment, error) {
	var f model.Fragment
	if err := s.DB.First(&f, "id = ?", id).Error; err != nil {
		if errors.Is(err, gorm.ErrRecordNotFound) {
			return nil, ErrNotFound
		}
		return nil, err
	}
	return &f, nil
}

// ---------- 图谱层 ----------

// GetOrCreateAnomaly 按 stable_code 幂等建节点，返回节点与是否新建。
// v2.1 字段（domain/severity/node_kind/clock_hint）由调用方在接纳时仲裁落档（service 层）。
func (s *Store) GetOrCreateAnomaly(a *model.AnomalyType) (bool, error) {
	var exist model.AnomalyType
	err := s.DB.Where("stable_code = ?", a.StableCode).First(&exist).Error
	if err == nil {
		*a = exist
		return false, nil
	}
	if !errors.Is(err, gorm.ErrRecordNotFound) {
		return false, err
	}
	a.ID = NewID()
	ts := now()
	a.CreatedAt, a.UpdatedAt = ts, ts
	if a.Status == "" {
		a.Status = model.StatusDraft
	}
	if a.NodeKind == "" {
		a.NodeKind = model.NodeKindAtomic
	}
	if err := s.DB.Create(a).Error; err != nil {
		return false, err
	}
	return true, nil
}

// UpdateAnomaly 更新节点（v2.1 仲裁回写等级/类型/时钟用）；修订由 service 层追加。
func (s *Store) UpdateAnomaly(a *model.AnomalyType) error {
	a.UpdatedAt = now()
	return s.DB.Save(a).Error
}

// GetAnomalyByCode / GetAnomalyByID 节点读取。
func (s *Store) GetAnomalyByCode(code string) (*model.AnomalyType, error) {
	return s.getAnomaly("stable_code = ?", code)
}

func (s *Store) GetAnomalyByID(id string) (*model.AnomalyType, error) {
	return s.getAnomaly("id = ?", id)
}

func (s *Store) getAnomaly(where string, arg string) (*model.AnomalyType, error) {
	var a model.AnomalyType
	if err := s.DB.First(&a, where, arg).Error; err != nil {
		if errors.Is(err, gorm.ErrRecordNotFound) {
			return nil, ErrNotFound
		}
		return nil, err
	}
	return &a, nil
}

// SearchAnomalies 名称/别名模糊检索（专家界面与对齐建议用）。
func (s *Store) SearchAnomalies(keyword string, limit int) ([]model.AnomalyType, error) {
	if limit <= 0 {
		limit = 20
	}
	var list []model.AnomalyType
	err := s.DB.Where("name LIKE ? OR stable_code LIKE ?", "%"+keyword+"%", "%"+keyword+"%").
		Limit(limit).Find(&list).Error
	return list, err
}

// ListAllAnomalies 全部异常节点（图谱可视化视图用）。
func (s *Store) ListAllAnomalies(limit int) ([]model.AnomalyType, error) {
	if limit <= 0 {
		limit = 500
	}
	var list []model.AnomalyType
	err := s.DB.Limit(limit).Find(&list).Error
	return list, err
}

// ListAllCausalRules 全部因果边（图谱可视化视图用）。
func (s *Store) ListAllCausalRules(limit int) ([]model.CausalRule, error) {
	if limit <= 0 {
		limit = 1000
	}
	var list []model.CausalRule
	err := s.DB.Limit(limit).Find(&list).Error
	return list, err
}

// ListAnomaliesPage 异常节点分页列表（知识清单用）；status/q 可选过滤。
func (s *Store) ListAnomaliesPage(status model.KnowledgeStatus, q string, limit, offset int) ([]model.AnomalyType, int64, error) {
	tx := s.DB.Model(&model.AnomalyType{})
	if status != "" {
		tx = tx.Where("status = ?", status)
	}
	if q != "" {
		tx = tx.Where("stable_code LIKE ? OR name LIKE ?", "%"+q+"%", "%"+q+"%")
	}
	var total int64
	if err := tx.Count(&total).Error; err != nil {
		return nil, 0, err
	}
	var list []model.AnomalyType
	err := tx.Order("updated_at DESC").Limit(limit).Offset(offset).Find(&list).Error
	return list, total, err
}

// ListAnomaliesFiltered 故障类型分页列表（/api/v1/anomalies 用）：
// 在 ListAnomaliesPage 基础上增加 domain 精确过滤；status/q 可选。
func (s *Store) ListAnomaliesFiltered(status model.KnowledgeStatus, domain, q string, limit, offset int) ([]model.AnomalyType, int64, error) {
	tx := s.DB.Model(&model.AnomalyType{})
	if status != "" {
		tx = tx.Where("status = ?", status)
	}
	if domain != "" {
		tx = tx.Where("domain = ?", domain)
	}
	if q != "" {
		tx = tx.Where("stable_code LIKE ? OR name LIKE ?", "%"+q+"%", "%"+q+"%")
	}
	var total int64
	if err := tx.Count(&total).Error; err != nil {
		return nil, 0, err
	}
	var list []model.AnomalyType
	err := tx.Order("updated_at DESC").Limit(limit).Offset(offset).Find(&list).Error
	return list, total, err
}

// ListRulesPage 因果边分页列表（知识清单用）；status/q 可选过滤。
func (s *Store) ListRulesPage(status model.KnowledgeStatus, q string, limit, offset int) ([]model.CausalRule, int64, error) {
	tx := s.DB.Model(&model.CausalRule{})
	if status != "" {
		tx = tx.Where("status = ?", status)
	}
	if q != "" {
		tx = tx.Where("source_anomaly_id LIKE ? OR target_anomaly_id LIKE ?", "%"+q+"%", "%"+q+"%")
	}
	var total int64
	if err := tx.Count(&total).Error; err != nil {
		return nil, 0, err
	}
	var list []model.CausalRule
	err := tx.Order("updated_at DESC").Limit(limit).Offset(offset).Find(&list).Error
	return list, total, err
}

// ListMappingsPage 告警映射分页列表（知识清单用）；status/q 可选过滤。
func (s *Store) ListMappingsPage(status model.KnowledgeStatus, q string, limit, offset int) ([]model.AlertMapping, int64, error) {
	tx := s.DB.Model(&model.AlertMapping{})
	if status != "" {
		tx = tx.Where("status = ?", status)
	}
	if q != "" {
		tx = tx.Where("alert_signature LIKE ?", "%"+q+"%")
	}
	var total int64
	if err := tx.Count(&total).Error; err != nil {
		return nil, 0, err
	}
	var list []model.AlertMapping
	err := tx.Order("updated_at DESC").Limit(limit).Offset(offset).Find(&list).Error
	return list, total, err
}

// CreateAlias 厂商别名登记（AI 建议）；ConfirmAlias 人工确认后才参与对齐。
func (s *Store) CreateAlias(al *model.AnomalyAlias) error {
	al.ID = NewID()
	al.CreatedAt = now()
	return s.DB.Create(al).Error
}

func (s *Store) ConfirmAlias(id string) error {
	res := s.DB.Model(&model.AnomalyAlias{}).Where("id = ?", id).Update("confirmed", true)
	if res.Error != nil {
		return res.Error
	}
	if res.RowsAffected == 0 {
		return ErrNotFound
	}
	return nil
}

// GetOrCreateCausalRule 幂等建边，返回边与是否新建。
// 幂等键：causal 边 =（源,目标,边类型,根因挂靠）；非因果边（same_event/same_family）= 无向节点对
// ——同一物理事件两侧观测与同族对比没有方向语义，反向断言命中同一条边。
// 同一对节点可并存多条不同语义的边（如 trigger + mitigate）；
// 同语义同对节点也可并存不同根因挂靠的 mitigate 边（"换模块·根因=老化" 与 "换模块·无条件"）。
func (s *Store) GetOrCreateCausalRule(r *model.CausalRule) (bool, error) {
	if r.EdgeKind == "" {
		r.EdgeKind = model.EdgeKindCausal
	}
	if r.EdgeType == "" && r.EdgeKind == model.EdgeKindCausal {
		r.EdgeType = model.EdgeTrigger
	}
	via := ""
	if r.MitigatedViaRootCause != nil {
		via = *r.MitigatedViaRootCause
	}
	var exist model.CausalRule
	var err error
	if r.EdgeKind == model.EdgeKindCausal {
		// 因果边有向：方向即语义（A→B ≠ B→A）
		err = s.DB.Where("source_anomaly_id = ? AND target_anomaly_id = ? AND edge_kind = 'causal' AND edge_type = ? AND COALESCE(mitigated_via_root_cause, '') = ?",
			r.SourceAnomalyID, r.TargetAnomalyID, r.EdgeType, via).First(&exist).Error
	} else {
		// 非因果关联无向：正反向命中同一条边，避免同一事件两侧重复建边
		err = s.DB.Where("edge_kind = ? AND ((source_anomaly_id = ? AND target_anomaly_id = ?) OR (source_anomaly_id = ? AND target_anomaly_id = ?))",
			r.EdgeKind, r.SourceAnomalyID, r.TargetAnomalyID, r.TargetAnomalyID, r.SourceAnomalyID).First(&exist).Error
	}
	if err == nil {
		*r = exist
		return false, nil
	}
	if !errors.Is(err, gorm.ErrRecordNotFound) {
		return false, err
	}
	r.ID = NewID()
	ts := now()
	r.CreatedAt, r.UpdatedAt = ts, ts
	if r.Status == "" {
		r.Status = model.StatusDraft
	}
	if err := s.DB.Create(r).Error; err != nil {
		return false, err
	}
	return true, nil
}

// GetCausalRule 边读取。
func (s *Store) GetCausalRule(id string) (*model.CausalRule, error) {
	var r model.CausalRule
	if err := s.DB.First(&r, "id = ?", id).Error; err != nil {
		if errors.Is(err, gorm.ErrRecordNotFound) {
			return nil, ErrNotFound
		}
		return nil, err
	}
	return &r, nil
}

// UpdateCausalRule 更新边（置信度/状态/复核标记/当前修订）；修订由 service 层追加。
func (s *Store) UpdateCausalRule(r *model.CausalRule) error {
	r.UpdatedAt = now()
	// 旧流程读取后若发生治理签发，禁止整行 Save 将线上关系覆盖回旧版。
	q := s.DB.Model(r).Where("COALESCE(current_revision_id, '') = ?", r.CurrentRevisionID).Select("*").Updates(r)
	if q.Error != nil {
		return q.Error
	}
	if q.RowsAffected == 0 {
		// MySQL 默认只统计发生变更的行，时间精度低的旧表可能出现空更新。
		var n int64
		if err := s.DB.Model(&model.CausalRule{}).Where("id = ? AND COALESCE(current_revision_id, '') = ?", r.ID, r.CurrentRevisionID).Count(&n).Error; err != nil {
			return err
		}
		if n == 0 {
			return ErrGovernanceConflict
		}
	}
	return nil
}

// ListEdgesFrom 遍历：取某节点的出边（trace BFS / 处置查询用）。
// v2.1：只返回 causal 边——same_event/same_family 不参与因果遍历（语义见 api-boundaries）。
// status/edgeType 为空串时不过滤；draft 是否入结果由 service 决定。
func (s *Store) ListEdgesFrom(anomalyID string, status model.KnowledgeStatus, edgeType model.EdgeType) ([]model.CausalRule, error) {
	q := s.DB.Where("source_anomaly_id = ? AND edge_kind = ?", anomalyID, model.EdgeKindCausal)
	if status != "" {
		q = q.Where("status = ?", status)
	}
	if edgeType != "" {
		q = q.Where("edge_type = ?", edgeType)
	}
	var list []model.CausalRule
	err := q.Find(&list).Error
	return list, err
}

// ListRelations v2.1 非因果关联边：按 edge_kind（same_event/same_family）取节点任一端的关联边。
// status 为空串时不过滤；供 lookup 的 peers 标注与 trace 的 relations 区使用。
func (s *Store) ListRelations(anomalyID string, kind model.EdgeKind, status model.KnowledgeStatus) ([]model.CausalRule, error) {
	q := s.DB.Where("edge_kind = ? AND (source_anomaly_id = ? OR target_anomaly_id = ?)", kind, anomalyID, anomalyID)
	if status != "" {
		q = q.Where("status = ?", status)
	}
	var list []model.CausalRule
	err := q.Find(&list).Error
	return list, err
}

// MitigationsFor 处置查询：指向某异常的全部 mitigate 入边（手段 → 被缓解异常）。
// v2.1：只查 causal 边（mitigate 语义仅对因果边有意义）。
// rootCauseID 非空时只返回"无条件适用"或"挂靠该根因"的边（根因挂靠过滤）。
func (s *Store) MitigationsFor(anomalyID, rootCauseID string, status model.KnowledgeStatus) ([]model.CausalRule, error) {
	q := s.DB.Where("target_anomaly_id = ? AND edge_kind = ? AND edge_type = ?", anomalyID, model.EdgeKindCausal, model.EdgeMitigate)
	if rootCauseID != "" {
		q = q.Where("mitigated_via_root_cause IS NULL OR mitigated_via_root_cause = ?", rootCauseID)
	}
	if status != "" {
		q = q.Where("status = ?", status)
	}
	var list []model.CausalRule
	err := q.Find(&list).Error
	return list, err
}

// IndicationsFrom indicate 正查：根因异常 → 全部症状边（"A 发生时会看到什么"）。
// v2.1：只查 causal 边。
func (s *Store) IndicationsFrom(anomalyID string, status model.KnowledgeStatus) ([]model.CausalRule, error) {
	q := s.DB.Where("source_anomaly_id = ? AND edge_kind = ? AND edge_type = ?", anomalyID, model.EdgeKindCausal, model.EdgeIndicate)
	if status != "" {
		q = q.Where("status = ?", status)
	}
	var list []model.CausalRule
	err := q.Find(&list).Error
	return list, err
}

// IndicationsFor indicate 反查：症状异常 ← 全部指示边（"看到 B 说明可能是什么"）。
// 诊断核心：由观测症状反推候选根因集合。v2.1：只查 causal 边。
func (s *Store) IndicationsFor(symptomAnomalyID string, status model.KnowledgeStatus) ([]model.CausalRule, error) {
	q := s.DB.Where("target_anomaly_id = ? AND edge_kind = ? AND edge_type = ?", symptomAnomalyID, model.EdgeKindCausal, model.EdgeIndicate)
	if status != "" {
		q = q.Where("status = ?", status)
	}
	var list []model.CausalRule
	err := q.Find(&list).Error
	return list, err
}

// GetOrCreateAlertMapping 按（signature,anomaly）幂等建入口。
func (s *Store) GetOrCreateAlertMapping(m *model.AlertMapping) (bool, error) {
	var exist model.AlertMapping
	err := s.DB.Where("alert_signature = ? AND anomaly_id = ?", m.AlertSignature, m.AnomalyID).First(&exist).Error
	if err == nil {
		*m = exist
		return false, nil
	}
	if !errors.Is(err, gorm.ErrRecordNotFound) {
		return false, err
	}
	m.ID = NewID()
	ts := now()
	m.CreatedAt, m.UpdatedAt = ts, ts
	if m.Status == "" {
		m.Status = model.StatusDraft
	}
	if err := s.DB.Create(m).Error; err != nil {
		return false, err
	}
	return true, nil
}

// UpdateAlertMapping 更新映射（印证计数升级状态）。
func (s *Store) UpdateAlertMapping(m *model.AlertMapping) error {
	m.UpdatedAt = now()
	return s.DB.Save(m).Error
}

// GetOrCreateUnmapped 3b 隔离队列幂等入队（domain+strategy_ref 唯一）。
func (s *Store) GetOrCreateUnmapped(u *model.UnmappedSignature) (bool, error) {
	var exist model.UnmappedSignature
	err := s.DB.Where("domain = ? AND strategy_ref = ?", u.Domain, u.StrategyRef).First(&exist).Error
	if err == nil {
		// 队列镜像当前产物：pending 行随产物刷新（桶/签名/原因/版本漂移即更新）；resolved 行人工裁决留痕不动
		if exist.Status == "pending" &&
			(exist.Bucket != u.Bucket || exist.Signature != u.Signature || exist.Reason != u.Reason || exist.AdapterVersion != u.AdapterVersion) {
			exist.Bucket, exist.Signature, exist.Reason, exist.AdapterVersion = u.Bucket, u.Signature, u.Reason, u.AdapterVersion
			exist.UpdatedAt = now()
			if err := s.DB.Save(&exist).Error; err != nil {
				return false, err
			}
		}
		*u = exist
		return false, nil
	}
	if !errors.Is(err, gorm.ErrRecordNotFound) {
		return false, err
	}
	u.ID = NewID()
	ts := now()
	u.CreatedAt, u.UpdatedAt = ts, ts
	if u.Status == "" {
		u.Status = "pending"
	}
	if err := s.DB.Create(u).Error; err != nil {
		return false, err
	}
	return true, nil
}

// MappingCount 映射总数（测试对账）。
func (s *Store) MappingCount() (int64, error) {
	var n int64
	err := s.DB.Model(&model.AlertMapping{}).Count(&n).Error
	return n, err
}

// ReconcileUnmapped 队列对账：隔离队列镜像当前 adapter 产物——pending 行若已不在
// 当前产物的 unmapped 集（已映射成功或策略已离开策略池）则删除；resolved 行是
// 人工裁决留痕，一律保留。幂等：重跑删除 0 行。返回删除条数。
func (s *Store) ReconcileUnmapped(domain string, keep map[string]bool) (int64, error) {
	var rows []model.UnmappedSignature
	if err := s.DB.Where("domain = ? AND status = ?", domain, "pending").Find(&rows).Error; err != nil {
		return 0, err
	}
	var n int64
	for _, r := range rows {
		if keep[r.StrategyRef] {
			continue
		}
		if err := s.DB.Delete(&r).Error; err != nil {
			return n, err
		}
		n++
	}
	return n, nil
}

// UnmappedCount 隔离队列总数（测试对账）。
func (s *Store) UnmappedCount() (int64, error) {
	var n int64
	err := s.DB.Model(&model.UnmappedSignature{}).Count(&n).Error
	return n, err
}

// ListMappingsByAlert lookup 入口（旧式单串/拼接键）：signature → 候选异常映射。
func (s *Store) ListMappingsByAlert(signature string, status model.KnowledgeStatus) ([]model.AlertMapping, error) {
	q := s.DB.Where("alert_signature = ?", signature)
	if status != "" {
		q = q.Where("status = ?", status)
	}
	var list []model.AlertMapping
	err := q.Find(&list).Error
	return list, err
}

// ListMappingsByStructured v2.1 结构化 signature 查询：domain + channel + sig_key → 候选映射。
func (s *Store) ListMappingsByStructured(domain, channel, sigKey string, status model.KnowledgeStatus) ([]model.AlertMapping, error) {
	q := s.DB.Where("domain = ? AND channel = ? AND sig_key = ?", domain, channel, sigKey)
	if status != "" {
		q = q.Where("status = ?", status)
	}
	var list []model.AlertMapping
	err := q.Find(&list).Error
	return list, err
}

// ---------- 证据与修订层 ----------

// AddEvidence 追加证据记录（不覆盖）；返回该实体的独立来源印证计数。
// 印证计数按 SourceID 去重——同一工单多条断言只算一次支撑。
func (s *Store) AddEvidence(ev *model.Evidence) (int, error) {
	ev.ID = NewID()
	ev.CreatedAt = now()
	if err := s.DB.Create(ev).Error; err != nil {
		return 0, err
	}
	return s.CountDistinctSupport(ev.EntityType, ev.EntityID)
}

// CountDistinctSupport 统计实体证据的独立来源数。
func (s *Store) CountDistinctSupport(et model.EntityType, entityID string) (int, error) {
	var n int64
	err := s.DB.Model(&model.Evidence{}).
		Where("entity_type = ? AND entity_id = ?", et, entityID).
		Distinct("source_id").Count(&n).Error
	return int(n), err
}

// ListEvidenceByEntity 实体的全部证据（evidence 原语用）。
func (s *Store) ListEvidenceByEntity(et model.EntityType, entityID string) ([]model.Evidence, error) {
	var list []model.Evidence
	err := s.DB.Where("entity_type = ? AND entity_id = ?", et, entityID).Find(&list).Error
	return list, err
}

// AppendRevision 追加式修订：插入新行，不覆盖旧行；返回修订 ID。
func (s *Store) AppendRevision(rev *model.Revision) error {
	rev.ID = NewID()
	rev.CreatedAt = now()
	return s.DB.Create(rev).Error
}

// LatestRevision 实体当前修订（钉 revision_id 用）。
func (s *Store) LatestRevision(et model.EntityType, entityID string) (*model.Revision, error) {
	var rev model.Revision
	q := s.DB.Where("entity_type = ? AND entity_id = ?", et, entityID).Order("created_at DESC")
	if et == model.EntityCausalRule {
		q = edgeRevisionHeads(s.DB, entityID)
	}
	err := q.First(&rev).Error
	if err != nil {
		if errors.Is(err, gorm.ErrRecordNotFound) {
			return nil, ErrNotFound
		}
		return nil, err
	}
	return &rev, nil
}

// AddFeedback 反馈飞轮入口：diagnosis_ref+edge 唯一索引保证幂等。
// 返回 ErrDuplicate 表示重复上报，不重复计数。
func (s *Store) AddFeedback(fb *model.Feedback) error {
	fb.ID = NewID()
	fb.CreatedAt = now()
	res := s.DB.Clauses(clause.OnConflict{DoNothing: true}).Create(fb)
	if res.Error != nil {
		return res.Error
	}
	// 冲突被 DoNothing 跳过时 RowsAffected=0，即重复上报
	if res.RowsAffected == 0 {
		return ErrDuplicate
	}
	return nil
}

// ListFeedbackByEdge 边的反馈历史（置信度回写与复核队列用）。
func (s *Store) ListFeedbackByEdge(edgeID string) ([]model.Feedback, error) {
	var list []model.Feedback
	err := s.DB.Where("edge_id = ?", edgeID).Find(&list).Error
	return list, err
}

// ListReviewFlagged 复核队列：被否决降级后待人工复核的边。
func (s *Store) ListReviewFlagged(limit int) ([]model.CausalRule, error) {
	if limit <= 0 {
		limit = 50
	}
	var list []model.CausalRule
	err := s.DB.Where("review_flagged = ?", true).Limit(limit).Find(&list).Error
	return list, err
}

// ---------- 场景 ----------

// UpsertScenario 保留场景 ID 和成员；只有元数据变化才更新。
func (s *Store) UpsertScenario(sc *model.Scenario) (bool, error) {
	var exist model.Scenario
	err := s.DB.Where("code = ?", sc.Code).First(&exist).Error
	if err == nil {
		if sc.Name != exist.Name || sc.Domain != exist.Domain || sc.Description != exist.Description {
			exist.Name, exist.Domain, exist.Description = sc.Name, sc.Domain, sc.Description
			exist.UpdatedAt = now()
			if err := s.DB.Model(&exist).Select("Name", "Domain", "Description", "UpdatedAt").Updates(&exist).Error; err != nil {
				return false, err
			}
		}
		*sc = exist
		return false, nil
	}
	if !errors.Is(err, gorm.ErrRecordNotFound) {
		return false, err
	}
	sc.ID = NewID()
	ts := now()
	sc.CreatedAt, sc.UpdatedAt = ts, ts
	if err := s.DB.Create(sc).Error; err != nil {
		return false, err
	}
	return true, nil
}

// ListScenarios 全部场景（卡片视图用）。
func (s *Store) ListScenarios() ([]model.Scenario, error) {
	var list []model.Scenario
	err := s.DB.Order("domain ASC, code ASC").Find(&list).Error
	return list, err
}

// GetScenarioByCode 按 code 取场景。
func (s *Store) GetScenarioByCode(code string) (*model.Scenario, error) {
	var sc model.Scenario
	if err := s.DB.First(&sc, "code = ?", code).Error; err != nil {
		if errors.Is(err, gorm.ErrRecordNotFound) {
			return nil, ErrNotFound
		}
		return nil, err
	}
	return &sc, nil
}

// AddScenarioNode 场景成员指派（幂等：唯一索引 + 冲突忽略）。
func (s *Store) AddScenarioNode(scenarioID, anomalyID string) error {
	sn := model.ScenarioNode{ID: NewID(), ScenarioID: scenarioID, AnomalyID: anomalyID, CreatedAt: now()}
	if err := s.DB.Clauses(clause.OnConflict{DoNothing: true}).Create(&sn).Error; err != nil {
		return err
	}
	return nil
}

// ListScenarioNodes 场景成员（含异常信息由 service 组装）。
func (s *Store) ListScenarioNodes(scenarioID string) ([]model.ScenarioNode, error) {
	var list []model.ScenarioNode
	err := s.DB.Where("scenario_id = ?", scenarioID).Find(&list).Error
	return list, err
}
