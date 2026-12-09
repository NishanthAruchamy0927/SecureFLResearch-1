import { useCallback, useEffect, useState } from 'react'
import { AlertCircle, Moon, RefreshCw, Sun } from 'lucide-react'
import { LoadingInline, PageErrorBoundary } from './components'
import type {
  AlgorithmInfo, Analysis, Campaign, ConfigItem, Experiment, Overview, Report, RunState, SystemInfo,
} from './lib'
import { getJson, isRecord } from './lib'
import { ArchitecturePage } from './pages/ArchitecturePage'
import { AttackPage } from './pages/AttackPage'
import { ClientAnalysisPage } from './pages/ClientAnalysisPage'
import { ComparisonPage } from './pages/ComparisonPage'
import { ConfigurationPage } from './pages/ConfigurationPage'
import { DocumentationPage } from './pages/DocumentationPage'
import { ObjectivesPage } from './pages/ObjectivesPage'
import { OverviewPage } from './pages/OverviewPage'
import { PerformancePage } from './pages/PerformancePage'
import { ProvenancePage } from './pages/ProvenancePage'
import { ResultsPage } from './pages/ResultsPage'
import { SimulationPage } from './pages/SimulationPage'
import type { Route } from './routes'
import { NAV_ITEMS, NAV_SECTIONS, routeFromHash } from './routes'

type Data = {
  overview: Overview
  experiments: Experiment[]
  configs: ConfigItem[]
  reports: Report[]
  system: SystemInfo | null
  analysis: Analysis | null
  campaign: Campaign | null
  algorithms: AlgorithmInfo | null
}

