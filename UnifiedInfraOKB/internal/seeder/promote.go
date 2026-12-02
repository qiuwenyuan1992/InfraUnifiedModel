// seed 通道的定稿落档：因果边清单/三份字典/adapter 映射都是 Git PR 定稿资产
// ——用户已批准的关系，入库状态应如实反映，而非占居 draft 等人工重审。
// 纪律红线（AGENTS）：ReviewFlagged（被反馈否决降级）的行不可被摄取自动恢复
// curated——复核队列只有专家确认可出队，这里一律跳过。幂等：重跑提升 0 行。
package seeder

import (
	"UnifiedInfraOKB/internal/model"
	"UnifiedInfraOKB/internal/repository"
)

// PromoteApproved 把 seed 通道中仍为 draft 的行提升为 curated。
// 仅限 seed 场景调用（cmd/seed 尾部）：运行期摄取（工单/LLM 提取）的 draft
// 候选不经过此通道，仍走专家确认/复核工作台签发。
// 返回三类实体的提升行数。
func PromoteApproved(store *repository.Store) (nodes, edges, mappings int64, err error) {
	if nodes, err = promoteNode(store); err != nil {
		return 0, 0, 0, err
	}
	if edges, err = promote(store, &model.CausalRule{}); err != nil {
		return 0, 0, 0, err
	}
	if mappings, err = promote(store, &model.AlertMapping{}); err != nil {
		return 0, 0, 0, err
	}
	return nodes, edges, mappings, nil
}

// promoteNode 节点无 review_flagged 列：draft 全量提升（节点不存在复核降级态）。
func promoteNode(store *repository.Store) (int64, error) {
	res := store.DB.Model(&model.AnomalyType{}).
		Where("status = ?", model.StatusDraft).
		Update("status", model.StatusCurated)
	return res.RowsAffected, res.Error
}

// promote 带复核标记的实体（边/映射）：ReviewFlagged 行跳过——被反馈否决降级后
// 不可被摄取自动恢复 curated，复核队列只有专家确认可出队（AGENTS 纪律）。
func promote(store *repository.Store, entity interface{}) (int64, error) {
	res := store.DB.Model(entity).
		Where("status = ?", model.StatusDraft).
		Where("review_flagged = ?", false).
		Update("status", model.StatusCurated)
	return res.RowsAffected, res.Error
}
