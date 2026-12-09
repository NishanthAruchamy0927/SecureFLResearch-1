// Shared API client, types and formatting helpers. Every number shown in the UI comes
// from these endpoints; nothing is simulated client-side.

export const API = import.meta.env.VITE_API_BASE ?? '/api'

export type Experiment = {
  name: string
  status: string
  seed: number | null
  dataset: string | null
  partition: string | null
  aggregator: string
  attack: string
  accuracy: number | null
  macro_f1: number | null
  malicious_clients: number[]
  evidence_class: string
  output_reference: string | null
  config_reference: string | null
  multi_krum_m: number | null
  f_assumed: number | null
  rounds: number | null
  started_at_utc: string | null
  finished_at_utc: string | null
  runtime_seconds: number | null
  source_sha256: string | null
  config_sha256: string | null
  error?: string
}

export type ConfigItem = {
  name: string
  config: Record<string, unknown>
  runnable: boolean
  validation_error: string | null
  output_reference: string | null
}

export type Overview = {
  total_experiments: number
  completed_experiments: number
  failed_experiments: number
  pending_experiments: number
  available_aggregators: string[]
  attack_scenarios: string[]
  datasets: string[]
  latest_experiment: Experiment | null
  recent_experiments: Experiment[]
}

export type Selection = {
  round: number
  selected: number[]
  malicious_selected: number[]
  krum_scores?: Record<string, number>
}

export type ClientData = {
  clients: { client_id: number; malicious: boolean; selected_rounds: number[] }[]
  selections: Selection[]
  aggregator: string | null
  actual_malicious_fraction: number | null
  assumed_byzantine_count: number | null
  scores_available: boolean
  rejected_clients_available: boolean
  counterfactual_available: boolean
}

export type RunState = {
  run_id: string
  status: string
  config: string
  run_name?: string | null
  output_reference?: string | null
  log: string[]
  return_code?: number
  custom?: boolean
  parameters?: Record<string, unknown>
  submitted_at_unix?: number
}

export type Report = { id: string; title: string; filename: string; size_bytes: number; kind: string }
export type ReportDetail = { id: string; title: string; content: string }
export type SystemInfo = {
  python: string
  platform: string
  dependencies: Record<string, string | null>
  integrity: Record<string, boolean | number>
}
export type Detail = {
  summary: Record<string, unknown>
  metrics: Record<string, string>[]
  config: Record<string, unknown> | null
  config_reference: string | null
  output_reference: string
  evidence_class: string
}

export type RoundRecord = {
  round: number
  aggregator: string
  participants: number[]
  honest_participants: number[]
  malicious_participants: number[]
  selected_clients: number[] | null
  malicious_selected: number[] | null
  krum_scores: Record<string, number> | null
  aggregation_weights: Record<string, number> | null
  client_train_loss: Record<string, number>
  honest_update_l2: Record<string, number>
  submitted_update_l2: Record<string, number>
  global_update_l2: number
  global_state_before_sha256: string
  global_state_after_sha256: string
  f_assumed: number | null
  multi_krum_m: number | null
  round_seconds: number
  test: { accuracy: number; macro_f1?: number; loss?: number; confusion_matrix?: number[][] }
  validation: { accuracy: number; macro_f1: number; loss: number } | null
}

export type AlgorithmInfo = {
  aggregators: { id: string; name: string; reference: string; definition: string; formula: string; parameters: { name: string; constraint: string }[]; robust: boolean }[]
  attacks: { id: string; name: string; definition: string; formula: string; in_protocol_v2: boolean }[]
  interactive_run_attacks: string[]
  interactive_run_aggregators: string[]
}

export type TableRow = Record<string, string | number | boolean | null>
export type Analysis = {
  available: boolean
  reason?: string
  overview?: {
    completed_runs: number
    not_completed_runs: number
    runs_by_experiment: Record<string, number>
    seeds_by_experiment: Record<string, number[]>
    distinct_source_revisions: string[]
    distinct_dataset_manifests: string[]
    distinct_validation_splits: string[]
    devices: string[]
    pairs: Record<string, number>
  }
  tables?: Record<string, TableRow[]>
  figures?: string[]
}

export type RoundSeries = {
  available: boolean
  experiment?: string
  series: { aggregator: string; attack: string; points: Record<string, number | null>[] }[]
}

export type Provenance = {
  git_head: string | null
  source_manifest: {
    schema_version?: number
    created_at_utc?: string
    source_revision?: string
    source_revision_sha256?: string
    line_ending_normalization?: string
    file_count?: number
    valid: boolean
    errors: string[]
    changed_files: string[]
    missing_files: string[]
    unexpected_files: string[]
    note: string
  }
  dataset_identity: { valid?: boolean; errors?: string[]; manifest_sha256?: string }
  protocol_v2: { available: boolean; protocol_version?: string; generated_at_utc?: string; config_count?: number; configs_by_group?: Record<string, number> }
  checked_at_unix: number
}