export default function App() {
  const [route, setRoute] = useState<Route>(() => routeFromHash())
  const [dark, setDark] = useState(() => {
    const requested = new URLSearchParams(window.location.search).get('theme')
    if (requested === 'light' || requested === 'dark') return requested === 'dark'
    return localStorage.getItem('securefl-theme') !== 'light'
  })
  const [data, setData] = useState<Data | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [health, setHealth] = useState<'checking' | 'connected' | 'offline'>('checking')
  const [runs, setRuns] = useState<RunState[]>([])
  const [activeRunId, setActiveRunId] = useState('')
  const [focus, setFocus] = useState('')

  const refresh = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const healthData = await getJson<Record<string, unknown>>('/health')
      if (healthData.status !== 'ok') throw new Error('Backend health check did not return ok')
      const [overview, experiments, configs, reports, system, analysis, campaign, algorithms, sessionRuns] = await Promise.all([
        getJson<Overview>('/overview'),
        getJson<Experiment[]>('/experiments'),
        getJson<ConfigItem[]>('/configs'),
        getJson<Report[]>('/reports'),
        getJson<SystemInfo>('/system').catch(() => null),
        getJson<Analysis>('/analysis').catch(() => null),
        getJson<Campaign>('/campaign').catch(() => null),
        getJson<AlgorithmInfo>('/algorithms').catch(() => null),
        getJson<RunState[]>('/runs').catch(() => []),
      ])
      if (!isRecord(overview) || !Array.isArray(overview.recent_experiments) || !Array.isArray(experiments)) {
        throw new Error('Invalid API response: overview or experiment schema is incomplete')
      }
      setData({ overview, experiments, configs, reports, system, analysis, campaign, algorithms })
      setRuns(sessionRuns)
      setHealth('connected')
    } catch (caught) {
      setHealth('offline')
      setError(caught instanceof Error ? caught.message : 'Unexpected API error')
    } finally {
      setLoading(false)
    }
  }, [])

  const refreshRuns = useCallback(() => {
    void getJson<RunState[]>('/runs').then(setRuns).catch(() => undefined)
  }, [])

  useEffect(() => {
    void refresh()
    const handleHash = () => setRoute(routeFromHash())
    window.addEventListener('hashchange', handleHash)
    return () => window.removeEventListener('hashchange', handleHash)
  }, [refresh])

  useEffect(() => { localStorage.setItem('securefl-theme', dark ? 'dark' : 'light') }, [dark])

  function navigate(next: Route) {
    window.location.hash = `/${next}`
    setRoute(next)
    window.scrollTo({ top: 0 })
  }

  function inspect(name: string) {
    setFocus(name)
    navigate('results')
  }

  const pageTitle = NAV_ITEMS.find(item => item.id === route)?.label ?? 'Overview'

  return (
    <div className={dark ? 'app-shell theme-dark' : 'app-shell theme-light'}>
      <aside className="sidebar">
        <div className="brand-lockup">
          <div className="brand-symbol">S<span>F</span></div>
          <div><strong>SecureFL</strong><small>Byzantine-robust FL research</small></div>
        </div>
        <nav className="primary-nav" aria-label="Main navigation">
          {NAV_SECTIONS.map(section => (
            <div className="nav-section" key={section}>
              <p>{section}</p>
              {NAV_ITEMS.filter(item => item.section === section).map(item => {
                const Icon = item.icon
                return (
                  <button className={`nav-item ${route === item.id ? 'selected' : ''}`} key={item.id} onClick={() => navigate(item.id)} aria-current={route === item.id ? 'page' : undefined}>
                    <Icon size={17} strokeWidth={1.8} /><span>{item.label}</span>
                  </button>
                )
              })}
            </div>
          ))}
        </nav>
        <div className="sidebar-foot">
          <div className="connection-card">
            <span className={`connection-dot ${health}`} />
            <div><b>{health === 'connected' ? 'API connected' : health === 'offline' ? 'API unavailable' : 'Checking API'}</b><small>Local research service</small></div>
          </div>
          <button className="theme-toggle" onClick={() => setDark(value => !value)}>
            {dark ? <Sun size={16} /> : <Moon size={16} />}
            {dark ? 'Switch to light' : 'Switch to dark'}
          </button>
          <div className="sidebar-version">SecureFLResearch <span>·</span> protocol v2.0</div>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div>
            <div className="breadcrumb">SecureFLResearch <span>/</span> {pageTitle}</div>
            <h1>{pageTitle}</h1>
          </div>
          <div className="topbar-actions">
            <span className={`api-pill ${health}`}><i />{health === 'connected' ? 'Backend online' : health === 'offline' ? 'Backend offline' : 'Connecting'}</span>
            <button className="icon-button" onClick={() => void refresh()} aria-label="Refresh data" title="Refresh data"><RefreshCw size={17} /></button>
          </div>
        </header>

        {error && <div className="alert error-alert" role="alert"><AlertCircle size={18} /><div><b>Data could not be loaded</b><span>{error}. Start the API with <code>uvicorn securefl.api:app --port 8000</code>.</span></div><button onClick={() => void refresh()}>Retry</button></div>}
        {loading && !data && <LoadingInline label="Connecting to the research API…" />}

        {data && (
          <PageErrorBoundary resetKey={route}>
            {route === 'overview' && <OverviewPage overview={data.overview} experiments={data.experiments} analysis={data.analysis} campaign={data.campaign} onNavigate={navigate} onInspect={inspect} />}
            {route === 'objectives' && <ObjectivesPage analysis={data.analysis} onNavigate={navigate} />}
            {route === 'architecture' && <ArchitecturePage />}
            {route === 'configuration' && <ConfigurationPage configs={data.configs} algorithms={data.algorithms} onLaunched={run => { setRuns(current => [...current, run]); setActiveRunId(run.run_id); navigate('simulation') }} />}
            {route === 'simulation' && <SimulationPage experiments={data.experiments} runs={runs} activeRunId={activeRunId} setActiveRunId={setActiveRunId} onRunsChanged={refreshRuns} dark={dark} initialRun={focus} />}
            {route === 'attacks' && <AttackPage experiments={data.experiments} algorithms={data.algorithms} dark={dark} />}
            {route === 'comparison' && <ComparisonPage analysis={data.analysis} dark={dark} />}
            {route === 'clients' && <ClientAnalysisPage experiments={data.experiments} analysis={data.analysis} dark={dark} />}
            {route === 'performance' && <PerformancePage analysis={data.analysis} campaign={data.campaign} dark={dark} />}
            {route === 'results' && <ResultsPage experiments={data.experiments} analysis={data.analysis} focus={focus} onFocus={setFocus} />}
            {route === 'provenance' && <ProvenancePage system={data.system} analysis={data.analysis} campaign={data.campaign} />}
            {route === 'documentation' && <DocumentationPage reports={data.reports} />}
          </PageErrorBoundary>
        )}
      </main>
    </div>
  )
}
