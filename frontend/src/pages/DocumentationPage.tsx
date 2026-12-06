import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { FileText } from 'lucide-react'
import { EmptyState, ErrorBox, LoadingInline, PageIntro, Panel } from '../components'
import type { Report, ReportDetail } from '../lib'
import { errorText, formatBytes, getJson } from '../lib'

export function DocumentationPage({ reports }: { reports: Report[] }) {
  const [selected, setSelected] = useState('')
  const [detail, setDetail] = useState<ReportDetail | null>(null)
  const [error, setError] = useState('')
  const [raw, setRaw] = useState(false)

  useEffect(() => {
    setSelected(current => current || reports.find(item => item.id === 'protocol-v2')?.id || reports[0]?.id || '')
  }, [reports])

  useEffect(() => {
    if (!selected) return
    let active = true
    setDetail(null)
    setError('')
    void getJson<ReportDetail>(`/reports/${encodeURIComponent(selected)}`)
      .then(data => active && setDetail(data))
      .catch(caught => active && setError(errorText(caught, 'Document could not be loaded')))
    return () => { active = false }
  }, [selected])

  const isMarkdown = reports.find(item => item.id === selected)?.kind === 'md'
  return (
    <div className="page-stack">
      <PageIntro eyebrow="Documentation" title="Protocol, analysis and project records" detail="Documents are served from a fixed server-side allowlist. Markdown is rendered as text structure only (no HTML is executed)." />
      <div className="reports-layout">
        <Panel title="Documents" subtitle={`${reports.length} available`}>
          <div className="report-list">{reports.map(report => (
            <button key={report.id} className={`report-item ${selected === report.id ? 'active' : ''}`} onClick={() => setSelected(report.id)}>
              <FileText size={17} /><span><b>{report.title}</b><small>{report.filename} · {formatBytes(report.size_bytes)}</small></span><span />
            </button>
          ))}</div>
          {!reports.length && <EmptyState title="No documents found" detail="The backend returned an empty allowlist." />}
        </Panel>
        <Panel title={detail?.title ?? 'Document'} subtitle={detail ? reports.find(item => item.id === detail.id)?.filename : undefined} actions={isMarkdown ? <button className="button button-quiet" onClick={() => setRaw(value => !value)}>{raw ? 'Rendered' : 'Source'}</button> : undefined}>
          {error && <ErrorBox message={error} />}
          {!detail && !error && <LoadingInline label="Loading document…" />}
          {detail && (isMarkdown && !raw ? <div className="markdown">{renderMarkdown(detail.content)}</div> : <pre className="report-content">{detail.content}</pre>)}
        </Panel>
      </div>
    </div>
  )
}

// Minimal, safe Markdown renderer: headings, paragraphs, lists, tables, code blocks,
// block quotes, inline code/bold/italic/links. Produces React nodes only.
export function renderMarkdown(source: string): ReactNode[] {
  const lines = source.replace(/\r\n/g, '\n').split('\n')
  const blocks: ReactNode[] = []
  let index = 0
  let key = 0
  while (index < lines.length) {
    const line = lines[index]
    if (line.startsWith('```')) {
      const body: string[] = []
      index += 1
      while (index < lines.length && !lines[index].startsWith('```')) { body.push(lines[index]); index += 1 }
      index += 1
      blocks.push(<pre key={key++} className="code-block">{body.join('\n')}</pre>)
      continue
    }
    const heading = /^(#{1,6})\s+(.*)$/.exec(line)
    if (heading) {
      const level = Math.min(heading[1].length + 1, 6)
      const Tag = `h${level}` as 'h2'
      blocks.push(<Tag key={key++}>{inline(heading[2])}</Tag>)
      index += 1
      continue
    }
    if (line.trim().startsWith('|') && index + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[index + 1])) {
      const header = splitRow(line)
      index += 2
      const rows: string[][] = []
      while (index < lines.length && lines[index].trim().startsWith('|')) { rows.push(splitRow(lines[index])); index += 1 }
      blocks.push(<div className="table-scroll" key={key++}><table className="data-table"><thead><tr>{header.map((cell, i) => <th key={i}>{inline(cell)}</th>)}</tr></thead><tbody>{rows.map((row, r) => <tr key={r}>{row.map((cell, c) => <td key={c} className="wrap">{inline(cell)}</td>)}</tr>)}</tbody></table></div>)
      continue
    }
    if (/^\s*([-*+]|\d+\.)\s+/.test(line)) {
      const ordered = /^\s*\d+\./.test(line)
      const items: string[] = []
      while (index < lines.length && /^\s*([-*+]|\d+\.)\s+/.test(lines[index])) {
        let item = lines[index].replace(/^\s*([-*+]|\d+\.)\s+/, '')
        index += 1
        while (index < lines.length && /^\s{2,}\S/.test(lines[index]) && !/^\s*([-*+]|\d+\.)\s+/.test(lines[index])) { item += ` ${lines[index].trim()}`; index += 1 }
        items.push(item)
      }
      const List = ordered ? 'ol' : 'ul'
      blocks.push(<List key={key++}>{items.map((item, i) => <li key={i}>{inline(item)}</li>)}</List>)
      continue
    }
    if (line.startsWith('>')) {
      const quote: string[] = []
      while (index < lines.length && lines[index].startsWith('>')) { quote.push(lines[index].replace(/^>\s?/, '')); index += 1 }
      blocks.push(<blockquote key={key++}>{inline(quote.join(' '))}</blockquote>)
      continue
    }
    if (/^\s*(---|\*\*\*)\s*$/.test(line)) { blocks.push(<hr key={key++} />); index += 1; continue }
    if (!line.trim()) { index += 1; continue }
    const paragraph: string[] = []
    while (index < lines.length && lines[index].trim() && !/^(#{1,6}\s|```|>|\s*([-*+]|\d+\.)\s+|\s*\|)/.test(lines[index])) { paragraph.push(lines[index].trim()); index += 1 }
    if (!paragraph.length) { paragraph.push(line); index += 1 }
    blocks.push(<p key={key++}>{inline(paragraph.join(' '))}</p>)
  }
  return blocks
}

function splitRow(line: string): string[] {
  return line.trim().replace(/^\|/, '').replace(/\|$/, '').split(/(?<!\\)\|/).map(cell => cell.trim())
}

function inline(text: string): ReactNode[] {
  const parts: ReactNode[] = []
  const pattern = /(`[^`]+`|\*\*[^*]+\*\*|\*[^*\s][^*]*\*|\[[^\]]+\]\([^)]+\))/g
  let last = 0
  let match: RegExpExecArray | null
  let key = 0
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > last) parts.push(text.slice(last, match.index))
    const token = match[0]
    if (token.startsWith('`')) parts.push(<code key={key++}>{token.slice(1, -1)}</code>)
    else if (token.startsWith('**')) parts.push(<strong key={key++}>{token.slice(2, -2)}</strong>)
    else if (token.startsWith('[')) {
      const link = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(token)!
      const href = /^https?:\/\//.test(link[2]) ? link[2] : undefined
      parts.push(href ? <a key={key++} href={href} target="_blank" rel="noreferrer">{link[1]}</a> : <span key={key++} className="mono">{link[1]}</span>)
    } else parts.push(<em key={key++}>{token.slice(1, -1)}</em>)
    last = match.index + token.length
  }
  if (last < text.length) parts.push(text.slice(last))
  return parts
}
