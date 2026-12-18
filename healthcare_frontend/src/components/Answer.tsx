// Renders a model answer as Markdown, safely:
// * raw HTML in the answer is never rendered (skipHtml);
// * images are never loaded (a prompt-injected image URL could leak data); their alt text
//   is shown instead;
// * links open only http(s) URLs, in a new tab, without a referrer;
// * citations such as [K1.E2] or FINAL_RESULTS.csv#L172-L176 become clickable chips.
import type { ReactNode } from 'react'
import Markdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'

export const CITATION_PATTERN =
  /\bK\d+\.E\d+\b|(?<![\w/.-])(?:[A-Za-z0-9_-]+\/)*[A-Za-z0-9_.-]+\.(?:md|csv|json|jsonl|log|bib)#L\d+(?:\s*-\s*L?\d+)?/g

const CITE_SCHEME = 'cite:'

interface MdNode {
  type: string
  value?: string
  url?: string
  children?: MdNode[]
}

/** remark plugin: split text nodes into text + link nodes with the cite: scheme. */
export function remarkCitations() {
  return (tree: MdNode) => {
    const walk = (node: MdNode) => {
      if (!node.children) return
      const out: MdNode[] = []
      for (const child of node.children) {
        if (child.type === 'text' && child.value) {
          let last = 0
          for (const m of child.value.matchAll(CITATION_PATTERN)) {
            const i = m.index ?? 0
            if (i > last) out.push({ type: 'text', value: child.value.slice(last, i) })
            out.push({ type: 'link', url: CITE_SCHEME + encodeURIComponent(m[0]),
              children: [{ type: 'text', value: m[0] }] })
            last = i + m[0].length
          }
          if (last < child.value.length) out.push({ type: 'text', value: child.value.slice(last) })
        } else {
          // never rewrite inside code or existing links
          if (child.type !== 'link' && child.type !== 'inlineCode' && child.type !== 'code') walk(child)
          out.push(child)
        }
      }
      node.children = out
    }
    walk(tree)
  }
}

export function safeUrl(url: string): string {
  if (url.startsWith(CITE_SCHEME)) return url
  try {
    const u = new URL(url)
    return u.protocol === 'http:' || u.protocol === 'https:' ? u.href : ''
  } catch {
    return ''
  }
}

export type CitationState = 'verified' | 'unverified' | 'unknown'

interface Props {
  text: string
  citationState: (cite: string) => CitationState
  onCite: (cite: string) => void
}

export function Answer({ text, citationState, onCite }: Props) {
  const components: Components = {
    a: ({ href, children }) => {
      if (href?.startsWith(CITE_SCHEME)) {
        const cite = decodeURIComponent(href.slice(CITE_SCHEME.length))
        const state = citationState(cite)
        return (
          <button type="button" className={`cite-chip ${state}`} onClick={() => onCite(cite)}
            title={state === 'verified' ? 'Verified: returned by a tool in this conversation. Click to see the quoted lines.'
              : 'Not verified: no tool returned this citation in this conversation.'}>
            {children}
          </button>
        )
      }
      if (!href) return <span>{children}</span>
      return <a href={href} target="_blank" rel="noopener noreferrer nofollow">{children}</a>
    },
    img: ({ alt }) => <span className="blocked-image" title="Images in answers are not loaded">[image: {alt || 'no description'}]</span>,
    table: ({ children }) => <div className="table-wrap"><table>{children as ReactNode}</table></div>,
  }
  return (
    <div className="markdown">
      <Markdown remarkPlugins={[remarkGfm, remarkCitations]} skipHtml urlTransform={safeUrl}
        components={components}>
        {text}
      </Markdown>
    </div>
  )
}
