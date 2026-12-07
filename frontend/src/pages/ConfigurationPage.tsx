import { useMemo, useState } from 'react'
import { Play, Search, ShieldAlert } from 'lucide-react'
import { Badge, EmptyState, ErrorBox, Note, PageIntro, Panel, SelectFilter } from '../components'
import type { AlgorithmInfo, ConfigItem, RunState } from '../lib'
import { aggregatorLabel, attackLabel, errorText, isRecord, postJson } from '../lib'

type CustomForm = {
  aggregator: string
  attack: string
  partition: string
  dirichlet_alpha: number
  seed: number
  rounds: number
  local_epochs: number
  batch_size: number
  learning_rate: number
  num_clients: number
  malicious_fraction: number
  f_assumed: number
  m: string
  scale_factor: number
  flip_source: number
  flip_target: number
  device: string
}

const DEFAULT_FORM: CustomForm = {
  aggregator: 'krum', attack: 'scale', partition: 'iid', dirichlet_alpha: 0.5, seed: 43, rounds: 3,
  local_epochs: 1, batch_size: 64, learning_rate: 0.01, num_clients: 10, malicious_fraction: 0.2, f_assumed: 2, m: '', scale_factor: 10, flip_source: 1,
  flip_target: 7, device: 'auto',
}

const FROZEN: [string, string][] = [
  ['Dataset', 'MNIST · 55,000 pool / 5,000 validation / 10,000 test'],
  ['Clients', '10, full participation'],
  ['Partition', 'IID (E1–E4, E6, E7) · Dirichlet α = 0.5 (E5)'],
  ['Model', 'MNISTCNN · SGD lr 0.01, momentum 0, batch 64, 1 local epoch'],
  ['Rounds', '10'],
  ['Malicious clients', '2 of 10 (fraction 0.2); 0 in clean arms'],
  ['Server bound', 'f_assumed = 2 in every arm · Multi-Krum m = 6'],
  ['Attacks', 'scaling ×10 · sign-flip · label-flip 1→7'],
  ['Seeds', '43–52 (main IID) · 43–47 (non-IID) · 43–45 (pairs, sensitivity)'],
  ['Randomness', 'per-client RNG stream sha256(seed:local_training:round:client)'],
]

