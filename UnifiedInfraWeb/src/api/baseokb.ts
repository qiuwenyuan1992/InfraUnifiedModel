export class BaseOkbApiError extends Error {
  constructor(public status: number, message: string) {
    super(message)
    this.name = 'BaseOkbApiError'
  }
}

export interface Page<T> {
  rows: T[]
  total: number
}

export interface BaseOkbType {
  l2_type: string
  l2_name: string
  status: 'draft'
  evidence_basis: string
  incident_support_count: number
  candidate_count: number
  rule_count: number
  enabled_count: number
  domains: string
}

export interface BaseOkbRule {
  record_uid: string
  source_rule_id: string
  rule_name: string
  domain: string
  channel: string
  enabled: boolean
  candidate_fault_type: string
  family_type: string
  l2_type: string
  l2_name: string
  semantic_role: string
  scenario_ids: string[]
  relation_ids: string[]
  relation_conditions: string[]
  evidence_basis: string
  incident_support_count: number
  raw_ref: string
}

export interface BaseOkbScenario {
  scenario_id: string
  name: string
  description: string
  relation_ids: string[]
  trigger_chains: {
    types: string[]
    type_names: string[]
    relations: {
      relation_id: string
      from_type: string
      to_type: string
      conditions: string[]
    }[]
  }[]
}

export interface BaseOkbRelation {
  relation_id: string
  relation_type: 'trigger' | 'risk' | 'indicate'
  traversable: boolean
  from_type: string
  to_type: string
  conditions: string[]
  propagation_kind: '' | 'object_cross_domain' | 'instance_dependent' | 'source_overlap' | 'observation_annotation'
  from_object_domain: string
  to_object_domain: string
  cross_domain_review_basis: string
  evidence_basis: string
  incident_support_count: number
  scenario_ids: string[]
}

export interface BaseOkbFamily {
  domain: string
  family_type: string
  family_name: string
  fault_description: string
  discriminator: string
  rule_count: number
  enabled_count: number
  max_severity_normalized: string
  confidence: 'low' | 'medium' | 'high'
  review_status: 'active' | 'pending' | 'inactive' | 'blocked'
  candidate_types: string[]
  l2_types: string[]
  example_rules: string[]
  review_order: number
  review_task?: {
    review_task_id: number
    assigned_reviewer: string
    state: string
    lock_version: number
  } | null
  review_state?: string
}

export interface BaseOkbReviewActionResult {
  status: string
  [key: string]: unknown
}

export interface BaseOkbReviewEvent {
  review_event_id: string
  event_type: string
  old_state: string | null
  new_state: string
  actor: string
  rationale: string
  evidence_refs: string
  created_at: string
}

export interface BaseOkbOverview {
  status: string
  evidence_basis: string
  incident_support_count: number
  types: number
  rules: number
  scenarios: number
  relations: number
  trigger_relations: number
  object_cross_domain: number
  authority: string[]
  verified_by_real_incidents: false
}

export interface BaseOkbReviewStatistics {
  pending: number
  in_review: number
  approved: number
  rejected: number
  blocked: number
  skipped: number
  tasks: number
  families: number
  unreviewed: number
}

export interface BaseOkbImportSnapshot {
  snapshot_id: string
  model_version: string
  status: string
  importer_version: string
  imported_at: string | null
  created_at: string
}

export interface BaseOkbExportManifest {
  snapshot_id: string
  review_event_head: number
  exporter_version: string
  files: {
    name: string
    row_count: number
    sha256: string
  }[]
  manifest_sha256: string
  export_id?: string
  status?: string
  download_base?: string
}

export interface BaseOkbScenarioProposal {
  proposal_id: number
  source_snapshot_id: string
  base_scenario_id: string | null
  scenario_id: string
  name: string
  description: string
  involved_types: string[]
  relation_ids: string[]
  origin: 'expert' | 'ai'
  status: 'draft' | 'in_review' | 'approved' | 'rejected' | 'merged'
  validation_status: 'pass' | 'warning' | 'fail'
  validation_errors: {
    errors: string[]
    warnings: string[]
  }
  created_by: string
  created_at: string
  lock_version: number
}

