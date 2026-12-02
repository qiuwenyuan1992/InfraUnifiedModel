package handler

import (
	"crypto/sha256"
	"crypto/subtle"
	"errors"
	"net/http"
	"strings"
)

// ReviewAuth 的零值禁用治理入口。服务端只保留凭据摘要和审计用主体名。
type ReviewAuth struct {
	expert, contributor reviewIdentity
	local               *localReview
}
type reviewIdentity struct {
	actor  string
	digest [sha256.Size]byte
}

func NewReviewAuth(expertActor, expertSecret, contributorActor, contributorSecret string) (ReviewAuth, error) {
	var auth ReviewAuth
	pairs := []struct {
		actor, secret string
		identity      *reviewIdentity
	}{{expertActor, expertSecret, &auth.expert}, {contributorActor, contributorSecret, &auth.contributor}}
	for _, p := range pairs {
		if p.actor == "" && p.secret == "" {
			continue
		}
		if strings.TrimSpace(p.actor) == "" || strings.TrimSpace(p.actor) != p.actor || len(p.actor) > 64 || len(p.secret) < 32 || strings.ContainsAny(p.secret, " \t\r\n") || p.secret == expertActor || p.secret == contributorActor {
			return ReviewAuth{}, errors.New("invalid review identity configuration")
		}
		*p.identity = reviewIdentity{actor: p.actor, digest: sha256.Sum256([]byte(p.secret))}
	}
	if auth.expert.actor != "" && auth.contributor.actor != "" && (expertActor == contributorActor || subtle.ConstantTimeCompare(auth.expert.digest[:], auth.contributor.digest[:]) == 1) {
		return ReviewAuth{}, errors.New("review roles must have distinct identities and credentials")
	}
	return auth, nil
}

func (a ReviewAuth) identify(r *http.Request) (actor string, expert bool) {
	headers := r.Header.Values("Authorization")
	if len(headers) != 1 {
		return "", false
	}
	scheme, token, ok := strings.Cut(headers[0], " ")
	if !ok || !strings.EqualFold(scheme, "Bearer") || token == "" {
		return "", false
	}
	digest := sha256.Sum256([]byte(token))
	e := subtle.ConstantTimeCompare(digest[:], a.expert.digest[:])
	c := subtle.ConstantTimeCompare(digest[:], a.contributor.digest[:])
	if e == 1 && a.expert.actor != "" {
		return a.expert.actor, true
	}
	if c == 1 && a.contributor.actor != "" {
		return a.contributor.actor, false
	}
	return "", false
}

func (h *Handler) protected(expertOnly bool, next func(http.ResponseWriter, *http.Request, string)) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		actor, expert := h.auth.identify(r)
		if l := h.auth.local; l != nil && len(r.Header.Values("Authorization")) == 0 && l.authorized(r) {
			actor, expert = l.actor, true
			if r.Method == http.MethodGet {
				w.Header().Set("X-OKB-Review-Session", "local")
			}
		}
		if actor == "" {
			w.Header().Set("WWW-Authenticate", `Bearer realm="okb-review"`)
			writeErr(w, http.StatusUnauthorized, "valid review credential required")
			return
		}
		if expertOnly && !expert {
			writeErr(w, http.StatusForbidden, "expert role required")
			return
		}
		next(w, r, actor)
	}
}
