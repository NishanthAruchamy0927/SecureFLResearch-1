import { useEffect, useState } from 'react'
import { AlertCircle, Check, FileCheck2, RefreshCw } from 'lucide-react'
import { Badge, EmptyState, ErrorBox, InfoField, LoadingInline, Note, PageIntro, Panel } from '../components'
import type { Analysis, Campaign, Provenance, SystemInfo } from '../lib'
import { aggregatorLabel, attackLabel, errorText, formatDate, formatNumber, getJson, shortHash, titleCase } from '../lib'

export function ProvenancePage({ system, analysis, campaign }: { system: SystemInfo | null; analysis: Analysis | null; campaign: Campaign | null }) {
  const [provenance, setProvenance] = useState<Provenance | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  async function load() {
    setLoading(true)
    setError('')
    try {
      setProvenance(await getJson<Provenance>('/provenance'))
    } catch (caught) {
      setError(errorText(caught, 'Provenance check failed'))
    } finally {
      setLoading(false)
    }
  }
  useEffect(() => { void load() }, [])

  const overview = analysis?.overview
  const repro = analysis?.tables?.reproducibility_check ?? []
  const pairs = analysis?.tables?.pairs_summary ?? []
  const identical = analysis?.tables?.krum_identical_selection_check ?? []
  const identicalModels = identical.filter(row => row.same_final_model_hash === true)
  const source = provenance?.source_manifest

  return (
    <div className="page-stack">
      <PageIntro eyebrow="Provenance" title="Can every number be traced to code and data?" detail="Live verification of the source-content manifest and the MNIST byte identity, the frozen protocol configuration set, and integrity checks computed from the saved runs." action={<button className="button" onClick={() => void load()} disabled={loading}><RefreshCw size={15} /> Re-verify</button>} />
      {error && <ErrorBox message={error} />}
      <div className="content-grid comparison-charts">
        <Panel title="Source-content manifest" subtitle="reports/SOURCE_REVISION_MANIFEST.json · verified now by hashing every tracked file">
          {!provenance ? <LoadingInline label="Hashing source files…" /> : source && <>
            <div className="status-line"><Badge value={source.valid ? 'verified' : 'invalid'} /><span className="muted">{source.valid ? 'Runs may start' : 'Runs are refused until the manifest is regenerated'}</span></div>
            <div className="provenance-grid">
              <InfoField label="Schema" value={`v${source.schema_version ?? '—'} · ${source.file_count ?? '—'} files`} />
              <InfoField label="Created" value={formatDate(source.created_at_utc)} />
              <InfoField label="Revision SHA-256" value={source.source_revision_sha256 ?? '—'} mono />
              <InfoField label="Git HEAD (working tree)" value={provenance.git_head ?? 'not a git checkout'} mono />
            </div>
            {!source.valid && (
              <div className="top-gap">
                <Note warning>{source.note}</Note>
                <ChangeList label="Changed" items={source.changed_files} />
                <ChangeList label="Missing" items={source.missing_files} />
                <ChangeList label="Unexpected" items={source.unexpected_files} />
              </div>
            )}
            <p className="muted top-gap">{source.line_ending_normalization}</p>
          </>}
        </Panel>
        <Panel title="Dataset identity" subtitle="data/mnist_dataset_identity.json · byte hashes of all 8 MNIST artifacts">
          {!provenance ? <LoadingInline label="Hashing dataset files…" /> : <>
            <div className="status-line"><Badge value={provenance.dataset_identity.valid ? 'verified' : 'invalid'} /><span className="muted">Every run re-checks these bytes before training</span></div>
            <InfoField label="Identity manifest SHA-256" value={provenance.dataset_identity.manifest_sha256 ?? '—'} mono />
            {(provenance.dataset_identity.errors ?? []).length > 0 && <ChangeList label="Errors" items={provenance.dataset_identity.errors ?? []} />}
          </>}
          <div className="subheading top-gap">Protocol v2 configuration set</div>
          {provenance?.protocol_v2.available ? <div className="provenance-grid">
            <InfoField label="Version" value={provenance.protocol_v2.protocol_version ?? '—'} />
            <InfoField label="Configs (SHA-256 listed)" value={String(provenance.protocol_v2.config_count ?? '—')} />
            <InfoField label="Generated" value={formatDate(provenance.protocol_v2.generated_at_utc)} />
            <InfoField label="Groups" value={Object.entries(provenance.protocol_v2.configs_by_group ?? {}).map(([group, count]) => `${group} ${count}`).join(' · ')} />
          </div> : <p className="muted">configs/protocol_v2/manifest.json not found.</p>}
        </Panel>
      </div>

      <Panel title="Protocol-v2 execution log" subtitle="reports/protocol_v2/run_log.csv · every attempt, including interrupted ones (quarantined, never deleted)">
        {campaign?.available ? <>
          <div className="inventory-summary">
            <div><span>Matrix items</span><b>{campaign.items}</b></div>
            <div><span>Attempts logged</span><b>{campaign.attempts}</b></div>
            {Object.entries(campaign.status_counts ?? {}).map(([status, count]) => <div key={status}><span>{titleCase(status)}</span><b>{count}</b></div>)}
          </div>
          <div className="table-scroll"><table className="data-table">
            <thead><tr><th>Group</th><th>Items</th><th>Completed</th><th>Pending</th><th>Other</th></tr></thead>
            <tbody>{Object.entries(campaign.groups ?? {}).map(([group, counts]) => (
              <tr key={group}><td>{group}</td><td>{counts.total}</td><td>{counts.completed ?? 0}</td><td>{counts.pending ?? 0}</td><td>{Object.entries(counts).filter(([key]) => !['total', 'completed', 'pending'].includes(key)).map(([key, value]) => `${key} ${value}`).join(', ') || '—'}</td></tr>
            ))}</tbody>
          </table></div>
        </> : <EmptyState title="No campaign manifest" detail="configs/protocol_v2/manifest.json is required." />}
      </Panel>

      <div className="content-grid comparison-charts">
        <Panel title="Run-level consistency" subtitle="Across all completed protocol-v2 runs (from the analysis)">
          {overview ? <div className="integrity-list">
            <Check1 ok={overview.distinct_source_revisions.length === 1} label="Single source revision" detail={overview.distinct_source_revisions.map(value => shortHash(value, 16)).join(', ') || '—'} />
            <Check1 ok={overview.distinct_dataset_manifests.length === 1} label="Single dataset identity" detail={overview.distinct_dataset_manifests.map(value => shortHash(value, 16)).join(', ') || '—'} />
            <Check1 ok={overview.distinct_validation_splits.length === 1} label="Single validation split" detail={overview.distinct_validation_splits.map(value => shortHash(value, 16)).join(', ') || '—'} />
            <Check1 ok={overview.devices.length === 1} label="Single device" detail={overview.devices.join(', ')} />
          </div> : <EmptyState title="Analysis not generated" detail="Run scripts/analyze_protocol_v2.py." />}
        </Panel>
        <Panel title="Determinism re-execution" subtitle="Two configurations re-run from scratch; tolerance zero (EXPERIMENTAL_PROTOCOL.md §12)">
          {repro.length ? <div className="table-scroll"><table className="data-table">
            <thead><tr><th>Run</th><th>All round hashes identical</th><th>Metrics identical (excl. timing)</th><th>|Δ accuracy|</th></tr></thead>
            <tbody>{repro.map(row => <tr key={String(row.run)}><td className="mono">{String(row.run)}</td><td><Badge value={row.original_available === false ? 'original pending' : row.all_round_hashes_identical ? 'identical' : 'different'} /></td><td>{row.metrics_identical_excluding_timing === undefined || row.metrics_identical_excluding_timing === null ? '—' : row.metrics_identical_excluding_timing ? 'yes' : 'no'}</td><td className="num">{formatNumber(row.abs_accuracy_difference, 6)}</td></tr>)}</tbody>
          </table></div> : <EmptyState title="Repro runs not completed" detail="They run after the first five main seeds." />}
        </Panel>
      </div>

      <Panel title="C1/C2 counterfactual pairs (E6)" subtitle="Accepted only if run_validated_pair reports completed: matched configs, identical trajectories, joined shadow hashes, bound execution IDs">
        {pairs.length ? <div className="table-scroll"><table className="data-table">
          <thead><tr><th>Pair</th><th>Status</th><th>Aggregator</th><th>Attack</th><th>Seed</th><th>C1 = C2 trajectory</th><th>Rounds where the attack changed the aggregate</th><th>Rounds where selection differs from honest replay</th></tr></thead>
          <tbody>{pairs.map(row => <tr key={String(row.pair_id)}>
            <td className="mono">{String(row.pair_id)}</td><td><Badge value={String(row.pair_status)} /></td><td>{aggregatorLabel(String(row.aggregator ?? ''))}</td><td>{attackLabel(String(row.attack ?? ''))}</td><td>{formatNumber(row.seed)}</td>
            <td>{row.c1_c2_trajectories_identical === null || row.c1_c2_trajectories_identical === undefined ? '—' : row.c1_c2_trajectories_identical ? 'bitwise identical' : 'NO'}</td>
            <td className="num">{row.rounds_attack_changed_aggregate === null || row.rounds_attack_changed_aggregate === undefined ? '—' : `${row.rounds_attack_changed_aggregate} / ${row.rounds}`}</td>
            <td className="num">{row.rounds_selection_differs_from_shadow === null || row.rounds_selection_differs_from_shadow === undefined ? 'n/a (FedAvg)' : `${row.rounds_selection_differs_from_shadow} / ${row.rounds}`}</td>
          </tr>)}</tbody>
        </table></div> : <EmptyState title="No pair manifests yet" detail="Pairs are written to results_v2_pairs/manifests/." />}
        <Note>The shadow aggregate is hashed but not evaluated, so pair influence is measured by hash inequality (did the attack change the aggregate at all?) and by Krum selection differences — not by an accuracy difference.</Note>
      </Panel>

      <Panel title="Identical Krum outcomes across attack conditions" subtitle="Investigates the historical observation that Krum chose the same clients under every attack">
        {identical.length ? <>
          <p className="muted bottom-gap">{identicalModels.length} of {identical.length} (aggregator, seed, condition-pair) comparisons ended in a bitwise-identical final global model. When Krum never selects a malicious update, honest updates are identical across conditions (attacks are applied after training and use the same RNG stream), so the whole trajectory is identical — the attack is fully removed.</p>
          <div className="table-scroll short-table"><table className="data-table">
            <thead><tr><th>Aggregator</th><th>Seed</th><th>Condition A</th><th>Condition B</th><th>Same selections every round</th><th>Same final model</th></tr></thead>
            <tbody>{identical.map(row => <tr key={`${row.aggregator}-${row.seed}-${row.condition_a}-${row.condition_b}`}><td>{aggregatorLabel(String(row.aggregator))}</td><td>{formatNumber(row.seed)}</td><td>{attackLabel(String(row.condition_a))}</td><td>{attackLabel(String(row.condition_b))}</td><td>{row.same_selected_clients_every_round ? 'yes' : 'no'}</td><td>{row.same_final_model_hash ? 'yes' : 'no'}</td></tr>)}</tbody>
          </table></div>
        </> : <EmptyState title="No Krum runs analysed yet" detail="Requires completed Krum/Multi-Krum runs in at least two conditions for the same seed." />}
      </Panel>

      {system && (
        <Panel title="Runtime environment" subtitle="Reported by the running API process">
          <div className="runtime-facts"><InfoField label="Python" value={system.python} /><InfoField label="Platform" value={system.platform} mono />{Object.entries(system.dependencies).map(([name, version]) => <InfoField key={name} label={name} value={version ?? 'Not installed'} />)}</div>
          <div className="integrity-list top-gap">{Object.entries(system.integrity).map(([key, value]) => <div key={key} className="integrity-row"><span className={`integrity-icon ${value ? 'ok' : 'missing'}`}>{typeof value === 'boolean' ? value ? <Check size={14} /> : <AlertCircle size={14} /> : <FileCheck2 size={15} />}</span><span><b>{titleCase(key)}</b><small>{typeof value === 'boolean' ? value ? 'Present' : 'Missing' : `${value} entries`}</small></span></div>)}</div>
        </Panel>
      )}
    </div>
  )
}

function ChangeList({ label, items }: { label: string; items: unknown[] }) {
  if (!items.length) return null
  const paths = items.map(item => (typeof item === 'object' && item !== null && 'path' in item ? String((item as { path: unknown }).path) : String(item)))
  return <div className="change-list"><b>{label} ({paths.length}{paths.length >= 50 ? '+' : ''})</b><ul>{paths.slice(0, 12).map(path => <li key={path} className="mono">{path}</li>)}</ul></div>
}

function Check1({ ok, label, detail }: { ok: boolean; label: string; detail: string }) {
  return <div className="integrity-row"><span className={`integrity-icon ${ok ? 'ok' : 'missing'}`}>{ok ? <Check size={14} /> : <AlertCircle size={14} />}</span><span><b>{label}</b><small className="mono">{detail}</small></span></div>
}
