// 字典 markdown 提取器：三份故障字典（docs/kg/故障字典-*.md）→ AnomalyCandidate。
// 264 码全量入库的数据通道，经 svc.Ingest 正式摄取（kind=alert_strategy）。
// 纪律：码不发明（只解析表行）；宁缺勿错（无等级源/已知错配留空）；
// 变体分级（P2/P1）不落节点单值（住条件边）。
package extractor

import (
	"context"
	"regexp"
	"strings"

	"UnifiedInfraOKB/internal/model"
)

// DictExtract 按 stable_code 表头解析字典正文表。
// 跨域对齐表/领域骨架表（无 stable_code 表头）自然跳过。Domain 显式指定，
// 覆盖 service 层按编码前缀的推导。
type DictExtract struct {
	Domain string // server / network / dci
}

var (
	rowRe  = regexp.MustCompile(`^[|][ ]*` + "`" + `([a-z_0-9.]+)` + "`" + `[ ]*[|](.*)$`)
	headRe = regexp.MustCompile(`^[|][ ]*stable_code[ ]*[|](.*)$`)
	sevRe  = regexp.MustCompile(`^P[0-9]$`)
	kindRe = regexp.MustCompile(`\bnode_kind\s*=\s*(atomic|aggregate|placeholder|event)\b`)
	// levelTokenRe 从含注记的等级单元格提取档位 token（如 **L1**（修正：…）→ L1、A5/A9 → A5）
	levelTokenRe = regexp.MustCompile(`[SALP][0-9]`)
)

// levelToP 等级归一（权威：docs/kg/等级映射-三域汇总.md）。
// 线上 S/L 四档、A 五档 → P0-P4；P 档输入按字典刻度推导（等级映射-三域汇总.md §三：
// P0→P1；P1/P2→P2；P3/P4→P3）。输入先提取档位 token（容忍 **粗体**/注记/多档取首值），
// 未识别返回空（宁缺勿错）。
func levelToP(l string) string {
	tok := levelTokenRe.FindString(strings.Split(l, "/")[0])
	switch tok {
	case "S1", "A1", "L1":
		return "P0"
	case "S2", "A3", "L2":
		return "P1"
	case "S3", "A5", "L3":
		return "P2"
	case "S4", "A7", "L4":
		return "P3"
	case "A9":
		return "P4"
	case "P0":
		return "P1"
	case "P1", "P2":
		return "P2"
	case "P3", "P4":
		return "P3"
	}
	return ""
}

// dictPFromOnline 字典等级自线上等级推导（等级映射-三域汇总.md §三）：
// P0→P1；P1/P2→P2；P3/P4→P3。字典刻度 P1 最高。
func dictPFromOnline(p string) string {
	switch p {
	case "P0":
		return "P1"
	case "P1", "P2":
		return "P2"
	case "P3", "P4":
		return "P3"
	}
	return ""
}

// Extract 解析全文：只认 stable_code 表头之后的正文表行。
func (d *DictExtract) Extract(_ context.Context, text string, fragments []model.Fragment) (*ExtractionResult, error) {
	res := &ExtractionResult{ModelVersion: "dict-markdown/v1"}
	lines := strings.Split(text, "\n")
	inBody := false
	var headers []string
	offset := 0
	for _, ln := range lines {
		if h := headRe.FindStringSubmatch(ln); h != nil {
			headers = splitCells(h[1])
			inBody = true
			offset += len(ln) + 1
			continue
		}
		if m := rowRe.FindStringSubmatch(ln); inBody && m != nil {
			cells := append([]string{m[1]}, splitCells(m[2])...)
			if a := parseRow(cells, headers); a != nil {
				a.Domain = d.Domain
				a.FragmentID = fragmentAt(fragments, offset)
				res.Anomalies = append(res.Anomalies, *a)
			}
		} else if inBody && !strings.HasPrefix(strings.TrimSpace(ln), "|") {
			inBody = false // 正文表结束（节标题/说明段落）
		}
		offset += len(ln) + 1
	}
	return res, nil
}

// fragmentAt 行字符偏移所在片段的 ID（出处回链）。
func fragmentAt(frags []model.Fragment, pos int) string {
	for _, f := range frags {
		if pos >= f.CharStart && pos < f.CharEnd {
			return f.ID
		}
	}
	return ""
}

func splitCells(s string) []string {
	parts := strings.Split(s, "|")
	for i := range parts {
		parts[i] = strings.TrimSpace(parts[i])
	}
	if n := len(parts); n > 0 && parts[n-1] == "" {
		parts = parts[:n-1]
	}
	return parts
}

// parseRow 按表头列名取值（三域列结构不同，按名索引而非列位）。
func parseRow(cells, headers []string) *AnomalyCandidate {
	if len(cells) < 2 || cells[0] == "" || cells[1] == "" {
		return nil
	}
	a := &AnomalyCandidate{StableCode: cells[0], Name: cells[1]}
	get := func(want string) string {
		for i, h := range headers {
			if h == want && i+1 < len(cells) {
				return cells[i+1]
			}
		}
		return ""
	}
	// 线上等级：S/A/L 档归一 → severity_online；多档取首值；
	// 含"将调整"（WDM 已知等级错配）整体留空——宁缺勿错（等级映射文档）。
	if m := kindRe.FindStringSubmatch(get("状态")); m != nil {
		a.NodeKind = m[1]
	}
	online := get("线上等级")
	if !strings.Contains(online, "将调整") {
		if p := levelToP(online); p != "" {
			a.SeverityOnline = p
			a.SeverityDict = dictPFromOnline(p) // 字典等级同步推导
		}
	}
	// 服务器字典"严重度"列（自有刻度 P1-P3，直抄）；
	// 变体分级（如 P2/P1）不落节点单值（纪律：变体住条件边）。
	if sev := strings.TrimSpace(get("严重度")); sevRe.MatchString(sev) {
		a.SeverityDict = sev
	}
	return a
}
