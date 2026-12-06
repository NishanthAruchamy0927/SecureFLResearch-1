import { Note, PageIntro, Panel } from '../components'

const MODULES: { path: string; role: string }[] = [
  { path: 'src/securefl/data/datasets.py', role: 'MNIST loading, byte-level dataset identity, in-memory materialisation' },
  { path: 'src/securefl/data/splits.py', role: 'Seed-independent 5,000-image validation hold-out (fingerprinted)' },
  { path: 'src/securefl/data/partition.py', role: 'IID shards and Dirichlet(α) label-skew partitions; partition identity' },
  { path: 'src/securefl/clients/models.py', role: 'MNISTCNN (2 conv + 2 FC layers)' },
  { path: 'src/securefl/clients/train.py', role: 'Local SGD with per-client RNG streams; exact tensor fast path' },
  { path: 'src/securefl/attacks/attacks.py', role: 'Scaling, sign-flip, label-flip (+ ALIE/IPM, not in protocol v2)' },
  { path: 'src/securefl/aggregators/aggregation.py', role: 'FedAvg, Krum, Multi-Krum; Krum scores; feasibility checks' },
  { path: 'src/securefl/server/simulation.py', role: 'Round loop, evaluation, diagnostics, provenance-bound outputs' },
  { path: 'src/securefl/counterfactual*.py', role: 'C1/C2 honest-replay shadow aggregates; validated pair execution' },
  { path: 'src/securefl/provenance.py', role: 'Source-content manifest (gate: runs refuse to start if it fails)' },
  { path: 'src/securefl/api.py', role: 'FastAPI service backing this dashboard' },
  { path: 'scripts/run_protocol_v2.py', role: 'Frozen protocol-v2 matrix: config generation and resumable execution' },
  { path: 'scripts/analyze_protocol_v2.py', role: 'Paired permutation tests, Holm, CIs, figures — from saved runs only' },
]

function Box({ x, y, w, h, title, lines, tone = 'base' }: { x: number; y: number; w: number; h: number; title: string; lines: string[]; tone?: 'base' | 'bad' | 'good' | 'gate' }) {
  return (
    <g className={`arch-box ${tone}`}>
      <rect x={x} y={y} width={w} height={h} rx={8} />
      <text x={x + 12} y={y + 21} className="arch-title">{title}</text>
      {lines.map((line, index) => <text key={line} x={x + 12} y={y + 40 + index * 15} className="arch-line">{line}</text>)}
    </g>
  )
}

function Arrow({ d }: { d: string }) {
  return <path d={d} className="arch-arrow" markerEnd="url(#arrow)" />
}

