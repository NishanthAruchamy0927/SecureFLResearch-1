import { Activity, AlertCircle, Check, Clock3, FlaskConical, ShieldCheck } from 'lucide-react'
import { Badge, EmptyState, EvidenceTag, MetricCard, Note, PageIntro, Panel } from '../components'
import type { Analysis, Campaign, Experiment, Overview } from '../lib'
import { aggregatorLabel, attackLabel, formatMetric, formatNumber, formatP } from '../lib'
import type { Route } from '../routes'

const EVIDENCE_CLASSES: { id: string; note: string }[] = [
  { id: 'protocol_v2', note: 'Frozen protocol v2.0 main matrix (E1–E5)' },
  { id: 'protocol_v2_pairs', note: 'C1/C2 matched counterfactual pairs (E6)' },
  { id: 'protocol_v2_sensitivity', note: 'Malicious fraction and Multi-Krum m (E7)' },
  { id: 'protocol_v2_repro', note: 'Bitwise re-execution check' },
  { id: 'historical', note: 'Published 3-round baseline (pre-v2; f inferred)' },
  { id: 'pilot', note: 'Exploratory pilots and recorded failures' },
  { id: 'smoke', note: 'Short smoke runs' },
  { id: 'interactive', note: 'Runs started from this dashboard' },
]

export function OverviewPage({ overview, experiments, analysis, campaign, onNavigate, onInspect }: {
  overview: Overview
  experiments: Experiment[]
  analysis: Analysis | null
  campaign: Campaign | null
  onNavigate: (route: Route) => void
  onInspect: (name: string) => void
}) {
  const confirm = analysis?.tables?.confirmatory_tests ?? []
  const v2Total = campaign?.items ?? 0
  const v2Done = campaign?.status_counts?.completed ?? 0
  const evidence = EVIDENCE_CLASSES.map(item => ({ ...item, count: experiments.filter(run => run.evidence_class === item.id).length }))
  return (
    <div className="page-stack">
      <PageIntro
        eyebrow="SecureFLResearch · MNIST federated learning"
        title="How robust are FedAvg, Krum and Multi-Krum to poisoning?"
        detail="Ten-client federated simulation with two malicious clients performing model-scaling, sign-flip or targeted label-flip attacks. Every value on this dashboard is read from saved run artifacts by the local API; nothing is simulated in the browser."
        action={<button className="button button-primary" onClick={() => onNavigate('results')}><FlaskConical size={16} /> Open results</button>}
      />
      <div className="metric-grid">
        <MetricCard label="Indexed runs" value={overview.total_experiments.toLocaleString()} note="All result roots, all evidence classes" icon={Activity} />
        <MetricCard label="Protocol v2 progress" value={v2Total ? `${v2Done} / ${v2Total}` : '—'} note="Completed matrix items (runs + pairs)" icon={Check} accent="green" />
        <MetricCard label="Failed attempts" value={overview.failed_experiments.toLocaleString()} note="Recorded failures (never hidden)" icon={AlertCircle} accent="orange" />
        <MetricCard label="Active in session" value={overview.pending_experiments.toLocaleString()} note="Runs started from this dashboard" icon={Clock3} accent="violet" />
      </div>

      <Panel title="Headline: confirmatory comparisons (protocol v2, IID)" subtitle="Paired by seed · exact sign-flip permutation test · Holm-corrected over 12 comparisons · differences in percentage points of final test accuracy" actions={<button className="button button-quiet" onClick={() => onNavigate('comparison')}>Full comparison →</button>}>
        {confirm.length && confirm.some(row => row.n && Number(row.n) >= 2) ? (
          <div className="table-scroll"><table className="data-table">
            <thead><tr><th>Condition</th><th>Contrast</th><th>n seeds</th><th>Mean diff (pp)</th><th>95% bootstrap CI</th><th>p (exact)</th><th>p (Holm)</th><th>Holm α=0.05</th></tr></thead>
            <tbody>{confirm.map(row => (
              <tr key={`${row.attack}-${row.contrast}`}>
                <td>{attackLabel(String(row.attack))}</td><td>{String(row.contrast)}</td><td>{formatNumber(row.n)}</td>
                <td className="num">{formatNumber(row.mean_diff_pp)}</td>
                <td className="num">{row.boot_ci95_low_pp === null || row.boot_ci95_low_pp === undefined ? '—' : `[${formatNumber(row.boot_ci95_low_pp)}, ${formatNumber(row.boot_ci95_high_pp)}]`}</td>
                <td className="num">{formatP(row.p_exact_permutation)}</td><td className="num">{formatP(row.p_holm)}</td>
                <td>{row.p_holm === null || row.p_holm === undefined ? '—' : <Badge value={row['significant_holm_0.05'] ? 'significant' : 'not significant'} />}</td>
              </tr>
            ))}</tbody>
          </table></div>
        ) : <EmptyState title="Confirmatory analysis not yet available" detail="It is computed by scripts/analyze_protocol_v2.py once paired protocol-v2 runs exist. No placeholder values are shown." />}
        <Note>With 10 seeds the smallest attainable exact two-sided p-value is 2/1024 ≈ 0.002. Exploratory analyses (non-IID, sensitivity) are not multiplicity-corrected and are labelled as such on the comparison page.</Note>
      </Panel>

      <div className="content-grid overview-grid">
        <Panel title="Latest activity" subtitle="Most recent run records reported by the backend">
          {overview.recent_experiments.length ? (
            <div className="activity-list">{overview.recent_experiments.slice(0, 8).map(item => (
              <button className="activity-row" key={`${item.name}-${item.evidence_class}`} onClick={() => onInspect(item.name)}>
                <span className={`activity-mark ${item.status}`} />
                <span className="activity-name"><b>{item.name}</b><small>{aggregatorLabel(item.aggregator)} · {attackLabel(item.attack)} · seed {item.seed ?? '—'}</small></span>
                <span className="activity-metric">{formatMetric(item.accuracy)}</span>
                <Badge value={item.status} />
              </button>
            ))}</div>
          ) : <EmptyState title="No recent activity" detail="No experiment outputs were returned by the API." />}
        </Panel>
        <Panel title="Evidence classes" subtitle="Separate evidence is never pooled across classes">
          <div className="evidence-list">{evidence.map(item => (
            <div key={item.id}><span className={`evidence-dot ${item.id}`} /><div><EvidenceTag value={item.id} /><small>{item.note}</small></div><strong>{item.count}</strong></div>
          ))}</div>
        </Panel>
      </div>

      <div className="content-grid three-grid">
        <button className="nav-card" onClick={() => onNavigate('architecture')}><ShieldCheck size={18} /><b>Architecture & threat model</b><span>Pipeline, modules, data split and the attacker model.</span></button>
        <button className="nav-card" onClick={() => onNavigate('simulation')}><Activity size={18} /><b>Federated simulation</b><span>Replay any run round by round, or launch a new one and watch it live.</span></button>
        <button className="nav-card" onClick={() => onNavigate('provenance')}><Check size={18} /><b>Provenance</b><span>Source manifest, dataset identity, configuration hashes and repro check.</span></button>
      </div>
    </div>
  )
}
