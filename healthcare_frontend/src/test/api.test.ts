import { describe, expect, it, vi } from 'vitest'
import { api, ApiError, explainError } from '../api'
import { stubFetch } from './fixtures'

describe('api client', () => {
  it('maps structured backend errors, including retry_after', async () => {
    const { fn } = stubFetch(() => ({ status: 429, body: { error: { type: 'llm_credits_exhausted', message: 'quota', retry_after: 2427 } } }))
    vi.stubGlobal('fetch', fn)
    const err = await api.chat('hi', null).catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect((err as ApiError).type).toBe('llm_credits_exhausted')
    expect((err as ApiError).retryAfter).toBe(2427)
    expect(explainError(err).title).toBe('Gemini quota used up')
  })

  it('reports an unreachable server clearly', async () => {
    vi.stubGlobal('fetch', async () => { throw new TypeError('Failed to fetch') })
    const err = await api.health().catch((e: unknown) => e)
    expect((err as ApiError).type).toBe('backend_unreachable')
  })

  it('sends only to /api on this origin, without credentials, and only the message', async () => {
    const { fn, calls } = stubFetch(() => ({ status: 200, body: {} }))
    vi.stubGlobal('fetch', fn)
    await api.chat('What is Krum?', 'conv 1')
    await api.evidence('conv 1', 'FINAL_RESULTS.csv#L22')
    expect(calls[0].url).toBe('/api/agent/chat')
    expect(calls[0].init?.credentials).toBe('omit')
    expect(JSON.parse(String(calls[0].init?.body))).toEqual({ message: 'What is Krum?', conversation_id: 'conv 1' })
    expect(calls[1].url).toBe('/api/conversations/conv%201/evidence?cite=FINAL_RESULTS.csv%23L22')
    for (const c of calls) {
      const headers = JSON.stringify(c.init?.headers ?? {})
      expect(headers.toLowerCase()).not.toMatch(/key|authorization/)
    }
  })
})
