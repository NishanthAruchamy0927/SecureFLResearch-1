import { useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { AlertTriangle, CheckCircle2, MessageSquarePlus, RotateCcw, Send, ShieldAlert, Trash2 } from 'lucide-react'
import { api, ApiError, explainError } from '../api'
import { citationStates } from '../citations'
import { Answer, type CitationState } from '../components/Answer'
import { ActivityPanel } from '../components/ActivityPanel'
import { EvidencePanel } from '../components/EvidencePanel'
import type { ChatResponse, ProviderStatus } from '../types'

interface TurnError { title: string; detail: string; retryAfter: number | null; retryable: boolean; at: number }

interface Turn {
  id: number
  question: string
  pending: boolean
  startedAt: number
  response?: ChatResponse
  error?: TurnError
}

interface Conversation {
  localId: number
  conversationId: string | null
  turns: Turn[]
}

let nextId = 1
const newConversation = (): Conversation => ({ localId: nextId++, conversationId: null, turns: [] })

const EXAMPLES = [
  'Which aggregator is most robust to the scaling attack under non-IID data?',
  'What condition on n and f does this project require for Krum?',
  'What are the main limitations of this study?',
]

function useNow(active: boolean): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!active) return
    const t = setInterval(() => setNow(Date.now()), 500)
    return () => clearInterval(t)
  }, [active])
  return now
}

function StatusBadge({ res }: { res: ChatResponse }) {
  const label: Record<string, string> = {
    complete: 'complete', truncated: 'cut off at the token limit', refused: 'declined', error: 'error',
  }
  const grounded = res.validation.grounded
  return (
    <div className="answer-meta">
      <span className={`badge ${res.status === 'complete' ? 'ok' : 'warn'}`}>{label[res.status] ?? res.status}</span>
      <span className={`badge ${grounded ? 'ok' : 'warn'}`}>
        {grounded ? <CheckCircle2 size={12} /> : <AlertTriangle size={12} />}
        {grounded ? `${res.validation.verified.length} verified citation${res.validation.verified.length === 1 ? '' : 's'}`
          : res.validation.unverified.length > 0 ? 'contains unverified citations' : 'no verified citations'}
      </span>
      <span className="meta-line">{res.seconds.toFixed(1)} s · {res.usage.turn.total_tokens.toLocaleString('en-US')} tokens</span>
    </div>
  )
}

function ErrorBox({ error, onRetry, disabled }: { error: TurnError; onRetry: () => void; disabled: boolean }) {
  const now = useNow(error.retryAfter !== null)
  const remaining = error.retryAfter === null ? 0 : Math.max(0, Math.ceil(error.at / 1000 + error.retryAfter - now / 1000))
  const mins = Math.floor(remaining / 60)
  const secs = remaining % 60
  return (
    <div className="error-box" role="alert">
      <strong><AlertTriangle size={15} /> {error.title}</strong>
      <p>{error.detail}</p>
      {remaining > 0 && <p className="countdown">Google suggests waiting {mins > 0 ? `${mins} min ` : ''}{secs} s before retrying.</p>}
      {error.retryable && (
        <button type="button" className="secondary" onClick={onRetry} disabled={disabled || remaining > 0}>
          <RotateCcw size={14} /> Retry
        </button>
      )}
    </div>
  )
}

