import { useEffect, useMemo, useState } from 'react'
import { ArrowDownToLine, Search } from 'lucide-react'
import {
  Badge, EmptyState, ErrorBox, EvidenceTag, InfoField, LoadingInline, PageIntro, Panel, SelectFilter,
} from '../components'
import type { Analysis, ClientData, Detail, Experiment } from '../lib'
import {
  API, aggregatorLabel, attackLabel, errorText, formatBytes, formatDate, formatMetric, getJson, lastMetric,
} from '../lib'

type Filters = { aggregator: string; attack: string; evidence: string; seed: string; status: string; partition: string }
const EMPTY: Filters = { aggregator: '', attack: '', evidence: '', seed: '', status: '', partition: '' }
const FIGURE_CAPTIONS: Record<string, string> = {
  fig1_accuracy: 'Final test accuracy by aggregator and attack (IID, 10 rounds)',
  fig2_macro_f1: 'Final test macro-F1 by aggregator and attack (IID)',
  fig3_training_loss: 'Mean client training loss per round (IID)',
  fig4_attack_impact: 'Attack impact: clean − attacked accuracy, paired by seed',
  fig5_iid_vs_noniid: 'IID vs Dirichlet(0.5) on the same seeds',
  fig6_accuracy_curves: 'Test accuracy per round across conditions',
  fig6b_validation_loss: 'Validation loss per round',
  fig7_client_selection: 'Share of Krum/Multi-Krum selections that were malicious',
  fig8_malicious_influence: 'Targeted flip rate and Krum score separation',
  fig9_sensitivity_fraction: 'Sensitivity to the malicious fraction',
}

