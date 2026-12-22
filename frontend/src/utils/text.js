export function normalizeNfc(value) {
  return typeof value === 'string' ? value.normalize('NFC') : ''
}

export function firstInitial(value, fallback = '?') {
  const trimmed = normalizeNfc(String(value ?? '')).trim()
  if (!trimmed) return fallback
  const match = trimmed.match(/^\P{M}\p{M}*/u)
  const grapheme = match ? match[0] : Array.from(trimmed)[0]
  return grapheme ? grapheme.toLocaleUpperCase('vi') : fallback
}

const PROTECTED_TOKEN_RE = /https?:\/\/[^\s<>"'\]“”‘’«»]+|\bISBN(?:-1[03])?[:\s]*[0-9Xx][0-9Xx\s-]{8,16}[0-9Xx]\b/gi
const COMBINING_MARK_RE = /\p{M}/u

export function safeTruncate(value, maxUnits, { wordBoundary = false } = {}) {
  const str = normalizeNfc(String(value ?? ''))
  if (!maxUnits || maxUnits <= 0) return ''
  if (str.length <= maxUnits) return str

  let cut = maxUnits

  // Avoid cutting inside a URL or ISBN token when possible.
  PROTECTED_TOKEN_RE.lastIndex = 0
  let match
  while ((match = PROTECTED_TOKEN_RE.exec(str)) !== null) {
    const start = match.index
    const end = start + match[0].length
    if (start >= cut) break
    if (start < cut && end > cut) {
      if (start > 0) cut = start
      break
    }
  }

  // Never split a UTF-16 surrogate pair.
  if (cut > 0 && cut < str.length) {
    const prev = str.charCodeAt(cut - 1)
    if (prev >= 0xd800 && prev <= 0xdbff) cut--
  }

  // Never leave a trailing combining mark orphaned after the cut.
  while (cut > 0 && cut < str.length && COMBINING_MARK_RE.test(str[cut])) {
    cut--
    if (cut > 0) {
      const prev = str.charCodeAt(cut - 1)
      if (prev >= 0xd800 && prev <= 0xdbff) cut--
    }
  }

  if (wordBoundary && cut > 0 && cut < str.length && !/\s/.test(str[cut]) && !/\s/.test(str[cut - 1])) {
    const minWordCut = Math.floor(maxUnits * 0.6)
    let ws = cut
    while (ws > minWordCut && !/\s/.test(str[ws - 1])) ws--
    if (ws > minWordCut) cut = ws
  }

  return str.slice(0, cut).trimEnd()
}

export function foldSearch(value) {
  return value.trim().toLocaleLowerCase('vi').normalize('NFD').replace(/\p{M}/gu, '').replaceAll('đ', 'd')
}

// Import errors start with the field key so code can tell them apart. Staff only need the sentence.
export const importErrorText = message => String(message ?? '').replace(/^[a-z_]+(?:\/[a-z_]+)?: /, '')
