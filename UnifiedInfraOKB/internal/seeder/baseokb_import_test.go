package seeder

import (
	"path/filepath"
	"testing"

	"github.com/glebarez/sqlite"
	"gorm.io/gorm"
	"gorm.io/gorm/logger"

	"UnifiedInfraOKB/internal/model"
	"UnifiedInfraOKB/internal/repository"
)

func TestImportBaseOKBProjection(t *testing.T) {
	db, err := gorm.Open(sqlite.Open(filepath.Join(t.TempDir(), "baseokb.sqlite")), &gorm.Config{Logger: logger.Default.LogMode(logger.Silent)})
	if err != nil {
		t.Fatal(err)
	}
	store, err := repository.New(db, true)
	if err != nil {
		t.Fatal(err)
	}
	moduleDir := filepath.Join("..", "..", "..", "UnifiedInfraBaseOKB")
	first, err := ImportBaseOKB(store, moduleDir)
	if err != nil {
		t.Fatal(err)
	}
	if first.Types != 86 || first.Rules != 885 || first.Relations != 69 || first.Scenarios != 21 {
		t.Fatalf("unexpected first import: %+v", first)
	}
	second, err := ImportBaseOKB(store, moduleDir)
	if err != nil {
		t.Fatal(err)
	}
	if second.Types != 0 || second.Rules != 0 || second.Relations != 0 || second.Scenarios != 0 {
		t.Fatalf("repeat import should create no rows: %+v", second)
	}
	var relation model.BaseOKBRelation
	if err := db.Where("relation_id = ?", "rel_power_004").First(&relation).Error; err != nil {
		t.Fatal(err)
	}
	if relation.FromType != "infra.power.rack_power_loss" || relation.ToType != "infra.power.device_power_loss" || relation.RelationType != "trigger" {
		t.Fatalf("unexpected rel_power_004: %+v", relation)
	}
}
