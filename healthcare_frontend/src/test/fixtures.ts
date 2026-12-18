import type { ChatResponse, Health, ProviderStatus } from '../types'

export const usage = { input_tokens: 100, output_tokens: 20, cache_creation_input_tokens: 0, cache_read_input_tokens: 0, total_tokens: 120 }

export function chatResponse(over: Partial<ChatResponse> = {}): ChatResponse {
  return {
    conversation_id: 'conv-abc',
    answer: 'Multi-Krum is most robust [K1.E2]; see FINAL_RESULTS.csv#L22 and K9.E9.',
    status: 'complete',
    generated_by: { provider: 'gemini', requested_model: 'gemini-test', served_models: ['gemini-test'], fallback_used: false },
    stop_reason: 'end_turn',
    tool_activity: [
      { kind: 'prefetch', round: 0, tool: 'search_knowledge_base', ok: true, sources: ['FINAL_RESULTS.csv'], evidence_found: true },
      { kind: 'tool', round: 1, tool: 'compare_aggregation_algorithms', ok: true, sources: ['FINAL_RESULTS.csv'], call_id: 'c1', duration_ms: 21.8 },
    ],
    citations: [{ id: 'K1.E2', citation: 'FINAL_RESULTS.csv#L20-L24', path: 'FINAL_RESULTS.csv', lines: [20, 24] }],
    validation: {
      citations_found: 3,
      verified: [{ citation: 'K1.E2' }, { citation: 'FINAL_RESULTS.csv#L22' }],
      unverified: [{ citation: 'K9.E9' }],
      grounded: false,
      warnings: [],
    },
    usage: { turn: usage, conversation: usage, llm_calls: 2, tool_calls: 1 },
    limits_hit: [],
    warnings: ['The answer contains citations that no tool returned in this conversation: K9.E9.'],
    seconds: 12.3,
    notice: 'Research prototype on MNIST; not clinical evidence or advice.',
    ...over,
  }
}

export const health: Health = { status: 'ok', service: 'securefl-agent', version: '0.0.1', llm_mode: 'online', knowledge_index_built: true, notice: 'Research prototype on MNIST; not a clinical system.' }

export function providerStatus(over: Partial<ProviderStatus> = {}): ProviderStatus {
  return {
    provider: 'gemini', mode: 'online', model: 'gemini-test', api_key_configured: true, reason: null,
    limits: { max_llm_rounds: 6, max_tool_calls: 12, tool_timeout_s: 30, tool_result_max_chars: 24000, max_message_chars: 8000, max_turns: 30, max_tokens_per_conversation: 600000 },
    rag_prefetch: true, tools: [], ...over,
  }
}

type Route = (url: string, init?: RequestInit) => { status: number; body?: unknown } | undefined

/** A fetch stub: routes return {status, body}; every call is recorded. */
export function stubFetch(route: Route) {
  const calls: { url: string; init?: RequestInit }[] = []
  const fn = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    calls.push({ url, init })
    const r = route(url, init)
    if (!r) return new Response(JSON.stringify({ error: { type: 'not_found', message: 'Not Found' } }), { status: 404 })
    return new Response(r.status === 204 ? null : JSON.stringify(r.body), { status: r.status, headers: { 'Content-Type': 'application/json; charset=utf-8' } })
  }
  return { fn, calls }
}
