// 集成测试：知识资产一致性守卫（2026-11-23 用户拍板 B 方案后新增）。
// 守卫规则：因果边清单任一端点码必须存在于三份故障字典的表行集合
// （脚注/预留位散文不算表行）——拦截"seeder 私码"回潮。
// 背景：gpu.reset.fail / power.genset.start_fail / net.port.optical_power.abnormal
// 三个私码靠人工抓出（边清单引用了字典不存在的码），本测试使其从此被自动拦截。
package integration

import (
	"fmt"
	"os"
	"regexp"
	"strings"
	"testing"
)

// dictTableRowCodes 解析三份字典全部 "| `code` |" 表行码。
func dictTableRowCodes(t *testing.T) map[string]bool {
	t.Helper()
	kgs := os.Getenv("OKB_KG_DIR")
	if kgs == "" {
		kgs = "../../docs/kg"
	}
	codes := map[string]bool{}
	rowRe := regexp.MustCompile("(?m)^\\|\\s*`([a-z_0-9.]+)`")
	for _, f := range []string{"故障字典-动环.md", "故障字典-网络.md", "故障字典-服务器.md"} {
		b, err := os.ReadFile(kgs + "/" + f)
		if err != nil {
			t.Fatalf("read dict %s: %v（OKB_KG_DIR=%q）", f, err, kgs)
		}
		for _, m := range rowRe.FindAllStringSubmatch(string(b), -1) {
			codes[m[1]] = true
		}
	}
	if len(codes) < 200 {
		t.Fatalf("字典表行码仅 %d 个（预期 250+），解析可能失效", len(codes))
	}
	return codes
}

// edgeListEndpointCodes 提取因果边清单全部反引号码（排除字段名/章节标题）。
func edgeListEndpointCodes(t *testing.T) map[string][]int {
	t.Helper()
	kgs := os.Getenv("OKB_KG_DIR")
	if kgs == "" {
		kgs = "../../docs/kg"
	}
	b, err := os.ReadFile(kgs + "/因果边清单-draft.md")
	if err != nil {
		t.Fatalf("read edge list: %v", err)
	}
	codeRe := regexp.MustCompile("`([a-z_0-9]+(?:\\.[a-z_0-9]+){2,})`")
	lines := strings.Split(string(b), "\n")
	endpoints := map[string][]int{}
	for i, line := range lines {
		for _, m := range codeRe.FindAllStringSubmatch(line, -1) {
			endpoints[m[1]] = append(endpoints[m[1]], i+1)
		}
	}
	return endpoints
}

// TestEdgeListEndpointsExistInDictionary 边清单端点码必须存在于字典表行集合。
// 私码（字典无表行）在 CI 即红，并报出清单行号定位。
func TestEdgeListEndpointsExistInDictionary(t *testing.T) {
	dict := dictTableRowCodes(t)
	endpoints := edgeListEndpointCodes(t)

	// 通配/族引用（server.sys.* 探活预留、跨域对齐表族级指代）与 §八 说明段合法出现，跳过
	wildcardOK := map[string]bool{
		"server.sys.*": true,
		"power.rack.pdu.*": true, "power.rack.busbar.*": true,
		"power.grid.*": true, "power.ups.*": true, "cooling.it_room.temp_*": true,
	}
	var bad []string
	for code, lines := range endpoints {
		if dict[code] || wildcardOK[code] {
			continue
		}
		bad = append(bad, fmt.Sprintf("%s（清单行 %v）", code, lines))
	}
	if len(bad) > 0 {
		t.Errorf("边清单引用了字典不存在的码（私码）：\n  %s", strings.Join(bad, "\n  "))
	}
}

// TestDictCodeCountBaseline 三域字典唯一码计数基线（2026-11-23 机器对账定稿：264）。
// 背景：连续两轮外部计数错误（55/269）混入讨论，本断言使任何增删码改动在 CI 即红、
// 强制人工确认基线——防止计数口径分歧回流仓库。
// 计数口径：单文件内 "| `code`" 表行码去重后的集合大小（跨域对齐表引用他域实码
// 不新增本域唯一码；通配符 * 不入正则自然排除）。
func TestDictCodeCountBaseline(t *testing.T) {
	kgs := os.Getenv("OKB_KG_DIR")
	if kgs == "" {
		kgs = "../../docs/kg"
	}
	rowRe := regexp.MustCompile("(?m)^\\|\\s*`([a-z_0-9.]+)`")
	want := map[string]int{"故障字典-动环.md": 52, "故障字典-网络.md": 66, "故障字典-服务器.md": 146}
	total := 0
	for f, w := range want {
		b, err := os.ReadFile(kgs + "/" + f)
		if err != nil {
			t.Fatalf("read dict %s: %v（OKB_KG_DIR=%q）", f, err, kgs)
		}
		codes := map[string]bool{}
		for _, m := range rowRe.FindAllStringSubmatch(string(b), -1) {
			codes[m[1]] = true
		}
		if len(codes) != w {
			t.Errorf("%s 唯一码 %d，基线 %d——字典有增删，请人工对账后更新基线并同步各文档计数", f, len(codes), w)
		}
		total += len(codes)
	}
	if total != 264 {
		t.Errorf("三域唯一码合计 %d，基线 264（动环 52 / 网络 66 / 服务器 146）", total)
	}
}
