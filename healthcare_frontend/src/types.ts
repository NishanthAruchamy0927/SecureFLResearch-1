// Response shapes of the agent backend (healthcare_extension, port 8100).

export interface Usage {
  input_tokens: number
  output_tokens: number
  cache_creation_input_tokens: number
  cache_read_input_tokens: number
  total_tokens: number
}

export interface ToolActivity {
  kind: 'tool' | 'prefetch'
  round: number
  tool: string
  arguments?: Record<string, unknown>
  ok: boolean
  error_type?: string | null
  sources?: string[]
  call_id?: string
  duration_ms?: number
  evidence_found?: boolean
  turn?: number
}

export interface CitedSource {
  id: string
  citation: string
  path: string
  lines?: [number, number]
  heading?: string
  source_sha256?: string | null
  chunk_id?: string
}

export interface Validation {
  citations_found: number
  verified: { citation: string; resolves_to?: string }[]
  unverified: { citation: string; reason?: string }[]
  grounded: boolean
  warnings: string[]
}

export type TurnStatus = 'complete' | 'truncated' | 'refused' | 'error' | string

export interface ChatResponse {
  conversation_id: string
  answer: string
  status: TurnStatus
  generated_by: {
    provider: string
    requested_model: string | null
    served_models: string[]
    fallback_used: boolean
  }
  stop_reason: string | null
  tool_activity: ToolActivity[]
  citations: CitedSource[]
  validation: Validation
  usage: { turn: Usage; conversation: Usage; llm_calls: number; tool_calls: number }
  limits_hit: string[]
  warnings: string[]
  seconds: number
  notice: string
}

export interface EvidenceQuote {
  citation: string
  kind: 'knowledge_passage' | 'file_range'
  path: string
  lines: [number, number]
  truncated: boolean
  heading: string | null
  text: string
  source_sha256: string | null
  current_sha256: string
  unchanged: boolean
  notice: string
}

export interface Health {
  status: string
  service: string
  version: string
  llm_mode: 'online' | 'offline'
  knowledge_index_built: boolean
  notice: string
}

export interface ProviderStatus {
  provider: string
  mode: 'online' | 'offline'
  model: string | null
  api_key_configured: boolean
  reason: string | null
  max_output_tokens?: number
  limits: {
    max_llm_rounds: number
    max_tool_calls: number
    tool_timeout_s: number
    tool_result_max_chars: number
    max_message_chars: number
    max_turns: number
    max_tokens_per_conversation: number
  }
  rag_prefetch: boolean
  tools: string[]
}

export interface ToolSchema {
  name: string
  description: string
  input_schema: Record<string, unknown>
  read_only: boolean
}

export interface SearchResult {
  evidence_id: string
  chunk_id: string
  path: string
  source_type: string
  heading: string
  line_start: number
  line_end: number
  citation: string
  source_sha256: string
  text: string
  scores: { fused_rrf?: number; vector_similarity?: number; bm25?: number }
  instruction_flags: string[]
  untrusted: boolean
  stale: boolean
}

export interface SearchData {
  query: string
  mode: string
  evidence_found: boolean
  message: string | null
  results: SearchResult[]
  warnings: string[]
  kind?: string
}

export interface ToolEnvelope<T> {
  tool: string
  call_id: string
  ok: boolean
  data: T
  sources: { path: string; sha256: string }[]
  warnings: string[]
  notes: string[]
  error: { type: string; message: string } | null
}
