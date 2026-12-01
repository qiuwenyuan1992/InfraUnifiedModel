package integration

// 字典 264 码全量入库集成测试（测试先行）：三份字典经 svc.Ingest 正式通道灌入 sqlite。
// 依据：docs/kg/故障字典-OKB入库流程说明.md §十（路径：字典提取 → svc.Ingest，kind=alert_strategy）。

import (
	"path/filepath"
	"strings"
	"testing"

	"github.com/glebarez/sqlite"
	"gorm.io/gorm"
	"gorm.io/gorm/logger"

	"UnifiedInfraOKB/internal/repository"
	"UnifiedInfraOKB/internal/seeder"
	"UnifiedInfraOKB/internal/service"
)

func newTestStore(t *testing.T) *repository.Store {
	t.Helper()
	db, err := gorm.Open(sqlite.Open(filepath.Join(t.TempDir(), "okb.db")), &gorm.Config{Logger: logger.Default.LogMode(logger.Silent)})
	if err != nil {
		t.Fatalf("open sqlite: %v", err)
	}
	store, err := repository.New(db, true)
	if err != nil {
		t.Fatalf("init store: %v", err)
	}
	return store
}

func TestSeedDictsIngestsAll264(t *testing.T) {
	store := newTestStore(t)
	rep, err := seeder.SeedDicts(store, "../../docs/kg")
	if err != nil {
		t.Fatalf("SeedDicts: %v", err)
	}
	if rep.Sources != 3 {
		t.Errorf("应登记 3 个字典 source，得 %d", rep.Sources)
	}
	if rep.Anomalies != 266 {
		t.Errorf("应新入 266 码（52+66+148，2026-11-23 闭卷考试补 2），得 %d", rep.Anomalies)
	}
	// 幂等：重跑同内容不虚增
	rep2, err := seeder.SeedDicts(store, "../../docs/kg")
	if err != nil {
		t.Fatalf("SeedDicts 重跑: %v", err)
	}
	if rep2.Anomalies != 0 {
		t.Errorf("内容寻址幂等：重跑应 0 新码，得 %d", rep2.Anomalies)
	}
	// 域分布抽查
	for _, tc := range []struct{ code, wantDomain string }{
		{"gpu.xid.48", "server"}, {"net.port.down", "network"}, {"power.battery.discharge", "dci"},
	} {
		a, err := store.GetAnomalyByCode(tc.code)
		if err != nil {
			t.Fatalf("GetAnomalyByCode %s: %v", tc.code, err)
		}
		if a.Domain != tc.wantDomain {
			t.Errorf("%s domain 应 %s，得 %s", tc.code, tc.wantDomain, a.Domain)
		}
	}
	// 等级纪律抽查：WDM 将调整留空；电池放电 L1→P0；xid.43 dict=P3
	wdm, _ := store.GetAnomalyByCode("net.wdm.hw.fault")
	if wdm.SeverityOnline != "" {
		t.Errorf("net.wdm.hw.fault（将调整）应留空，得 %q", wdm.SeverityOnline)
	}
	bat, _ := store.GetAnomalyByCode("power.battery.discharge")
	if bat.SeverityOnline != "P0" {
		t.Errorf("battery.discharge L1 应 P0，得 %q", bat.SeverityOnline)
	}
	x43, _ := store.GetAnomalyByCode("gpu.xid.43")
	if x43.SeverityDict != "P3" {
		t.Errorf("xid.43 dict 应 P3，得 %q", x43.SeverityDict)
	}
	// discriminator（2026-11-23 拍板唯一新列）：数据源=观测族 YAML 块 discriminators；
	// 成族码判别要点必须点名邻居（互指），独立码留空
	pd, _ := store.GetAnomalyByCode("net.port.down")
	if !strings.Contains(pd.Discriminator, "net.port.flapping") {
		t.Errorf("net.port.down discriminator 应点名 net.port.flapping，得 %q", pd.Discriminator)
	}
	x43d, _ := store.GetAnomalyByCode("gpu.xid.43")
	if !strings.Contains(x43d.Discriminator, "gpu.perf.degrade") {
		t.Errorf("gpu.xid.43 discriminator 应点名 gpu.perf.degrade，得 %q", x43d.Discriminator)
	}
	wdmOther, _ := store.GetAnomalyByCode("net.wdm.other")
	if wdmOther.Discriminator != "" {
		t.Errorf("net.wdm.other 独立码 discriminator 应留空，得 %q", wdmOther.Discriminator)
	}
}

// TestSeedDictsAfterDemoData 字典入库与演示种子并存：同码幂等合并，不覆盖实测等级。
func TestSeedDictsAfterDemoData(t *testing.T) {
	store := newTestStore(t)
	svc := service.New(store, nil, service.DefaultConfig())
	if _, err := seeder.Seed(svc); err != nil {
		t.Fatalf("demo seed: %v", err)
	}
	rep, err := seeder.SeedDicts(store, "../../docs/kg")
	if err != nil {
		t.Fatalf("SeedDicts: %v", err)
	}
	// 264 减去与演示种子重叠的码数——具体值不硬编码，只验证 <264 且 >0
	if rep.Anomalies == 0 || rep.Anomalies >= 264 {
		t.Errorf("演示种子先入后字典应只新增未重叠码（0<new<264），得 %d", rep.Anomalies)
	}
	// 演示种子的人工定稿等级不被字典声明清空（仲裁链：声明只补空位；
	// server.nic.link_down 种子只有 severity_dict=P2 无 online——断言 dict 保留）
	a, _ := store.GetAnomalyByCode("server.nic.link_down")
	if a.SeverityDict == "" {
		t.Error("server.nic.link_down 演示种子 severity_dict 被字典清空——声明不得覆盖已有值")
	}
}
