// 3b（2026-11-23）：三域 adapter 产物 alert_mappings.json（Git 事实源）落库。
// 本体是资产、策略是视图——映射可整表重灌，unmapped 三桶进隔离队列待人工裁决。
// 硬约束：① adapter 不得发明码——stable_code 不在库即整体报错（不部分入库）；
// ② 每条映射带 adapter_version（历史 feedback 挂映射，换版可追溯）；
// ③ excluded 不进隔离队列——网络字典 §挖掘判定记录 已裁决排除，非待复核项。
package seeder

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"

	"UnifiedInfraOKB/internal/model"
	"UnifiedInfraOKB/internal/repository"
)

// adapterFile adapter 产物 JSON 结构（cloudbee/netops/dci 三域同构）。
type adapterFile struct {
	Adapter        string                       `json:"adapter"`
	AdapterVersion string                       `json:"adapter_version"`
	Mappings       []adapterMapping             `json:"mappings"`
	Unmapped       map[string][]adapterUnmapped `json:"unmapped"`
}

type adapterMapping struct {
	StrategyID    int64  `json:"strategy_id"`
	Signature      string `json:"signature"`
	StableCode     string `json:"stable_code"`
	RuleID         string `json:"rule_id"`
	AdapterVersion string `json:"adapter_version"`
}

type adapterUnmapped struct {
	StrategyID int64  `json:"strategy_id"`
	Reason     string `json:"reason"`
	Signature  string `json:"signature"`
}

// SeedAlertMappings 三域映射落库 + unmapped 隔离队列。幂等：映射按 (signature, anomaly)、
// 队列按 (domain, strategy_ref) 去重，重跑 0 新增。
func SeedAlertMappings(store *repository.Store, kgDir string) (*Report, error) {
	rep := &Report{}
	domains := []string{"server", "network", "dci"}
	files := make(map[string]adapterFile, len(domains))

	// 第一遍：全部读入 + 私码校验（整体失败，不部分入库）
	var invented []string
	for _, dom := range domains {
		b, err := os.ReadFile(filepath.Join(kgDir, "raw", dom, "alert_mappings.json"))
		if err != nil {
			return nil, fmt.Errorf("read %s alert_mappings.json: %w", dom, err)
		}
		var f adapterFile
		if err := json.Unmarshal(b, &f); err != nil {
			return nil, fmt.Errorf("parse %s alert_mappings.json: %w", dom, err)
		}
		files[dom] = f
		for _, m := range f.Mappings {
			if _, err := store.GetAnomalyByCode(m.StableCode); err != nil {
				invented = append(invented, fmt.Sprintf("%s:%s", dom, m.StableCode))
			}
		}
	}
	if len(invented) > 0 {
		return nil, fmt.Errorf("硬约束违规：adapter 产出字典未收录的码（不得发明码）: %v", invented)
	}

	// 第二遍：落库（映射 → 队列）
	for _, dom := range domains {
		f := files[dom]
		for _, m := range f.Mappings {
			a, err := store.GetAnomalyByCode(m.StableCode)
			if err != nil {
				return rep, fmt.Errorf("resolve %s: %w", m.StableCode, err)
			}
			av := m.AdapterVersion
			if av == "" {
				av = f.AdapterVersion
			}
			entry := model.AlertMapping{
				AlertSignature: fmt.Sprintf("%s|strategy:%d", dom, m.StrategyID),
				Domain:         dom,
				SigKey:         m.Signature,
				AnomalyID:      a.ID,
				Confidence:     0.8, // 机械规则产出的推断映射
				EvidenceLevel:  model.EvidenceInferred,
				Status:         model.StatusDraft,
				AdapterVersion: av,
				StrategyRef:    fmt.Sprintf("%d", m.StrategyID),
			}
			created, err := store.GetOrCreateAlertMapping(&entry)
			if err != nil {
				return rep, err
			}
			if created {
				rep.Mappings++
			}
		}
		for _, bucket := range []string{"parse_fail", "adapter_gap", "dict_gap"} {
			for _, u := range f.Unmapped[bucket] {
				sig := u.Signature
				if sig == "" {
					sig = "(空)" // parse_fail 桶可能无 signature
				}
				q := model.UnmappedSignature{
					Domain:         dom,
					StrategyRef:    fmt.Sprintf("%d", u.StrategyID),
					Signature:      sig,
					Bucket:         bucket,
					Reason:         u.Reason,
					AdapterVersion: f.AdapterVersion,
				}
				created, err := store.GetOrCreateUnmapped(&q)
				if err != nil {
					return rep, err
				}
				if created {
					rep.Unmapped++
				}
			}
		}
		// 队列对账：镜像当前产物——已映射或已离开策略池的 pending 幽灵行出队（resolved 人工裁决留痕保留）
		keep := map[string]bool{}
		for _, bucket := range []string{"parse_fail", "adapter_gap", "dict_gap"} {
			for _, u := range f.Unmapped[bucket] {
				keep[fmt.Sprintf("%d", u.StrategyID)] = true
			}
		}
		purged, err := store.ReconcileUnmapped(dom, keep)
		if err != nil {
			return rep, err
		}
		rep.UnmappedPurged += int(purged)
	}
	return rep, nil
}
