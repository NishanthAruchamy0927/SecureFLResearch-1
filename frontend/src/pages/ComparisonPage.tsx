import { useEffect, useMemo, useState } from 'react'
import {
  CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { Badge, EmptyState, ErrorBox, LoadingInline, Note, PageIntro, Panel, Segmented, SeriesLegend } from '../components'
import type { Analysis, RoundSeries, TableRow } from '../lib'
import {
  AGGREGATORS, ATTACKS, aggregatorLabel, attackLabel, chartTheme, errorText, formatMetric, formatNumber, formatP, getJson,
  seriesColor,
} from '../lib'

type Metric = 'accuracy' | 'macro_f1' | 'train_loss' | 'val_loss'
const METRICS: { id: Metric; label: string; percent: boolean }[] = [
  { id: 'accuracy', label: 'Test accuracy', percent: true },
  { id: 'macro_f1', label: 'Test macro-F1', percent: true },
  { id: 'train_loss', label: 'Training loss', percent: false },
  { id: 'val_loss', label: 'Validation loss', percent: false },
]
const EXPERIMENT_LABEL: Record<string, string> = {
  'E1-4_iid': 'E1–E4 · IID main matrix',
  E5_noniid: 'E5 · Dirichlet α = 0.5',
  E6_pairs: 'E6 · C1/C2 pairs',
  E7a_fraction: 'E7a · malicious fraction',
  E7b_m: 'E7b · Multi-Krum m',
}

export function ComparisonPage({ analysis, dark }: { analysis: Analysis | null; dark: boolean }) {
  const [experiment, setExperiment] = useState<'E1-4_iid' | 'E5_noniid'>('E1-4_iid')
  const [metric, setMetric] = useState<Metric>('accuracy')
  const [series, setSeries] = useState<RoundSeries | null>(null)
  const [error, setError] = useState('')
  const theme = chartTheme(dark)

  useEffect(() => {
    let active = true
    setSeries(null)
    void getJson<RoundSeries>(`/analysis/rounds?experiment=${encodeURIComponent(experiment)}`)
      .then(data => active && setSeries(data))
      .catch(caught => active && setError(errorText(caught, 'Round series unavailable')))
    return () => { active = false }
  }, [experiment])

  const tables = analysis?.tables ?? {}
  const cells = (tables.cell_summary ?? []).filter(row => row.experiment === experiment)
  const confirm = tables.confirmatory_tests ?? []
  const explore = tables.exploratory_noniid_tests ?? []
  const impact = (tables.attack_impact ?? []).filter(row => row.experiment === experiment && row.metric === 'accuracy')
  const selection = (tables.selection_summary ?? []).filter(row => row.experiment === experiment)
  const sensitivity = (tables.cell_summary ?? []).filter(row => String(row.experiment).startsWith('E7'))
  const metricInfo = METRICS.find(item => item.id === metric)!
  const attacks = ATTACKS.filter(attack => series?.series.some(item => item.attack === attack))

  const charts = useMemo(() => attacks.map(attack => {
    const byRound = new Map<number, Record<string, number | null>>()
    for (const item of series?.series.filter(entry => entry.attack === attack) ?? []) {
      for (const point of item.points) {
        const round = Number(point.round)
        const row = byRound.get(round) ?? { round }
        row[item.aggregator] = (point[metric] as number | null) ?? null
        row[`${item.aggregator}_n`] = point.n as number
        byRound.set(round, row)
      }
    }
    return { attack, data: [...byRound.values()].sort((a, b) => Number(a.round) - Number(b.round)) }
  }), [attacks, series, metric])

  if (!analysis) return <LoadingInline label="Loading analysis…" />

  return (
    <div className="page-stack">
      <PageIntro eyebrow="Aggregation comparison" title="FedAvg vs Krum vs Multi-Krum" detail="All numbers are computed by scripts/analyze_protocol_v2.py from saved runs. Colour always identifies the aggregator (blue FedAvg, orange Krum, green Multi-Krum)." />
      {!analysis.available && <Note warning>{analysis.reason ?? 'The analysis has not been generated yet.'}</Note>}
      {error && <ErrorBox message={error} />}
      <div className="filter-line">
        <Segmented label="Experiment" value={experiment} onChange={setExperiment} options={[{ id: 'E1-4_iid', label: 'IID (E1–E4)' }, { id: 'E5_noniid', label: 'Non-IID (E5)' }]} />
        <Segmented label="Metric" value={metric} onChange={setMetric} options={METRICS.map(item => ({ id: item.id, label: item.label }))} />
        <SeriesLegend items={AGGREGATORS} dark={dark} />
      </div>
      <Panel title={`${metricInfo.label} per round`} subtitle={`${EXPERIMENT_LABEL[experiment]} · mean over seeds (hover for n) · one panel per attack condition`}>
        {!series ? <LoadingInline label="Loading round series…" /> : charts.length === 0 ? <EmptyState title="No per-round data yet" detail="Curves appear once runs for this experiment have completed and the analysis has been regenerated." /> : (
          <div className="small-multiples">{charts.map(chart => (
            <div key={chart.attack}>
              <div className="subheading">{attackLabel(chart.attack)}</div>
              <div className="chart-area chart-short">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={chart.data} margin={{ top: 6, right: 10, left: -14, bottom: 2 }}>
                    <CartesianGrid stroke={theme.grid} strokeDasharray="3 4" />
                    <XAxis dataKey="round" tick={{ fill: theme.axis, fontSize: 10 }} />
                    <YAxis scale={metricInfo.percent ? 'auto' : 'log'} domain={['auto', 'auto']} allowDataOverflow tick={{ fill: theme.axis, fontSize: 10 }} tickFormatter={value => (metricInfo.percent ? `${Math.round(Number(value) * 100)}%` : formatNumber(Number(value), 2))} />
                    <Tooltip contentStyle={theme.tooltip} formatter={(value, key) => [metricInfo.percent ? formatMetric(Number(value)) : formatNumber(Number(value), 4), aggregatorLabel(String(key))]} labelFormatter={value => `Round ${value}`} />
                    {AGGREGATORS.map(agg => <Line key={agg} dataKey={agg} name={agg} stroke={seriesColor(agg, dark)} strokeWidth={2} dot={false} activeDot={{ r: 4 }} connectNulls isAnimationActive={false} />)}
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          ))}</div>
        )}
      </Panel>

      <Panel title="Final-round outcome by cell" subtitle="Descriptive statistics over seeds; 95% CI is the t-interval of the mean">
        {cells.length ? <CellTable rows={cells} dark={dark} /> : <EmptyState title="No completed cells" detail="Cells appear when at least one seed has completed." />}
      </Panel>

      {experiment === 'E1-4_iid' ? (
        <Panel title="Confirmatory paired comparisons" subtitle="Pre-registered family of 12 · exact sign-flip permutation test · Holm-corrected · differences in percentage points (pp)">
          <PairedTable rows={confirm} corrected />
          <Note>The family is defined on 10 seeds (43–52). If fewer seeds have completed, n in the table shows how many were paired; results with n &lt; 10 are interim and must not be read as the confirmatory result.</Note>
        </Panel>
      ) : (
        <Panel title="Exploratory paired comparisons (non-IID)" subtitle="Same estimators, no multiplicity correction — exploratory only">
          <PairedTable rows={explore} corrected={false} />
        </Panel>
      )}

      <div className="content-grid comparison-charts">
        <Panel title="Attack impact" subtitle="Clean − attacked final test accuracy, paired by seed (pp); positive = attack hurt">
          {impact.length ? <div className="table-scroll"><table className="data-table">
            <thead><tr><th>Aggregator</th><th>Attack</th><th>n</th><th>Mean drop (pp)</th><th>95% t-CI</th><th>p (exact)</th></tr></thead>
            <tbody>{impact.map(row => <tr key={`${row.aggregator}-${row.attack}`}><td>{aggregatorLabel(String(row.aggregator))}</td><td>{attackLabel(String(row.attack))}</td><td>{formatNumber(row.n)}</td><td className="num">{formatNumber(row.impact_mean_pp)}</td><td className="num">[{formatNumber(row.impact_ci95_low_pp)}, {formatNumber(row.impact_ci95_high_pp)}]</td><td className="num">{formatP(row.p_exact_permutation)}</td></tr>)}</tbody>
          </table></div> : <EmptyState title="No paired clean/attacked runs yet" detail="Requires the clean and attacked run for the same seed." />}
        </Panel>
        <Panel title="Which updates did Krum keep?" subtitle="Share of all selections over all rounds that came from malicious clients">
          {selection.length ? <div className="table-scroll"><table className="data-table">
            <thead><tr><th>Aggregator</th><th>Attack</th><th>Runs</th><th>Malicious / all selections</th><th>Rounds with a malicious pick</th></tr></thead>
            <tbody>{selection.map(row => <tr key={`${row.aggregator}-${row.attack}-${row.m}`}><td>{aggregatorLabel(String(row.aggregator))}</td><td>{attackLabel(String(row.attack))}</td><td>{formatNumber(row.runs)}</td><td className="num">{formatNumber(row.malicious_selections)} / {formatNumber(row.selections)} ({formatMetric(Number(row.malicious_selection_share), 1)})</td><td className="num">{formatNumber(row.rounds_with_malicious_selected)} / {formatNumber(row.rounds)}</td></tr>)}</tbody>
          </table></div> : <EmptyState title="No Krum selections yet" detail="Requires completed Krum or Multi-Krum runs." />}
        </Panel>
      </div>

      <Panel title="Sensitivity analyses (E7, exploratory)" subtitle="Malicious fraction 0.1 / 0.3 with f = actual attackers; Multi-Krum m ∈ {2, 4} at f = 2 · seeds 43–45">
        {sensitivity.length ? <CellTable rows={sensitivity} dark={dark} showSetting /> : <EmptyState title="Sensitivity runs not completed" detail="E7 runs are last in the pre-registered execution order." />}
      </Panel>
    </div>
  )
}

function CellTable({ rows, dark, showSetting = false }: { rows: TableRow[]; dark: boolean; showSetting?: boolean }) {
  const sorted = [...rows].sort((a, b) => (ATTACKS.indexOf(String(a.attack)) - ATTACKS.indexOf(String(b.attack)))
    || (AGGREGATORS.indexOf(String(a.aggregator)) - AGGREGATORS.indexOf(String(b.aggregator)))
    || (Number(a.malicious_fraction) - Number(b.malicious_fraction)) || (Number(a.m ?? 0) - Number(b.m ?? 0)))
  return (
    <div className="table-scroll"><table className="data-table">
      <thead><tr><th>Attack</th><th>Aggregator</th>{showSetting && <th>Setting</th>}<th>n</th><th>Accuracy mean ± SD</th><th>95% CI</th><th>Median [min, max]</th><th>Macro-F1</th><th>Test loss</th><th>1→7 flip rate</th></tr></thead>
      <tbody>{sorted.map(row => (
        <tr key={`${row.experiment}-${row.attack}-${row.aggregator}-${row.malicious_fraction}-${row.m}`}>
          <td>{attackLabel(String(row.attack))}</td>
          <td><span className="agg-tag"><i style={{ background: seriesColor(String(row.aggregator), dark) }} />{aggregatorLabel(String(row.aggregator))}</span></td>
          {showSetting && <td>{row.experiment === 'E7b_m' ? `m = ${row.m}` : `fraction ${row.malicious_fraction}`}</td>}
          <td>{formatNumber(row.n_seeds)}</td>
          <td className="num">{formatMetric(Number(row.accuracy_mean))} ± {row.accuracy_sd === null ? '—' : formatMetric(Number(row.accuracy_sd))}</td>
          <td className="num">{row.accuracy_ci95_low === null ? '—' : `[${formatMetric(Number(row.accuracy_ci95_low))}, ${formatMetric(Number(row.accuracy_ci95_high))}]`}</td>
          <td className="num">{formatMetric(Number(row.accuracy_median))} [{formatMetric(Number(row.accuracy_min))}, {formatMetric(Number(row.accuracy_max))}]</td>
          <td className="num">{formatMetric(Number(row.macro_f1_mean))}</td>
          <td className="num">{formatNumber(row.test_loss_mean, 4)}</td>
          <td className="num">{formatMetric(Number(row.targeted_flip_rate_mean))}</td>
        </tr>
      ))}</tbody>
    </table></div>
  )
}

function PairedTable({ rows, corrected }: { rows: TableRow[]; corrected: boolean }) {
  if (!rows.length || !rows.some(row => Number(row.n) >= 2)) return <EmptyState title="Not enough paired seeds" detail="Paired tests need at least two seeds with both arms completed." />
  return (
    <div className="table-scroll"><table className="data-table">
      <thead><tr><th>Condition</th><th>Contrast</th><th>n</th><th>Mean diff (pp)</th><th>Bootstrap 95% CI</th><th>t 95% CI</th><th>d_z</th><th>+ / 0 seeds</th><th>p (exact)</th>{corrected && <th>p (Holm)</th>}{corrected && <th>Result</th>}</tr></thead>
      <tbody>{rows.map(row => (
        <tr key={`${row.attack}-${row.contrast}`}>
          <td>{attackLabel(String(row.attack))}</td><td>{String(row.contrast)}</td><td>{formatNumber(row.n)}</td>
          <td className="num">{formatNumber(row.mean_diff_pp)}</td>
          <td className="num">{row.boot_ci95_low_pp === null || row.boot_ci95_low_pp === undefined ? '—' : `[${formatNumber(row.boot_ci95_low_pp)}, ${formatNumber(row.boot_ci95_high_pp)}]`}</td>
          <td className="num">{row.t_ci95_low_pp === null || row.t_ci95_low_pp === undefined ? '—' : `[${formatNumber(row.t_ci95_low_pp)}, ${formatNumber(row.t_ci95_high_pp)}]`}</td>
          <td className="num">{formatNumber(row.cohens_dz)}</td>
          <td className="num">{row.n_positive === undefined ? '—' : `${row.n_positive} / ${row.n_zero}`}</td>
          <td className="num">{formatP(row.p_exact_permutation)}</td>
          {corrected && <td className="num">{formatP(row.p_holm)}</td>}
          {corrected && <td>{row.p_holm === null || row.p_holm === undefined ? '—' : <Badge value={row['significant_holm_0.05'] ? 'significant' : 'not significant'} />}</td>}
        </tr>
      ))}</tbody>
    </table></div>
  )
}
