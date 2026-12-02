// candidate.go 知识空白与新边候选的 HTTP 门面：
// 空白上报是诊断侧写入口（对齐 report：operatorID 服务端识别，非治理接口）；
// 候选队列与裁决是治理入口（对齐 review：protected + reviewResult 错误映射）。
package handler

import (
	"errors"
	"net/http"

	"UnifiedInfraOKB/internal/repository"
	"UnifiedInfraOKB/internal/service"
)

// handleReportGap POST /api/v1/gaps —— 诊断上报知识空白（幂等）。
func (h *Handler) handleReportGap(w http.ResponseWriter, r *http.Request) {
	var req service.ReportGapInput
	if !decodeJSONBody(w, r, &req) {
		return
	}
	res, err := h.svc.ReportKnowledgeGap(req, h.operatorID(r))
	if err != nil {
		if errors.Is(err, repository.ErrNotFound) {
			writeErr(w, http.StatusNotFound, "anomaly not found")
			return
		}
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, res)
}

// handleGaps GET /api/v1/gaps?status=pending|resolved —— 空白队列。
func (h *Handler) handleGaps(w http.ResponseWriter, r *http.Request, _ string) {
	res, err := h.svc.KnowledgeGaps(r.URL.Query().Get("status"))
	if err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, res)
}

// handleCreateCandidate POST /api/v1/edge-candidates —— 新边候选提案（AI/诊断可写）。
func (h *Handler) handleCreateCandidate(w http.ResponseWriter, r *http.Request) {
	var req service.EdgeCandidateInput
	if !decodeJSONBody(w, r, &req) {
		return
	}
	res, err := h.svc.CreateEdgeCandidate(req, h.operatorID(r))
	if err != nil {
		candidateWriteErr(w, err)
		return
	}
	writeJSON(w, http.StatusCreated, res)
}

// handleCandidates GET /api/v1/edge-candidates?status= —— 候选队列。
func (h *Handler) handleCandidates(w http.ResponseWriter, r *http.Request, _ string) {
	res, err := h.svc.EdgeCandidates(r.URL.Query().Get("status"))
	if err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, res)
}

// handleCandidateDecision 专家裁决：approve 落 draft 边；reject 留痕不落边。
func (h *Handler) handleCandidateDecision(approve bool) func(http.ResponseWriter, *http.Request, string) {
	return func(w http.ResponseWriter, r *http.Request, actor string) {
		reason := ""
		if !approve {
			var req struct {
				Reason string `json:"reason"`
			}
			if !decodeJSONBody(w, r, &req) {
				return
			}
			reason = req.Reason
		}
		res, err := h.svc.DecideEdgeCandidate(r.PathValue("id"), actor, approve, reason)
		if err != nil {
			candidateWriteErr(w, err)
			return
		}
		writeJSON(w, http.StatusOK, res)
	}
}

// decodeJSONBody 统一解码：单对象、有界、未知字段拒绝。
func decodeJSONBody[T any](w http.ResponseWriter, r *http.Request, v *T) bool {
	in, ok := reviewBody[T](w, r, true)
	if !ok {
		return false
	}
	*v = *in
	return true
}

// candidateWriteErr 候选写路径错误映射（对齐 reviewResult 语义）。
func candidateWriteErr(w http.ResponseWriter, err error) {
	switch {
	case errors.Is(err, service.ErrGovernanceConflict),
		errors.Is(err, repository.ErrGovernanceConflict):
		writeErr(w, http.StatusConflict, "candidate review conflicts with current state")
	case errors.Is(err, repository.ErrNotFound):
		writeErr(w, http.StatusNotFound, "referenced entity not found")
	case errors.Is(err, service.ErrGovernanceInvalid):
		writeErr(w, http.StatusBadRequest, err.Error())
	default:
		writeErr(w, http.StatusBadRequest, err.Error())
	}
}
