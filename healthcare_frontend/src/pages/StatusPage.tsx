import { useEffect, useState } from 'react'
import { AlertTriangle, CheckCircle2, RefreshCw } from 'lucide-react'
import { api, explainError } from '../api'
import type { Health, ProviderStatus, ToolSchema } from '../types'

interface Props {
  health: Health | null
  status: ProviderStatus | null
  error: string | null
  onRefresh: () => void
}

const Yes = ({ ok, yes, no }: { ok: boolean; yes: string; no: string }) =>
  ok ? <span className="ok"><CheckCircle2 size={13} /> {yes}</span> : <span className="warn"><AlertTriangle size={13} /> {no}</span>

export function StatusPage({ health, status, error, onRefresh }: Props) {
  const [tools, setTools] = useState<ToolSchema[]>([])
  const [toolError, setToolError] = useState<string | null>(null)
  const [check, setCheck] = useState<string | null>(null)
  const [checking, setChecking] = useState(false)

  useEffect(() => {
    api.tools().then((t) => setTools(t.tools)).catch((e: unknown) => setToolError(explainError(e).detail))
  }, [])

  async function connectivity() {
    setChecking(true)
    setCheck(null)
    try {
      await api.providerStatus(true)
      setCheck('Gemini answered the connectivity check (model metadata only, no tokens used).')
    } catch (e: unknown) {
      const info = explainError(e)
      setCheck(`${info.title}: ${info.detail}`)
    } finally {
      setChecking(false)
    }
  }

  return (
    <div className="page">
      <header className="page-head">
        <h1>Status</h1>
        <p className="muted">Live state of the local agent server. Checking it uses no Gemini quota.</p>
      </header>
      {error && <p className="notice warn" role="alert"><AlertTriangle size={14} /> {error}</p>}
      <div className="cards">
        <section className="card">
          <span className="eyebrow">Language model</span>
          <dl className="kv">
            <dt>Provider</dt><dd>{status?.provider ?? '–'}</dd>
            <dt>Model</dt><dd className="mono">{status?.model ?? 'not set'}</dd>
            <dt>Mode</dt><dd>{status ? <Yes ok={status.mode === 'online'} yes="online" no={`offline – ${status.reason ?? ''}`} /> : '–'}</dd>
            <dt>API key</dt><dd>{status ? <Yes ok={status.api_key_configured} yes="configured on the server" no="not configured" /> : '–'}</dd>
          </dl>
          <div className="row">
            <button type="button" className="secondary" onClick={onRefresh}><RefreshCw size={14} /> Refresh</button>
            <button type="button" className="secondary" onClick={() => void connectivity()} disabled={checking || status?.mode !== 'online'}>
              Check connection to Gemini
            </button>
          </div>
          {check && <p className="fine-print">{check}</p>}
        </section>
        <section className="card">
          <span className="eyebrow">Server</span>
          <dl className="kv">
            <dt>Service</dt><dd>{health ? `${health.service} ${health.version}` : '–'}</dd>
            <dt>Knowledge index</dt><dd>{health ? <Yes ok={health.knowledge_index_built} yes="built" no="not built" /> : '–'}</dd>
            <dt>Automatic retrieval</dt><dd>{status ? (status.rag_prefetch ? 'on' : 'off') : '–'}</dd>
          </dl>
          <p className="fine-print">{health?.notice}</p>
        </section>
        {status && (
          <section className="card">
            <span className="eyebrow">Limits per request</span>
            <dl className="kv">
              <dt>Model rounds</dt><dd className="num">{status.limits.max_llm_rounds}</dd>
              <dt>Tool calls</dt><dd className="num">{status.limits.max_tool_calls}</dd>
              <dt>Tool timeout</dt><dd className="num">{status.limits.tool_timeout_s} s</dd>
              <dt>Message length</dt><dd className="num">{status.limits.max_message_chars.toLocaleString('en-US')} chars</dd>
              <dt>Turns per conversation</dt><dd className="num">{status.limits.max_turns}</dd>
              <dt>Tokens per conversation</dt><dd className="num">{status.limits.max_tokens_per_conversation.toLocaleString('en-US')}</dd>
            </dl>
          </section>
        )}
      </div>
      <section className="card">
        <span className="eyebrow">Research tools ({tools.length}) – all read-only</span>
        {toolError && <p className="notice warn">{toolError}</p>}
        <ul className="tool-list">
          {tools.map((t) => (
            <li key={t.name}><span className="mono tool-name">{t.name}</span><span>{t.description}</span></li>
          ))}
        </ul>
      </section>
    </div>
  )
}
