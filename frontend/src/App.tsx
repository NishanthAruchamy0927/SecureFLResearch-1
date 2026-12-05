import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Activity, AlertCircle, ArrowDownToLine, BarChart3, BookOpen, Check, ChevronDown,
  CircleHelp, Clock3, Database, FileCheck2, FileText, FlaskConical, Gauge, LayoutDashboard,
  Moon, Play, RefreshCw, Search, Server, ShieldAlert, Square, Sun, TerminalSquare,
} from 'lucide-react'
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'

const API = import.meta.env.VITE_API_BASE ?? '/api'

type Route =
  | 'overview'
  | 'experiments'
  | 'comparison'
  | 'diagnostics'
  | 'runner'
  | 'reports'
  | 'system'

type Experiment = {
  name: string
  status: string
  seed: number | null
  dataset: string | null
  partition: string | null
  aggregator: string
  attack: string
  accuracy: number | null
  macro_f1: number | null
  malicious_clients: number[]
  evidence_class: string
  output_reference: string | null
  config_reference: string | null
  multi_krum_m: number | null
  f_assumed: number | null
  rounds: number | null
  started_at_utc: string | null
  finished_at_utc: string | null
  runtime_seconds: number | null
  source_sha256: string | null
  config_sha256: string | null
  error?: string
}

type ConfigItem = {
  name: string
  config: Record<string, unknown>
  runnable: boolean
  validation_error: string | null
  output_reference: string | null
}

type Overview = {
  total_experiments: number
  completed_experiments: number
  failed_experiments: number
  pending_experiments: number
  available_aggregators: string[]
  attack_scenarios: string[]
  datasets: string[]
  latest_experiment: Experiment | null
  recent_experiments: Experiment[]
}

type ClientData = {
  clients: { client_id: number; malicious: boolean; selected_rounds: number[] }[]
  selections: { round: number; selected: number[]; malicious_selected: number[] }[]
  aggregator: string | null
  actual_malicious_fraction: number | null
  assumed_byzantine_count: number | null
  scores_available: boolean
  rejected_clients_available: boolean
  counterfactual_available: boolean
}

type RunState = {
  run_id: string
  status: string
  config: string
  output_reference?: string | null
  log: string[]
  return_code?: number
}

type Report = { id: string; title: string; filename: string; size_bytes: number; kind: string }
type ReportDetail = { id: string; title: string; content: string }
type SystemInfo = {
  python: string
  platform: string
  dependencies: Record<string, string | null>
  integrity: Record<string, boolean | number>
}
type Detail = {
  summary: Record<string, unknown>
  metrics: Record<string, string>[]
  config: Record<string, unknown> | null
  config_reference: string | null
  output_reference: string
  evidence_class: string
}

const navItems: { id: Route; label: string; icon: typeof Activity; section: string }[] = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard, section: 'Workspace' },
  { id: 'experiments', label: 'Experiment explorer', icon: FlaskConical, section: 'Workspace' },
  { id: 'comparison', label: 'Aggregator comparison', icon: BarChart3, section: 'Analysis' },
  { id: 'diagnostics', label: 'Byzantine diagnostics', icon: ShieldAlert, section: 'Analysis' },
  { id: 'runner', label: 'Experiment runner', icon: TerminalSquare, section: 'Operations' },
  { id: 'reports', label: 'Research reports', icon: FileText, section: 'Operations' },
  { id: 'system', label: 'System & reproducibility', icon: Server, section: 'Operations' },
]

const chartColors = ['#62c6ee', '#9d8df1', '#52d1b2', '#f4b76b']

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function asArray<T>(value: unknown, label: string): T[] {
  if (!Array.isArray(value)) throw new Error(`Invalid API response: expected ${label} to be a list`)
  return value as T[]
}