export function ChatPage({ status }: { status: ProviderStatus | null }) {
  const [conversations, setConversations] = useState<Conversation[]>(() => [newConversation()])
  const [activeLocal, setActiveLocal] = useState(() => conversations[0].localId)
  const [draft, setDraft] = useState('')
  const [selectedTurn, setSelectedTurn] = useState<number | null>(null)
  const [evidence, setEvidence] = useState<{ cite: string; state: CitationState } | null>(null)
  const threadEnd = useRef<HTMLDivElement>(null)

  const conv = conversations.find((c) => c.localId === activeLocal) ?? conversations[0]
  const pending = conv.turns.some((t) => t.pending)
  const now = useNow(pending)
  const offline = status !== null && status.mode !== 'online'
  const maxChars = status?.limits.max_message_chars ?? 8000

  const answered = conv.turns.filter((t) => t.response)
  const shownTurn = conv.turns.find((t) => t.id === selectedTurn && t.response) ?? answered[answered.length - 1]
  const shownStates = useMemo(() => citationStates(shownTurn?.response), [shownTurn])

  useEffect(() => { threadEnd.current?.scrollIntoView?.({ block: 'end' }) }, [conv.turns.length, pending])

  const update = (localId: number, fn: (c: Conversation) => Conversation) =>
    setConversations((all) => all.map((c) => (c.localId === localId ? fn(c) : c)))

  async function ask(question: string, replaceTurnId?: number) {
    const target = conv
    const turnId = replaceTurnId ?? nextId++
    const turn: Turn = { id: turnId, question, pending: true, startedAt: Date.now() }
    update(target.localId, (c) => ({
      ...c,
      turns: replaceTurnId ? c.turns.map((t) => (t.id === replaceTurnId ? turn : t)) : [...c.turns, turn],
    }))
    setSelectedTurn(null)
    try {
      const res = await api.chat(question, target.conversationId)
      update(target.localId, (c) => ({
        ...c,
        conversationId: res.conversation_id,
        turns: c.turns.map((t) => (t.id === turnId ? { ...t, pending: false, response: res } : t)),
      }))
    } catch (e: unknown) {
      const info = { ...explainError(e), at: Date.now() }
      const expired = e instanceof ApiError && e.type === 'conversation_not_found'
      update(target.localId, (c) => ({
        ...c,
        conversationId: expired ? null : c.conversationId,
        turns: c.turns.map((t) => (t.id === turnId ? { ...t, pending: false, error: expired
          ? { ...info, detail: 'The server no longer has this conversation (it was restarted or the conversation expired). Retry to start a new one.', retryable: true }
          : info } : t)),
      }))
    }
  }

  function submit(e?: FormEvent) {
    e?.preventDefault()
    const text = draft.trim()
    if (!text || pending || offline) return
    setDraft('')
    void ask(text)
  }

  function onKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      submit()
    }
  }

  function startNew() {
    const c = newConversation()
    setConversations((all) => [...all, c])
    setActiveLocal(c.localId)
    setEvidence(null)
    setSelectedTurn(null)
  }

  async function removeConversation(c: Conversation) {
    if (c.conversationId) {
      try { await api.deleteConversation(c.conversationId) } catch { /* already gone */ }
    }
    const rest = conversations.filter((x) => x.localId !== c.localId)
    const next = rest.length ? rest : [newConversation()]
    setConversations(next)
    if (c.localId === activeLocal) setActiveLocal(next[next.length - 1].localId)
    setEvidence(null)
  }

  const title = (c: Conversation) => c.turns[0]?.question.slice(0, 48) || 'New conversation'

  return (
    <div className="chat-layout">
      <nav className="conversation-list" aria-label="Conversations">
        <button type="button" className="primary wide" onClick={startNew}><MessageSquarePlus size={15} /> New conversation</button>
        <ul>
          {conversations.map((c) => (
            <li key={c.localId} className={c.localId === conv.localId ? 'selected' : ''}>
              <button type="button" className="conv-title" onClick={() => { setActiveLocal(c.localId); setEvidence(null); setSelectedTurn(null) }}>
                {title(c)}
              </button>
              <button type="button" className="icon-button" aria-label="Delete conversation"
                onClick={() => void removeConversation(c)} disabled={c.turns.some((t) => t.pending)}>
                <Trash2 size={13} />
              </button>
            </li>
          ))}
        </ul>
        <p className="fine-print">Conversations live only in this tab and in the server's memory. Nothing is saved.</p>
      </nav>

      <section className="thread" aria-label="Conversation">
        <div className="thread-scroll">
          {conv.turns.length === 0 && (
            <div className="empty-state">
              <h2>Ask about the SecureFL research</h2>
              <p className="muted">The agent answers from this project's results and documents, cites its sources, and says when evidence is missing.</p>
              <div className="examples">
                {EXAMPLES.map((q) => (
                  <button type="button" key={q} className="example" onClick={() => setDraft(q)} disabled={offline}>{q}</button>
                ))}
              </div>
            </div>
          )}
          {conv.turns.map((t) => {
            const states = citationStates(t.response)
            return (
              <article key={t.id} className={`turn ${shownTurn?.id === t.id ? 'selected' : ''}`}>
                <div className="question">{t.question}</div>
                {t.pending && (
                  <div className="pending" aria-live="polite">
                    <span className="spinner" /> The agent is researching… {Math.max(0, Math.floor((now - t.startedAt) / 1000))} s
                    <span className="muted"> (usually 10–30 s)</span>
                  </div>
                )}
                {t.response && (
                  <div className="answer" onClick={() => setSelectedTurn(t.id)}>
                    <Answer text={t.response.answer || '(empty answer)'} citationState={states}
                      onCite={(cite) => { setSelectedTurn(t.id); setEvidence({ cite, state: states(cite) }) }} />
                    <StatusBadge res={t.response} />
                    {t.response.warnings.length > 0 && (
                      <ul className="warnings">
                        {t.response.warnings.map((w) => <li key={w}><AlertTriangle size={13} /> {w}</li>)}
                      </ul>
                    )}
                  </div>
                )}
                {t.error && <ErrorBox error={t.error} disabled={pending} onRetry={() => void ask(t.question, t.id)} />}
              </article>
            )
          })}
          <div ref={threadEnd} />
        </div>

        <form className="composer" onSubmit={submit}>
          {offline && (
            <p className="notice warn"><AlertTriangle size={14} /> The agent is offline: {status?.reason ?? 'no model configured'}. Knowledge search still works.</p>
          )}
          <textarea value={draft} onChange={(e) => setDraft(e.target.value)} onKeyDown={onKey}
            maxLength={maxChars} rows={3} disabled={offline}
            placeholder="Ask a research question… (Enter to send, Shift+Enter for a new line)"
            aria-label="Message" />
          <div className="composer-foot">
            <span className="fine-print"><ShieldAlert size={13} /> Do not enter patient data or personal identifiers. Research prototype on MNIST.</span>
            <span className="fine-print num">{draft.length}/{maxChars}</span>
            <button type="submit" className="primary" disabled={!draft.trim() || pending || offline}>
              <Send size={14} /> Send
            </button>
          </div>
        </form>
      </section>

      <div className="side-column">
        {evidence
          ? <EvidencePanel conversationId={conv.conversationId} citation={evidence.cite}
              state={shownStates(evidence.cite) === 'unknown' ? evidence.state : shownStates(evidence.cite)}
              onClose={() => setEvidence(null)} />
          : <ActivityPanel response={shownTurn?.response} />}
      </div>
    </div>
  )
}
