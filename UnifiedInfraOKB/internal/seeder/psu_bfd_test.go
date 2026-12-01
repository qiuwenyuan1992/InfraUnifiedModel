package seeder

import (
	"path/filepath"
	"reflect"
	"testing"

	"UnifiedInfraOKB/internal/model"
	"UnifiedInfraOKB/internal/repository"
	"UnifiedInfraOKB/internal/service"
	"github.com/glebarez/sqlite"
	"gorm.io/gorm"
	"gorm.io/gorm/logger"
)

func newEdgeSeedService(t *testing.T) *service.Service {
	t.Helper()
	db, err := gorm.Open(sqlite.Open(filepath.Join(t.TempDir(), "seed.sqlite")), &gorm.Config{Logger: logger.Default.LogMode(logger.Silent)})
	if err != nil {
		t.Fatal(err)
	}
	sqlDB, err := db.DB()
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { sqlDB.Close() })
	store, err := repository.New(db, true)
	if err != nil {
		t.Fatal(err)
	}
	return service.New(store, nil, service.DefaultConfig())
}

func TestSeedPSUAndPeerBFD(t *testing.T) {
	svc := newEdgeSeedService(t)
	if _, err := Seed(svc); err != nil {
		t.Fatal(err)
	}
	t.Run("独立解释不建任何边", func(t *testing.T) {
		a, err := svc.Store().GetAnomalyByCode("net.device.psu.fault")
		if err != nil {
			t.Fatal(err)
		}
		b, err := svc.Store().GetAnomalyByCode("power.rack.pdu.output_lost_dual")
		if err != nil {
			t.Fatal(err)
		}
		var n int64
		if err := svc.Store().DB.Model(&model.CausalRule{}).Where("(source_anomaly_id = ? AND target_anomaly_id = ?) OR (source_anomaly_id = ? AND target_anomaly_id = ?)", a.ID, b.ID, b.ID, a.ID).Count(&n).Error; err != nil {
			t.Fatal(err)
		}
		if n != 0 {
			t.Fatalf("PSU/PDU 间存在 %d 条无依据的边", n)
		}
	})
	// 前向预测不要求 BGP 已中断，但策略名和绑定本身不能证明源 BFD 事件。
	for _, tc := range []struct {
		name, binding, down string
		want                []string
	}{
		{"仅策略及绑定", "enabled", "", []string{"passed", "unknown"}},
		{"实际BFD已断可预测后果", "enabled", "yes", []string{"passed", "passed"}},
		{"实际BFD仍在线", "enabled", "no", nil},
		{"未绑定", "disabled", "yes", nil},
	} {
		t.Run(tc.name, func(t *testing.T) {
			facts := map[string]interface{}{"policy_name": "BFD异常", "bgp_peer_bfd": tc.binding}
			if tc.down != "" {
				facts["bfd_session_down"] = tc.down
			}
			result, err := svc.Trace("net.protocol.bfd.down", 1, 5, facts, true)
			if err != nil {
				t.Fatal(err)
			}
			var got []string
			for _, chain := range result.Chains {
				for _, h := range chain.Hops {
					if h.TargetCode == "net.protocol.bgp.peer_down" {
						for _, ev := range h.Evaluations {
							got = append(got, string(ev.Result))
						}
					}
				}
			}
			if !reflect.DeepEqual(got, tc.want) {
				t.Fatalf("BGP 边评估=%v，希望 %v", got, tc.want)
			}
		})
	}
}
