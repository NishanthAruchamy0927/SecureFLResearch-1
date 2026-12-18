import { useCallback, useEffect, useState } from 'react'
import { Activity, MessageSquare, Moon, Search, ShieldAlert, Sun } from 'lucide-react'
import { api, explainError } from './api'
import { ChatPage } from './pages/ChatPage'
import { SearchPage } from './pages/SearchPage'
import { StatusPage } from './pages/StatusPage'
import type { Health, ProviderStatus } from './types'

type Page = 'chat' | 'search' | 'status'

const NAV: { id: Page; label: string; icon: typeof MessageSquare }[] = [
  { id: 'chat', label: 'Research chat', icon: MessageSquare },
  { id: 'search', label: 'Knowledge search', icon: Search },
  { id: 'status', label: 'Status', icon: Activity },
]

export default function App() {
  const [page, setPage] = useState<Page>('chat')
  const [light, setLight] = useState(false)
  const [health, setHealth] = useState<Health | null>(null)
  const [status, setStatus] = useState<ProviderStatus | null>(null)
  const [error, setError] = useState<string | null>(null)

  // /health and /provider/status never call Gemini.
  const refresh = useCallback(() => {
    Promise.all([api.health(), api.providerStatus()])
      .then(([h, s]) => { setHealth(h); setStatus(s); setError(null) })
      .catch((e: unknown) => { const i = explainError(e); setError(`${i.title}: ${i.detail}`); setHealth(null) })
  }, [])

  useEffect(() => {
    refresh()
    const t = setInterval(refresh, 30_000)
    return () => clearInterval(t)
  }, [refresh])

  const connection = error ? 'offline' : health?.llm_mode === 'online' ? 'connected' : health ? 'degraded' : 'pending'
  const connectionText = error ? 'Agent server not reachable'
    : !health ? 'Connecting…'
      : health.llm_mode === 'online' ? `Gemini online · ${status?.model ?? ''}` : 'Agent offline (search only)'

  return (
    <div className={`app-shell ${light ? 'theme-light' : ''}`}>
      <aside className="sidebar">
        <div className="brand-lockup">
          <div className="brand-symbol">S<span>A</span></div>
          <div>
            <strong>SecureFL Agent</strong>
            <small>Research workspace · healthcare extension</small>
          </div>
        </div>
        <nav className="primary-nav" aria-label="Pages">
          {NAV.map(({ id, label, icon: Icon }) => (
            <button key={id} type="button" className={`nav-item ${page === id ? 'selected' : ''}`}
              aria-current={page === id ? 'page' : undefined} onClick={() => setPage(id)}>
              <Icon size={16} /><span>{label}</span>
            </button>
          ))}
        </nav>
        <div className="sidebar-foot">
          <div className="connection-card" title={status?.reason ?? undefined}>
            <i className={`connection-dot ${connection}`} />
            <div><b>{connectionText}</b><small>API 127.0.0.1:8100</small></div>
          </div>
          <button type="button" className="theme-toggle" onClick={() => setLight((v) => !v)}>
            {light ? <Moon size={14} /> : <Sun size={14} />} {light ? 'Dark theme' : 'Light theme'}
          </button>
        </div>
      </aside>
      <main className="main">
        <div className="prototype-banner" role="note">
          <ShieldAlert size={15} />
          <span><b>Research prototype on MNIST – not a clinical system.</b> Answers are not medical advice or clinical evidence. Any “hospital” or “client” is simulated. Do not enter patient data.</span>
        </div>
        {/* kept mounted so conversations survive switching pages */}
        <div className="page-slot" hidden={page !== 'chat'}><ChatPage status={status} /></div>
        {page === 'search' && <SearchPage indexBuilt={health?.knowledge_index_built ?? null} />}
        {page === 'status' && <StatusPage health={health} status={status} error={error} onRefresh={refresh} />}
      </main>
    </div>
  )
}