export type Campaign = {
  available: boolean
  items?: number
  attempts?: number
  groups?: Record<string, Record<string, number>>
  status_counts?: Record<string, number>
  recent_attempts?: Record<string, string>[]
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

export async function getJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, init)
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`
    try {
      const body: unknown = await response.json()
      if (isRecord(body) && typeof body.detail === 'string') detail = body.detail
      else if (isRecord(body) && Array.isArray(body.detail)) {
        detail = body.detail.map(item => (isRecord(item) ? `${(item.loc as unknown[] | undefined)?.slice(1).join('.') ?? ''}: ${String(item.msg)}` : String(item))).join('; ')
      }
    } catch {
      // Keep the HTTP status when an error body is not JSON.
    }
    throw new Error(detail)
  }
  const body: unknown = await response.json()
  if (body === null || body === undefined) throw new Error(`Invalid empty API response for ${path}`)
  return body as T
}

export function postJson<T>(path: string, payload?: unknown): Promise<T> {
  return getJson<T>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: payload === undefined ? undefined : JSON.stringify(payload),
  })
}

export function errorText(caught: unknown, fallback: string): string {
  return caught instanceof Error ? caught.message : fallback
}

// Round half away from zero on the decimal value. Plain toFixed rounds the binary float, so an
// exact mean such as 0.94475 would print as 94.47% while the analysis reports 94.48%.
export function roundHalfUp(value: number, digits: number): number {
  const factor = 10 ** digits
  const scaled = value * factor
  return Math.sign(scaled) * Math.round(Math.abs(scaled) + 1e-9) / factor
}

export function formatMetric(value: number | null | undefined, digits = 2): string {
  return value === null || value === undefined || !Number.isFinite(value) ? '—' : `${roundHalfUp(value * 100, digits).toFixed(digits)}%`
}

export function isTrue(value: unknown): boolean {
  return value === true || String(value).toLowerCase() === 'true'
}

export function formatNumber(value: number | string | boolean | null | undefined, digits = 2): string {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'boolean') return value ? 'yes' : 'no'
  const number = typeof value === 'number' ? value : Number(value)
  if (!Number.isFinite(number)) return String(value)
  if (Number.isInteger(number) && Math.abs(number) < 1e6) return number.toLocaleString()
  if (Math.abs(number) !== 0 && (Math.abs(number) < 1e-3 || Math.abs(number) >= 1e6)) return number.toExponential(2)
  return roundHalfUp(number, digits).toFixed(digits)
}

export function formatP(value: number | string | boolean | null | undefined): string {
  if (value === null || value === undefined || value === '' || typeof value === 'boolean') return '—'
  const number = Number(value)
  if (!Number.isFinite(number)) return '—'
  return number < 0.001 ? number.toExponential(1) : number.toFixed(3)
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return 'Not recorded'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

export function titleCase(value: string): string {
  return value.replace(/_/g, ' ').replace(/\b\w/g, (character: string) => character.toUpperCase())
}

export const AGGREGATOR_LABEL: Record<string, string> = {
  fedavg: 'FedAvg', krum: 'Krum', multi_krum: 'Multi-Krum', fedprox: 'FedProx',
}
export const ATTACK_LABEL: Record<string, string> = {
  none: 'Clean', clean: 'Clean', scale: 'Scaling ×10', sign_flip: 'Sign-flip', label_flip: 'Label-flip 1→7',
}
export const AGGREGATORS = ['fedavg', 'krum', 'multi_krum']
export const ATTACKS = ['none', 'scale', 'sign_flip', 'label_flip']

export function aggregatorLabel(value: string | null | undefined): string {
  return value ? AGGREGATOR_LABEL[value] ?? titleCase(value) : 'Unknown'
}
export function attackLabel(value: string | null | undefined): string {
  return value ? ATTACK_LABEL[value] ?? titleCase(value) : 'Unknown'
}

// Categorical palette validated with the dataviz validator (CVD-safe adjacent pairs) for
// each surface; colour always follows the aggregator, never its rank.
const SERIES_DARK: Record<string, string> = { fedavg: '#338ced', krum: '#e76624', multi_krum: '#00a888' }
const SERIES_LIGHT: Record<string, string> = { fedavg: '#257de0', krum: '#f47230', multi_krum: '#00b894' }
export function seriesColor(aggregator: string, dark: boolean): string {
  return (dark ? SERIES_DARK : SERIES_LIGHT)[aggregator] ?? (dark ? '#91a1b7' : '#65768c')
}
export const ROLE_COLORS = { malicious: '#ef8290', honest: '#91a1b7', selected: '#51d6cb' }

export function chartTheme(dark: boolean) {
  return {
    grid: dark ? '#22324a' : '#e1e8f0',
    axis: dark ? '#8da0b8' : '#5f7085',
    tooltip: {
      backgroundColor: dark ? '#101b2b' : '#ffffff',
      border: `1px solid ${dark ? '#2b3c52' : '#d7e0eb'}`,
      borderRadius: 8,
      color: dark ? '#e7eef8' : '#1d2a3b',
      fontSize: 12,
    },
  }
}

export function mean(values: (number | null | undefined)[]): number | null {
  const actual = values.filter((value): value is number => value !== null && value !== undefined && Number.isFinite(value))
  return actual.length ? actual.reduce((sum, value) => sum + value, 0) / actual.length : null
}

export function lastMetric(metrics: Record<string, string>[], key: string): number | null {
  const row = [...metrics].reverse().find(item => item[key] !== undefined && item[key] !== '')
  if (!row) return null
  const value = Number(row[key])
  return Number.isFinite(value) ? value : null
}

export function shortHash(value: unknown, length = 12): string {
  return typeof value === 'string' && value.length > length ? `${value.slice(0, length)}…` : String(value ?? '—')
}