export function ConfigurationPage({ configs, algorithms, onLaunched }: {
  configs: ConfigItem[]
  algorithms: AlgorithmInfo | null
  onLaunched: (run: RunState) => void
}) {
  const [folder, setFolder] = useState('protocol_v2')
  const [query, setQuery] = useState('')
  const [selected, setSelected] = useState('')
  const [form, setForm] = useState<CustomForm>(DEFAULT_FORM)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  const folders = useMemo(() => [...new Set(configs.map(item => item.name.split('/')[0]).filter(name => !name.endsWith('.yaml')))].sort(), [configs])
  const visible = configs.filter(item => (!folder || item.name.startsWith(`${folder}/`)) && (!query || item.name.toLowerCase().includes(query.toLowerCase())))
  const selectedItem = configs.find(item => item.name === selected)
  const n = form.num_clients
  const maxM = n - form.f_assumed - 2
  const attackers = form.attack === 'none' ? 0 : Math.floor(form.malicious_fraction * n)
  const krumFeasible = n > 2 * form.f_assumed + 2
  const localIssues = [
    !Number.isInteger(form.num_clients) || form.num_clients < 4 || form.num_clients > 30 ? 'Clients must be an integer from 4 to 30.' : '',
    !Number.isInteger(form.seed) || form.seed < 0 ? 'Seed must be a non-negative integer.' : '',
    !Number.isInteger(form.rounds) || form.rounds < 1 || form.rounds > 30 ? 'Rounds must be an integer from 1 to 30.' : '',
    !Number.isInteger(form.local_epochs) || form.local_epochs < 1 || form.local_epochs > 5 ? 'Local epochs must be an integer from 1 to 5.' : '',
    !Number.isInteger(form.batch_size) || form.batch_size < 8 || form.batch_size > 1024 ? 'Batch size must be an integer from 8 to 1024.' : '',
    !Number.isFinite(form.learning_rate) || form.learning_rate <= 0 || form.learning_rate > 1 ? 'Learning rate must be greater than 0 and at most 1.' : '',
    !Number.isInteger(form.f_assumed) || form.f_assumed < 0 || form.f_assumed > 14 ? 'f assumed must be an integer from 0 to 14.' : '',
    !Number.isFinite(form.malicious_fraction) || form.malicious_fraction < 0 || form.malicious_fraction >= 0.5 ? 'Malicious fraction must be from 0 to less than 0.5.' : '',
    form.aggregator !== 'fedavg' && !krumFeasible ? `Krum needs n > 2f + 2 (here ${n} ≤ ${2 * form.f_assumed + 2}).` : '',
    form.aggregator === 'multi_krum' && form.m !== '' && (Number(form.m) < 1 || Number(form.m) > maxM) ? `Multi-Krum m must be between 1 and n − f − 2 = ${maxM}.` : '',
    form.attack !== 'none' && attackers < 1 ? 'The malicious fraction selects no client.' : '',
    form.attack === 'label_flip' && form.flip_source === form.flip_target ? 'Source and target classes must differ.' : '',
  ].filter(Boolean)

  async function launch(body: () => Promise<RunState>, description: string) {
    if (!window.confirm(`${description}\n\nThis starts a real training run on this machine and writes a new result directory.`)) return
    setSubmitting(true)
    setError('')
    try {
      onLaunched(await body())
    } catch (caught) {
      setError(errorText(caught, 'Run could not be submitted'))
    } finally {
      setSubmitting(false)
    }
  }

  function update<K extends keyof CustomForm>(key: K, value: CustomForm[K]) {
    setForm(current => ({ ...current, [key]: value }))
  }

  const payload = {
    ...form,
    m: form.aggregator === 'multi_krum' && form.m !== '' ? Number(form.m) : null,
  }

  return (
    <div className="page-stack">
      <PageIntro eyebrow="Experiment configuration" title="Configurations and custom runs" detail="Browse every YAML configuration with its feasibility and overwrite checks, launch an existing configuration, or compose a new validated run. The protocol-v2 matrix itself is frozen and is executed by scripts/run_protocol_v2.py." />
      {error && <ErrorBox message={error} />}
      <div className="content-grid runner-grid">
        <Panel title="Custom run builder" subtitle="Validated by the backend (schema, Krum feasibility, overwrite protection) before anything starts">
          <div className="form-grid">
            <SelectFilter label="Aggregator" value={form.aggregator} allLabel={null} values={algorithms?.interactive_run_aggregators ?? ['fedavg', 'krum', 'multi_krum']} format={aggregatorLabel} onChange={value => update('aggregator', value)} />
            <SelectFilter label="Attack" value={form.attack} allLabel={null} values={algorithms?.interactive_run_attacks ?? ['none', 'scale', 'sign_flip', 'label_flip']} format={attackLabel} onChange={value => update('attack', value)} />
            <SelectFilter label="Partition" value={form.partition} allLabel={null} values={['iid', 'dirichlet']} format={value => (value === 'iid' ? 'IID' : 'Dirichlet')} onChange={value => update('partition', value)} />
            <NumberField label="Dirichlet α" value={form.dirichlet_alpha} step={0.1} min={0.01} disabled={form.partition !== 'dirichlet'} onChange={value => update('dirichlet_alpha', value)} />
            <NumberField label="Seed" value={form.seed} min={0} onChange={value => update('seed', value)} />
            <NumberField label="Rounds (≤ 30)" value={form.rounds} min={1} max={30} onChange={value => update('rounds', value)} />
            <NumberField label="Local epochs" value={form.local_epochs} min={1} max={5} onChange={value => update('local_epochs', value)} />
            <NumberField label="Batch size" value={form.batch_size} min={8} max={1024} onChange={value => update('batch_size', value)} />
            <NumberField label="Learning rate" value={form.learning_rate} step={0.001} min={0.0001} max={1} onChange={value => update('learning_rate', value)} />
            <NumberField label="Clients" value={form.num_clients} min={4} max={30} onChange={value => update('num_clients', value)} />
            <NumberField label="Malicious fraction" value={form.malicious_fraction} step={0.05} min={0} max={0.45} disabled={form.attack === 'none'} onChange={value => update('malicious_fraction', value)} />
            <NumberField label="f assumed" value={form.f_assumed} min={0} onChange={value => update('f_assumed', value)} />
            <label className="filter-select"><span>Multi-Krum m (blank = {maxM})</span><input className="text-input" value={form.m} disabled={form.aggregator !== 'multi_krum'} onChange={event => update('m', event.target.value.replace(/[^0-9]/g, ''))} /></label>
            <NumberField label="Scale factor" value={form.scale_factor} min={0.1} disabled={form.attack !== 'scale'} onChange={value => update('scale_factor', value)} />
            <NumberField label="Flip source class" value={form.flip_source} min={0} max={9} disabled={form.attack !== 'label_flip'} onChange={value => update('flip_source', value)} />
            <NumberField label="Flip target class" value={form.flip_target} min={0} max={9} disabled={form.attack !== 'label_flip'} onChange={value => update('flip_target', value)} />
            <SelectFilter label="Device" value={form.device} allLabel={null} values={['auto', 'cuda', 'cpu']} format={value => value.toUpperCase()} onChange={value => update('device', value)} />
          </div>
          <div className="derived-line">
            <span>Attackers: <b>{attackers}</b> of {n}</span>
            <span>Krum neighbours n − f − 2: <b>{n - form.f_assumed - 2}</b></span>
            <span>Feasible: <b>{form.aggregator === 'fedavg' || krumFeasible ? 'yes' : 'no'}</b></span>
          </div>
          {localIssues.map(issue => <div className="alert warning-alert" key={issue}><ShieldAlert size={16} /><span>{issue}</span></div>)}
          <Note>Interactive runs use the protocol-v2 data split, model and per-client RNG scheme, are stored under <code>results_api/</code> as evidence class "interactive", and are never pooled with protocol results. A run refuses to start if the source manifest does not verify (see Provenance).</Note>
          <div className="actions-row top-gap">
            <button className="button button-primary" disabled={submitting || localIssues.length > 0} onClick={() => void launch(() => postJson<RunState>('/runs/custom', payload), `Start ${aggregatorLabel(form.aggregator)} · ${attackLabel(form.attack)} · seed ${form.seed} · ${form.rounds} rounds?`)}><Play size={15} /> Validate & start run</button>
          </div>
        </Panel>
        <Panel title="Protocol v2.0 frozen settings" subtitle="EXPERIMENTAL_PROTOCOL.md — fixed before any v2 run">
          <table className="data-table"><tbody>{FROZEN.map(([key, value]) => <tr key={key}><td>{key}</td><td className="wrap">{value}</td></tr>)}</tbody></table>
        </Panel>
      </div>

      <Panel title="Configuration inventory" subtitle={`${visible.length} of ${configs.length} YAML files under configs/`}>
        <div className="filter-toolbar">
          <label className="search-field"><Search size={16} /><input value={query} onChange={event => setQuery(event.target.value)} placeholder="Filter by file name…" /></label>
          <SelectFilter label="Folder" value={folder} values={folders} onChange={setFolder} allLabel="All folders" format={value => value} />
        </div>
        <div className="table-scroll tall-table"><table className="data-table">
          <thead><tr><th>Configuration</th><th>Aggregator</th><th>Attack</th><th>Partition</th><th>Seed</th><th>Status</th></tr></thead>
          <tbody>{visible.slice(0, 400).map(item => {
            const federation = isRecord(item.config.federation) ? item.config.federation : {}
            const attack = isRecord(item.config.attack) ? item.config.attack : {}
            const data = isRecord(item.config.data) ? item.config.data : {}
            const run = isRecord(item.config.run) ? item.config.run : {}
            return (
              <tr key={item.name} className={selected === item.name ? 'row-selected' : ''}>
                <td><button className="table-link" onClick={() => setSelected(item.name)}>{item.name}</button></td>
                <td>{aggregatorLabel(String(federation.aggregator ?? ''))}{federation.aggregator === 'multi_krum' && <small>m={String(federation.m ?? 'default')} · f={String(federation.f_assumed ?? '—')}</small>}</td>
                <td>{attackLabel(String(attack.type ?? ''))}</td><td>{String(data.partition ?? '—')}</td><td>{String(run.seed ?? '—')}</td>
                <td><Badge value={item.runnable ? 'ready' : 'blocked'} />{item.validation_error && <small className="wrap-small">{item.validation_error}</small>}</td>
              </tr>
            )
          })}</tbody>
        </table>{visible.length === 0 && <EmptyState title="No configurations match" detail="Clear the filter or choose another folder." />}</div>
      </Panel>

      {selectedItem && (
        <Panel title={selectedItem.name} subtitle={selectedItem.output_reference ? `Output: ${selectedItem.output_reference}` : 'No output destination'} actions={<button className="button button-primary" disabled={!selectedItem.runnable || submitting} onClick={() => void launch(() => postJson<RunState>('/runs', { config: selectedItem.name }), `Run ${selectedItem.name}?`)}><Play size={15} /> Run this configuration</button>}>
          {selectedItem.validation_error && <div className="alert warning-alert"><ShieldAlert size={16} /><span>{selectedItem.validation_error}</span></div>}
          <pre className="code-block config-preview">{JSON.stringify(selectedItem.config, null, 2)}</pre>
        </Panel>
      )}
    </div>
  )
}

function NumberField({ label, value, onChange, min, max, step = 1, disabled = false }: {
  label: string; value: number; onChange: (value: number) => void; min?: number; max?: number; step?: number; disabled?: boolean
}) {
  return (
    <label className="filter-select"><span>{label}</span>
      <input className="text-input" type="number" value={Number.isFinite(value) ? value : ''} min={min} max={max} step={step} disabled={disabled} onChange={event => onChange(event.target.valueAsNumber)} />
    </label>
  )
}