export function ResultsPage({ experiments, analysis, focus, onFocus }: {
  experiments: Experiment[]
  analysis: Analysis | null
  focus: string
  onFocus: (name: string) => void
}) {
  const [query, setQuery] = useState('')
  const [filters, setFilters] = useState<Filters>({ ...EMPTY, evidence: 'protocol_v2' })
  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase()
    return experiments.filter(item => {
      if (needle && !item.name.toLowerCase().includes(needle)) return false
      if (filters.aggregator && item.aggregator !== filters.aggregator) return false
      if (filters.attack && item.attack !== filters.attack) return false
      if (filters.evidence && item.evidence_class !== filters.evidence) return false
      if (filters.seed && String(item.seed ?? '') !== filters.seed) return false
      if (filters.status && item.status !== filters.status) return false
      if (filters.partition && item.partition !== filters.partition) return false
      return true
    })
  }, [experiments, filters, query])
  const unique = (values: (string | number | null | undefined)[]) => [...new Set(values.filter((value): value is string | number => value !== null && value !== undefined && value !== '').map(String))].sort((a, b) => a.localeCompare(b, undefined, { numeric: true }))
  const figures = (analysis?.figures ?? []).filter(name => name.endsWith('.png'))

  function download(path: string) {
    window.location.assign(`${API}${path}`)
  }

  return (
    <div className="page-stack">
      <PageIntro eyebrow="Results dashboard" title="Every run, every artifact" detail="Search all indexed runs, inspect a run's configuration, provenance hashes and Krum selections, and download its raw artifacts. Figures below are generated from the same saved runs." />
      <Panel title="Run records" subtitle={`${filtered.length} of ${experiments.length} records`}>
        <div className="filter-toolbar">
          <label className="search-field"><Search size={16} /><input value={query} onChange={event => setQuery(event.target.value)} placeholder="Search run name…" /></label>
          <SelectFilter label="Evidence" value={filters.evidence} values={unique(experiments.map(item => item.evidence_class))} onChange={value => setFilters({ ...filters, evidence: value })} />
          <SelectFilter label="Aggregator" value={filters.aggregator} values={unique(experiments.map(item => item.aggregator))} format={aggregatorLabel} onChange={value => setFilters({ ...filters, aggregator: value })} />
          <SelectFilter label="Attack" value={filters.attack} values={unique(experiments.map(item => item.attack))} format={attackLabel} onChange={value => setFilters({ ...filters, attack: value })} />
          <SelectFilter label="Partition" value={filters.partition} values={unique(experiments.map(item => item.partition))} onChange={value => setFilters({ ...filters, partition: value })} />
          <SelectFilter label="Seed" value={filters.seed} values={unique(experiments.map(item => item.seed))} onChange={value => setFilters({ ...filters, seed: value })} format={value => value} />
          <SelectFilter label="Status" value={filters.status} values={unique(experiments.map(item => item.status))} onChange={value => setFilters({ ...filters, status: value })} />
          <button className="button button-quiet" onClick={() => setFilters(EMPTY)}>Clear</button>
          <button className="button button-quiet" onClick={() => download('/export/csv')}><ArrowDownToLine size={15} /> CSV</button>
          <button className="button button-quiet" onClick={() => download('/export/json')}><ArrowDownToLine size={15} /> JSON</button>
        </div>
        <div className="table-scroll tall-table"><table className="data-table">
          <thead><tr><th>Run</th><th>Evidence</th><th>Aggregator</th><th>Attack</th><th>Partition</th><th>Seed</th><th>Rounds</th><th>Accuracy</th><th>Macro-F1</th><th>Status</th></tr></thead>
          <tbody>{filtered.slice(0, 500).map(item => (
            <tr key={`${item.evidence_class}-${item.name}`} className={focus === item.name ? 'row-selected' : ''}>
              <td><button className="table-link" onClick={() => onFocus(item.name)}>{item.name}</button></td>
              <td><EvidenceTag value={item.evidence_class} /></td>
              <td>{aggregatorLabel(item.aggregator)}{item.aggregator === 'multi_krum' && <small>m={item.multi_krum_m ?? '—'} · f={item.f_assumed ?? '—'}</small>}</td>
              <td>{attackLabel(item.attack)}</td><td>{item.partition ?? '—'}</td><td>{item.seed ?? '—'}</td><td>{item.rounds ?? '—'}</td>
              <td className="num">{formatMetric(item.accuracy)}</td><td className="num">{formatMetric(item.macro_f1)}</td><td><Badge value={item.status} /></td>
            </tr>
          ))}</tbody>
        </table>{filtered.length === 0 && <EmptyState title="No matching runs" detail="Clear one or more filters." />}{filtered.length > 500 && <p className="muted">Showing the first 500 rows; refine the filters to see more.</p>}</div>
      </Panel>
      {focus && <RunDetail name={focus} onDownload={download} />}
      <Panel title="Figures" subtitle="reports/figures/protocol_v2 · PNG and PDF, generated by scripts/analyze_protocol_v2.py">
        {figures.length ? <div className="figure-grid">{figures.map(file => {
          const stem = file.replace(/\.png$/, '')
          return (
            <figure key={file}>
              <a href={`${API}/figures/${file}`} target="_blank" rel="noreferrer"><img src={`${API}/figures/${file}`} alt={FIGURE_CAPTIONS[stem] ?? stem} loading="lazy" /></a>
              <figcaption><b>{stem}</b> {FIGURE_CAPTIONS[stem] ?? ''} · <a href={`${API}/figures/${stem}.pdf`} target="_blank" rel="noreferrer">PDF</a></figcaption>
            </figure>
          )
        })}</div> : <EmptyState title="No figures generated yet" detail="Run scripts/analyze_protocol_v2.py after protocol-v2 runs complete." />}
      </Panel>
    </div>
  )
}

