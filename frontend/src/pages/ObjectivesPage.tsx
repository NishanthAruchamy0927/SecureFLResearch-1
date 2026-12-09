import { ArrowRight, CheckCircle2, CircleDashed, XCircle } from 'lucide-react'
import { Badge, EmptyState, Note, PageIntro, Panel } from '../components'
import type { Analysis, TableRow } from '../lib'
import { attackLabel, formatNumber, formatP, isTrue } from '../lib'
import type { Route } from '../routes'

type Verdict = 'supported' | 'not supported' | 'interim' | 'pending'

type Hypothesis = {
  id: string
  title: string
  prediction: string
  rows: (rows: TableRow[]) => TableRow[]
  judge: (rows: TableRow[]) => boolean
}

const num = (value: unknown) => Number(value)
const significant = (row: TableRow) => isTrue(row['significant_holm_0.05'])

// Each verdict is recomputed from confirmatory_tests.csv; the rule is the pre-registered prediction
// in EXPERIMENTAL_PROTOCOL.md §2, not a judgement typed into the page.
const HYPOTHESES: Hypothesis[] = [
  {
    id: 'H1',
    title: 'Robustness to model poisoning',
    prediction: 'Under the scaling and sign-flip attacks, Krum and Multi-Krum reach higher final test accuracy than FedAvg.',
    rows: rows => rows.filter(row => ['scale', 'sign_flip'].includes(String(row.attack)) && String(row.contrast).endsWith('FedAvg')),
    judge: rows => rows.length === 4 && rows.every(row => significant(row) && num(row.mean_diff_pp) > 0),
  },
  {
    id: 'H2',
    title: 'Cost without attack',
    prediction: 'Without attack, Krum is below FedAvg, and Multi-Krum’s cost relative to FedAvg is smaller than Krum’s.',
    rows: rows => rows.filter(row => row.attack === 'none' && String(row.contrast).endsWith('FedAvg')),
    judge: rows => {
      const krum = rows.find(row => String(row.contrast).startsWith('Krum'))
      const multi = rows.find(row => String(row.contrast).startsWith('Multi-Krum'))
      return !!krum && !!multi && significant(krum) && num(krum.mean_diff_pp) < 0
        && Math.abs(num(multi.mean_diff_pp)) < Math.abs(num(krum.mean_diff_pp))
    },
  },
  {
    id: 'H3',
    title: 'Targeted label flip',
    prediction: 'With two of ten clients flipping 1→7, aggregator differences in overall accuracy are small (< 1 pp).',
    rows: rows => rows.filter(row => row.attack === 'label_flip'),
    judge: rows => rows.length === 3 && rows.every(row => Math.abs(num(row.mean_diff_pp)) < 1),
  },
]

const OBJECTIVES: { id: string; text: string; route: Route; label: string }[] = [
  { id: 'O1', text: 'Measure the protection Krum and Multi-Krum give against scaling, sign-flip and label-flip attacks relative to FedAvg.', route: 'comparison', label: 'Aggregation comparison' },
  { id: 'O2', text: 'Measure what each robust rule costs when no client is malicious.', route: 'performance', label: 'Performance dashboard' },
  { id: 'O3', text: 'Explain the outcome from per-round client selections, Krum scores and counterfactual pairs.', route: 'clients', label: 'Client analysis' },
  { id: 'O4', text: 'Make every number traceable to verified source, configuration and dataset hashes, and reproducible bit for bit.', route: 'provenance', label: 'Provenance' },
]

