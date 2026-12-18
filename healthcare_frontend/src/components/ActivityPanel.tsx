import { CheckCircle2, Search, Wrench, XCircle } from 'lucide-react'
import type { ChatResponse, Usage } from '../types'

const fmt = (n: number | undefined) => (n ?? 0).toLocaleString('en-US')

function UsageTable({ title, usage }: { title: string; usage: Usage }) {
  return (
    <div className="usage">
      <span className="eyebrow">{title}</span>
      <dl>
        <dt>Input</dt><dd className="num">{fmt(usage.input_tokens)}</dd>
        <dt>Cached input</dt><dd className="num">{fmt(usage.cache_read_input_tokens)}</dd>
        <dt>Output</dt><dd className="num">{fmt(usage.output_tokens)}</dd>
        <dt>Total</dt><dd className="num strong">{fmt(usage.total_tokens)}</dd>
      </dl>
    </div>
  )
}

/** What the agent did for one answer: tools, sources, timing and tokens. */
export function ActivityPanel({ response }: { response: ChatResponse | undefined }) {
  if (!response) {
    return (
      <aside className="activity-panel">
        <span className="eyebrow">Activity</span>
        <p className="muted">Tool calls, sources and token usage for the selected answer appear here.</p>
      </aside>
    )
  }
  const { tool_activity: activity, usage, generated_by: gen } = response
  return (
    <aside className="activity-panel" aria-label="Agent activity">
      <span className="eyebrow">Activity for this answer</span>
      <p className="meta-line">
        {gen.provider} · <span className="mono">{gen.served_models.join(', ') || gen.requested_model}</span>
        {' · '}{response.seconds.toFixed(1)} s · {usage.llm_calls} model call{usage.llm_calls === 1 ? '' : 's'}
      </p>
      <ol className="activity-list">
        {activity.length === 0 && <li className="muted">No tools were used.</li>}
        {activity.map((a, i) => (
          <li key={a.call_id ?? `${a.tool}-${i}`} className={a.ok ? 'ok' : 'failed'}>
            <div className="activity-head">
              {a.kind === 'prefetch' ? <Search size={14} /> : <Wrench size={14} />}
              <span className="mono tool-name">{a.tool}</span>
              {a.ok ? <CheckCircle2 size={14} className="ok" aria-label="succeeded" />
                : <XCircle size={14} className="bad" aria-label="failed" />}
            </div>
            <div className="activity-sub">
              {a.kind === 'prefetch' ? 'automatic knowledge search' : `round ${a.round}`}
              {a.duration_ms !== undefined && ` · ${a.duration_ms} ms`}
              {a.error_type && <> · <span className="bad">{a.error_type}</span></>}
              {a.evidence_found === false && ' · no relevant evidence'}
            </div>
            {a.sources && a.sources.length > 0 && (
              <ul className="sources">
                {a.sources.map((s) => <li key={s} className="mono">{s}</li>)}
              </ul>
            )}
          </li>
        ))}
      </ol>
      {response.limits_hit.length > 0 && (
        <p className="notice warn">Limits reached: {response.limits_hit.join(', ')}</p>
      )}
      <UsageTable title="Tokens, this answer" usage={usage.turn} />
      <UsageTable title="Tokens, whole conversation" usage={usage.conversation} />
    </aside>
  )
}
