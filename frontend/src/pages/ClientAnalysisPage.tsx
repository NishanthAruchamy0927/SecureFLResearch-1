import { useEffect, useMemo, useState } from 'react'
import {
  Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { EmptyState, ErrorBox, LoadingInline, Note, PageIntro, Panel, SelectFilter } from '../components'
import type { Analysis, Experiment, RoundRecord, TableRow } from '../lib'
import {
  ROLE_COLORS, aggregatorLabel, attackLabel, chartTheme, errorText, formatMetric, formatNumber, getJson, mean,
} from '../lib'

const PARTITION_LABEL: Record<string, string> = { iid: 'IID (E1–E4)', dirichlet: 'Non-IID α = 0.5 (E5)' }

export function ClientAnalysisPage({ experiments, analysis, dark }: { experiments: Experiment[]; analysis: Analysis | null; dark: boolean }) {
  const runs = useMemo(() => experiments.filter(item => item.status === 'completed' && item.evidence_class === 'protocol_v2'), [experiments])
  const [partition, setPartition] = useState('iid')
  const [aggregator, setAggregator] = useState('krum')
  const [attack, setAttack] = useState('scale')
  const options = useMemo(() => runs.filter(item => item.partition === partition && item.aggregator === aggregator && item.attack === attack)
    .sort((a, b) => Number(a.seed) - Number(b.seed)), [runs, partition, aggregator, attack])
  const [name, setName] = useState('')
  useEffect(() => {
    setName(current => (options.some(item => item.name === current) ? current : options[0]?.name ?? ''))
  }, [options])
  const run = options.find(item => item.name === name)
  const selection = (analysis?.tables?.selection_summary ?? []).filter(row => row.experiment === 'E1-4_iid' || row.experiment === 'E5_noniid')

  return (
    <div className="page-stack">
      <PageIntro eyebrow="Client analysis" title="Who was selected, and why"
        detail="Per-client behaviour of one protocol-v2 run, read from its round_diagnostics.jsonl: role, selections, Krum scores, update norms and local training loss. The campaign-level table at the bottom aggregates every Krum and Multi-Krum selection." />
      <Panel title="Choose a run" subtitle="Malicious identities are fixed by the seed and shared across aggregators and attacks">
        <div className="filter-toolbar">
          <SelectFilter label="Data" value={partition} allLabel={null} values={['iid', 'dirichlet']} format={value => PARTITION_LABEL[value] ?? value} onChange={setPartition} />
          <SelectFilter label="Aggregator" value={aggregator} allLabel={null} values={['krum', 'multi_krum', 'fedavg']} format={aggregatorLabel} onChange={setAggregator} />
          <SelectFilter label="Condition" value={attack} allLabel={null} values={['none', 'scale', 'sign_flip', 'label_flip']} format={attackLabel} onChange={setAttack} />
          <label className="filter-select grow"><span>Seed</span><select value={name} onChange={event => setName(event.target.value)}>
            {options.length === 0 && <option value="">No completed run for this combination</option>}
            {options.map(item => <option key={item.name} value={item.name}>seed {item.seed} · {item.name} · {formatMetric(item.accuracy)}</option>)}
          </select></label>
        </div>
      </Panel>
      {run ? <ClientDetail run={run} dark={dark} /> : <EmptyState title="No run selected" detail="Completed protocol-v2 runs appear here once the API indexes them." />}

      <Panel title="Campaign-level selection record" subtitle="All Krum and Multi-Krum rounds, E1–E4 (10 seeds) and E5 (5 seeds) · from selection_summary.csv">
        {selection.length ? <div className="table-scroll"><table className="data-table">
          <thead><tr><th>Data</th><th>Aggregator</th><th>Condition</th><th>Runs</th><th>Malicious / all selections</th><th>Rounds with a malicious pick</th><th>Mean ‖update‖ malicious</th><th>Mean ‖update‖ honest</th></tr></thead>
          <tbody>{selection.map(row => <tr key={`${row.experiment}-${row.aggregator}-${row.attack}`}>
            <td>{row.partition === 'iid' ? 'IID' : 'Non-IID'}</td><td>{aggregatorLabel(String(row.aggregator))}</td><td>{attackLabel(String(row.attack))}</td>
            <td className="num">{formatNumber(row.runs)}</td>
            <td className="num">{formatNumber(row.malicious_selections)} / {formatNumber(row.selections)}{Number(row.malicious_selections) > 0 ? ` (${formatMetric(Number(row.malicious_selection_share), 1)})` : ''}</td>
            <td className="num">{formatNumber(row.rounds_with_malicious_selected)} / {formatNumber(row.rounds)}</td>
            <td className="num">{formatNumber(row.mean_malicious_submitted_l2, 3)}</td><td className="num">{formatNumber(row.mean_honest_submitted_l2, 3)}</td>
          </tr>)}</tbody>
        </table></div> : <EmptyState title="Selection table unavailable" detail="Generate the analysis with scripts/analyze_protocol_v2.py." />}
        {selection.length > 0 && <SelectionNote rows={selection} />}
      </Panel>
    </div>
  )
}

function SelectionNote({ rows }: { rows: TableRow[] }) {
  const total = (filter: (row: TableRow) => boolean, key: string) => rows.filter(filter).reduce((sum, row) => sum + Number(row[key] ?? 0), 0)
  const iidMalicious = total(row => row.partition === 'iid', 'malicious_selections')
  const iidSelections = total(row => row.partition === 'iid', 'selections')
  const admitted = rows.filter(row => row.partition !== 'iid' && Number(row.malicious_selections) > 0)
  return (
    <Note>
      Under IID data {formatNumber(iidMalicious)} of {formatNumber(iidSelections)} selections were malicious.
      {admitted.length > 0
        ? ` Under non-IID data malicious updates were admitted by ${admitted.map(row => `${aggregatorLabel(String(row.aggregator))} under ${attackLabel(String(row.attack)).toLowerCase()} (${formatNumber(row.malicious_selections)} of ${formatNumber(row.selections)})`).join(' and ')} — heterogeneity narrows the gap between honest and poisoned updates.`
        : ' Under non-IID data no malicious update was selected either.'}
    </Note>
  )
}

function ClientDetail({ run, dark }: { run: Experiment; dark: boolean }) {
  const [rounds, setRounds] = useState<RoundRecord[] | null>(null)
  const [error, setError] = useState('')
  const theme = chartTheme(dark)

  useEffect(() => {
    let active = true
    setRounds(null)
    setError('')
    void getJson<{ rounds: RoundRecord[] }>(`/experiments/${encodeURIComponent(run.name)}/rounds`)
      .then(data => active && setRounds(data.rounds))
      .catch(caught => active && setError(errorText(caught, 'Diagnostics unavailable')))
    return () => { active = false }
  }, [run.name])

  const clients = useMemo(() => {
    if (!rounds?.length) return []
    const ids = rounds[0].participants
    const malicious = new Set(rounds[0].malicious_participants)
    return ids.map(id => {
      const key = String(id)
      const picked = rounds.filter(record => record.selected_clients?.includes(id)).length
      const weights = rounds.map(record => record.aggregation_weights?.[key]).filter((value): value is number => value !== undefined)
      return {
        id,
        malicious: malicious.has(id),
        selected: picked,
        weightShare: weights.length ? mean(rounds.map(record => {
          const all = record.aggregation_weights ? Object.values(record.aggregation_weights) : []
          const total = all.reduce((sum, value) => sum + value, 0)
          return total ? (record.aggregation_weights?.[key] ?? 0) / total : null
        })) : null,
        norm: mean(rounds.map(record => record.submitted_update_l2[key])),
        loss: mean(rounds.map(record => record.client_train_loss[key])),
      }
    })
  }, [rounds])

  if (error) return <ErrorBox message={error} />
  if (!rounds) return <LoadingInline label="Loading per-round diagnostics…" />
  if (!rounds.length) return <EmptyState title="No per-round diagnostics" detail="This run predates round_diagnostics.jsonl." />

  const robust = run.aggregator !== 'fedavg'
  const hasScores = rounds.some(record => record.krum_scores)
  const scoreSeries = hasScores ? rounds.map(record => {
    const row: Record<string, number> = { round: record.round }
    for (const [id, value] of Object.entries(record.krum_scores ?? {})) row[`c${id}`] = value
    return row
  }) : []
  const normData = clients.map(client => ({ client: `C${client.id}`, norm: client.norm, malicious: client.malicious }))

  return (
    <>
      <Panel title={`Clients in ${run.name}`} subtitle={`${aggregatorLabel(run.aggregator)} · ${attackLabel(run.attack)} · seed ${run.seed} · final accuracy ${formatMetric(run.accuracy)}${run.f_assumed !== null ? ` · f = ${run.f_assumed}` : ''}${run.multi_krum_m ? ` · m = ${run.multi_krum_m}` : ''}`}>
        <div className="client-legend"><span><i className="dot malicious" />designated malicious</span><span><i className="dot honest" />honest</span>{robust && <span><i className="dot kept" />selected at least once</span>}</div>
        <div className="client-grid">{clients.map(client => (
          <div key={client.id} className={`client-card ${client.malicious ? 'is-malicious' : ''} ${robust && client.selected > 0 ? 'was-selected' : ''}`}>
            <span className="client-number">CLIENT {client.id}</span>
            <b>{client.malicious ? (run.attack === 'none' ? 'Would-be attacker (clean run)' : 'Malicious') : 'Honest'}</b>
            <small>{robust ? `Selected ${client.selected} / ${rounds.length} rounds` : `Mean weight ${formatMetric(client.weightShare, 1)}`}</small>
            <small>‖update‖ {formatNumber(client.norm, 3)} · loss {formatNumber(client.loss, 3)}</small>
          </div>
        ))}</div>
        {robust && <div className="selection-matrix" role="table" aria-label="Selection by round and client">
          <div className="selection-matrix-row header" role="row"><span role="columnheader">Round</span>{clients.map(client => <span role="columnheader" key={client.id} className={client.malicious ? 'mal' : ''}>C{client.id}</span>)}</div>
          {rounds.map(record => (
            <div className="selection-matrix-row" role="row" key={record.round}>
              <span role="rowheader">{record.round}</span>
              {clients.map(client => {
                const picked = record.selected_clients?.includes(client.id) ?? false
                return <span role="cell" key={client.id} className={`cell ${picked ? (client.malicious ? 'picked-mal' : 'picked') : ''}`} title={`Round ${record.round}, client ${client.id}: ${picked ? 'selected' : 'not selected'}`}>{picked ? '●' : ''}</span>
              })}
            </div>
          ))}
        </div>}
      </Panel>

      <div className="content-grid comparison-charts">
        <Panel title="Krum score per round" subtitle="Lower = more central; selection takes the lowest score(s) · log scale">
          {hasScores ? <div className="chart-area">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={scoreSeries} margin={{ top: 8, right: 12, left: 0, bottom: 2 }}>
                <CartesianGrid stroke={theme.grid} strokeDasharray="3 4" />
                <XAxis dataKey="round" tick={{ fill: theme.axis, fontSize: 10 }} />
                <YAxis scale="log" domain={['auto', 'auto']} allowDataOverflow tick={{ fill: theme.axis, fontSize: 10 }} tickFormatter={value => formatNumber(Number(value), 1)} width={58} />
                <Tooltip contentStyle={theme.tooltip} formatter={(value, key) => [formatNumber(Number(value), 3), `Client ${String(key).slice(1)}`]} labelFormatter={value => `Round ${value}`} />
                {clients.map(client => <Line key={client.id} dataKey={`c${client.id}`} stroke={client.malicious ? ROLE_COLORS.malicious : ROLE_COLORS.honest} strokeWidth={client.malicious ? 2.2 : 1.1} strokeOpacity={client.malicious ? 1 : 0.7} dot={false} isAnimationActive={false} />)}
              </LineChart>
            </ResponsiveContainer>
          </div> : <EmptyState title="No Krum scores" detail="FedAvg does not score updates; choose Krum or Multi-Krum." />}
        </Panel>
        <Panel title="Mean submitted update norm" subtitle="‖w_i − w_t‖₂ averaged over rounds · malicious clients in red">
          <div className="chart-area">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={normData} margin={{ top: 8, right: 12, left: 0, bottom: 2 }}>
                <CartesianGrid stroke={theme.grid} strokeDasharray="3 4" vertical={false} />
                <XAxis dataKey="client" tick={{ fill: theme.axis, fontSize: 10 }} />
                <YAxis tick={{ fill: theme.axis, fontSize: 10 }} tickFormatter={value => formatNumber(Number(value), 2)} width={48} />
                <Tooltip contentStyle={theme.tooltip} formatter={value => [formatNumber(Number(value), 4), 'mean L2 norm']} />
                <Bar dataKey="norm" radius={[3, 3, 0, 0]} isAnimationActive={false}>
                  {normData.map(item => <Cell key={item.client} fill={item.malicious ? ROLE_COLORS.malicious : ROLE_COLORS.honest} />)}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>
      </div>
    </>
  )
}
