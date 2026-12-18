import { useEffect, useState } from 'react'
import { AlertTriangle, CheckCircle2, FileText, X } from 'lucide-react'
import { api, explainError } from '../api'
import { normalizeCitation } from '../citations'
import type { EvidenceQuote } from '../types'
import type { CitationState } from './Answer'

interface Props {
  conversationId: string | null
  citation: string
  state: CitationState
  onClose: () => void
}

/** The exact lines behind a citation, fetched from the backend's read-only quote endpoint. */
export function EvidencePanel({ conversationId, citation, state, onClose }: Props) {
  const [quote, setQuote] = useState<EvidenceQuote | null>(null)
  const [error, setError] = useState<string | null>(null)
  const cite = normalizeCitation(citation)

  useEffect(() => {
    let live = true
    setQuote(null)
    setError(null)
    if (!conversationId || state === 'unverified') return
    api.evidence(conversationId, cite)
      .then((q) => { if (live) setQuote(q) })
      .catch((e: unknown) => { if (live) setError(explainError(e).detail) })
    return () => { live = false }
  }, [conversationId, cite, state])

  return (
    <aside className="evidence-panel" aria-label={`Evidence for ${cite}`}>
      <header>
        <div>
          <span className="eyebrow">Evidence</span>
          <h3 className="mono">{cite}</h3>
        </div>
        <button type="button" className="icon-button" onClick={onClose} aria-label="Close evidence">
          <X size={16} />
        </button>
      </header>
      {state === 'unverified' && (
        <p className="notice warn">
          <AlertTriangle size={15} /> No tool returned this citation in this conversation, so it
          cannot be checked. Treat the statement it supports as unverified.
        </p>
      )}
      {error && <p className="notice warn"><AlertTriangle size={15} /> {error}</p>}
      {state !== 'unverified' && !quote && !error && <p className="muted">Loading the quoted lines…</p>}
      {quote && (
        <>
          <dl className="evidence-meta">
            <dt>File</dt><dd className="mono"><FileText size={13} /> {quote.path}</dd>
            <dt>Lines</dt><dd className="mono">{quote.lines[0]}–{quote.lines[1]}{quote.truncated ? ' (truncated)' : ''}</dd>
            {quote.heading && <><dt>Section</dt><dd>{quote.heading}</dd></>}
            <dt>File check</dt>
            <dd>{quote.unchanged
              ? <span className="ok"><CheckCircle2 size={13} /> unchanged since the tool read it</span>
              : <span className="warn"><AlertTriangle size={13} /> file changed since the tool read it</span>}</dd>
          </dl>
          <pre className="quote">{quote.text}</pre>
          <p className="fine-print">{quote.notice}</p>
        </>
      )}
    </aside>
  )
}
