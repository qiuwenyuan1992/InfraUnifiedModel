package handler

import (
	"encoding/json"
	"errors"
	"io"
	"net/http"

	"UnifiedInfraOKB/internal/repository"
	"UnifiedInfraOKB/internal/service"
)

type reviewService interface {
	PendingEdges() (*service.PendingEdgesResult, error)
	ApproveEdgeBatch(service.ApproveEdgeBatchInput, string) (*service.ApproveEdgeBatchResult, error)
	EdgeGovernance(string) (*service.EdgeGovernanceResult, error)
	CreateEdgeProposal(string, service.EdgeProposalInput, string) (*service.EdgeProposalResult, error)
	ApproveEdgeProposal(string, string, string) (*service.EdgeProposalResult, error)
	RejectEdgeProposal(string, string, string, string) (*service.EdgeProposalResult, error)
	DecideEdge(string, string, string, bool) (string, error)
}

// 只接受单个 JSON 对象；较大的批次也须有界。批准、退回提案允许空体。
func reviewBody[T any](w http.ResponseWriter, r *http.Request, optional bool) (*T, bool) {
	d := json.NewDecoder(http.MaxBytesReader(w, r.Body, 8<<20))
	d.DisallowUnknownFields()
	d.UseNumber()
	var v *T
	err := d.Decode(&v)
	if err == io.EOF && optional {
		return new(T), true
	}
	if err == nil && v != nil && d.Decode(new(json.RawMessage)) == io.EOF {
		return v, true
	}
	writeErr(w, http.StatusBadRequest, "invalid JSON body")
	return nil, false
}

func reviewResult(w http.ResponseWriter, status int, result any, err error) {
	switch {
	case err == nil:
		writeJSON(w, status, result)
	case errors.Is(err, service.ErrGovernanceConflict):
		writeErr(w, http.StatusConflict, "review conflict; reload current revision")
	case errors.Is(err, repository.ErrNotFound):
		writeErr(w, http.StatusNotFound, "edge or proposal not found")
	case errors.Is(err, service.ErrGovernanceInvalid):
		writeErr(w, http.StatusBadRequest, err.Error())
	default:
		writeErr(w, http.StatusInternalServerError, "review service failed")
	}
}

func (h *Handler) handlePendingEdges(w http.ResponseWriter, _ *http.Request, _ string) {
	v, err := h.review.PendingEdges()
	reviewResult(w, http.StatusOK, v, err)
}
func (h *Handler) handleGovernance(w http.ResponseWriter, r *http.Request, _ string) {
	v, err := h.review.EdgeGovernance(r.PathValue("id"))
	reviewResult(w, http.StatusOK, v, err)
}
func (h *Handler) handleApproveBatch(w http.ResponseWriter, r *http.Request, actor string) {
	in, ok := reviewBody[service.ApproveEdgeBatchInput](w, r, false)
	if !ok {
		return
	}
	v, err := h.review.ApproveEdgeBatch(*in, actor)
	reviewResult(w, http.StatusOK, v, err)
}
func (h *Handler) handleCreateProposal(w http.ResponseWriter, r *http.Request, actor string) {
	// 这是完整替换而非 PATCH；字段缺失不能被解释成清空正式值。
	type proposalBody struct {
		service.EdgeProposalInput
		Time *string `json:"time_constraints"`
	}
	in, ok := reviewBody[proposalBody](w, r, false)
	if !ok {
		return
	}
	if in.Conditions == nil || in.Time == nil {
		writeErr(w, http.StatusBadRequest, "conditions and time_constraints are required")
		return
	}
	in.TimeConstraints = *in.Time
	v, err := h.review.CreateEdgeProposal(r.PathValue("id"), in.EdgeProposalInput, actor)
	reviewResult(w, http.StatusCreated, v, err)
}
func (h *Handler) proposalDecision(approve bool) func(http.ResponseWriter, *http.Request, string) {
	return func(w http.ResponseWriter, r *http.Request, actor string) {
		e, p := r.PathValue("id"), r.PathValue("proposalId")
		var v *service.EdgeProposalResult
		var err error
		if approve {
			if _, ok := reviewBody[struct{}](w, r, true); !ok {
				return
			}
			v, err = h.review.ApproveEdgeProposal(e, p, actor)
		} else {
			in, ok := reviewBody[struct {
				Reason string `json:"reason"`
			}](w, r, true)
			if !ok {
				return
			}
			v, err = h.review.RejectEdgeProposal(e, p, actor, in.Reason)
		}
		reviewResult(w, http.StatusOK, v, err)
	}
}
func (h *Handler) singleDecision(approve bool) func(http.ResponseWriter, *http.Request, string) {
	return func(w http.ResponseWriter, r *http.Request, actor string) {
		in, ok := reviewBody[struct {
			RevisionID string `json:"revision_id"`
		}](w, r, false)
		if !ok {
			return
		}
		rev, err := h.review.DecideEdge(r.PathValue("id"), in.RevisionID, actor, approve)
		status := "draft"
		if approve {
			status = "curated"
		}
		reviewResult(w, http.StatusOK, map[string]string{"revision_id": rev, "status": status}, err)
	}
}
