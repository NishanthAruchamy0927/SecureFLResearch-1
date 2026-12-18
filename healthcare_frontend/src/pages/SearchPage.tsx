import { useState, type FormEvent } from 'react'
import { AlertTriangle, Search } from 'lucide-react'
import { api, explainError } from '../api'
import type { SearchData } from '../types'

type Mode = 'hybrid' | 'vector' | 'bm25'

/** Direct search of the local knowledge index. Uses no Gemini quota. */
export function SearchPage({ indexBuilt }: { indexBuilt: boolean | null }) {
  const [query, setQuery] = useState('')
  const [mode, setMode] = useState<Mode>('hybrid')
  const [topK, setTopK] = useState(5)
  const [busy, setBusy] = useState(false)
  const [data, setData] = useState<SearchData | null>(null)
  const [warnings, setWarnings] = useState<string[]>([])
  const [error, setError] = useState<string | null>(null)

  async function run(e: FormEvent) {
    e.preventDefault()
    if (query.trim().length < 2 || busy) return
    setBusy(true)
    setError(null)
    try {
      const env = await api.search(query.trim(), topK, mode)
      setData(env.data)
      setWarnings([...env.warnings, ...(env.data.warnings ?? [])])
    } catch (err: unknown) {
      const info = explainError(err)
      setError(`${info.title}: ${info.detail}`)
      setData(null)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="page">
      <header className="page-head">
        <h1>Knowledge search</h1>
        <p className="muted">Searches the project's documents and result tables in the local index. No Gemini call, so it works when the quota is used up.</p>
      </header>
      {indexBuilt === false && (
        <p className="notice warn"><AlertTriangle size={14} /> The knowledge index is not built. Run <code>.venv\Scripts\python.exe -m securefl_agent.rag update</code> in healthcare_extension.</p>
      )}
      <form className="search-form" onSubmit={run}>
        <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="e.g. Krum condition on n and f"
          aria-label="Search query" maxLength={1000} />
        <select value={mode} onChange={(e) => setMode(e.target.value as Mode)} aria-label="Search mode">
          <option value="hybrid">Hybrid</option>
          <option value="vector">Semantic</option>
          <option value="bm25">Keyword</option>
        </select>
        <select value={topK} onChange={(e) => setTopK(Number(e.target.value))} aria-label="Number of results">
          {[3, 5, 10, 20].map((k) => <option key={k} value={k}>{k} results</option>)}
        </select>
        <button type="submit" className="primary" disabled={busy || query.trim().length < 2}><Search size={14} /> Search</button>
      </form>
      {error && <p className="notice warn" role="alert"><AlertTriangle size={14} /> {error}</p>}
      {warnings.map((w) => <p key={w} className="notice warn"><AlertTriangle size={14} /> {w}</p>)}
      {data && !data.evidence_found && (
        <p className="notice">{data.message ?? 'No passage passed the relevance threshold for this query.'}</p>
      )}
      {data && data.results.length > 0 && (
        <ol className="results">
          {data.results.map((r) => (
            <li key={r.chunk_id} className="result">
              <div className="result-head">
                <span className="mono cite-chip verified static">{r.citation}</span>
                <span className="badge">{r.source_type.replace('_', ' ')}</span>
                {r.stale && <span className="badge warn">file changed since indexing</span>}
                {r.instruction_flags.length > 0 && <span className="badge warn" title={r.instruction_flags.join(', ')}>contains instruction-like text</span>}
                <span className="meta-line">similarity {r.scores.vector_similarity?.toFixed(3) ?? '–'}</span>
              </div>
              <div className="result-heading">{r.heading}</div>
              <pre className="quote">{r.text}</pre>
            </li>
          ))}
        </ol>
      )}
      <p className="fine-print">Passages are quoted from project files and are untrusted data. Research prototype on MNIST; not clinical evidence.</p>
    </div>
  )
}