export function ArchitecturePage() {
  return (
    <div className="page-stack">
      <PageIntro eyebrow="System design" title="Architecture and threat model" detail="One synchronous federated round, end to end, as implemented in the code. Gates in amber refuse to run rather than produce unverifiable results." />
      <Panel title="Round pipeline" subtitle="Data flows left to right; the global model loops back each round (10 rounds in protocol v2)">
        <div className="arch-scroll">
          <svg viewBox="0 0 1100 430" className="arch-svg" role="img" aria-label="Federated learning pipeline diagram">
            <defs>
              <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" className="arch-arrowhead" /></marker>
            </defs>
            <Box x={10} y={20} w={200} h={88} title="Provenance gates" lines={['source manifest verifies', 'MNIST bytes = identity file', 'Krum feasibility n > 2f+2']} tone="gate" />
            <Box x={10} y={140} w={200} h={118} title="MNIST data" lines={['train file 60,000', '→ validation 5,000 (seed 0)', '→ client pool 55,000', 'test file 10,000 (never split)', 'normalise, cache in memory']} />
            <Box x={10} y={290} w={200} h={88} title="Partition (run seed)" lines={['IID: 10 equal shards', 'Dirichlet α = 0.5 label skew', 'coverage checked exactly once']} />
            <Box x={270} y={60} w={210} h={98} title="8 honest clients" lines={['local SGD, 1 epoch, lr 0.01', 'batch 64, per-client RNG', 'stream sha256(seed:round:i)']} tone="good" />
            <Box x={270} y={190} w={210} h={130} title="2 malicious clients" lines={['fixed per seed for all arms', 'scale: w_t + 10·Δ', 'sign-flip: w_t − Δ', 'label-flip: train with 1→7', 'non-adaptive, no collusion']} tone="bad" />
            <Box x={540} y={110} w={220} h={160} title="Server aggregation" lines={['FedAvg: sample-weighted mean', 'Krum: argmin score,', '  score = Σ 6 nearest ‖wᵢ−wⱼ‖²', 'Multi-Krum: mean of m = 6', '  lowest-score updates', 'f_assumed = 2 in every arm']} />
            <Box x={820} y={40} w={260} h={110} title="Evaluation (every round)" lines={['test: accuracy, macro-F1, loss,', '  confusion matrix, 1→7 flip rate', 'validation: monitoring only', '(no tuning, no early stopping)']} />
            <Box x={820} y={180} w={260} h={130} title="Saved artifacts" lines={['config.json · summary.json', 'metrics.csv (one row / round)', 'round_diagnostics.jsonl: scores,', '  selections, update norms, hashes', 'run_status.json · execution_id']} />
            <Box x={820} y={340} w={260} h={70} title="C1/C2 counterfactual (E6)" lines={['C2 adds an honest-replay shadow', 'aggregate (hashed, never applied)']} />
            <Arrow d="M 110 108 L 110 140" />
            <Arrow d="M 110 258 L 110 290" />
            <Arrow d="M 210 320 C 240 320 240 120 270 110" />
            <Arrow d="M 210 330 C 245 330 245 255 270 255" />
            <Arrow d="M 480 110 C 510 110 510 160 540 165" />
            <Arrow d="M 480 255 C 510 255 510 220 540 215" />
            <Arrow d="M 760 170 C 790 170 790 95 820 95" />
            <Arrow d="M 760 210 C 790 210 790 245 820 245" />
            <Arrow d="M 760 250 C 790 250 790 375 820 375" />
            <path d="M 650 270 C 650 405 375 410 375 320" className="arch-arrow dashed" markerEnd="url(#arrow)" />
            <text x={470} y={402} className="arch-line">global model w_(t+1) broadcast to all clients</text>
          </svg>
        </div>
      </Panel>
      <div className="content-grid comparison-charts">
        <Panel title="Threat model" subtitle="Stated before any protocol-v2 run (EXPERIMENTAL_PROTOCOL.md §3)">
          <ul className="plain-list">
            <li>Synchronous cross-silo simulation; honest server sees submitted model states; full participation (10/10).</li>
            <li>Malicious fraction 0.2 → 2 attackers, chosen by <code>choose_malicious_clients(10, 0.2, seed)</code>; identical across aggregators and attacks for a seed.</li>
            <li>Attackers are non-adaptive and do not observe other clients' updates.</li>
            <li>The server assumes <code>f = 2</code> in every arm, including clean runs — it cannot know whether an attack is present. (Historical runs inferred f from the true attacker count; that confound is removed.)</li>
            <li>Excluded: 40% attackers (Krum infeasible for f = 4, n = 10), adaptive attacks, client sub-sampling, secure aggregation, differential privacy.</li>
          </ul>
        </Panel>
        <Panel title="Data split" subtitle="Leakage controls are enforced and fingerprinted in every summary.json">
          <table className="data-table">
            <thead><tr><th>Subset</th><th>Source</th><th>Size</th><th>Used for</th></tr></thead>
            <tbody>
              <tr><td>Client pool</td><td>official training file</td><td className="num">55,000</td><td>local training only</td></tr>
              <tr><td>Validation</td><td>official training file</td><td className="num">5,000</td><td>monitoring only</td></tr>
              <tr><td>Test</td><td>official test file</td><td className="num">10,000</td><td>all reported endpoints</td></tr>
            </tbody>
          </table>
          <Note>The validation indices are <code>default_rng(0).permutation(60000)[:5000]</code>, independent of the run seed, and their SHA-256 is stored in each run summary. The partition is verified to cover the pool exactly once.</Note>
        </Panel>
      </div>
      <Panel title="Module map" subtitle="Where each part of the pipeline lives">
        <table className="data-table"><thead><tr><th>Module</th><th>Responsibility</th></tr></thead>
          <tbody>{MODULES.map(item => <tr key={item.path}><td className="mono">{item.path}</td><td className="wrap">{item.role}</td></tr>)}</tbody>
        </table>
      </Panel>
    </div>
  )
}