async function getJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, init)
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`
    try {
      const body: unknown = await response.json()
      if (isRecord(body) && typeof body.detail === 'string') detail = body.detail
    } catch {
      // Keep the HTTP status when an error body is not JSON.
    }
    throw new Error(detail)
  }
  const body: unknown = await response.json()
  if (body === null || body === undefined) throw new Error(`Invalid empty API response for ${path}`)
  return body as T
}

function routeFromHash(): Route {
  const route = window.location.hash.replace(/^#\/?/, '') as Route
  return navItems.some(item => item.id === route) ? route : 'overview'
}

function formatMetric(value: number | null | undefined): string {
  return value === null || value === undefined || !Number.isFinite(value) ? '—' : `${(value * 100).toFixed(2)}%`
}

function formatDate(value: string | null | undefined): string {
  if (!value) return 'Not recorded'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

function titleCase(value: string): string {
  return value.replace(/_/g, ' ').replace(/\b\w/g, (character: string) => character.toUpperCase())
}

export default function App() {
  const [route, setRoute] = useState<Route>(() => routeFromHash())
  const [dark, setDark] = useState(true)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [health, setHealth] = useState<'checking' | 'connected' | 'offline'>('checking')
  const [overview, setOverview] = useState<Overview | null>(null)
  const [experiments, setExperiments] = useState<Experiment[]>([])
  const [analytics, setAnalytics] = useState<Experiment[]>([])
  const [configs, setConfigs] = useState<ConfigItem[]>([])
  const [reports, setReports] = useState<Report[]>([])
  const [system, setSystem] = useState<SystemInfo | null>(null)
  const [query, setQuery] = useState('')
  const [filters, setFilters] = useState({ aggregator: '', attack: '', dataset: '', seed: '', status: '' })
  const [selectedExperiment, setSelectedExperiment] = useState('')
  const [detail, setDetail] = useState<Detail | null>(null)
  const [clientData, setClientData] = useState<ClientData | null>(null)
  const [clientError, setClientError] = useState('')
  const [comparisonAttack, setComparisonAttack] = useState('')
  const [comparisonEvidence, setComparisonEvidence] = useState('')
  const [curveRun, setCurveRun] = useState('')
  const [selectedConfig, setSelectedConfig] = useState('')
  const [runState, setRunState] = useState<RunState | null>(null)
  const [runActionError, setRunActionError] = useState('')
  const [selectedReport, setSelectedReport] = useState('')
  const [reportDetail, setReportDetail] = useState<ReportDetail | null>(null)
  const [reportError, setReportError] = useState('')

  const refresh = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [healthData, overviewData, experimentData, configData, analyticsData, reportData, systemData] =
        await Promise.all([
          getJson<Record<string, unknown>>('/health'),
          getJson<Overview>('/overview'),
          getJson<Experiment[]>('/experiments'),
          getJson<ConfigItem[]>('/configs'),
          getJson<{ metrics: Experiment[] }>('/analytics'),
          getJson<Report[]>('/reports'),
          getJson<SystemInfo>('/system'),
        ])
      if (healthData.status !== 'ok') throw new Error('Backend health check did not return ok')
      if (!isRecord(overviewData) || !Array.isArray(overviewData.recent_experiments)) {
        throw new Error('Invalid API response: overview schema is incomplete')
      }
      if (!isRecord(analyticsData)) throw new Error('Invalid API response: analytics schema is invalid')
      setOverview(overviewData)
      setExperiments(asArray<Experiment>(experimentData, 'experiments'))
      setConfigs(asArray<ConfigItem>(configData, 'configs'))
      setAnalytics(asArray<Experiment>(analyticsData.metrics, 'analytics.metrics'))
      setReports(asArray<Report>(reportData, 'reports'))
      setSystem(systemData)
      setHealth('connected')
      setSelectedConfig(current => {
        if (current && configData.some(item => item.name === current)) return current
        return configData.find(item => item.runnable)?.name ?? configData[0]?.name ?? ''
      })
      setCurveRun(current => current || experimentData.find(item => item.status === 'completed')?.name || '')
      setSelectedReport(current => current || reportData[0]?.id || '')
    } catch (caught) {
      setHealth('offline')
      setError(caught instanceof Error ? caught.message : 'Unexpected API error')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void refresh()
    const handleHash = () => setRoute(routeFromHash())
    window.addEventListener('hashchange', handleHash)
    return () => window.removeEventListener('hashchange', handleHash)
  }, [refresh])

  useEffect(() => {
    if (!runState?.run_id || !['queued', 'running'].includes(runState.status)) return
    const timer = window.setInterval(() => {
      void getJson<RunState>(`/runs/${encodeURIComponent(runState.run_id)}`)
        .then(next => {
          setRunState(next)
          if (!['queued', 'running'].includes(next.status)) void refresh()
        })
        .catch(caught => setRunActionError(caught instanceof Error ? caught.message : 'Run status unavailable'))
    }, 1200)
    return () => window.clearInterval(timer)
  }, [runState?.run_id, runState?.status, refresh])

  useEffect(() => {
    if (!selectedReport) return
    setReportError('')
    void getJson<ReportDetail>(`/reports/${encodeURIComponent(selectedReport)}`)
      .then(setReportDetail)
      .catch(caught => {
        setReportDetail(null)
        setReportError(caught instanceof Error ? caught.message : 'Report could not be loaded')
      })
  }, [selectedReport])

  const filteredExperiments = useMemo(() => {
    const needle = query.trim().toLowerCase()
    return experiments.filter(item => {
      if (needle && !JSON.stringify(item).toLowerCase().includes(needle)) return false
      if (filters.aggregator && item.aggregator !== filters.aggregator) return false
      if (filters.attack && item.attack !== filters.attack) return false
      if (filters.dataset && item.dataset !== filters.dataset) return false
      if (filters.seed && String(item.seed ?? '') !== filters.seed) return false
      if (filters.status && item.status !== filters.status) return false
      return true
    })
  }, [experiments, filters, query])

  const comparisonRows = useMemo(() => {
    const eligible = analytics.filter(item =>
      (!comparisonAttack || item.attack === comparisonAttack)
      && (!comparisonEvidence || item.evidence_class === comparisonEvidence),
    )
    const grouped = new Map<string, Experiment[]>()
    for (const item of eligible) {
      const key = item.aggregator === 'multi_krum'
        ? `multi_krum · m=${item.multi_krum_m ?? 'unknown'} · f=${item.f_assumed ?? 'unknown'}`
        : item.aggregator
      grouped.set(key, [...(grouped.get(key) ?? []), item])
    }
    return [...grouped.entries()].map(([group, items]) => {
      const accuracies = items.map(item => item.accuracy).filter((value): value is number => value !== null)
      const f1Values = items.map(item => item.macro_f1).filter((value): value is number => value !== null)
      const mean = (values: number[]) => values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null
      const sd = (values: number[]) => {
        if (values.length < 2) return null
        const average = mean(values) ?? 0
        return Math.sqrt(values.reduce((sum, value) => sum + (value - average) ** 2, 0) / (values.length - 1))
      }
      return {
        group,
        aggregator: items[0].aggregator,
        accuracy: mean(accuracies),
        macro_f1: mean(f1Values),
        accuracy_sd: sd(accuracies),
        f1_sd: sd(f1Values),
        samples: items.length,
        items,
      }
    }).sort((left, right) => left.group.localeCompare(right.group))
  }, [analytics, comparisonAttack, comparisonEvidence])

  const selectedCurve = useMemo(() => experiments.find(item => item.name === curveRun), [experiments, curveRun])
  const selectedConfigItem = configs.find(item => item.name === selectedConfig)
  const runnerConfigs = configs.filter(item => item.config.run)
  const attackOptions = [...new Set(experiments.map(item => item.attack).filter(Boolean))].sort()
  const aggregatorOptions = [...new Set(experiments.map(item => item.aggregator).filter(Boolean))].sort()

  function navigate(next: Route) {
    window.location.hash = `/${next}`
    setRoute(next)
  }

  async function inspectExperiment(name: string) {
    setSelectedExperiment(name)
    setDetail(null)
    setClientData(null)
    setClientError('')
    try {
      const [nextDetail, nextClients] = await Promise.all([
        getJson<Detail>(`/experiments/${encodeURIComponent(name)}`),
        getJson<ClientData>(`/experiments/${encodeURIComponent(name)}/clients`),
      ])
      if (!Array.isArray(nextDetail.metrics) || !Array.isArray(nextClients.clients)) {
        throw new Error('Invalid API response: experiment detail is incomplete')
      }
      setDetail(nextDetail)
      setClientData(nextClients)
    } catch (caught) {
      setClientError(caught instanceof Error ? caught.message : 'Experiment detail unavailable')
    }
  }

  async function submitRun() {
    if (!selectedConfigItem?.runnable) return
    const output = selectedConfigItem.output_reference ?? 'configured output path'
    if (!window.confirm(`Submit ${selectedConfigItem.name}?\n\nThis will start a real experiment and write to ${output}.`)) return
    setRunActionError('')
    try {
      const started = await fetch(`${API}/runs`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ config: selectedConfigItem.name }),
      })
      if (!started.ok) {
        const body: unknown = await started.json().catch(() => null)
        throw new Error(isRecord(body) && typeof body.detail === 'string' ? body.detail : `${started.status} ${started.statusText}`)
      }
      const state: unknown = await started.json()
      if (!isRecord(state) || typeof state.run_id !== 'string' || typeof state.status !== 'string') {
        throw new Error('Invalid API response: run submission did not include a run ID and status')
      }
      setRunState(state as RunState)
    } catch (caught) {
      setRunActionError(caught instanceof Error ? caught.message : 'Run could not be submitted')
    }
  }

  async function cancelRun() {
    if (!runState?.run_id) return
    setRunActionError('')
    try {
      setRunState(await getJson<RunState>(`/runs/${encodeURIComponent(runState.run_id)}/cancel`, { method: 'POST' }))
    } catch (caught) {
      setRunActionError(caught instanceof Error ? caught.message : 'Run could not be cancelled')
    }
  }

  function download(path: string) {
    window.location.assign(`${API}${path}`)
  }

  const pageTitle = navItems.find(item => item.id === route)?.label ?? 'Overview'
  const completeCount = overview?.completed_experiments ?? 0
  const meanAccuracy = average(experiments.map(item => item.accuracy))
  const meanF1 = average(experiments.map(item => item.macro_f1))
  const distribution = aggregatorOptions.map(aggregator => ({
    aggregator: titleCase(aggregator),
    runs: experiments.filter(item => item.aggregator === aggregator).length,
  }))

  return (
    <div className={dark ? 'app-shell theme-dark' : 'app-shell theme-light'}>
      <aside className="sidebar">
        <div className="brand-lockup">
          <div className="brand-symbol">S<span>F</span></div>
          <div><strong>SecureFL</strong><small>Research workstation</small></div>
        </div>
        <div className="workspace-label">PROJECT SPACE <span>LOCAL</span></div>
        <nav className="primary-nav" aria-label="Main navigation">
          {['Workspace', 'Analysis', 'Operations'].map(section => (
            <div className="nav-section" key={section}>
              <p>{section}</p>
              {navItems.filter(item => item.section === section).map(item => {
                const Icon = item.icon
                return (
                  <button
                    className={`nav-item ${route === item.id ? 'selected' : ''}`}
                    key={item.id}
                    onClick={() => navigate(item.id)}
                    aria-current={route === item.id ? 'page' : undefined}
                  >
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
          <div className="sidebar-version">SecureFLResearch <span>·</span> v0.2</div>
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

        {error && <div className="alert error-alert" role="alert"><AlertCircle size={18} /><div><b>Data could not be loaded</b><span>{error}</span></div><button onClick={() => void refresh()}>Retry</button></div>}
        {loading && !overview && <div className="loading-state"><span className="spinner" />Connecting to the research API…</div>}

        {!loading && !error && route === 'overview' && overview && (
          <OverviewPage
            overview={overview}
            experiments={experiments}
            meanAccuracy={meanAccuracy}
            meanF1={meanF1}
            distribution={distribution}
            onNavigate={navigate}
            onInspect={name => { void inspectExperiment(name); navigate('experiments') }}
          />
        )}

        {!loading && !error && route === 'experiments' && (
          <ExplorerPage
            experiments={filteredExperiments}
            allExperiments={experiments}
            query={query}
            setQuery={setQuery}
            filters={filters}
            setFilters={setFilters}
            aggregators={aggregatorOptions}
            attacks={attackOptions}
            selectedExperiment={selectedExperiment}
            detail={detail}
            clientData={clientData}
            detailError={clientError}
            onInspect={name => void inspectExperiment(name)}
            onDownload={download}
          />
        )}

        {!loading && !error && route === 'comparison' && (
          <ComparisonPage
            analytics={analytics}
            rows={comparisonRows}
            experiments={experiments.filter(item => item.status === 'completed')}
            curveRun={curveRun}
            setCurveRun={setCurveRun}
            selectedCurve={selectedCurve}
            comparisonAttack={comparisonAttack}
            setComparisonAttack={setComparisonAttack}
            comparisonEvidence={comparisonEvidence}
            setComparisonEvidence={setComparisonEvidence}
            attacks={attackOptions}
          />
        )}

        {!loading && !error && route === 'diagnostics' && (
          <DiagnosticsPage
            experiments={experiments.filter(item => ['krum', 'multi_krum'].includes(item.aggregator) && item.status === 'completed')}
            selectedExperiment={selectedExperiment}
            clientData={clientData}
            error={clientError}
            onSelect={name => void inspectExperiment(name)}
            analytics={analytics}
          />
        )}

        {!loading && !error && route === 'runner' && (
          <RunnerPage
            configs={runnerConfigs}
            selectedConfig={selectedConfig}
            setSelectedConfig={setSelectedConfig}
            config={selectedConfigItem}
            runState={runState}
            actionError={runActionError}
            onStart={() => void submitRun()}
            onCancel={() => void cancelRun()}
          />
        )}

        {!loading && !error && route === 'reports' && (
          <ReportsPage
            reports={reports}
            selectedReport={selectedReport}
            setSelectedReport={setSelectedReport}
            detail={reportDetail}
            error={reportError}
          />
        )}

        {!loading && !error && route === 'system' && system && <SystemPage system={system} configs={configs} />}
      </main>
    </div>
  )
}

function average(values: (number | null | undefined)[]): number | null {
  const actual = values.filter((value): value is number => value !== null && value !== undefined && Number.isFinite(value))
  return actual.length ? actual.reduce((sum, value) => sum + value, 0) / actual.length : null
}

function OverviewPage({
  overview, experiments, meanAccuracy, meanF1, distribution, onNavigate, onInspect,
}: {
  overview: Overview
  experiments: Experiment[]
  meanAccuracy: number | null
  meanF1: number | null
  distribution: { aggregator: string; runs: number }[]
  onNavigate: (route: Route) => void
  onInspect: (name: string) => void
}) {
  const evidenceCounts = ['historical', 'pilot', 'smoke', 'confirmatory'].map(label => ({
    label,
    count: experiments.filter(item => item.evidence_class === label).length,
  }))
  return (
    <div className="page-stack">
      <div className="page-intro">
        <div><p className="eyebrow">Research operations</p><h2>Evidence, at a glance.</h2><p>Live inventory from the local experiment store. Values below are observed outputs, not estimates.</p></div>
        <button className="button button-primary" onClick={() => onNavigate('experiments')}><FlaskConical size={16} /> Browse experiments</button>
      </div>
      <div className="metric-grid">
        <MetricCard label="Recorded runs" value={overview.total_experiments} note="Across indexed result roots" icon={Activity} />
        <MetricCard label="Completed" value={overview.completed_experiments} note="With evaluated metrics" icon={Check} accent="green" />
        <MetricCard label="Failed attempts" value={overview.failed_experiments} note="Includes recorded pilot aborts" icon={AlertCircle} accent="orange" />
        <MetricCard label="In progress" value={overview.pending_experiments} note="Active in this API session" icon={Clock3} accent="violet" />
      </div>
      <div className="metric-strip">
        <div><span>Mean final accuracy</span><strong>{formatMetric(meanAccuracy)}</strong><small>{experiments.filter(item => item.accuracy !== null).length} observed runs</small></div>
        <div><span>Mean final Macro-F1</span><strong>{formatMetric(meanF1)}</strong><small>Computed from indexed result metrics</small></div>
        <div><span>Datasets</span><strong>{overview.datasets.join(', ') || '—'}</strong><small>From run metadata and configuration</small></div>
        <div><span>Aggregators</span><strong>{overview.available_aggregators.length}</strong><small>{overview.available_aggregators.map(titleCase).join(' · ') || 'No indexed data'}</small></div>
      </div>
      <div className="content-grid overview-grid">
        <Panel title="Aggregator distribution" subtitle="Count of indexed experiment records">
          {distribution.length ? (
            <div className="chart-area chart-short">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={distribution} margin={{ top: 10, right: 12, left: -18, bottom: 4 }}>
                  <CartesianGrid stroke="#243449" vertical={false} />
                  <XAxis dataKey="aggregator" tick={{ fill: '#9aacc2', fontSize: 11 }} axisLine={false} tickLine={false} />
                  <YAxis tick={{ fill: '#71839b', fontSize: 11 }} axisLine={false} tickLine={false} />
                  <Tooltip contentStyle={tooltipStyle} />
                  <Bar dataKey="runs" name="Runs" radius={[5, 5, 0, 0]}>{distribution.map((item, index) => <Cell key={item.aggregator} fill={chartColors[index % chartColors.length]} />)}</Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : <EmptyState title="No experiment data" detail="Result files will appear here after the API indexes them." />}
        </Panel>
        <Panel title="Evidence classes" subtitle="Keep historical and new evidence distinct">
          <div className="evidence-list">{evidenceCounts.map(item => <div key={item.label}><span className={`evidence-dot ${item.label}`} /><div><b>{titleCase(item.label)}</b><small>{item.label === 'historical' ? 'Canonical historical outputs' : item.label === 'pilot' ? 'Approved pilot results and failures' : item.label === 'smoke' ? 'Short smoke runs' : 'Frozen confirmatory studies'}</small></div><strong>{item.count}</strong></div>)}</div>
          <div className="note-box"><CircleHelp size={16} /><span>Pilot and smoke results are exploratory; they are not pooled with confirmatory evidence.</span></div>
        </Panel>
      </div>
      <div className="content-grid overview-grid">
        <Panel title="Latest activity" subtitle="Most recent run records reported by the backend">
          {overview.recent_experiments.length ? (
            <div className="activity-list">{overview.recent_experiments.slice(0, 6).map(item => (
              <button className="activity-row" key={`${item.name}-${item.status}`} onClick={() => onInspect(item.name)}>
                <span className={`activity-mark ${item.status}`} />
                <span className="activity-name"><b>{item.name}</b><small>{titleCase(item.aggregator || 'unknown')} · {titleCase(item.attack || 'unknown')} · seed {item.seed ?? '—'}</small></span>
                <span className="activity-metric">{formatMetric(item.accuracy)}</span>
                <Badge value={item.status} />
              </button>
            ))}</div>
          ) : <EmptyState title="No recent activity" detail="No experiment outputs were returned by the API." />}
        </Panel>
        <Panel title="Dataset snapshot" subtitle="Observed data and partition metadata">
          <div className="dataset-card"><div className="dataset-icon"><Database size={20} /></div><div><b>{overview.datasets.join(' · ') || 'Dataset not identified'}</b><small>{[...new Set(experiments.map(item => item.partition).filter(Boolean))].map(item => titleCase(item!)).join(' / ') || 'Partition metadata unavailable'}</small></div></div>
          <div className="dataset-foot"><span>Attack conditions observed</span><b>{overview.attack_scenarios.map(titleCase).join(', ') || '—'}</b></div>
          <button className="text-button" onClick={() => onNavigate('system')}>Review integrity and manifests <span>→</span></button>
        </Panel>
      </div>
    </div>
  )
}

function ExplorerPage({
  experiments, allExperiments, query, setQuery, filters, setFilters, aggregators, attacks,
  selectedExperiment, detail, clientData, detailError, onInspect, onDownload,
}: {
  experiments: Experiment[]
  allExperiments: Experiment[]
  query: string
  setQuery: (value: string) => void
  filters: { aggregator: string; attack: string; dataset: string; seed: string; status: string }
  setFilters: (value: { aggregator: string; attack: string; dataset: string; seed: string; status: string }) => void
  aggregators: string[]
  attacks: string[]
  selectedExperiment: string
  detail: Detail | null
  clientData: ClientData | null
  detailError: string
  onInspect: (name: string) => void
  onDownload: (path: string) => void
}) {
  const datasets = [...new Set(allExperiments.map(item => item.dataset).filter((value): value is string => Boolean(value)))].sort()
  const seeds = [...new Set(allExperiments.map(item => item.seed).filter((value): value is number => value !== null))].sort((a, b) => a - b)
  return (
    <div className="page-stack">
      <PageIntro eyebrow="Run inventory" title="Experiment explorer" detail="Search actual result records, filter by protocol metadata, and inspect persisted configuration and provenance." />
      <Panel title="Experiment records" subtitle={`${experiments.length} of ${allExperiments.length} records`}>
        <div className="filter-toolbar">
          <label className="search-field"><Search size={16} /><input value={query} onChange={event => setQuery(event.target.value)} placeholder="Search run name, attack, dataset…" /></label>
          <SelectFilter label="Aggregator" value={filters.aggregator} values={aggregators} onChange={value => setFilters({ ...filters, aggregator: value })} />
          <SelectFilter label="Attack" value={filters.attack} values={attacks} onChange={value => setFilters({ ...filters, attack: value })} />
          <SelectFilter label="Dataset" value={filters.dataset} values={datasets} onChange={value => setFilters({ ...filters, dataset: value })} />
          <SelectFilter label="Seed" value={filters.seed} values={seeds.map(String)} onChange={value => setFilters({ ...filters, seed: value })} />
          <SelectFilter label="Status" value={filters.status} values={[...new Set(allExperiments.map(item => item.status))].sort()} onChange={value => setFilters({ ...filters, status: value })} />
          <button className="button button-quiet" onClick={() => onDownload('/export/csv')}><ArrowDownToLine size={15} /> CSV</button>
          <button className="button button-quiet" onClick={() => onDownload('/export/json')}><ArrowDownToLine size={15} /> JSON</button>
        </div>
        <div className="table-scroll"><table className="data-table">
          <thead><tr><th>Experiment</th><th>Evidence</th><th>Aggregator</th><th>Attack</th><th>Seed</th><th>Accuracy</th><th>Macro-F1</th><th>Status</th></tr></thead>
          <tbody>{experiments.map(item => <tr key={item.name} className={selectedExperiment === item.name ? 'row-selected' : ''}>
            <td><button className="table-link" onClick={() => onInspect(item.name)}>{item.name}</button><small>{item.dataset ?? 'Dataset unknown'} · {item.partition ?? 'partition unknown'}</small></td>
            <td><EvidenceTag value={item.evidence_class} /></td><td>{titleCase(item.aggregator || 'unknown')}{item.aggregator === 'multi_krum' && <small>m={item.multi_krum_m ?? '—'}, f={item.f_assumed ?? '—'}</small>}</td>
            <td>{titleCase(item.attack)}</td><td>{item.seed ?? '—'}</td><td>{formatMetric(item.accuracy)}</td><td>{formatMetric(item.macro_f1)}</td><td><Badge value={item.status} /></td>
          </tr>)}</tbody>
        </table>{experiments.length === 0 && <EmptyState title="No matching experiments" detail="Try clearing one or more filters." />}</div>
      </Panel>
      {selectedExperiment && <Panel title={`Run detail · ${selectedExperiment}`} subtitle="Metadata and output references are read from the selected run">
        {detailError && <div className="alert error-alert"><AlertCircle size={17} /><span>{detailError}</span></div>}
        {detail ? <div className="detail-layout">
          <div className="detail-summary">
            <div className="detail-topline"><EvidenceTag value={detail.evidence_class} /><Badge value={String(detail.summary.status ?? 'completed')} /><span className="muted">{detail.output_reference || 'No output directory was created'}</span></div>
            {typeof detail.summary.error === 'string' && <div className="alert error-alert"><AlertCircle size={17} /><span>{detail.summary.error}</span></div>}
            <div className="detail-kpis"><div><small>Final accuracy</small><b>{formatMetric(lastMetric(detail.metrics, 'accuracy'))}</b></div><div><small>Final Macro-F1</small><b>{formatMetric(lastMetric(detail.metrics, 'macro_f1'))}</b></div><div><small>Runtime</small><b>{typeof detail.summary.runtime_seconds === 'number' ? `${detail.summary.runtime_seconds.toFixed(1)} s` : 'Not recorded'}</b></div></div>
            <div className="provenance-grid"><InfoField label="Started" value={formatDate(String(detail.summary.started_at_utc ?? ''))} /><InfoField label="Finished" value={formatDate(String(detail.summary.finished_at_utc ?? ''))} /><InfoField label="Source SHA-256" value={String(detail.summary.source_sha256 ?? 'Not recorded')} mono /><InfoField label="Config SHA-256" value={String(detail.summary.config_sha256 ?? 'Not recorded')} mono /><InfoField label="Output" value={detail.output_reference || 'No output was created'} mono /><InfoField label="Config" value={detail.config_reference ?? 'Configuration not found'} mono /></div>
          </div>
          <div className="detail-config"><div className="subheading">Resolved configuration</div><pre className="code-block">{JSON.stringify(detail.config ?? detail.summary, null, 2)}</pre></div>
          {clientData && <div className="detail-diagnostics"><div className="subheading">Persisted client selection</div><div className="compact-chips">{clientData.clients.filter(client => client.malicious || client.selected_rounds.length).map(client => <span className={client.malicious ? 'client-chip malicious' : 'client-chip'} key={client.client_id}>Client {client.client_id}{client.malicious ? ' · malicious' : ''}{client.selected_rounds.length ? ` · R${client.selected_rounds.join(', R')}` : ''}</span>)}</div><small className="muted">Selection details are available for rounds with persisted Krum records; scores are not reconstructed.</small></div>}
        </div> : !detailError && <LoadingInline label="Loading run detail…" />}
      </Panel>}
    </div>
  )
}

function lastMetric(metrics: Record<string, string>[], key: string): number | null {
  const row = [...metrics].reverse().find(item => item[key] !== undefined && item[key] !== '')
  if (!row) return null
  const value = Number(row[key])
  return Number.isFinite(value) ? value : null
}

function ComparisonPage({
  analytics, rows, experiments, curveRun, setCurveRun, selectedCurve,
  comparisonAttack, setComparisonAttack, comparisonEvidence, setComparisonEvidence, attacks,
}: {
  analytics: Experiment[]
  rows: { group: string; aggregator: string; accuracy: number | null; macro_f1: number | null; accuracy_sd: number | null; f1_sd: number | null; samples: number; items: Experiment[] }[]
  experiments: Experiment[]
  curveRun: string
  setCurveRun: (value: string) => void
  selectedCurve: Experiment | undefined
  comparisonAttack: string
  setComparisonAttack: (value: string) => void
  comparisonEvidence: string
  setComparisonEvidence: (value: string) => void
  attacks: string[]
}) {
  const evidenceTypes = [...new Set(analytics.map(item => item.evidence_class).filter(Boolean))].sort()
  const [curveMetrics, setCurveMetrics] = useState<{ round: number; accuracy: number | null; macro_f1: number | null }[]>([])
  const [curveState, setCurveState] = useState<'idle' | 'loading' | 'error'>('idle')

  useEffect(() => {
    let active = true
    if (!selectedCurve?.name) {
      setCurveMetrics([])
      return
    }
    setCurveState('loading')
    void getJson<Detail>(`/experiments/${encodeURIComponent(selectedCurve.name)}`)
      .then(data => {
        const roundMap = new Map<number, { round: number; accuracy: number | null; macro_f1: number | null }>()
        for (const row of data.metrics) {
          const round = Number(row.round)
          if (!Number.isInteger(round)) continue
          const point = roundMap.get(round) ?? { round, accuracy: null, macro_f1: null }
          if (row.accuracy) point.accuracy = Number(row.accuracy)
          if (row.macro_f1) point.macro_f1 = Number(row.macro_f1)
          roundMap.set(round, point)
        }
        if (active) {
          setCurveMetrics([...roundMap.values()].filter(point => point.accuracy !== null || point.macro_f1 !== null).sort((a, b) => a.round - b.round))
          setCurveState('idle')
        }
      })
      .catch(() => active && setCurveState('error'))
    return () => { active = false }
  }, [selectedCurve?.name])

  return (
    <div className="page-stack">
      <PageIntro eyebrow="Comparative analysis" title="Aggregator comparison" detail="Summaries are computed from available final-round records. Multi-Krum groups remain separated by selection parameter and assumed Byzantine count." />
      <div className="filter-line">
        <SelectFilter label="Attack condition" value={comparisonAttack} values={attacks} onChange={setComparisonAttack} allLabel="All conditions" />
        <SelectFilter label="Evidence class" value={comparisonEvidence} values={evidenceTypes} onChange={setComparisonEvidence} allLabel="All evidence" />
        <div className="comparison-count"><span>Observed records</span><b>{rows.reduce((sum, item) => sum + item.samples, 0)}</b></div>
      </div>
      <div className="content-grid comparison-charts">
        <Panel title="Final accuracy" subtitle="Mean across the selected records">
          <div className="chart-area"><ResponsiveContainer width="100%" height="100%"><BarChart data={rows} margin={{ top: 8, right: 12, left: -18, bottom: 16 }}><CartesianGrid stroke="#243449" vertical={false} /><XAxis dataKey="group" tick={{ fill: '#9aacc2', fontSize: 10 }} angle={-12} textAnchor="end" interval={0} height={54} axisLine={false} tickLine={false} /><YAxis domain={[0, 1]} tickFormatter={value => `${Math.round(value * 100)}%`} tick={{ fill: '#71839b', fontSize: 11 }} axisLine={false} tickLine={false} /><Tooltip contentStyle={tooltipStyle} formatter={value => formatMetric(Number(value))} /><Bar dataKey="accuracy" name="Mean accuracy" radius={[5, 5, 0, 0]} fill="#62c6ee" /></BarChart></ResponsiveContainer></div>
        </Panel>
        <Panel title="Final Macro-F1" subtitle="Mean across the selected records">
          <div className="chart-area"><ResponsiveContainer width="100%" height="100%"><BarChart data={rows} margin={{ top: 8, right: 12, left: -18, bottom: 16 }}><CartesianGrid stroke="#243449" vertical={false} /><XAxis dataKey="group" tick={{ fill: '#9aacc2', fontSize: 10 }} angle={-12} textAnchor="end" interval={0} height={54} axisLine={false} tickLine={false} /><YAxis domain={[0, 1]} tickFormatter={value => `${Math.round(value * 100)}%`} tick={{ fill: '#71839b', fontSize: 11 }} axisLine={false} tickLine={false} /><Tooltip contentStyle={tooltipStyle} formatter={value => formatMetric(Number(value))} /><Bar dataKey="macro_f1" name="Mean Macro-F1" radius={[5, 5, 0, 0]} fill="#9d8df1" /></BarChart></ResponsiveContainer></div>
        </Panel>
      </div>
      <Panel title="Summary by compatible configuration" subtitle="Mean, sample SD, and sample count; records are not pooled across Multi-Krum m/f settings">
        {rows.length ? <div className="table-scroll"><table className="data-table">
          <thead><tr><th>Configuration group</th><th>n</th><th>Accuracy mean ± SD</th><th>Macro-F1 mean ± SD</th><th>Seeds</th><th>Evidence classes</th></tr></thead>
          <tbody>{rows.map(row => <tr key={row.group}><td>{titleCase(row.group)}</td><td>{row.samples}</td><td>{formatMetric(row.accuracy)} <small>± {row.accuracy_sd === null ? '—' : formatMetric(row.accuracy_sd)}</small></td><td>{formatMetric(row.macro_f1)} <small>± {row.f1_sd === null ? '—' : formatMetric(row.f1_sd)}</small></td><td>{row.items.map(item => item.seed).filter((seed): seed is number => seed !== null).sort((a, b) => a - b).join(', ') || '—'}</td><td>{[...new Set(row.items.map(item => item.evidence_class))].map(titleCase).join(', ')}</td></tr>)}</tbody>
        </table></div> : <EmptyState title="No comparison records" detail="Choose a broader evidence class or attack condition." />}
      </Panel>
      <Panel title="Observed training curve" subtitle="Per-round metrics from one selected result file">
        <div className="curve-toolbar"><label>Run<select value={curveRun} onChange={event => setCurveRun(event.target.value)}>{experiments.map(item => <option key={item.name} value={item.name}>{item.name}</option>)}</select></label><span>{selectedCurve ? `${titleCase(selectedCurve.aggregator)} · ${titleCase(selectedCurve.attack)} · seed ${selectedCurve.seed ?? '—'}` : 'No run selected'}</span></div>
        {curveState === 'error' ? <EmptyState title="Curve unavailable" detail="The selected run detail could not be loaded." /> : curveMetrics.length ? <div className="chart-area chart-tall"><ResponsiveContainer width="100%" height="100%"><LineChart data={curveMetrics} margin={{ top: 12, right: 18, left: -15, bottom: 2 }}><CartesianGrid stroke="#243449" strokeDasharray="3 4" /><XAxis dataKey="round" tick={{ fill: '#9aacc2', fontSize: 11 }} label={{ value: 'Communication round', position: 'insideBottom', offset: -2, fill: '#71839b', fontSize: 11 }} /><YAxis domain={[0, 1]} tickFormatter={value => `${Math.round(value * 100)}%`} tick={{ fill: '#71839b', fontSize: 11 }} /><Tooltip contentStyle={tooltipStyle} formatter={value => formatMetric(Number(value))} /><Legend /><Line type="monotone" dataKey="accuracy" name="Accuracy" stroke="#62c6ee" strokeWidth={2.5} dot={{ r: 3 }} connectNulls /><Line type="monotone" dataKey="macro_f1" name="Macro-F1" stroke="#9d8df1" strokeWidth={2.5} dot={{ r: 3 }} connectNulls /></LineChart></ResponsiveContainer></div> : <LoadingInline label={curveState === 'loading' ? 'Loading observed round metrics…' : 'No per-round evaluation data was persisted for this run.'} />}
      </Panel>
      <div className="note-box"><CircleHelp size={16} /><span>These descriptive summaries do not replace the paired statistical analysis. Sample sizes are shown and uncertainty estimates are not interpreted as confirmatory evidence.</span></div>
    </div>
  )
}

function DiagnosticsPage({
  experiments, selectedExperiment, clientData, error, onSelect, analytics,
}: {
  experiments: Experiment[]
  selectedExperiment: string
  clientData: ClientData | null
  error: string
  onSelect: (name: string) => void
  analytics: Experiment[]
}) {
  const selected = experiments.find(item => item.name === selectedExperiment)
  const attackSummary = useMemo(() => {
    const rows = analytics.filter(item => ['krum', 'multi_krum'].includes(item.aggregator))
    return [...new Set(rows.map(item => item.attack))].map(attack => ({
      attack: titleCase(attack),
      accuracy: average(rows.filter(item => item.attack === attack).map(item => item.accuracy)),
      macro_f1: average(rows.filter(item => item.attack === attack).map(item => item.macro_f1)),
    }))
  }, [analytics])
  return (
    <div className="page-stack">
      <PageIntro eyebrow="Robust aggregation" title="Byzantine diagnostics" detail="Inspect persisted Krum/Multi-Krum selections and malicious-client overlap. Unrecorded scores and rejected-client identities are reported as unavailable, never inferred." />
      <Panel title="Run selection" subtitle="Only completed Krum and Multi-Krum outputs with actual result files are listed">
        <div className="diagnostic-selector"><label>Experiment<select value={selectedExperiment} onChange={event => onSelect(event.target.value)}><option value="">Select a robust-aggregator run</option>{experiments.map(item => <option key={item.name} value={item.name}>{item.name} · {titleCase(item.aggregator)} · {titleCase(item.attack)}</option>)}</select></label>
          {selected && <div className="selection-meta"><EvidenceTag value={selected.evidence_class} /><span>{titleCase(selected.aggregator)}{selected.aggregator === 'multi_krum' ? ` · m=${selected.multi_krum_m ?? 'unknown'} · f=${selected.f_assumed ?? 'unknown'}` : ''}</span><span>Actual malicious: {selected.malicious_clients.length}</span></div>}
        </div>
        {error && <div className="alert error-alert"><AlertCircle size={17} /><span>{error}</span></div>}
        {clientData ? <>
          <div className="diagnostic-stat-grid"><div><small>Actual malicious fraction</small><b>{clientData.actual_malicious_fraction === null ? 'Not recorded' : formatMetric(clientData.actual_malicious_fraction)}</b></div><div><small>Assumed Byzantine bound</small><b>{clientData.assumed_byzantine_count ?? 'Not recorded'}</b></div><div><small>Persisted selection rounds</small><b>{clientData.selections.length}</b></div><div><small>Malicious selected events</small><b>{clientData.selections.reduce((sum, item) => sum + item.malicious_selected.length, 0)}</b></div></div>
          <div className="client-visual">
            <div className="subheading">Client selection map</div>
            <div className="client-grid">{clientData.clients.map(client => <div key={client.client_id} className={`client-card ${client.malicious ? 'is-malicious' : ''} ${client.selected_rounds.length ? 'was-selected' : ''}`}><span className="client-number">C{String(client.client_id).padStart(2, '0')}</span><b>{client.malicious ? 'Malicious' : client.selected_rounds.length ? 'Selected' : 'No selection recorded'}</b><small>{client.selected_rounds.length ? `Selected in round${client.selected_rounds.length > 1 ? 's' : ''} ${client.selected_rounds.join(', ')}` : 'No persisted selection record'}</small></div>)}</div>
          </div>
          {clientData.selections.length ? <div className="table-scroll selection-table"><table className="data-table"><thead><tr><th>Round</th><th>Selected clients</th><th>Malicious selected</th></tr></thead><tbody>{clientData.selections.map(item => <tr key={item.round}><td>{item.round}</td><td>{item.selected.map(id => `C${String(id).padStart(2, '0')}`).join(', ')}</td><td>{item.malicious_selected.length ? item.malicious_selected.map(id => `C${String(id).padStart(2, '0')}`).join(', ') : 'None recorded'}</td></tr>)}</tbody></table></div> : <EmptyState title="No persisted selection events" detail="This run's metrics file does not contain Krum client selection records." />}
          <div className="note-box warning-note"><CircleHelp size={16} /><span>Krum score values and rejected-client identities are not persisted by the current results. The dashboard does not reconstruct or invent them.</span></div>
          {clientData.counterfactual_available && <div className="note-box"><Check size={16} /><span>Counterfactual shadow-aggregate hashes are present in this run's summary.</span></div>}
        </> : !selectedExperiment && <EmptyState title="Choose a run to inspect" detail="Selection and malicious-client indicators require an actual run record." />}
      </Panel>
      <Panel title="Attack-condition comparison" subtitle="Observed final metrics for robust aggregators; descriptive only">
        {attackSummary.length ? <div className="chart-area chart-tall"><ResponsiveContainer width="100%" height="100%"><AreaChart data={attackSummary} margin={{ top: 12, right: 14, left: -15, bottom: 0 }}><CartesianGrid stroke="#243449" strokeDasharray="3 4" /><XAxis dataKey="attack" tick={{ fill: '#9aacc2', fontSize: 11 }} /><YAxis domain={[0, 1]} tickFormatter={value => `${Math.round(value * 100)}%`} tick={{ fill: '#71839b', fontSize: 11 }} /><Tooltip contentStyle={tooltipStyle} formatter={value => formatMetric(Number(value))} /><Legend /><Area type="monotone" dataKey="accuracy" name="Accuracy" stroke="#62c6ee" fill="#62c6ee" fillOpacity={0.12} connectNulls /><Area type="monotone" dataKey="macro_f1" name="Macro-F1" stroke="#9d8df1" fill="#9d8df1" fillOpacity={0.1} connectNulls /></AreaChart></ResponsiveContainer></div> : <EmptyState title="No attack metrics available" detail="The API has not returned metrics for robust aggregation runs." />}
      </Panel>
    </div>
  )
}

function RunnerPage({
  configs, selectedConfig, setSelectedConfig, config, runState, actionError, onStart, onCancel,
}: {
  configs: ConfigItem[]
  selectedConfig: string
  setSelectedConfig: (value: string) => void
  config: ConfigItem | undefined
  runState: RunState | null
  actionError: string
  onStart: () => void
  onCancel: () => void
}) {
  const runnable = configs.filter(item => item.runnable)
  return (
    <div className="page-stack">
      <PageIntro eyebrow="Controlled execution" title="Experiment runner" detail="Submitting a run executes the selected configuration on this machine. Nothing starts until you explicitly submit and confirm." />
      <div className="runner-safety"><ShieldAlert size={18} /><div><b>Write protection enabled</b><span>Runs are blocked when aggregation parameters are infeasible or the target output already exists.</span></div><Badge value={`${runnable.length} runnable`} /></div>
      <div className="content-grid runner-grid">
        <Panel title="Configuration" subtitle={`${configs.length} YAML configurations discovered under configs/`}>
          <label className="field-label">Runnable configuration<select value={selectedConfig} onChange={event => setSelectedConfig(event.target.value)}>{configs.map(item => <option key={item.name} value={item.name} disabled={!item.runnable}>{item.name}{item.runnable ? '' : ' · blocked'}</option>)}</select></label>
          {config ? <div className="config-status">
            <div className="status-line"><Badge value={config.runnable ? 'ready' : 'blocked'} />{config.output_reference && <span className="mono">{config.output_reference}</span>}</div>
            {config.validation_error && <div className="alert warning-alert"><AlertCircle size={17} /><span>{config.validation_error}</span></div>}
            <pre className="code-block config-preview">{JSON.stringify(config.config, null, 2)}</pre>
            <button className="button button-primary" onClick={onStart} disabled={!config.runnable || Boolean(runState && ['queued', 'running'].includes(runState.status))}><Play size={16} /> Submit experiment</button>
          </div> : <EmptyState title="No configuration selected" detail="Add a supported YAML configuration under configs/." />}
        </Panel>
        <Panel title="Execution status" subtitle="Status and logs are returned by the API">
          {actionError && <div className="alert error-alert" role="alert"><AlertCircle size={17} /><span>{actionError}</span></div>}
          {runState ? <div className="run-status-card">
            <div className="run-state-heading"><div><small>Run ID</small><b className="mono">{runState.run_id}</b></div><Badge value={runState.status} /></div>
            <div className="run-config-line"><span>Config</span><b>{runState.config}</b></div>
            {runState.output_reference && <div className="run-config-line"><span>Output</span><b className="mono">{runState.output_reference}</b></div>}
            <div className="logs-header"><span>Process output</span><small>{runState.log?.length ?? 0} lines</small></div>
            <pre className="log-console">{runState.log?.length ? runState.log.slice(-100).join('\n') : 'Waiting for process output…'}</pre>
            <div className="actions-row">{['queued', 'running'].includes(runState.status) && <button className="button button-danger" onClick={onCancel}><Square size={14} /> Cancel run</button>}{runState.status === 'completed' && <span className="success-text"><Check size={15} /> Run completed</span>}{runState.status === 'failed' && <span className="danger-text"><AlertCircle size={15} /> Failed · code {runState.return_code ?? 'unknown'}</span>}</div>
          </div> : <EmptyState title="No execution submitted" detail="Choose a runnable config to review it. Submitting requires an explicit confirmation." />}
        </Panel>
      </div>
    </div>
  )
}

function ReportsPage({
  reports, selectedReport, setSelectedReport, detail, error,
}: {
  reports: Report[]
  selectedReport: string
  setSelectedReport: (value: string) => void
  detail: ReportDetail | null
  error: string
}) {
  return (
    <div className="page-stack">
      <PageIntro eyebrow="Research record" title="Research reports" detail="Browse the actual protocol, analysis, dataset, and reproducibility artifacts present in this workspace." />
      <div className="reports-layout">
        <Panel title="Available documents" subtitle={`${reports.length} workspace artifacts`}>
          <div className="report-list">{reports.map(report => <button key={report.id} className={`report-item ${selectedReport === report.id ? 'active' : ''}`} onClick={() => setSelectedReport(report.id)}><FileText size={17} /><span><b>{report.title}</b><small>{report.filename} · {formatBytes(report.size_bytes)}</small></span><ChevronDown size={15} /></button>)}</div>
          {!reports.length && <EmptyState title="No report files found" detail="The backend returned an empty report inventory." />}
        </Panel>
        <Panel title={detail?.title ?? 'Document preview'} subtitle={detail?.id ? 'Loaded from a fixed, server-side allowlist' : 'Select a report to load its contents'}>
          {error ? <div className="alert error-alert"><AlertCircle size={17} /><span>{error}</span></div> : detail ? <pre className="report-content">{detail.content}</pre> : <EmptyState title="Select a document" detail="The report content is fetched only when selected." />}
        </Panel>
      </div>
    </div>
  )
}

function formatBytes(bytes: number): string {
  return bytes < 1024 ? `${bytes} B` : `${(bytes / 1024).toFixed(1)} KB`
}

function SystemPage({ system, configs }: { system: SystemInfo; configs: ConfigItem[] }) {
  const integrityItems = Object.entries(system.integrity)
  const configStatus = {
    runnable: configs.filter(item => item.runnable).length,
    blocked: configs.filter(item => !item.runnable).length,
  }
  return (
    <div className="page-stack">
      <PageIntro eyebrow="Environment and integrity" title="System & reproducibility" detail="Runtime facts and manifest-presence checks reported by the local API. A present artifact does not imply it has been independently verified." />
      <div className="content-grid system-grid">
        <Panel title="Runtime environment" subtitle="Reported by the active FastAPI process">
          <div className="runtime-facts"><InfoField label="Python" value={system.python} /><InfoField label="Platform" value={system.platform} mono />{Object.entries(system.dependencies).map(([name, version]) => <InfoField key={name} label={name} value={version ?? 'Not installed'} />)}</div>
        </Panel>
        <Panel title="Integrity artifacts" subtitle="Existence and manifest row counts, not a fresh hash audit">
          <div className="integrity-list">{integrityItems.map(([key, value]) => <div key={key} className="integrity-row"><span className={`integrity-icon ${value ? 'ok' : 'missing'}`}>{typeof value === 'boolean' ? value ? <Check size={14} /> : <AlertCircle size={14} /> : <FileCheck2 size={15} />}</span><span><b>{titleCase(key)}</b><small>{typeof value === 'boolean' ? value ? 'Present' : 'Missing' : `${value} entries`}</small></span></div>)}</div>
        </Panel>
      </div>
      <Panel title="Configuration inventory" subtitle="Runner eligibility includes parameter feasibility and destination overwrite checks">
        <div className="inventory-summary"><div><span>Available YAMLs</span><b>{configs.length}</b></div><div><span>Runnable now</span><b>{configStatus.runnable}</b></div><div><span>Blocked</span><b>{configStatus.blocked}</b></div></div>
        <div className="table-scroll"><table className="data-table"><thead><tr><th>Configuration</th><th>Aggregator</th><th>Attack</th><th>Output</th><th>Status / reason</th></tr></thead><tbody>{configs.slice(0, 80).map(item => {
          const federation = isRecord(item.config.federation) ? item.config.federation : {}
          const attack = isRecord(item.config.attack) ? item.config.attack : {}
          return <tr key={item.name}><td>{item.name}</td><td>{String(federation.aggregator ?? '—')}{federation.aggregator === 'multi_krum' ? ` · m=${federation.m ?? 'default'} · f=${federation.f_assumed ?? '—'}` : ''}</td><td>{String(attack.type ?? '—')}</td><td className="mono">{item.output_reference ?? '—'}</td><td><Badge value={item.runnable ? 'ready' : 'blocked'} />{item.validation_error && <small>{item.validation_error}</small>}</td></tr>
        })}</tbody></table></div>
      </Panel>
    </div>
  )
}

const tooltipStyle = {
  backgroundColor: '#111c2c',
  border: '1px solid #2b3c52',
  borderRadius: 8,
  color: '#e7eef8',
  fontSize: 12,
}

function PageIntro({ eyebrow, title, detail }: { eyebrow: string; title: string; detail: string }) {
  return <div className="page-intro"><div><p className="eyebrow">{eyebrow}</p><h2>{title}</h2><p>{detail}</p></div></div>
}

function MetricCard({ label, value, note, icon: Icon, accent = 'blue' }: {
  label: string; value: number; note: string; icon: typeof Activity; accent?: string
}) {
  return <div className={`metric-card ${accent}`}><div className="metric-card-top"><span>{label}</span><i><Icon size={17} /></i></div><strong>{value.toLocaleString()}</strong><small>{note}</small></div>
}

function Panel({ title, subtitle, children }: { title: string; subtitle?: string; children: React.ReactNode }) {
  return <section className="panel"><div className="panel-heading"><div><h3>{title}</h3>{subtitle && <p>{subtitle}</p>}</div></div><div className="panel-body">{children}</div></section>
}

function Badge({ value }: { value: string }) {
  const style = value.includes('failed') || value === 'blocked' ? 'bad' : value.includes('running') || value.includes('queued') ? 'active' : value.includes('ready') || value.includes('completed') ? 'good' : 'neutral'
  return <span className={`badge ${style}`}>{value}</span>
}

function EvidenceTag({ value }: { value: string }) {
  return <span className={`evidence-tag ${value}`}>{titleCase(value || 'unknown')}</span>
}

function EmptyState({ title, detail }: { title: string; detail: string }) {
  return <div className="empty-state"><div><Gauge size={18} /></div><b>{title}</b><span>{detail}</span></div>
}

function LoadingInline({ label }: { label: string }) {
  return <div className="loading-inline"><span className="spinner" />{label}</div>
}

function InfoField({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  return <div className="info-field"><small>{label}</small><b className={mono ? 'mono' : ''}>{value}</b></div>
}

function SelectFilter({
  label, value, values, onChange, allLabel,
}: { label: string; value: string; values: string[]; onChange: (value: string) => void; allLabel?: string }) {
  return <label className="filter-select"><span>{label}</span><select value={value} onChange={event => onChange(event.target.value)}><option value="">{allLabel ?? 'All'}</option>{values.map(item => <option value={item} key={item}>{titleCase(item)}</option>)}</select></label>
}
