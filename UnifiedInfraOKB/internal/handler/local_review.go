package handler

import (
	"net"
	"net/http"
	"net/netip"
)

// 本机操作者是开发工作台的审计标记，不冒充已认证的个人身份。
type localReview struct{ actor string }

func NewLocalWorkbenchAuth() ReviewAuth {
	return ReviewAuth{local: &localReview{actor: "local-workbench"}}
}

func (l *localReview) authorized(r *http.Request) bool {
	peer, err := netip.ParseAddrPort(r.RemoteAddr)
	if err != nil || !peer.Addr().Unmap().IsLoopback() {
		return false
	}
	host, _, err := net.SplitHostPort(r.Host)
	if err != nil {
		return false
	}
	ip, err := netip.ParseAddr(host)
	if host != "localhost" && (err != nil || !ip.Unmap().IsLoopback()) {
		return false
	}
	for _, k := range []string{"Forwarded", "X-Forwarded-For", "X-Forwarded-Host", "X-Real-IP"} {
		if len(r.Header.Values(k)) != 0 {
			return false
		}
	}
	marker := r.Header.Values("X-OKB-Review-UI")
	if len(marker) != 1 || marker[0] != "1" {
		return false
	}
	site := r.Header.Values("Sec-Fetch-Site")
	if len(site) > 0 && !(len(site) == 1 && site[0] == "same-origin") {
		return false
	}
	origins := r.Header.Values("Origin")
	if r.Method == http.MethodGet && len(origins) == 0 {
		return true
	}
	return len(origins) == 1 && (origins[0] == "http://127.0.0.1:5173" || origins[0] == "http://localhost:5173" || origins[0] == "http://[::1]:5173")
}
