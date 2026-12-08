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

  it('reports transport failures without exposing response bodies', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')))
    try {
      await expect(baseOkbApi.overview()).rejects.toThrow('BaseOKB 服务不可达')
    } finally {
      vi.unstubAllGlobals()
    }
  })
})
