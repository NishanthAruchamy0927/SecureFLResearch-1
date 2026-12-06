import { useEffect, useMemo, useRef, useState } from 'react'
import { ChevronLeft, ChevronRight, Pause, Play, Square } from 'lucide-react'
import {
  Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { Badge, EmptyState, ErrorBox, EvidenceTag, InfoField, LoadingInline, Note, PageIntro, Panel } from '../components'
import type { Experiment, RoundRecord, RunState } from '../lib'
import {
  ROLE_COLORS, aggregatorLabel, attackLabel, chartTheme, errorText, formatMetric, formatNumber, getJson, postJson, shortHash,
} from '../lib'

const LIVE_LINE = /Round (\d+): accuracy=([0-9.]+), macro_f1=([0-9.]+)/

export function SimulationPage({ experiments, runs, activeRunId, setActiveRunId, onRunsChanged, dark, initialRun }: {
  experiments: Experiment[]
  runs: RunState[]
  activeRunId: string
  setActiveRunId: (id: string) => void
  onRunsChanged: () => void
  dark: boolean
  initialRun: string
}) {
  return (
    <div className="page-stack">
      <PageIntro eyebrow="Federated simulation" title="Watch federated rounds unfold" detail="Monitor runs started from this dashboard as they train, or replay any saved run round by round: who participated, who was malicious, what each client submitted, which updates the server kept, and how the global model changed." />
      <RunMonitor runs={runs} activeRunId={activeRunId} setActiveRunId={setActiveRunId} onRunsChanged={onRunsChanged} dark={dark} />
      <RoundReplay experiments={experiments} dark={dark} initialRun={initialRun} />
    </div>
  )
}

function RunMonitor({ runs, activeRunId, setActiveRunId, onRunsChanged, dark }: {
  runs: RunState[]; activeRunId: string; setActiveRunId: (id: string) => void; onRunsChanged: () => void; dark: boolean
}) {
  const [lines, setLines] = useState<string[]>([])
  const [status, setStatus] = useState('')
  const [error, setError] = useState('')
  const offset = useRef(0)
  const theme = chartTheme(dark)

  useEffect(() => {
    setLines([])
    setStatus('')
    setError('')
    offset.current = 0
    if (!activeRunId) return
    let active = true
    let timer = 0
    const poll = async () => {
      try {
        const data = await getJson<{ status: string; lines: string[]; next_offset: number }>(`/runs/${encodeURIComponent(activeRunId)}/log?offset=${offset.current}`)
        if (!active) return
        offset.current = data.next_offset
        if (data.lines.length) setLines(current => [...current, ...data.lines])
        setStatus(data.status)
        if (['queued', 'running'].includes(data.status)) timer = window.setTimeout(() => void poll(), 1500)
        else onRunsChanged()
      } catch (caught) {
        if (active) setError(errorText(caught, 'Run log unavailable'))
      }
    }
    void poll()
    return () => { active = false; window.clearTimeout(timer) }
  }, [activeRunId, onRunsChanged])

  const live = useMemo(() => lines.flatMap(line => {
    const match = LIVE_LINE.exec(line)
    return match ? [{ round: Number(match[1]), accuracy: Number(match[2]), macro_f1: Number(match[3]) }] : []
  }), [lines])
  const run = runs.find(item => item.run_id === activeRunId)

  async function cancel() {
    if (!activeRunId || !window.confirm('Cancel this run? The partial output is kept and marked interrupted.')) return
    try {
      await postJson(`/runs/${encodeURIComponent(activeRunId)}/cancel`)
      onRunsChanged()
    } catch (caught) {
      setError(errorText(caught, 'Run could not be cancelled'))
    }
  }

  return (
    <Panel title="Live run monitor" subtitle="Runs started in this API session (Experiment configuration page). Output is streamed from the training process.">
      {runs.length === 0 ? <EmptyState title="No run started in this session" detail="Start a run from the Experiment configuration page; it will appear here with its live log." /> : (
        <div className="monitor-layout">
          <div className="run-list">
            {[...runs].reverse().map(item => (
              <button key={item.run_id} className={`report-item ${item.run_id === activeRunId ? 'active' : ''}`} onClick={() => setActiveRunId(item.run_id)}>
                <Badge value={item.status} /><span><b>{item.run_name ?? item.config}</b><small>{item.run_id.slice(0, 8)}</small></span><span />
              </button>
            ))}
          </div>
          <div>
            {error && <ErrorBox message={error} />}
            {run ? <>
              <div className="run-state-heading"><div><small>Run</small><b className="mono">{run.run_name ?? run.config}</b></div><Badge value={status || run.status} /></div>
              {live.length > 0 && (
                <div className="chart-area chart-short">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={live} margin={{ top: 10, right: 16, left: -10, bottom: 4 }}>
                      <CartesianGrid stroke={theme.grid} strokeDasharray="3 4" />
                      <XAxis dataKey="round" tick={{ fill: theme.axis, fontSize: 11 }} />
                      <YAxis domain={[0, 1]} tickFormatter={value => `${Math.round(value * 100)}%`} tick={{ fill: theme.axis, fontSize: 11 }} />
                      <Tooltip contentStyle={theme.tooltip} formatter={value => formatMetric(Number(value))} />
                      <Line dataKey="accuracy" name="Test accuracy" stroke="#338ced" strokeWidth={2} dot={{ r: 3 }} isAnimationActive={false} />
                      <Line dataKey="macro_f1" name="Test macro-F1" stroke="#9d8df1" strokeWidth={2} strokeDasharray="5 4" dot={{ r: 3 }} isAnimationActive={false} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              )}
              <div className="logs-header"><span>Process output</span><small>{lines.length} lines</small></div>
              <pre className="log-console">{lines.length ? lines.slice(-200).join('\n') : 'Waiting for process output…'}</pre>
              <div className="actions-row top-gap">
                {['queued', 'running'].includes(status || run.status) && <button className="button button-danger" onClick={() => void cancel()}><Square size={14} /> Cancel run</button>}
                {run.return_code !== undefined && <span className="muted">Exit code {run.return_code}</span>}
              </div>
            </> : <EmptyState title="Select a run" detail="Choose a run on the left." />}
          </div>
        </div>
      )}
    </Panel>
  )
}

function RoundReplay({ experiments, dark, initialRun }: { experiments: Experiment[]; dark: boolean; initialRun: string }) {
  const candidates = useMemo(() => experiments.filter(item => item.status === 'completed'
    && ['protocol_v2', 'protocol_v2_pairs', 'protocol_v2_sensitivity', 'protocol_v2_repro', 'interactive'].includes(item.evidence_class)), [experiments])
  const [name, setName] = useState('')
  const [rounds, setRounds] = useState<RoundRecord[] | null>(null)
  const [unavailable, setUnavailable] = useState('')
  const [error, setError] = useState('')
  const [index, setIndex] = useState(0)
  const [playing, setPlaying] = useState(false)
  const theme = chartTheme(dark)

  useEffect(() => {
    if (initialRun && candidates.some(item => item.name === initialRun)) setName(initialRun)
    else setName(current => current || candidates.find(item => item.aggregator === 'krum' && item.attack === 'scale')?.name || candidates[0]?.name || '')
  }, [candidates, initialRun])

  useEffect(() => {
    if (!name) return
    let active = true
    setRounds(null)
    setError('')
    setUnavailable('')
    setPlaying(false)
    void getJson<{ available: boolean; rounds: RoundRecord[]; reason?: string }>(`/experiments/${encodeURIComponent(name)}/rounds`)
      .then(data => {
        if (!active) return
        if (!data.available) setUnavailable(data.reason ?? 'No per-round diagnostics for this run.')
        setRounds(data.rounds)
        setIndex(Math.max(0, data.rounds.length - 1))
      })
      .catch(caught => active && setError(errorText(caught, 'Round diagnostics unavailable')))
    return () => { active = false }
  }, [name])

  useEffect(() => {
    if (!playing || !rounds) return
    if (index >= rounds.length - 1) { setPlaying(false); return }
    const timer = window.setTimeout(() => setIndex(value => value + 1), 900)
    return () => window.clearTimeout(timer)
  }, [playing, index, rounds])

  const run = candidates.find(item => item.name === name)
  const record = rounds?.[index]
  const curve = (rounds ?? []).map(item => ({ round: item.round, accuracy: item.test.accuracy, val: item.validation?.accuracy ?? null }))
  const clients = record ? record.participants.map(id => {
    const key = String(id)
    const malicious = record.malicious_participants.includes(id)
    const selected = record.selected_clients ? record.selected_clients.includes(id) : null
    return {
      id, key, malicious, selected,
      submitted: record.submitted_update_l2[key],
      honest: record.honest_update_l2[key],
      loss: record.client_train_loss[key],
      score: record.krum_scores?.[key] ?? null,
      weight: record.aggregation_weights?.[key] ?? null,
    }
  }) : []
  const robust = record?.selected_clients !== null && record?.selected_clients !== undefined

  return (
    <Panel title="Round-by-round replay" subtitle="From round_diagnostics.jsonl of a saved run (protocol-v2 and interactive runs record these)">
      <div className="diagnostic-selector">
        <label>Run<select value={name} onChange={event => setName(event.target.value)}>
          {candidates.length === 0 && <option value="">No protocol-v2 or interactive runs yet</option>}
          {candidates.map(item => <option key={`${item.evidence_class}-${item.name}`} value={item.name}>{item.name}</option>)}
        </select></label>
        {run && <div className="selection-meta"><EvidenceTag value={run.evidence_class} /><span>{aggregatorLabel(run.aggregator)} · {attackLabel(run.attack)} · seed {run.seed ?? '—'}</span></div>}
      </div>
      {error && <ErrorBox message={error} />}
      {unavailable && <Note warning>{unavailable}</Note>}
      {!rounds && !error && name && <LoadingInline label="Loading round diagnostics…" />}
      {!name && <EmptyState title="No replayable runs yet" detail="Protocol-v2 runs appear here as soon as they finish." />}
      {record && rounds && (
        <>
          <div className="replay-controls">
            <button className="icon-button" aria-label="Previous round" disabled={index === 0} onClick={() => setIndex(value => Math.max(0, value - 1))}><ChevronLeft size={16} /></button>
            <button className="icon-button" aria-label={playing ? 'Pause' : 'Play'} onClick={() => { if (index >= rounds.length - 1) setIndex(0); setPlaying(value => !value) }}>{playing ? <Pause size={16} /> : <Play size={16} />}</button>
            <button className="icon-button" aria-label="Next round" disabled={index >= rounds.length - 1} onClick={() => setIndex(value => Math.min(rounds.length - 1, value + 1))}><ChevronRight size={16} /></button>
            <input type="range" min={0} max={rounds.length - 1} value={index} onChange={event => setIndex(Number(event.target.value))} aria-label="Round" />
            <b>Round {record.round} / {rounds.length}</b>
          </div>
          <div className="diagnostic-stat-grid">
            <div><small>Test accuracy after round</small><b>{formatMetric(record.test.accuracy)}</b></div>
            <div><small>Validation accuracy</small><b>{formatMetric(record.validation?.accuracy)}</b></div>
            <div><small>Global update ‖Δ‖₂</small><b>{formatNumber(record.global_update_l2, 3)}</b></div>
            <div><small>{robust ? 'Malicious updates kept' : 'Malicious updates averaged'}</small><b>{robust ? `${record.malicious_selected?.length ?? 0} of ${record.selected_clients?.length ?? 0} kept` : `${record.malicious_participants.length} of ${record.participants.length}`}</b></div>
          </div>
          <div className="client-legend"><span><i className="dot malicious" />malicious</span><span><i className="dot honest" />honest</span>{robust && <span><i className="dot kept" />kept by {aggregatorLabel(record.aggregator)}</span>}</div>
          <div className="client-grid">{clients.map(client => (
            <div key={client.id} className={`client-card ${client.malicious ? 'is-malicious' : ''} ${client.selected ? 'was-selected' : ''} ${client.selected === false ? 'was-rejected' : ''}`}>
              <span className="client-number">C{String(client.id).padStart(2, '0')} {client.selected ? '· kept' : client.selected === false ? '· rejected' : ''}</span>
              <b>{client.malicious ? 'Malicious' : 'Honest'}</b>
              <small>submitted ‖Δ‖ {formatNumber(client.submitted, 3)}{client.malicious && client.honest !== undefined ? ` (honest ${formatNumber(client.honest, 3)})` : ''}</small>
              <small>train loss {formatNumber(client.loss, 3)}</small>
              {client.score !== null && <small>Krum score {formatNumber(client.score, 2)}</small>}
            </div>
          ))}</div>
          <div className="content-grid comparison-charts top-gap">
            <div>
              <div className="subheading">Submitted update norm per client (log scale)</div>
              <div className="chart-area chart-short">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={clients} margin={{ top: 8, right: 12, left: -6, bottom: 4 }}>
                    <CartesianGrid stroke={theme.grid} vertical={false} />
                    <XAxis dataKey="id" tickFormatter={value => `C${value}`} tick={{ fill: theme.axis, fontSize: 11 }} />
                    <YAxis scale="log" domain={['auto', 'auto']} allowDataOverflow tick={{ fill: theme.axis, fontSize: 11 }} tickFormatter={value => formatNumber(Number(value), 2)} />
                    <Tooltip contentStyle={theme.tooltip} formatter={value => formatNumber(Number(value), 4)} labelFormatter={value => `Client ${value}`} />
                    <Bar dataKey="submitted" name="‖submitted − global‖₂" radius={[4, 4, 0, 0]} isAnimationActive={false}>
                      {clients.map(client => <Cell key={client.id} fill={client.malicious ? ROLE_COLORS.malicious : client.selected ? ROLE_COLORS.selected : ROLE_COLORS.honest} />)}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
            <div>
              <div className="subheading">Global model accuracy by round</div>
              <div className="chart-area chart-short">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={curve} margin={{ top: 8, right: 16, left: -10, bottom: 4 }}>
                    <CartesianGrid stroke={theme.grid} strokeDasharray="3 4" />
                    <XAxis dataKey="round" tick={{ fill: theme.axis, fontSize: 11 }} />
                    <YAxis domain={[0, 1]} tickFormatter={value => `${Math.round(value * 100)}%`} tick={{ fill: theme.axis, fontSize: 11 }} />
                    <Tooltip contentStyle={theme.tooltip} formatter={value => formatMetric(Number(value))} />
                    <ReferenceLine x={record.round} stroke={theme.axis} strokeDasharray="4 3" />
                    <Line dataKey="accuracy" name="Test" stroke="#338ced" strokeWidth={2} dot={{ r: 3 }} isAnimationActive={false} />
                    <Line dataKey="val" name="Validation" stroke="#9d8df1" strokeDasharray="5 4" strokeWidth={2} dot={{ r: 3 }} isAnimationActive={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>
          <div className="provenance-grid top-gap">
            <InfoField label="Global state before (SHA-256)" value={shortHash(record.global_state_before_sha256, 24)} mono />
            <InfoField label="Global state after (SHA-256)" value={shortHash(record.global_state_after_sha256, 24)} mono />
            <InfoField label="Server bound f / Multi-Krum m" value={`${record.f_assumed ?? '—'} / ${record.multi_krum_m ?? '—'}`} />
            <InfoField label="Round wall-clock" value={`${formatNumber(record.round_seconds, 1)} s`} />
          </div>
          {!robust && <Note>FedAvg keeps every update, weighted by sample count; malicious updates enter the average in every round. Krum and Multi-Krum runs show which updates were kept.</Note>}
        </>
      )}
    </Panel>
  )
}
