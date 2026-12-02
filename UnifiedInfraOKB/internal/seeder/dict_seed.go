// 字典 264 码全量入库（路径见 docs/kg/README.md 各层职责表）：三份故障字典经 svc.Ingest
// 正式通道摄取（kind=alert_strategy），提取器为 extractor.DictExtract——非 seeder 手编。
// 纪律：字典只入 anomaly_types + fragments + evidences，不加因果边（边需实证源）；
// 等级仲裁链由 service 层执行（声明只补空位，实测不被覆盖）。
package seeder

import (
	"context"
	"fmt"
	"os"
	"path/filepath"

	"UnifiedInfraOKB/internal/extractor"
	"UnifiedInfraOKB/internal/model"
	"UnifiedInfraOKB/internal/repository"
	"UnifiedInfraOKB/internal/service"
)

// dictFiles 三域字典清单（file 相对 kgDir；domain 显式指定，覆盖前缀推导）。
var dictFiles = []struct{ file, domain, title string }{
	{"故障字典-动环.md", "dci", "动环故障字典 v1.0（52 码）"},
	{"故障字典-网络.md", "network", "网络故障字典 v1.0（66 码）"},
	{"故障字典-服务器.md", "server", "服务器故障字典 v0.1（146 码）"},
}

// SeedDicts 三份字典全量入库。kgDir 为 docs/kg 目录（cmd/seed 传相对路径）。
// 内容寻址幂等：字典改版=新 content_hash=新版本；同内容重跑 0 新增。
func SeedDicts(store *repository.Store, kgDir string) (*Report, error) {
	rep := &Report{}
	for _, d := range dictFiles {
		text, err := os.ReadFile(filepath.Join(kgDir, d.file))
		if err != nil {
			return nil, fmt.Errorf("read dict %s: %w", d.file, err)
		}
		// 每域一个 DictExtract 实例（Domain 是提取器字段，非 Ingest 参数）
		svc := service.New(store, &extractor.DictExtract{Domain: d.domain}, service.DefaultConfig())
		out, err := svc.Ingest(context.Background(), service.IngestInput{
			Kind:    model.SourceAlertStrategy,
			Title:   d.title,
			Content: string(text),
		})
		if err != nil {
			return nil, fmt.Errorf("ingest dict %s: %w", d.file, err)
		}
		rep.Sources++
		rep.Anomalies += out.NewAnomalies
	}
	// discriminator 回填（2026-11-23 拍板"唯一新增列"的落地）：
	// 数据源=观测族 YAML 块 discriminators 节；只补空位幂等，码不在库即报错（一致性守卫）
	svc := service.New(store, nil, service.DefaultConfig())
	n, err := svc.ApplyDiscriminators(kgDir)
	if err != nil {
		return nil, fmt.Errorf("apply discriminators: %w", err)
	}
	rep.Discriminators = n
	return rep, nil
}