function RunDetail({ name, onDownload }: { name: string; onDownload: (path: string) => void }) {
  const [detail, setDetail] = useState<Detail | null>(null)
  const [clients, setClients] = useState<ClientData | null>(null)
  const [files, setFiles] = useState<{ filename: string; size_bytes: number }[]>([])
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    setDetail(null)
    setClients(null)
    setFiles([])
    setError('')
    const path = encodeURIComponent(name)
    void Promise.all([
      getJson<Detail>(`/experiments/${path}`),
      getJson<ClientData>(`/experiments/${path}/clients`).catch(() => null),
      getJson<{ filename: string; size_bytes: number }[]>(`/experiments/${path}/files`).catch(() => []),
    ]).then(([nextDetail, nextClients, nextFiles]) => {
      if (!active) return
      setDetail(nextDetail)
      setClients(nextClients)
      setFiles(nextFiles)
    }).catch(caught => active && setError(errorText(caught, 'Run detail unavailable')))
    return () => { active = false }
  }, [name])

  const summary = detail?.summary ?? {}
  const split = (summary.dataset_split ?? {}) as Record<string, unknown>
  const holdout = (split.validation_holdout ?? {}) as Record<string, unknown>
  return (
    <Panel title={`Run detail · ${name}`} subtitle="Read from the run directory; nothing is recomputed">
      {error && <ErrorBox message={error} />}
      {!detail && !error && <LoadingInline label="Loading run detail…" />}
      {detail && (
        <div className="detail-layout">
          <div className="detail-summary">
            <div className="detail-topline"><EvidenceTag value={detail.evidence_class} /><Badge value={String(summary.status ?? 'completed')} /><span className="muted mono">{detail.output_reference}</span></div>
            {typeof summary.error === 'string' && <ErrorBox message={summary.error} />}
            <div className="detail-kpis">
              <div><small>Final test accuracy</small><b>{formatMetric(lastMetric(detail.metrics, 'accuracy'))}</b></div>
              <div><small>Final macro-F1</small><b>{formatMetric(lastMetric(detail.metrics, 'macro_f1'))}</b></div>
              <div><small>Runtime</small><b>{typeof summary.runtime_seconds === 'number' ? `${summary.runtime_seconds.toFixed(1)} s` : '—'}</b></div>
            </div>
            <div className="provenance-grid">
              <InfoField label="Started" value={formatDate(String(summary.started_at_utc ?? ''))} />
              <InfoField label="Device" value={String(summary.cuda_device ?? summary.device ?? '—')} />
              <InfoField label="Config SHA-256" value={String(summary.config_sha256 ?? '—')} mono />
              <InfoField label="Source SHA-256" value={String(summary.source_sha256 ?? '—')} mono />
              <InfoField label="Source revision SHA-256" value={String(summary.source_revision_sha256 ?? '—')} mono />
              <InfoField label="Dataset manifest SHA-256" value={String(summary.dataset_manifest_sha256 ?? '—')} mono />
              <InfoField label="Split SHA-256" value={String(summary.dataset_split_sha256 ?? '—')} mono />
              <InfoField label="Validation indices SHA-256" value={String(holdout.validation_indices_sha256 ?? '—')} mono />
              <InfoField label="Execution ID" value={String(summary.execution_id ?? '—')} mono />
              <InfoField label="Malicious clients" value={Array.isArray(summary.malicious_clients) ? (summary.malicious_clients as number[]).map(id => `C${id}`).join(', ') || 'none' : '—'} />
            </div>
            <div className="subheading top-gap">Artifacts</div>
            {files.length ? <div className="file-list">{files.map(file => (
              <button key={file.filename} className="button button-quiet" onClick={() => onDownload(`/experiments/${encodeURIComponent(name)}/files/${file.filename}`)}><ArrowDownToLine size={14} /> {file.filename} <small>{formatBytes(file.size_bytes)}</small></button>
            ))}</div> : <p className="muted">No downloadable artifacts (failed attempt or historical layout).</p>}
          </div>
          <div className="detail-config"><div className="subheading">Resolved configuration</div><pre className="code-block">{JSON.stringify(detail.config ?? summary.config ?? {}, null, 2)}</pre></div>
          {clients && clients.selections.length > 0 && (
            <div className="detail-diagnostics">
              <div className="subheading">Krum selections by round {clients.scores_available ? '(with recorded scores)' : ''}</div>
              <div className="table-scroll"><table className="data-table">
                <thead><tr><th>Round</th><th>Kept clients</th><th>Malicious kept</th>{clients.scores_available && <th>Lowest malicious score / lowest honest score</th>}</tr></thead>
                <tbody>{clients.selections.map(selection => {
                  const malicious = new Set(clients.clients.filter(client => client.malicious).map(client => client.client_id))
                  const scores = selection.krum_scores ?? {}
                  const mal = Object.entries(scores).filter(([id]) => malicious.has(Number(id))).map(([, value]) => value)
                  const honest = Object.entries(scores).filter(([id]) => !malicious.has(Number(id))).map(([, value]) => value)
                  return (
                    <tr key={selection.round}>
                      <td>{selection.round}</td><td>{selection.selected.map(id => `C${id}`).join(', ')}</td>
                      <td>{selection.malicious_selected.length ? selection.malicious_selected.map(id => `C${id}`).join(', ') : 'none'}</td>
                      {clients.scores_available && <td className="num">{mal.length && honest.length ? `${Math.min(...mal).toExponential(3)} / ${Math.min(...honest).toExponential(3)}` : '—'}</td>}
                    </tr>
                  )
                })}</tbody>
              </table></div>
            </div>
          )}
        </div>
      )}
    </Panel>
  )
}