export interface BaseOkbScenarioProposalDraft {
  base_scenario_id?: string
  scenario_id: string
  name: string
  description: string
  involved_types: string[]
  relation_ids: string[]
  origin?: 'expert' | 'ai'
}

export interface BaseOkbScenarioProposalSaveResult {
  status: 'created' | 'updated' | 'submitted' | string
  proposal_id: number
  validation_status: 'pass' | 'warning' | 'fail' | string
  lock_version?: number
  errors?: string[]
  warnings?: string[]
  proposal?: BaseOkbScenarioProposalDraft
  review?: Record<string, unknown>
  llm?: {
    generation_id: number
    model: string
    prompt_version: string
    messages: BaseOkbLlmMessage[]
    output: string
    usage: {
      total_tokens?: number | null
      prompt_tokens?: number | null
      completion_tokens?: number | null
    }
  }
}

export interface BaseOkbLlmStatus {
  available: boolean
  model: string
  prompt_version: string
}

export interface BaseOkbLlmMessage {
  role: 'system' | 'user' | 'assistant'
  content: string
}

export interface BaseOkbLlmGeneration {
  generation_id: number
  actor: string
  prompt_version: string
  model: string
  context_sha256: string
  output_sha256: string
  proposal_id: number | null
  total_tokens: number | null
  prompt_tokens: number | null
  completion_tokens: number | null
  error: string
  created_at: string
  output: string
  messages: BaseOkbLlmMessage[]
}

export interface BaseOkbReviewTask {
  review_task_id: number
  snapshot_id: string
  subject_type: string
  subject_id: string
  title: string
  assigned_reviewer: string
  state: 'pending' | 'in_review' | 'approved' | 'rejected' | 'blocked' | 'skipped' | string
  lock_version: number
  created_at: string
  review_subject?: Record<string, unknown>
}

async function request<T>(path: string, query: Record<string, string | number | undefined>): Promise<T> {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== '') params.set(key, String(value))
  }
  let response: Response
  try {
    response = await fetch(`/api/baseokb/v1${path}?${params}`)
  } catch {
    throw new BaseOkbApiError(0, 'BaseOKB 服务不可达，请确认 18091 服务已启动。')
  }
  let body: unknown
  try {
    body = await response.json()
  } catch {
    throw new BaseOkbApiError(response.status, 'BaseOKB 服务响应无法解析。')
  }
  if (!response.ok) {
    const message = (body as { error?: string }).error || `请求失败（HTTP ${response.status}）`
    throw new BaseOkbApiError(response.status, message)
  }
  return body as T
}

async function post<T>(path: string, payload: Record<string, unknown>): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api/baseokb/v1${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  } catch {
    throw new BaseOkbApiError(0, 'BaseOKB 服务不可达，请确认 18091 服务已启动。')
  }
  let body: unknown
  try {
    body = await response.json()
  } catch {
    throw new BaseOkbApiError(response.status, 'BaseOKB 服务响应无法解析。')
  }
  if (!response.ok && response.status !== 409) {
    const message = (body as { error?: string }).error || `请求失败（HTTP ${response.status}）`
    throw new BaseOkbApiError(response.status, message)
  }
  return body as T
}

