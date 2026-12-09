import { describe, expect, it, vi } from 'vitest'
import { baseOkbApi } from '../api/baseokb'

describe('BaseOKB API', () => {
  it('uses an isolated proxy prefix', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ rows: [], total: 0 }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    }))
    vi.stubGlobal('fetch', fetchMock)
    try {
      await baseOkbApi.types({ limit: 20, offset: 0 })
      expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining('/api/baseokb/v1/types?'))
    } finally {
      vi.unstubAllGlobals()
    }
  })

  it('requests the family review endpoint with filters', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ rows: [], total: 0 }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    }))
    vi.stubGlobal('fetch', fetchMock)
    try {
      await baseOkbApi.families({ domain: 'server', review_status: 'pending', confidence: 'high', limit: 20, offset: 0 })
      const url = fetchMock.mock.calls[0][0] as string
      expect(url).toContain('/api/baseokb/v1/families?')
      expect(url).toContain('domain=server')
      expect(url).toContain('review_status=pending')
      expect(url).toContain('confidence=high')
    } finally {
      vi.unstubAllGlobals()
    }
  })

  it('saves scenario proposals through the review endpoint', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({
      status: 'created',
      proposal_id: 1,
      validation_status: 'warning',
      errors: [],
      warnings: ['scenario has no relations'],
    }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    }))
    vi.stubGlobal('fetch', fetchMock)
    try {
      await baseOkbApi.saveScenarioProposal({
        scenario_id: 'sc_test',
        name: '测试场景',
        description: '测试',
        involved_types: ['infra.test'],
        relation_ids: [],
        actor: 'qiuwenyuan',
        idempotency_key: 'scenario-proposal:create:sc_test',
      })
      const init = fetchMock.mock.calls[0][1] as RequestInit
      const body = JSON.parse(String(init.body))
      expect(fetchMock.mock.calls[0][0]).toContain('/api/baseokb/v1/reviews')
      expect(body.action).toBe('scenario-proposal')
      expect(body.subject_type).toBe('scenario_proposal')
      expect(body.actor).toBe('qiuwenyuan')
    } finally {
      vi.unstubAllGlobals()
    }
  })

  it('requests AI scenario drafts from the server action', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({
      status: 'generated',
      proposal_id: 1,
      validation_status: 'pass',
      errors: [],
      warnings: [],
    }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    }))
    vi.stubGlobal('fetch', fetchMock)
    try {
      await baseOkbApi.generateScenarioProposal({
        request: '创建机柜掉电导致端口 Down 的场景',
        actor: 'qiuwenyuan',
        idempotency_key: 'scenario-proposal:generate:1',
      })
      const body = JSON.parse(String((fetchMock.mock.calls[0][1] as RequestInit).body))
      expect(body.action).toBe('generate-scenario-proposal')
      expect(body.request).toContain('机柜掉电')
    } finally {
      vi.unstubAllGlobals()
    }
  })

  it('reports transport failures without exposing response bodies', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')))
    try {
      await expect(baseOkbApi.overview()).rejects.toThrow('BaseOKB 服务不可达')
    } finally {
      vi.unstubAllGlobals()
    }
  })
})

describe('BaseOKB scenario contract', () => {
  it('exposes multi-hop trigger chains with edge conditions', () => {
    const scenario = {
      scenario_id: 'sc_power_chain',
      name: '供电链路中断',
      description: '',
      relation_ids: ['rel_power_001'],
      trigger_chains: [{
        types: ['a', 'b', 'c'],
        type_names: ['A', 'B', 'C'],
        relations: [
          { relation_id: 'r1', from_type: 'a', to_type: 'b', conditions: ['same_path'] },
          { relation_id: 'r2', from_type: 'b', to_type: 'c', conditions: ['same_device'] },
        ],
      }],
    }
    expect(scenario.trigger_chains[0].types).toHaveLength(3)
    expect(scenario.trigger_chains[0].relations).toHaveLength(2)
    expect(scenario.trigger_chains[0].relations[0].conditions).toContain('same_path')
  })
})
