// Minimal typed client for the agent backend. All requests go to /api on this origin
// (Vite forwards them to 127.0.0.1:8100). No credentials are ever handled here.
import type {
  ChatResponse, EvidenceQuote, Health, ProviderStatus, SearchData, ToolEnvelope, ToolSchema,
} from './types'

export const API_BASE = '/api'

/** A structured backend error: {"error": {"type", "message", "retry_after"?}}. */
export class ApiError extends Error {
  readonly type: string
  readonly status: number
  readonly retryAfter: number | null

  constructor(type: string, message: string, status: number, retryAfter: number | null = null) {
    super(message)
    this.name = 'ApiError'
    this.type = type
    this.status = status
    this.retryAfter = retryAfter
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(API_BASE + path, {
      ...init,
      headers: { Accept: 'application/json', ...(init?.body ? { 'Content-Type': 'application/json' } : {}) },
      credentials: 'omit',
      referrerPolicy: 'no-referrer',
    })
  } catch {
    throw new ApiError('backend_unreachable',
      'Cannot reach the agent server on 127.0.0.1:8100. Start it with: '
      + '.venv\\Scripts\\python.exe -m securefl_agent.api', 0)
  }
  if (res.status === 204) return undefined as T
  let body: unknown = null
  try {
    body = await res.json()
  } catch {
    body = null
  }
  if (!res.ok) {
    const err = (body as { error?: { type?: string; message?: string; retry_after?: number } } | null)?.error
    if (err?.type) {
      throw new ApiError(err.type, err.message ?? 'Request failed', res.status, err.retry_after ?? null)
    }
    // tool endpoints return the tool envelope with ok=false
    const envErr = (body as ToolEnvelope<unknown> | null)?.error
    if (envErr?.type) throw new ApiError(envErr.type, envErr.message, res.status)
    throw new ApiError(res.status === 502 || res.status === 504 ? 'backend_unreachable' : 'http_error',
      `The agent server answered HTTP ${res.status}.`, res.status)
  }
  return body as T
}

export const api = {
  health: () => request<Health>('/health'),
  providerStatus: (check = false) => request<ProviderStatus>(`/provider/status${check ? '?check=true' : ''}`),
  tools: () => request<{ tools: ToolSchema[]; auto_executable: string[] }>('/tools'),
  chat: (message: string, conversationId: string | null) =>
    request<ChatResponse>('/agent/chat', {
      method: 'POST',
      body: JSON.stringify(conversationId ? { message, conversation_id: conversationId } : { message }),
    }),
  evidence: (conversationId: string, cite: string) =>
    request<EvidenceQuote>(
      `/conversations/${encodeURIComponent(conversationId)}/evidence?cite=${encodeURIComponent(cite)}`),
  resetConversation: (conversationId: string) =>
    request<unknown>(`/conversations/${encodeURIComponent(conversationId)}/reset`, { method: 'POST' }),
  deleteConversation: (conversationId: string) =>
    request<void>(`/conversations/${encodeURIComponent(conversationId)}`, { method: 'DELETE' }),
  search: (query: string, topK: number, mode: 'hybrid' | 'vector' | 'bm25') =>
    request<ToolEnvelope<SearchData>>('/knowledge/search', {
      method: 'POST',
      body: JSON.stringify({ query, top_k: topK, mode }),
    }),
}

/** Plain-language explanation for each error type the backend can return. */
export function explainError(err: unknown): { title: string; detail: string; retryAfter: number | null; retryable: boolean } {
  if (!(err instanceof ApiError)) {
    return { title: 'Unexpected error', detail: String(err), retryAfter: null, retryable: true }
  }
  const t: Record<string, [string, boolean]> = {
    backend_unreachable: ['Agent server not reachable', true],
    llm_unavailable: ['Agent is offline', false],
    llm_rate_limited: ['Gemini rate limit reached', true],
    llm_credits_exhausted: ['Gemini quota used up', true],
    llm_overloaded: ['Gemini is overloaded', true],
    llm_timeout: ['Gemini did not answer in time', true],
    llm_network_error: ['Cannot reach Gemini', true],
    llm_auth_error: ['Gemini rejected the API key', false],
    llm_permission_denied: ['The key may not use this model', false],
    llm_model_not_found: ['Gemini model not found', false],
    llm_request_too_large: ['Conversation too long', false],
    patient_data_rejected: ['Message rejected: possible patient identifier', false],
    invalid_request: ['Invalid message', false],
    conversation_busy: ['Still answering the previous message', true],
    conversation_limit: ['Conversation limit reached', false],
    conversation_not_found: ['Conversation expired', false],
    too_many_conversations: ['Too many open conversations', true],
  }
  const [title, retryable] = t[err.type] ?? ['Request failed', true]
  return { title, detail: err.message, retryAfter: err.retryAfter, retryable }
}