export const baseOkbApi = {
  overview: () => request<BaseOkbOverview>('/overview', {}),
  reviewers: () => request<{ rows: string[] }>('/reviewers', {}),
  scenarioProposals: (query?: { status?: string; limit?: number; offset?: number }) =>
    request<Page<BaseOkbScenarioProposal>>('/scenario-proposals', query ?? {}),
  llmStatus: () => request<BaseOkbLlmStatus>('/llm/status', {}),
  llmGenerations: (proposal_id?: number) =>
    request<Page<BaseOkbLlmGeneration>>('/llm/generations', proposal_id ? { proposal_id } : {}),
  reviewTasks: (query?: {
    state?: string
    assigned_reviewer?: string
    subject_type?: string
    subject_id?: string
    limit?: number
    offset?: number
  }) => request<Page<BaseOkbReviewTask>>('/reviews/tasks', query ?? {}),
  reviewEvents: (query: { subject_type: 'family'; subject_id: string }) =>
    request<{ rows: BaseOkbReviewEvent[]; total: number }>('/reviews/events', query),
  reviewStatistics: () => request<BaseOkbReviewStatistics>('/review-statistics', {}),
  importHistory: () => request<{ rows: BaseOkbImportSnapshot[] }>('/import-history', {}),
  exportReview: () => post<BaseOkbExportManifest>('/reviews', {
    action: 'export',
    subject_type: 'family',
    subject_id: 'all',
    actor: 'system',
    idempotency_key: 'current',
  }),
  saveScenarioProposal: (payload: BaseOkbScenarioProposalDraft & {
    actor: string
    idempotency_key: string
  }) => post<BaseOkbScenarioProposalSaveResult>('/reviews', {
    action: 'scenario-proposal',
    subject_type: 'scenario_proposal',
    subject_id: 'new',
    ...payload,
  }),
  updateScenarioProposal: (payload: BaseOkbScenarioProposalDraft & {
    proposal_id: number
    actor: string
    idempotency_key: string
    expected_lock_version: number
  }) => post<BaseOkbScenarioProposalSaveResult>('/reviews', {
    action: 'update-scenario-proposal',
    subject_type: 'scenario_proposal',
    subject_id: String(payload.proposal_id),
    ...payload,
  }),
  generateScenarioProposal: (payload: {
    request: string
    actor: string
    idempotency_key: string
    current_draft?: BaseOkbScenarioProposalDraft & {
      proposal_id?: number
      lock_version?: number
    }
  }) =>
    post<BaseOkbScenarioProposalSaveResult>('/reviews', {
      action: 'generate-scenario-proposal',
      subject_type: 'scenario_proposal',
      subject_id: 'new',
      ...payload,
    }),
  submitScenarioProposal: (payload: {
    proposal_id: number
    actor: string
    assigned_reviewer: string
    expected_lock_version: number
    idempotency_key: string
  }) => post<BaseOkbScenarioProposalSaveResult>('/reviews', {
    action: 'submit-scenario-proposal',
    subject_type: 'scenario_proposal',
    subject_id: String(payload.proposal_id),
    ...payload,
  }),
  mergeScenarioProposals: (payload: { actor: string; idempotency_key: string }) =>
    post<{ status: string; snapshot_id: string; proposal_ids: number[] }>('/reviews', {
      action: 'merge-scenario-proposals',
      subject_type: 'scenario_proposal',
      subject_id: 'approved',
      ...payload,
    }),
  types: (query: { q?: string; domain?: string; limit: number; offset: number }) =>
    request<Page<BaseOkbType>>('/types', query),
  rules: (query: { q?: string; domain?: string; l2_type?: string; enabled?: string; limit: number; offset: number }) =>
    request<Page<BaseOkbRule>>('/rules', query),
  families: (query: { q?: string; domain?: string; review_status?: string; confidence?: string; l2_type?: string; limit: number; offset: number }) =>
    request<Page<BaseOkbFamily>>('/families', query),
  scenarios: (query: { q?: string; limit: number; offset: number }) =>
    request<Page<BaseOkbScenario>>('/scenarios', query),
  relations: (query: { q?: string; relation_type?: string; propagation_kind?: string; limit: number; offset: number }) =>
    request<Page<BaseOkbRelation>>('/relations', query),
  createReview: (payload: {
    subject_type: 'family'
    subject_id: string
    assigned_reviewer: string
    actor: string
    idempotency_key: string
  }) => post<BaseOkbReviewActionResult>('/reviews', { action: 'create', ...payload }),
  transitionReview: (payload: {
    subject_type: 'family'
    subject_id: string
    actor: string
    event_type: 'started' | 'approved' | 'rejected' | 'blocked' | 'skipped' | 'reopened'
    expected_lock_version: number
    idempotency_key: string
    evidence_refs?: string
    rationale: string
  }) => post<BaseOkbReviewActionResult>('/reviews', { action: 'transition', ...payload }),
}
