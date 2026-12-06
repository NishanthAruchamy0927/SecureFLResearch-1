import { Component } from 'react'
import type { ReactNode } from 'react'
import { Activity, AlertCircle, CircleHelp, Gauge } from 'lucide-react'
import { aggregatorLabel, seriesColor, titleCase } from './lib'

export function PageIntro({ eyebrow, title, detail, action }: { eyebrow: string; title: string; detail: string; action?: ReactNode }) {
  return <div className="page-intro"><div><p className="eyebrow">{eyebrow}</p><h2>{title}</h2><p>{detail}</p></div>{action}</div>
}

export function MetricCard({ label, value, note, icon: Icon = Activity, accent = 'blue' }: {
  label: string; value: ReactNode; note: string; icon?: typeof Activity; accent?: string
}) {
  return <div className={`metric-card ${accent}`}><div className="metric-card-top"><span>{label}</span><i><Icon size={17} /></i></div><strong>{value}</strong><small>{note}</small></div>
}

export function Panel({ title, subtitle, children, actions, className }: { title: string; subtitle?: string; children: ReactNode; actions?: ReactNode; className?: string }) {
  return <section className={`panel ${className ?? ''}`}><div className="panel-heading"><div><h3>{title}</h3>{subtitle && <p>{subtitle}</p>}</div>{actions && <div className="panel-actions">{actions}</div>}</div><div className="panel-body">{children}</div></section>
}

export function Badge({ value }: { value: string }) {
  const style = value.includes('fail') || value === 'blocked' || value === 'invalid' || value === 'interrupted'
    ? 'bad'
    : value.includes('running') || value.includes('queued')
      ? 'active'
      : value.includes('ready') || value.includes('completed') || value === 'valid' || value === 'verified'
        ? 'good'
        : 'neutral'
  return <span className={`badge ${style}`}>{value}</span>
}

const EVIDENCE_LABEL: Record<string, string> = {
  protocol_v2: 'Protocol v2',
  protocol_v2_pairs: 'v2 · C1/C2 pair',
  protocol_v2_sensitivity: 'v2 · sensitivity',
  protocol_v2_repro: 'v2 · repro check',
  interactive: 'Interactive',
}
export function EvidenceTag({ value }: { value: string }) {
  return <span className={`evidence-tag ${value}`}>{EVIDENCE_LABEL[value] ?? titleCase(value || 'unknown')}</span>
}

export function AggregatorTag({ value, dark }: { value: string; dark: boolean }) {
  return <span className="agg-tag"><i style={{ background: seriesColor(value, dark) }} />{aggregatorLabel(value)}</span>
}

export function EmptyState({ title, detail }: { title: string; detail: string }) {
  return <div className="empty-state"><div><Gauge size={18} /></div><b>{title}</b><span>{detail}</span></div>
}

export function LoadingInline({ label }: { label: string }) {
  return <div className="loading-inline"><span className="spinner" />{label}</div>
}

export function ErrorBox({ message }: { message: string }) {
  return <div className="alert error-alert" role="alert"><AlertCircle size={17} /><span>{message}</span></div>
}

export function Note({ children, warning = false }: { children: ReactNode; warning?: boolean }) {
  return <div className={`note-box ${warning ? 'warning-note' : ''}`}><CircleHelp size={16} /><span>{children}</span></div>
}

export function InfoField({ label, value, mono = false }: { label: string; value: ReactNode; mono?: boolean }) {
  return <div className="info-field"><small>{label}</small><b className={mono ? 'mono' : ''}>{value}</b></div>
}

export function SelectFilter({
  label, value, values, onChange, allLabel, format = titleCase,
}: { label: string; value: string; values: string[]; onChange: (value: string) => void; allLabel?: string | null; format?: (value: string) => string }) {
  return (
    <label className="filter-select">
      <span>{label}</span>
      <select value={value} onChange={event => onChange(event.target.value)}>
        {allLabel !== null && <option value="">{allLabel ?? 'All'}</option>}
        {values.map(item => <option value={item} key={item}>{format(item)}</option>)}
      </select>
    </label>
  )
}

export function Segmented<T extends string>({ value, options, onChange, label }: { value: T; options: { id: T; label: string }[]; onChange: (value: T) => void; label: string }) {
  return (
    <div className="segmented" role="radiogroup" aria-label={label}>
      {options.map(option => (
        <button key={option.id} role="radio" aria-checked={value === option.id} className={value === option.id ? 'active' : ''} onClick={() => onChange(option.id)}>{option.label}</button>
      ))}
    </div>
  )
}

export function SeriesLegend({ items, dark }: { items: string[]; dark: boolean }) {
  return <div className="series-legend">{items.map(item => <span key={item}><i style={{ background: seriesColor(item, dark) }} />{aggregatorLabel(item)}</span>)}</div>
}

type BoundaryState = { error: Error | null }
export class PageErrorBoundary extends Component<{ children: ReactNode; resetKey: string }, BoundaryState> {
  state: BoundaryState = { error: null }

  static getDerivedStateFromError(error: Error): BoundaryState {
    return { error }
  }

  componentDidUpdate(previous: { resetKey: string }) {
    if (previous.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: null })
  }

  render() {
    if (this.state.error) {
      return <div className="alert error-alert" role="alert"><AlertCircle size={18} /><div><b>This page failed to render</b><span>{this.state.error.message}</span></div></div>
    }
    return this.props.children
  }
}
