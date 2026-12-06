import { useEffect, useMemo, useState } from 'react'
import {
  CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { EmptyState, ErrorBox, EvidenceTag, LoadingInline, Note, PageIntro, Panel, SelectFilter } from '../components'
import type { AlgorithmInfo, Experiment, RoundRecord } from '../lib'
import {
  ROLE_COLORS, aggregatorLabel, attackLabel, chartTheme, errorText, formatMetric, formatNumber, getJson, mean,
} from '../lib'

export function AttackPage({ experiments, algorithms, dark }: { experiments: Experiment[]; algorithms: AlgorithmInfo | null; dark: boolean }) {
  const attacked = useMemo(() => experiments.filter(item => item.status === 'completed' && item.attack !== 'none'
    && ['protocol_v2', 'protocol_v2_sensitivity', 'interactive'].includes(item.evidence_class)), [experiments])
  const [attack, setAttack] = useState('scale')
  const [aggregator, setAggregator] = useState('krum')
  const options = attacked.filter(item => item.attack === attack && item.aggregator === aggregator)
  const [name, setName] = useState('')
  useEffect(() => {
    setName(current => (options.some(item => item.name === current) ? current : options[0]?.name ?? ''))
  }, [options])
  const run = options.find(item => item.name === name)
  const clean = run ? experiments.find(item => item.status === 'completed' && item.attack === 'none' && item.aggregator === run.aggregator
    && item.seed === run.seed && item.partition === run.partition && item.evidence_class === 'protocol_v2') : undefined

  return (
    <div className="page-stack">
      <PageIntro eyebrow="Attack simulation" title="What the attackers do, and what gets through" detail="Attack definitions as implemented, followed by a per-round view of one attacked run next to its matched clean run (same aggregator, seed and partition). Malicious identities are fixed per seed." />
      <Panel title="Attack catalogue" subtitle="From /api/algorithms — Δ = wᵢ − w_t is the client's honest local update">
        {algorithms ? <div className="table-scroll"><table className="data-table">
          <thead><tr><th>Attack</th><th>What the malicious client submits</th><th>Formula</th><th>In protocol v2</th></tr></thead>
          <tbody>{algorithms.attacks.map(item => <tr key={item.id}><td>{item.name}</td><td className="wrap">{item.definition}</td><td className="mono">{item.formula}</td><td>{item.in_protocol_v2 ? 'yes' : 'implemented, not run'}</td></tr>)}</tbody>
        </table></div> : <LoadingInline label="Loading attack definitions…" />}
      </Panel>
      <Panel title="Attack in action" subtitle="Attacked run vs matched clean run, read from round_diagnostics.jsonl">
        <div className="filter-toolbar">
          <SelectFilter label="Attack" value={attack} allLabel={null} values={['scale', 'sign_flip', 'label_flip']} format={attackLabel} onChange={setAttack} />
          <SelectFilter label="Aggregator" value={aggregator} allLabel={null} values={['fedavg', 'krum', 'multi_krum']} format={aggregatorLabel} onChange={setAggregator} />
          <label className="filter-select grow"><span>Run</span><select value={name} onChange={event => setName(event.target.value)}>
            {options.length === 0 && <option value="">No completed run for this combination yet</option>}
            {options.map(item => <option key={`${item.evidence_class}-${item.name}`} value={item.name}>{item.name}</option>)}
          </select></label>
        </div>
        {run ? <AttackDetail run={run} clean={clean} dark={dark} /> : <EmptyState title="No attacked run available" detail="Completed protocol-v2 or interactive runs with this attack and aggregator will appear here." />}
      </Panel>
    </div>
  )
}

function AttackDetail({ run, clean, dark }: { run: Experiment; clean: Experiment | undefined; dark: boolean }) {
  const [rounds, setRounds] = useState<RoundRecord[] | null>(null)
  const [cleanRounds, setCleanRounds] = useState<RoundRecord[] | null>(null)
  const [error, setError] = useState('')
  const theme = chartTheme(dark)

  useEffect(() => {
    let active = true
    setRounds(null)
    setCleanRounds(null)
    setError('')
    const load = (name: string) => getJson<{ rounds: RoundRecord[] }>(`/experiments/${encodeURIComponent(name)}/rounds`).then(data => data.rounds)
    void Promise.all([load(run.name), clean ? load(clean.name) : Promise.resolve(null)])
      .then(([attackedRounds, matched]) => { if (active) { setRounds(attackedRounds); setCleanRounds(matched) } })
      .catch(caught => active && setError(errorText(caught, 'Diagnostics unavailable')))
    return () => { active = false }
  }, [run.name, clean?.name])

  if (error) return <ErrorBox message={error} />
  if (!rounds) return <LoadingInline label="Loading per-round diagnostics…" />
  if (!rounds.length) return <EmptyState title="No per-round diagnostics" detail="This run predates round_diagnostics.jsonl." />

  const malicious = rounds[0].malicious_participants
  const series = rounds.map((record, index) => {
    const honestIds = record.honest_participants.filter(id => !record.malicious_participants.includes(id))
    const row: Record<string, number | null> = {
      round: record.round,
      attacked_accuracy: record.test.accuracy,
      clean_accuracy: cleanRounds?.[index]?.test.accuracy ?? null,
      honest_norm: mean(honestIds.map(id => record.submitted_update_l2[String(id)])),
      malicious_norm: mean(record.malicious_participants.map(id => record.submitted_update_l2[String(id)])),
      kept: record.malicious_selected ? record.malicious_selected.length : null,
      flip: flipRate(record.test.confusion_matrix),
      clean_flip: flipRate(cleanRounds?.[index]?.test.confusion_matrix),
    }
    return row
  })
  const robust = rounds[0].selected_clients !== null
  const keptTotal = robust ? rounds.reduce((sum, record) => sum + (record.malicious_selected?.length ?? 0), 0) : null
  const selectionsTotal = robust ? rounds.reduce((sum, record) => sum + (record.selected_clients?.length ?? 0), 0) : null
  const last = series[series.length - 1]

  return (
    <>
      <div className="selection-meta bottom-gap"><EvidenceTag value={run.evidence_class} /><span>Malicious clients: {malicious.map(id => `C${id}`).join(', ') || 'none'}</span><span>Matched clean run: {clean?.name ?? 'not available yet'}</span></div>
      <div className="diagnostic-stat-grid">
        <div><small>Final accuracy · attacked</small><b>{formatMetric(last.attacked_accuracy)}</b></div>
        <div><small>Final accuracy · matched clean</small><b>{formatMetric(last.clean_accuracy)}</b></div>
        <div><small>Malicious updates kept (all rounds)</small><b>{robust ? `${keptTotal} of ${selectionsTotal} selections` : 'all (FedAvg averages every update)'}</b></div>
        <div><small>True-1 predicted as 7 · final round</small><b>{formatMetric(last.flip)}</b></div>
      </div>
      <div className="content-grid comparison-charts">
        <div>
          <div className="subheading">Test accuracy: attacked vs matched clean</div>
          <div className="chart-area">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={series} margin={{ top: 8, right: 16, left: -10, bottom: 4 }}>
                <CartesianGrid stroke={theme.grid} strokeDasharray="3 4" />
                <XAxis dataKey="round" tick={{ fill: theme.axis, fontSize: 11 }} />
                <YAxis domain={[0, 1]} tickFormatter={value => `${Math.round(value * 100)}%`} tick={{ fill: theme.axis, fontSize: 11 }} />
                <Tooltip contentStyle={theme.tooltip} formatter={value => formatMetric(Number(value))} />
                <Legend />
                <Line dataKey="attacked_accuracy" name={`Attacked (${attackLabel(run.attack)})`} stroke={ROLE_COLORS.malicious} strokeWidth={2} dot={{ r: 3 }} isAnimationActive={false} />
                <Line dataKey="clean_accuracy" name="Matched clean" stroke={ROLE_COLORS.honest} strokeWidth={2} strokeDasharray="5 4" dot={{ r: 3 }} connectNulls isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
        <div>
          {run.attack === 'label_flip' ? <>
            <div className="subheading">Targeted effect: share of true-1 test images predicted as 7</div>
            <div className="chart-area">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={series} margin={{ top: 8, right: 16, left: -6, bottom: 4 }}>
                  <CartesianGrid stroke={theme.grid} strokeDasharray="3 4" />
                  <XAxis dataKey="round" tick={{ fill: theme.axis, fontSize: 11 }} />
                  <YAxis tickFormatter={value => `${(value * 100).toFixed(1)}%`} tick={{ fill: theme.axis, fontSize: 11 }} />
                  <Tooltip contentStyle={theme.tooltip} formatter={value => formatMetric(Number(value))} />
                  <Legend />
                  <Line dataKey="flip" name="Attacked" stroke={ROLE_COLORS.malicious} strokeWidth={2} dot={{ r: 3 }} isAnimationActive={false} />
                  <Line dataKey="clean_flip" name="Matched clean" stroke={ROLE_COLORS.honest} strokeWidth={2} strokeDasharray="5 4" dot={{ r: 3 }} connectNulls isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </> : <>
            <div className="subheading">Submitted update norm: malicious vs honest mean (log scale)</div>
            <div className="chart-area">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={series} margin={{ top: 8, right: 16, left: -6, bottom: 4 }}>
                  <CartesianGrid stroke={theme.grid} strokeDasharray="3 4" />
                  <XAxis dataKey="round" tick={{ fill: theme.axis, fontSize: 11 }} />
                  <YAxis scale="log" domain={['auto', 'auto']} allowDataOverflow tick={{ fill: theme.axis, fontSize: 11 }} tickFormatter={value => formatNumber(Number(value), 2)} />
                  <Tooltip contentStyle={theme.tooltip} formatter={value => formatNumber(Number(value), 4)} />
                  <Legend />
                  <Line dataKey="malicious_norm" name="Malicious (mean)" stroke={ROLE_COLORS.malicious} strokeWidth={2} dot={{ r: 3 }} isAnimationActive={false} />
                  <Line dataKey="honest_norm" name="Honest (mean)" stroke={ROLE_COLORS.honest} strokeWidth={2} strokeDasharray="5 4" dot={{ r: 3 }} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </>}
        </div>
      </div>
      <Note>{run.attack === 'sign_flip'
        ? 'A sign-flipped update has the same norm as the honest one; distance-based rules see it through its direction, not its length.'
        : run.attack === 'scale'
          ? 'Scaling multiplies the update length by the scale factor, which pushes the malicious updates far from the honest cluster in Krum distance.'
          : 'Label-flipped updates are genuine SGD updates on corrupted labels; their norms are close to honest ones, so the effect shows up in class-1 predictions rather than overall accuracy.'}</Note>
    </>
  )
}

function flipRate(confusion: number[][] | undefined): number | null {
  if (!confusion || !confusion[1]) return null
  const total = confusion[1].reduce((sum, value) => sum + value, 0)
  return total ? confusion[1][7] / total : null
}
