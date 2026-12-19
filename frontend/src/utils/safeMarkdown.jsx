import { Fragment, memo } from 'react'
import { safeUrl } from '../services/chatApi.js'

const INLINE_SOURCE = '(`[^`\\n]+`)|(\\[([^\\[\\]\\n]+)\\]\\()|(\\*\\*([^*\\n]+(?:\\*[^*\\n]+)*)\\*\\*)|((?<![\\w*])\\*([^*\\n]+)\\*(?![\\w*]))|([hH][tT][tT][pP][sS]?:\\/\\/[^\\s<>"\'\\]“”‘’«»…）}】」』》〉。、；：]+)'
const INLINE_PATTERNS = Array.from({ length: 4 }, () => new RegExp(INLINE_SOURCE, 'g'))
const HAS_MARKDOWN_RE = /(?:^|\n)\s*(?:```|#{1,4}[^\S\n]+\S|[-*•]\s+|\d+\.\s+)|`[^`\n]+`|\*\*[^*\n]+(?:\*[^*\n]+)*\*\*|(?<![\w*])\*[^*\n]+\*(?![\w*])|\[[^[\]\n]+\]\(|[hH][tT][tT][pP][sS]?:\/\//
const FENCE_RE = /^\s*```/
const FENCE_END_RE = /^\s*```\s*$/
const HEADING_RE = /^\s{0,3}(#{1,4})\s+(\S.*?)\s*$/s
const HEADING_CHECK_RE = /^\s{0,3}#{1,4}\s+\S/
const UL_RE = /^\s*[-*•]\s+/
const OL_RE = /^\s*\d+\.\s+/
const TRAILING_PUNCT_RE = /[.,;:!?)…}）\]】」』》〉。、；：]$/
const MAX_LINK_PAREN_DEPTH = 8
const MAX_LINK_URL_LENGTH = 4096

function readMarkdownLinkUrl(text, openParenIndex) {
  let depth = 1
  const limit = Math.min(text.length, openParenIndex + 1 + MAX_LINK_URL_LENGTH)
  for (let i = openParenIndex + 1; i < limit; i++) {
    const ch = text[i]
    if (ch === '\n' || ch === '\r' || ch === ' ' || ch === '\t' || ch === '<' || ch === '>' || ch === '"' || ch === "'") {
      return null
    }
    if (ch === '(') {
      depth++
      if (depth > MAX_LINK_PAREN_DEPTH) return null
    } else if (ch === ')') {
      depth--
      if (depth === 0) {
        const rawUrl = text.slice(openParenIndex + 1, i)
        return rawUrl ? { rawUrl, closeIndex: i } : null
      }
    }
  }
  return null
}

function trimTrailingPunctuation(raw) {
  let url = raw
  let trailing = ''
  while (TRAILING_PUNCT_RE.test(url)) {
    if (url.endsWith(')') && (url.match(/\(/g)?.length || 0) >= (url.match(/\)/g)?.length || 0)) break
    trailing = url.slice(-1) + trailing
    url = url.slice(0, -1)
  }
  return [url, trailing]
}

function pushText(nodes, value) {
  if (!value) return
  if (nodes.length > 0 && typeof nodes[nodes.length - 1] === 'string') {
    nodes[nodes.length - 1] += value
  } else {
    nodes.push(value)
  }
}

function renderInline(text, keyPrefix, depth = 0, linkedUrls) {
  if (!text) return null
  if (depth > 3) return text
  const pattern = INLINE_PATTERNS[depth]
  pattern.lastIndex = 0
  const nodes = []
  let lastIndex = 0
  let part = 0
  let match
  while ((match = pattern.exec(text)) !== null) {
    let matchEnd = pattern.lastIndex
    if (match.index > lastIndex) pushText(nodes, text.slice(lastIndex, match.index))
    const key = `${keyPrefix}-${part++}`
    if (match[1]) {
      nodes.push(<code key={key} className="md-code">{match[1].slice(1, -1)}</code>)
    } else if (match[2]) {
      const label = match[3]
      const parsedLink = readMarkdownLinkUrl(text, matchEnd - 1)
      if (parsedLink) {
        matchEnd = parsedLink.closeIndex + 1
        pattern.lastIndex = matchEnd
        const href = safeUrl(parsedLink.rawUrl)
        if (href) {
          linkedUrls?.add(href)
          nodes.push(<a key={key} href={href} target="_blank" rel="noopener noreferrer">{label}</a>)
        } else {
          pushText(nodes, text.slice(match.index, matchEnd))
        }
      } else {
        pushText(nodes, match[0])
      }
    } else if (match[4]) {
      nodes.push(<strong key={key}>{renderInline(match[5], `${key}-b`, depth + 1, linkedUrls)}</strong>)
    } else if (match[6]) {
      nodes.push(<em key={key}>{renderInline(match[7], `${key}-i`, depth + 1, linkedUrls)}</em>)
    } else if (match[8]) {
      const [cleanUrl, trailing] = trimTrailingPunctuation(match[8])
      const href = safeUrl(cleanUrl)
      if (href) {
        linkedUrls?.add(href)
        nodes.push(<Fragment key={key}><a href={href} target="_blank" rel="noopener noreferrer">{cleanUrl}</a>{trailing}</Fragment>)
      } else {
        pushText(nodes, match[0])
      }
    }
    lastIndex = matchEnd
  }
  if (lastIndex < text.length) pushText(nodes, text.slice(lastIndex))
  return nodes.length === 1 && typeof nodes[0] === 'string' ? nodes[0] : nodes
}

// A caller can collect only the URLs actually rendered as links (never code or unsafe text).
export function renderSafeMarkdown(text, linkedUrls) {
  const source = String(text ?? '').replace(/\r\n?/g, '\n')
  if (!source) return null
  if (!HAS_MARKDOWN_RE.test(source)) return source

  const lines = source.split('\n')
  const blocks = []
  let i = 0

  while (i < lines.length) {
    const line = lines[i]
    if (!line.trim()) {
      i++
      continue
    }
    if (FENCE_RE.test(line)) {
      const start = i
      const codeLines = []
      i++
      while (i < lines.length && !FENCE_END_RE.test(lines[i])) {
        codeLines.push(lines[i])
        i++
      }
      if (i < lines.length && FENCE_END_RE.test(lines[i])) i++
      blocks.push(
        <pre key={`pre-${start}`} className="md-pre">
          <code>{codeLines.join('\n')}</code>
        </pre>,
      )
      continue
    }
    const headingMatch = line.match(HEADING_RE)
    if (headingMatch) {
      blocks.push(<h4 key={`h-${i}`} className="md-heading">{renderInline(headingMatch[2], `h-${i}`, 0, linkedUrls)}</h4>)
      i++
      continue
    }
    if (UL_RE.test(line)) {
      const items = []
      const start = i
      while (i < lines.length && UL_RE.test(lines[i])) {
        const content = lines[i].replace(UL_RE, '')
        items.push(<li key={`ul-${i}`}>{renderInline(content, `ul-${i}`, 0, linkedUrls)}</li>)
        i++
      }
      blocks.push(<ul key={`ul-b-${start}`} className="md-list">{items}</ul>)
      continue
    }
    if (OL_RE.test(line)) {
      const items = []
      const start = i
      while (i < lines.length && OL_RE.test(lines[i])) {
        const content = lines[i].replace(OL_RE, '')
        items.push(<li key={`ol-${i}`}>{renderInline(content, `ol-${i}`, 0, linkedUrls)}</li>)
        i++
      }
      blocks.push(<ol key={`ol-b-${start}`} className="md-list">{items}</ol>)
      continue
    }
    const paraLines = []
    const start = i
    while (
      i < lines.length &&
      lines[i].trim() &&
      !FENCE_RE.test(lines[i]) &&
      !HEADING_CHECK_RE.test(lines[i]) &&
      !UL_RE.test(lines[i]) &&
      !OL_RE.test(lines[i])
    ) {
      paraLines.push(lines[i])
      i++
    }
    if (i === start) {
      paraLines.push(lines[i])
      i++
    }
    blocks.push(
      <p key={`p-${start}`} className="md-paragraph">
        {paraLines.map((pLine, idx) => (
          <Fragment key={`pl-${start}-${idx}`}>
            {idx > 0 && '\n'}
            {renderInline(pLine, `p-${start}-${idx}`, 0, linkedUrls)}
          </Fragment>
        ))}
      </p>,
    )
  }

  return blocks
}

export const SafeMarkdown = memo(function SafeMarkdown({ text }) {
  return renderSafeMarkdown(text)
})
