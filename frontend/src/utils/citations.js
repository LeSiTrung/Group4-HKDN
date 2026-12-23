import { pickSafeUrl } from '../services/chatApi.js'

export const CITATION_STYLES = [
  { id: 'apa', label: 'APA 7' },
  { id: 'ieee', label: 'IEEE' },
  { id: 'ris', label: 'RIS · Zotero' },
  { id: 'bibtex', label: 'BibTeX' },
]

// Catalogue records write "PGS. TS. Nguyễn Văn A (Chủ biên), Trần B; Lê C (dịch); GVHD. TS. D".
// A citation names the writers only. Keep these rules the same as citation_authors() in catalog.py.
const DEGREES = /^(?:(?:GS|PGS|TSKH|TS|PTS|Th\.?\s?S|KS|KTS|CN|GVCC|GVC|GV|NCS|NGƯT|NGND|VS|MTr|TTr|ĐT|Điện trưởng|Thuyền trưởng|Máy trưởng|MBA|PhD|Dr|Prof|Capt|Đ\/C)(?=[\s.])\.?\s*)+/i
const SUPERVISOR = /^GV(?:HD|PB)/i
const HELPER = /\((?:d|bd|hđ|h\.\s?đính|(?![^)]*(?:soạn|chủ biên))[^)]*(?:dịch|hiệu đính|vẽ tranh|giới thiệu|thẩm định)[^)]*)\)/i

function parseAuthors(raw) {
  if (!raw || typeof raw !== 'string') return []
  const groups = raw
    .normalize('NFC')
    .replace(/[\u0000-\u001f\u007f]+/g, ' ')
    .split(/[;|]/)
    .map(part => part.trim())
    .filter(part => part && !SUPERVISOR.test(part))
  const names = list => list.flatMap(group => {
    const plain = group.replace(/\s*\([^)]*\)/g, '').trim()
    const parts = plain.split(',').map(part => part.trim()).filter(part => /[\p{L}\p{N}]/u.test(part))
    return parts.every(part => /\s/.test(part)) ? parts : [plain]
  }).filter(part => !SUPERVISOR.test(part))
    .map(part => part.replace(DEGREES, '').replace(/[\s,:]+$/, '').replace(/\s+/g, ' ').replace(/ ,/g, ',').trim())
    .filter(Boolean)
  const writers = names(groups.filter(group => !HELPER.test(group)))
  return writers.length ? writers : names(groups)
}

function cleanYear(raw) {
  const match = String(raw || '').match(/(?<!\d)(1[89]\d{2}|20\d{2})(?!\d)/)
  return match ? match[1] : ''
}

function asciiSlug(value) {
  return String(value || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/đ/g, 'd')
    .replace(/Đ/g, 'D')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '')
    .slice(0, 18) || 'uthdoc'
}

function escapeBibtex(value) {
  return String(value || '')
    .replace(/[\u0000-\u001f\u007f]+/g, ' ')
    .replace(/[{}]/g, '')
    .replace(/\\/g, '\\textbackslash{}')
    .replace(/([%#$&_])/g, '\\$1')
    .replace(/\^/g, '\\textasciicircum{}')
    .replace(/~/g, '\\textasciitilde{}')
    .trim()
}

function escapeBibtexUrl(value) {
  return String(value || '')
    .replace(/[\u0000-\u001f\u007f\s]+/g, '')
    .replace(/\\/g, '%5C')
    .replace(/\{/g, '%7B')
    .replace(/\}/g, '%7D')
    .replace(/%(?![0-9A-Fa-f]{2})/g, '%25')
}

export function formatCitation(book, style = 'apa') {
  const rawTitle = typeof book?.title === 'string'
    ? book.title.normalize('NFC').replace(/[\u0000-\u001f\u007f]+/g, ' ').replace(/\s+/g, ' ').replace(/ ([:;,.])(?= |$)/g, '$1').trim()
    : ''
  const title = rawTitle || 'Chưa rõ nhan đề'
  const authors = parseAuthors(book?.author)
  const year = cleanYear(book?.year)
  const url = pickSafeUrl(book?.url, book?.source_url)
  const missingFields = []
  if (!rawTitle) missingFields.push('nhan đề')
  if (!authors.length) missingFields.push('tác giả')
  if (!year) missingFields.push('năm xuất bản')

  if (style === 'ieee') {
    const parts = []
    if (authors.length) parts.push(`${authors.join(', ')},`)
    parts.push(`"${title},"`)
    parts.push('Thư viện Trường Đại học Giao thông Vận tải TP.HCM (UTH)')
    if (year) parts.push(`${year}.`)
    else parts[parts.length - 1] += '.'
    if (url) parts.push(`[Trực tuyến]. Địa chỉ: ${url}`)
    return { text: parts.join(' ').replace(/\s+,/g, ','), missingFields }
  }

  if (style === 'ris') {
    const clean = s => String(s || '').replace(/[\u0000-\u001f\u007f]+/g, ' ').trim()
    const lines = [book?.kind === 'digital' ? 'TY  - GEN' : 'TY  - BOOK', rawTitle && 'TI  - ' + clean(rawTitle),
      ...authors.map(a => 'AU  - ' + clean(a)), year && 'PY  - ' + year, url && 'UR  - ' + clean(url), 'ER  - ']
    return { text: lines.filter(Boolean).join('\r\n'), missingFields }
  }
  if (style === 'bibtex') {
    const entryType = book?.kind === 'digital' ? 'misc' : 'book'
    const keyBase = authors.length ? asciiSlug(authors[0].split(/\s+/).at(-1)) : asciiSlug(rawTitle)
    const safeId = book?.id !== undefined && book?.id !== null
      ? String(book.id).replace(/[^a-zA-Z0-9_-]/g, '')
      : ''
    const citeKey = `${keyBase}${year || 'nd'}${safeId ? `_${safeId}` : ''}`
    const fields = []
    if (authors.length) fields.push(`  author = {${escapeBibtex(authors.join(' and '))}}`)
    if (rawTitle) fields.push(`  title = {${escapeBibtex(rawTitle)}}`)
    if (year) fields.push(`  year = {${year}}`)
    fields.push(`  howpublished = {Thư viện Trường Đại học Giao thông Vận tải TP.HCM (UTH)}`)
    if (url) fields.push(`  url = {${escapeBibtexUrl(url)}}`)
    return { text: `@${entryType}{${citeKey},\n${fields.join(',\n')}\n}`, missingFields }
  }

  // Default: APA 7th edition
  const yearPart = year ? `(${year})` : '(n.d.)'
  const authorText = authors.length
    ? authors.length === 1 ? authors[0] : `${authors.slice(0, -1).join(', ')} & ${authors.at(-1)}`
    : ''
  const base = authorText
    ? `${authorText}. ${yearPart}. ${title}. Thư viện Trường Đại học Giao thông Vận tải TP.HCM (UTH).`
    : `${title}. ${yearPart}. Thư viện Trường Đại học Giao thông Vận tải TP.HCM (UTH).`
  const text = url ? `${base} ${url}` : base
  return { text, missingFields }
}
