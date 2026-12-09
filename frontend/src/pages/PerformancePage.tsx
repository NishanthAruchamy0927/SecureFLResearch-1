import { useState } from 'react'
import {
  Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { CheckCircle2, Gauge, ShieldAlert, Timer } from 'lucide-react'
import { Badge, EmptyState, LoadingInline, MetricCard, Note, PageIntro, Panel, Segmented, SeriesLegend } from '../components'
import type { Analysis, Campaign, TableRow } from '../lib'
import {
  AGGREGATORS, ATTACKS, aggregatorLabel, attackLabel, chartTheme, formatMetric, formatNumber, isTrue, seriesColor,
} from '../lib'

type Experiment = 'E1-4_iid' | 'E5_noniid'
type Metric = 'accuracy_mean' | 'macro_f1_mean'

export function PerformancePage({ analysis, campaign, dark }: { analysis: Analysis | null; campaign: Campaign | null; dark: boolean }) {
  const [experiment, setExperiment] = useState<Experiment>('E1-4_iid')
  const [metric, setMetric] = useState<Metric>('accuracy_mean')
  const theme = chartTheme(dark)
  if (!analysis) return <LoadingInline label="Loading analysis…" />
  if (!analysis.available) return <EmptyState title="Analysis not generated" detail={analysis.reason ?? 'Run scripts/analyze_protocol_v2.py.'} />

  const tables = analysis.tables ?? {}
  const cells = (tables.cell_summary ?? []).filter(row => row.experiment === experiment)
  const cell = (agg: string, attack: string) => cells.find(row => row.aggregator === agg && row.attack === attack)
  const iid = (tables.cell_summary ?? []).filter(row => row.experiment === 'E1-4_iid')
  const worst = iid.reduce<TableRow | null>((low, row) => (low === null || Number(row.accuracy_mean) < Number(low.accuracy_mean) ? row : low), null)
  const best = iid.reduce<TableRow | null>((top, row) => (top === null || Number(row.accuracy_mean) > Number(top.accuracy_mean) ? row : top), null)
  const repro = tables.reproducibility_check ?? []
  const reproOk = repro.filter(row => isTrue(row.all_round_hashes_identical)).length
  const overview = analysis.overview
  const values = cells.map(row => Number(row[metric])).filter(Number.isFinite)
  const low = Math.min(...values)
  const high = Math.max(...values)
  const intensity = (value: number) => (high > low ? (value - low) / (high - low) : 1)

  const chartData = ATTACKS.map(attack => {
    const row: Record<string, string | number | null> = { attack: attackLabel(attack) }
    for (const agg of AGGREGATORS) {
      const found = cell(agg, attack)
      row[agg] = found ? Number(found[metric]) : null
    }
    return row
  })
  const runtime = AGGREGATORS.map(agg => {
    const rows = iid.filter(row => row.aggregator === agg)
    const seconds = rows.map(row => Number(row.runtime_seconds_mean)).filter(Number.isFinite)
    return { agg, seconds: seconds.length ? seconds.reduce((a, b) => a + b, 0) / seconds.length : null }
  })

  return (
    <div className="page-stack">
      <PageIntro eyebrow="Performance dashboard" title="Final-round performance at a glance"
        detail="Every tile and cell is computed from cell_summary.csv and reproducibility_check.csv, which scripts/analyze_protocol_v2.py derives from the saved runs and scripts/verify_final_results.py re-derives independently." />
      <div className="metric-grid">
        <MetricCard label="Protocol-v2 runs" value={formatNumber(overview?.completed_runs ?? null)} note={`${formatNumber(overview?.not_completed_runs ?? 0)} not completed · one source revision`} icon={CheckCircle2} accent="green" />
        <MetricCard label="Best IID cell" value={formatMetric(best ? Number(best.accuracy_mean) : null)} note={best ? `${aggregatorLabel(String(best.aggregator))} · ${attackLabel(String(best.attack))} · n = ${formatNumber(best.n_seeds)}` : '—'} icon={Gauge} />
        <MetricCard label="Worst IID cell" value={formatMetric(worst ? Number(worst.accuracy_mean) : null)} note={worst ? `${aggregatorLabel(String(worst.aggregator))} · ${attackLabel(String(worst.attack))}` : '—'} icon={ShieldAlert} accent="orange" />
        <MetricCard label="Bitwise re-executions" value={`${reproOk} / ${repro.length}`} note="per-round state hashes identical" icon={Timer} accent="violet" />
      </div>

      <div className="filter-line">
        <Segmented label="Experiment" value={experiment} onChange={setExperiment} options={[{ id: 'E1-4_iid', label: 'IID · 10 seeds' }, { id: 'E5_noniid', label: 'Non-IID · 5 seeds' }]} />
        <Segmented label="Metric" value={metric} onChange={setMetric} options={[{ id: 'accuracy_mean', label: 'Test accuracy' }, { id: 'macro_f1_mean', label: 'Macro-F1' }]} />
      </div>

      <Panel title="Aggregator × condition" subtitle={`Mean final ${metric === 'accuracy_mean' ? 'test accuracy' : 'macro-F1'} · shading scaled from the lowest to the highest cell shown · ± SD over seeds`}>
        {cells.length ? <div className="table-scroll"><table className="heat-table">
          <thead><tr><th>Aggregator</th>{ATTACKS.map(attack => <th key={attack}>{attackLabel(attack)}</th>)}</tr></thead>
          <tbody>{AGGREGATORS.map(agg => <tr key={agg}>
            <th scope="row"><span className="agg-tag"><i style={{ background: seriesColor(agg, dark) }} />{aggregatorLabel(agg)}</span></th>
            {ATTACKS.map(attack => {
              const found = cell(agg, attack)
              const value = found ? Number(found[metric]) : null
              const sd = found ? Number(found[metric.replace('_mean', '_sd')]) : null
              const share = value === null ? 0 : Math.round(6 + 30 * intensity(value))
              return <td key={attack} style={value === null ? undefined : { background: `color-mix(in srgb, var(--blue) ${share}%, var(--surface))` }}>
                <b>{formatMetric(value)}</b><small>± {sd === null ? '—' : formatMetric(sd)} · n = {found ? formatNumber(found.n_seeds) : 0}</small>
              </td>
            })}
          </tr>)}</tbody>
        </table></div> : <EmptyState title="No cells" detail="No completed runs for this experiment." />}
      </Panel>

      <div className="content-grid comparison-charts">
        <Panel title="By condition" subtitle="Same values as the table, grouped by condition" actions={<SeriesLegend items={AGGREGATORS} dark={dark} />}>
          <div className="chart-area">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData} margin={{ top: 8, right: 10, left: -6, bottom: 2 }}>
                <CartesianGrid stroke={theme.grid} strokeDasharray="3 4" vertical={false} />
                <XAxis dataKey="attack" tick={{ fill: theme.axis, fontSize: 10 }} />
                <YAxis domain={[0, 1]} tick={{ fill: theme.axis, fontSize: 10 }} tickFormatter={value => `${Math.round(Number(value) * 100)}%`} />
                <Tooltip contentStyle={theme.tooltip} formatter={(value, key) => [formatMetric(Number(value)), aggregatorLabel(String(key))]} />
                {AGGREGATORS.map(agg => <Bar key={agg} dataKey={agg} fill={seriesColor(agg, dark)} radius={[3, 3, 0, 0]} isAnimationActive={false} />)}
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>
        <Panel title="Run cost" subtitle="Mean wall-clock seconds per 10-round IID run (3 runs shared one GPU, so this is indicative only)">
          <div className="table-scroll"><table className="data-table">
            <thead><tr><th>Aggregator</th><th>Mean runtime</th></tr></thead>
            <tbody>{runtime.map(row => <tr key={row.agg}><td>{aggregatorLabel(row.agg)}</td><td className="num">{row.seconds === null ? '—' : `${formatNumber(row.seconds, 1)} s`}</td></tr>)}</tbody>
          </table></div>
          <div className="subheading top-gap">Reproducibility re-executions</div>
          {repro.length ? <div className="table-scroll"><table className="data-table">
            <thead><tr><th>Run</th><th>Hashes</th><th>Metrics</th><th>Accuracy</th></tr></thead>
            <tbody>{repro.map(row => <tr key={String(row.run)}>
              <td className="mono">{String(row.run)}</td>
              <td><Badge value={isTrue(row.all_round_hashes_identical) ? 'verified' : 'mismatch'} /></td>
              <td><Badge value={isTrue(row.metrics_identical_excluding_timing) ? 'verified' : 'mismatch'} /></td>
              <td className="num">{formatMetric(Number(row.accuracy_original))} / {formatMetric(Number(row.accuracy_repeat))}</td>
            </tr>)}</tbody>
          </table></div> : <EmptyState title="No re-executions" detail="reproducibility_check.csv is missing." />}
          {campaign?.available && <Note>Campaign log: {formatNumber(campaign.items ?? null)} work items, {formatNumber(campaign.attempts ?? null)} attempts.</Note>}
        </Panel>
      </div>
    </div>
  )
}
