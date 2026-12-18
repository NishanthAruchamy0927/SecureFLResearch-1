import type { ChatResponse } from './types'
import type { CitationState } from './components/Answer'

const FILE_CITE = /^((?:[A-Za-z0-9_-]+\/)*[A-Za-z0-9_.-]+\.(?:md|csv|json|jsonl|log|bib))#L(\d+)(?:\s*-\s*L?(\d+))?$/

/** Same normal form as the backend validator: path#L5 or path#L5-L9. */
export function normalizeCitation(cite: string): string {
  const c = cite.trim()
  const m = FILE_CITE.exec(c)
  if (!m) return c
  const start = Number(m[2])
  const end = m[3] ? Number(m[3]) : start
  return `${m[1]}#L${start}` + (end !== start ? `-L${end}` : '')
}

/** Verification state of each citation, as decided by the backend for this answer. */
export function citationStates(res: ChatResponse | undefined): (cite: string) => CitationState {
  const verified = new Set<string>()
  const unverified = new Set<string>()
  if (res) {
    for (const v of res.validation?.verified ?? []) verified.add(normalizeCitation(v.citation))
    for (const c of res.citations ?? []) verified.add(normalizeCitation(c.id))
    for (const u of res.validation?.unverified ?? []) unverified.add(normalizeCitation(u.citation))
  }
  return (cite) => {
    const n = normalizeCitation(cite)
    if (verified.has(n)) return 'verified'
    if (unverified.has(n)) return 'unverified'
    return 'unknown'
  }
}
