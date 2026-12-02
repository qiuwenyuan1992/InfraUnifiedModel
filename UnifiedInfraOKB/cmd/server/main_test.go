package main

import (
	"UnifiedInfraOKB/internal/handler"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestReviewSettings(t *testing.T) {
	for _, tc := range []struct {
		name       string
		settings   map[string]string
		addr       string
		local, bad bool
	}{
		{"默认本机", map[string]string{"OKB_DB_DRIVER": "mysql"}, "127.0.0.1:18090", true, false},
		{"自定回环端口", map[string]string{"OKB_LISTEN": "[::1]:18093"}, "[::1]:18093", true, false},
		{"显式共享监听", map[string]string{"OKB_LISTEN": "0.0.0.0:18090"}, "0.0.0.0:18090", false, false},
		{"已配置专家", map[string]string{"OKB_REVIEW_EXPERT_ACTOR": "test-expert", "OKB_REVIEW_EXPERT_TOKEN": strings.Repeat("x", 40), "OKB_LISTEN": "127.0.0.1:18090"}, "127.0.0.1:18090", false, false},
		{"配置不完整", map[string]string{"OKB_REVIEW_EXPERT_ACTOR": "test-expert"}, "", false, true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			addr, auth, err := reviewSettings(func(k string) string { return tc.settings[k] })
			if tc.bad {
				if err == nil {
					t.Fatal("未拒绝无效配置")
				}
				return
			}
			if err != nil || addr != tc.addr {
				t.Fatalf("listen=%q, err=%v", addr, err)
			}
			mux := http.NewServeMux()
			handler.NewWithReviewAuth(nil, auth).Routes(mux)
			req := httptest.NewRequest(http.MethodPost, "http://127.0.0.1:18090/api/v1/review/edges/approve-batch", strings.NewReader("{"))
			req.RemoteAddr = "127.0.0.1:54321"
			req.Header.Set("Origin", "http://127.0.0.1:5173")
			req.Header.Set("X-OKB-Review-UI", "1")
			out := httptest.NewRecorder()
			mux.ServeHTTP(out, req)
			want := http.StatusUnauthorized
			if tc.local {
				want = http.StatusBadRequest
			}
			if out.Code != want {
				t.Fatalf("got HTTP %d want %d", out.Code, want)
			}
		})
	}
}
