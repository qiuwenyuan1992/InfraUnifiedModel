// cmd/seed 种子灌库入口：把因果边清单（draft 种子数据）经摄取接口灌入 OKB 库。
// 与 server 同一连接约定：OKB_DB_DRIVER=sqlite|mysql + OKB_MYSQL_DSN / OKB_SQLITE_PATH。
// OKB_RESET=true：先清空全部知识表（含老 demo 数据）再灌——"全部数据按当前 OKB 走一遍"。
// 默认模式幂等：摄取内容寻址去重，重复执行返回 duplicate 不虚增。
package main

import (
	"fmt"
	"os"

	"github.com/glebarez/sqlite"
	"gorm.io/driver/mysql"
	"gorm.io/gorm"
	"gorm.io/gorm/logger"

	"UnifiedInfraOKB/internal/repository"
	"UnifiedInfraOKB/internal/seeder"
	"UnifiedInfraOKB/internal/service"
)

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, "okb-seed:", err)
		os.Exit(1)
	}
}

func run() error {
	driver := envOr("OKB_DB_DRIVER", "mysql")
	var db *gorm.DB
	var err error
	switch driver {
	case "mysql":
		dsn := os.Getenv("OKB_MYSQL_DSN")
		if dsn == "" {
			dsn = "root:123456@tcp(127.0.0.1:3306)/okb?charset=utf8mb4&parseTime=True&loc=Local"
		}
		db, err = gorm.Open(mysql.Open(dsn), &gorm.Config{Logger: logger.Default.LogMode(logger.Warn)})
	case "sqlite":
		db, err = gorm.Open(sqlite.Open(envOr("OKB_SQLITE_PATH", "file::memory:?cache=shared")), &gorm.Config{Logger: logger.Default.LogMode(logger.Warn)})
	default:
		return fmt.Errorf("unknown driver %q (expect sqlite/mysql)", driver)
	}
	if err != nil {
		return fmt.Errorf("open db: %w", err)
	}
	store, err := repository.New(db, true)
	if err != nil {
		return fmt.Errorf("init store: %w", err)
	}
	svc := service.New(store, nil, service.DefaultConfig())
	// OKB_RESET=true：清空老 demo 数据（v2 演示遗留，等级被污染不保留）后全量重灌
	if envOr("OKB_RESET", "") == "true" {
		if err := seeder.ResetAll(store); err != nil {
			return fmt.Errorf("reset: %w", err)
		}
		fmt.Println("reset done: all knowledge tables cleared")
	}
	rep, err := seeder.Seed(svc)
	if err != nil {
		return fmt.Errorf("seed: %w", err)
	}
	// 字典 264 码全量入库（2026-11-23 落地，路径见 docs/kg/README.md 各层职责表）：
	// 经 svc.Ingest 正式通道（kind=alert_strategy），非 seeder 手编；
	// 与演示种子同码幂等合并，等级按仲裁链（声明只补空位）。
	drep, err := seeder.SeedDicts(store, envOr("OKB_KG_DIR", "docs/kg"))
	if err != nil {
		return fmt.Errorf("seed dicts: %w", err)
	}
	// 3b（2026-11-23）：三域 adapter 产物 alert_mappings.json 落库（Git 事实源→库投影）。
	// 硬约束：私码整体报错不部分入库；unmapped 三桶进隔离队列（excluded 不入队）。
	arep, err := seeder.SeedAlertMappings(store, envOr("OKB_KG_DIR", "docs/kg"))
	if err != nil {
		return fmt.Errorf("seed alert mappings: %w", err)
	}
	srep, err := seeder.RebuildScenarios(svc)
	if err != nil {
		return fmt.Errorf("rebuild scenarios: %w", err)
	}
	baseOKBDir := envOr("OKB_BASEOKB_DIR", "../UnifiedInfraBaseOKB")
	brep, err := seeder.ImportBaseOKB(store, baseOKBDir)
	if err != nil {
		return fmt.Errorf("import BaseOKB: %w", err)
	}
	if err != nil {
		return fmt.Errorf("rebuild scenarios: %w", err)
	}
	// 种子资产是 Git PR 定稿（用户已批准的关系）：draft 行提升为 curated 如实落档。
	// ReviewFlagged 行除外——复核队列只有专家确认可出队（AGENTS 纪律）。幂等：重跑提升 0 行。
	pn, pe, pm, err := seeder.PromoteApproved(store)
	if err != nil {
		return fmt.Errorf("promote approved: %w", err)
	}
	fmt.Printf("seed done (driver=%s): sources=%d new_anomalies=%d new_rules=%d new_mappings=%d scenarios=%d assigned=%d | dicts: sources=%d new_anomalies=%d discriminators=%d | adapters: mappings=%d unmapped=%d unmapped_purged=%d | promoted: nodes=%d edges=%d mappings=%d | BaseOKB: types=%d rules=%d relations=%d scenarios=%d scenario_relations=%d changes=%d/%d/%d/%d\n",
		driver, rep.Sources, rep.Anomalies, rep.Rules, rep.Mappings, srep.Scenarios, srep.Assigned, drep.Sources, drep.Anomalies, drep.Discriminators, arep.Mappings, arep.Unmapped, arep.UnmappedPurged, pn, pe, pm, brep.Types, brep.Rules, brep.Relations, brep.Scenarios, brep.ScenarioRelations, brep.TypeChanges, brep.RuleChanges, brep.RelationChanges, brep.ScenarioChanges)
	return nil
}

func envOr(key, def string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return def
}
