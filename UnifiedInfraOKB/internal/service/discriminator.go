// discriminator 回填（2026-11-23 拍板"唯一新增列"的落地）：
// 数据源=docs/kg/观测族与判别要点-draft.md 机器可读 YAML 块的 discriminators 节
// （跨族邻接判别对，互指纪律）。独立码不进清单→留空。
// 纪律：只补空位（幂等，重跑不改已落值）；码不在库即报错（字典与清单一致性守卫）；
// 每次回填追加修订留痕（appendRevision）。
package service

import (
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"

	"UnifiedInfraOKB/internal/model"
)

var discEntryRe = regexp.MustCompile(`-\s*\{code:\s*([a-z0-9_.]+),\s*against:\s*([a-z0-9_.]+),\s*text:\s*"([^"]*)"\}`)

// ApplyDiscriminators 解析观测族文件 YAML 块并回填 anomaly_types.discriminator。
// kgDir 为 docs/kg 目录。返回回填条数。
func (s *Service) ApplyDiscriminators(kgDir string) (int, error) {
	raw, err := os.ReadFile(filepath.Join(kgDir, "观测族与判别要点-draft.md"))
	if err != nil {
		return 0, fmt.Errorf("read discriminators source: %w", err)
	}
	text := string(raw)
	// 截取 discriminators: 节（YAML 块内、观察族之后）
	idx := strings.Index(text, "discriminators:")
	if idx < 0 {
		return 0, fmt.Errorf("观测族文件缺 discriminators 节")
	}
	section := text[idx:]
	// YAML 块结束围栏（```）前截断
	if end := strings.Index(section, "\n``"); end >= 0 {
		section = section[:end]
	}

	// 聚合同码多邻条目（一码可有多个判别对——如 queue_drop 区别于 drop 与 qos_drop——全部合并落库）
	type discEntry struct{ against, text string }
	byCode := map[string][]discEntry{}
	var order []string
	for _, m := range discEntryRe.FindAllStringSubmatch(section, -1) {
		code, against, disc := m[1], m[2], m[3]
		if _, seen := byCode[code]; !seen {
			order = append(order, code)
		}
		byCode[code] = append(byCode[code], discEntry{against, disc})
	}

	applied := 0
	var unresolved []string
	for _, code := range order {
		entries := byCode[code]
		a, err := s.store.GetAnomalyByCode(code)
		if err != nil {
			unresolved = append(unresolved, code)
			continue
		}
		if a.Discriminator != "" {
			continue // 只补空位：已落值不改（仲裁纪律）
		}
		parts := make([]string, len(entries))
		for i, e := range entries {
			parts[i] = fmt.Sprintf("%s——区别于 %s", e.text, e.against)
		}
		a.Discriminator = strings.Join(parts, "；")
		if err := s.store.UpdateAnomaly(a); err != nil {
			return applied, fmt.Errorf("update discriminator %s: %w", code, err)
		}
		if err := s.appendRevision(model.EntityAnomalyType, a.ID, a, "okb-seed", "discriminator backfill（观测族 YAML 块）"); err != nil {
			return applied, err
		}
		applied++
	}
	if len(unresolved) > 0 {
		return applied, fmt.Errorf("discriminators 引用了库中不存在的码（字典与清单不一致）: %s", strings.Join(unresolved, ", "))
	}
	return applied, nil
}
