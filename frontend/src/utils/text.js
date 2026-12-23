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

const KNOWLEDGE_CATEGORIES = {
  about: 'Giới thiệu thư viện',
  borrowing_guide: 'Hướng dẫn mượn',
  branch_directory: 'Địa chỉ cơ sở',
  computers: 'Máy tính',
  desk_rules: 'Quy định tại quầy',
  digital_library: 'Thư viện số',
  facilities: 'Cơ sở vật chất',
  fees: 'Mức phí',
  general: 'Thông tin chung',
  hours: 'Giờ mở cửa',
  hours_contact: 'Giờ mở cửa và liên hệ',
  hours_reference: 'Giờ mở cửa tham khảo',
  interlibrary: 'Mượn liên thư viện',
  library_rules: 'Nội quy thư viện',
  opac: 'Tra cứu OPAC',
  orientation: 'Hướng dẫn tân sinh viên',
  policy: 'Chính sách',
  publishing: 'Xuất bản',
  reading_room: 'Phòng đọc',
  renewal: 'Gia hạn',
  resources: 'Nguồn tài liệu',
  support: 'Hỗ trợ bạn đọc',
  web_resources: 'Nguồn trực tuyến',
}

export const KNOWLEDGE_CATEGORY_CODES = Object.keys(KNOWLEDGE_CATEGORIES)

// Staff may type a category of their own; it is shown as written.
export function knowledgeCategoryLabel(code) {
  return Object.hasOwn(KNOWLEDGE_CATEGORIES, code || 'general') ? KNOWLEDGE_CATEGORIES[code || 'general'] : code
}
