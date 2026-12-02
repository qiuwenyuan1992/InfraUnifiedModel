package handler

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestLocalWorkbenchNeedsNoLogin(t *testing.T) {
	svc := new(stubReview)
	h := NewWithReviewAuth(nil, NewLocalWorkbenchAuth())
	h.review = svc
	mux := http.NewServeMux()
	h.Routes(mux)
	req := func(method, path, body string) *http.Request {
		r := httptest.NewRequest(method, "http://127.0.0.1:18090/api/v1/"+path, strings.NewReader(body))
		r.RemoteAddr = "127.0.0.1:45678"
		r.Header.Set("X-OKB-Review-UI", "1")
		if method == "POST" {
			r.Header.Set("Origin", "http://127.0.0.1:5173")
		}
		return r
	}
	send := func(r *http.Request) *httptest.ResponseRecorder {
		w := httptest.NewRecorder()
		mux.ServeHTTP(w, r)
		return w
	}
	get := req("GET", "edges/e/governance", "")
	w := send(get)
	if w.Code != 200 || w.Header().Get("X-OKB-Review-Session") != "local" || w.Header().Get("Set-Cookie") != "" || svc.approved {
		t.Fatalf("预览不应设置凭据或签发，HTTP %d", w.Code)
	}
	for name, change := range map[string]func(*http.Request){
		"非本机连接": func(r *http.Request) { r.RemoteAddr = "192.0.2.10:8100" }, "非本机请求域": func(r *http.Request) { r.Host = "okb.example:18090" }, "外部代理": func(r *http.Request) { r.Header.Set("Forwarded", "for=192.0.2.10") }, "跨站页面": func(r *http.Request) { r.Header.Set("Sec-Fetch-Site", "cross-site") }, "非本机源": func(r *http.Request) { r.Header.Set("Origin", "https://example.com") }, "无写入来源": func(r *http.Request) { r.Header.Del("Origin") }, "无页面标记": func(r *http.Request) { r.Header.Del("X-OKB-Review-UI") }, "无效显式身份": func(r *http.Request) { r.Header.Set("Authorization", "Bearer invalid") },
	} {
		t.Run(name, func(t *testing.T) {
			r := req("POST", "edges/e/confirm", `{"revision_id":"v2"}`)
			change(r)
			if w := send(r); w.Code != 401 || svc.approved {
				t.Fatalf("错误放行：HTTP %d", w.Code)
			}
		})
	}
	w = send(req("POST", "edges/e/confirm", `{"revision_id":"v2"}`))
	if w.Code != 200 || svc.gotActor != "local-workbench" || svc.gotBase != "v2" || !svc.approved {
		t.Fatalf("本机确认应保留版本和本机操作署名，HTTP %d", w.Code)
	}
	if h.operatorID(get) != "anonymous" {
		t.Fatal("不应把其他接口的匿名请求标成专家")
	}
}