export function ObjectivesPage({ analysis, onNavigate }: { analysis: Analysis | null; onNavigate: (route: Route) => void }) {
  const confirm = analysis?.tables?.confirmatory_tests ?? []
  return (
    <div className="page-stack">
      <PageIntro eyebrow="Research objectives" title="Question, hypotheses and what the data say"
        detail="The question and hypotheses were frozen in protocol v2.0 before any run. Each verdict below is recomputed in the browser from the confirmatory test table served by the API." />

      <Panel title="Research question" subtitle="EXPERIMENTAL_PROTOCOL.md §1">
        <p className="lead-text">In a controlled ten-client MNIST federation in which two clients are malicious, how do FedAvg, Krum and Multi-Krum compare in final test accuracy, macro-F1 and loss under a model-scaling attack, a sign-flipping attack and a targeted label-flipping attack, and what does each aggregator pay in the absence of attack?</p>
      </Panel>

      <Panel title="Pre-registered hypotheses" subtitle="Confirmatory family: 12 paired contrasts, 10 seeds, exact sign-flip test, Holm-corrected">
        {!analysis?.available ? <EmptyState title="Analysis not generated" detail={analysis?.reason ?? 'Run scripts/analyze_protocol_v2.py to produce the confirmatory table.'} /> : (
          <div className="hypothesis-list">{HYPOTHESES.map(h => {
            const rows = h.rows(confirm)
            const complete = rows.length > 0 && rows.every(row => num(row.n) >= 10)
            const verdict: Verdict = rows.length === 0 ? 'pending' : !complete ? 'interim' : h.judge(rows) ? 'supported' : 'not supported'
            const Icon = verdict === 'supported' ? CheckCircle2 : verdict === 'not supported' ? XCircle : CircleDashed
            return (
              <article className={`hypothesis-card ${verdict.replace(' ', '-')}`} key={h.id}>
                <header><span className="hypothesis-id">{h.id}</span><div><b>{h.title}</b><p>{h.prediction}</p></div><span className="hypothesis-verdict"><Icon size={16} />{verdict}</span></header>
                {rows.length > 0 && <div className="table-scroll"><table className="data-table compact">
                  <thead><tr><th>Condition</th><th>Contrast</th><th>n</th><th>Mean Δ (pp)</th><th>95% bootstrap CI</th><th>p (Holm)</th><th>Result</th></tr></thead>
                  <tbody>{rows.map(row => <tr key={`${row.attack}-${row.contrast}`}>
                    <td>{attackLabel(String(row.attack))}</td><td>{String(row.contrast)}</td><td>{formatNumber(row.n)}</td>
                    <td className="num">{formatNumber(row.mean_diff_pp)}</td>
                    <td className="num">[{formatNumber(row.boot_ci95_low_pp)}, {formatNumber(row.boot_ci95_high_pp)}]</td>
                    <td className="num">{formatP(row.p_holm)}</td>
                    <td><Badge value={significant(row) ? 'significant' : 'not significant'} /></td>
                  </tr>)}</tbody>
                </table></div>}
              </article>
            )
          })}</div>
        )}
        <Note>H3’s targeted effect (share of true-1 test images predicted as 7) is a descriptive secondary endpoint; see Attack simulation and Results.</Note>
      </Panel>

      <Panel title="Objectives" subtitle="Where each objective is answered in this dashboard">
        <div className="objective-list">{OBJECTIVES.map(item => (
          <button className="objective-row" key={item.id} onClick={() => onNavigate(item.route)}>
            <span className="hypothesis-id">{item.id}</span><span>{item.text}</span><em>{item.label}<ArrowRight size={14} /></em>
          </button>
        ))}</div>
      </Panel>

      <div className="content-grid comparison-charts">
        <Panel title="In scope" subtitle="What this study establishes">
          <ul className="plain-list">
            <li>FedAvg, Krum and Multi-Krum (m = 6, f = 2) on MNIST with ten fully participating clients</li>
            <li>Two non-adaptive attackers: scaling ×10, sign flip, label flip 1→7</li>
            <li>IID data (confirmatory, 10 seeds) and Dirichlet α = 0.5 (exploratory, 5 seeds)</li>
            <li>Malicious fraction 0.1 / 0.3 and Multi-Krum m ∈ {'{'}2, 4{'}'} (exploratory, 3 seeds)</li>
          </ul>
        </Panel>
        <Panel title="Out of scope" subtitle="Claims the evidence does not support">
          <ul className="plain-list">
            <li>Robustness to adaptive attacks designed against Krum (ALIE, inner-product manipulation, optimisation attacks)</li>
            <li>Other datasets, larger models, partial participation or cross-device scale</li>
            <li>Convergence behaviour beyond the fixed 10-round budget</li>
            <li>Differential privacy or cryptographic secure aggregation</li>
          </ul>
        </Panel>
      </div>
    </div>
  )
}
