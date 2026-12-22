const fold = (s) => s.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '').replaceAll('đ', 'd')
const tokens = (s) => fold(s).match(/[a-z0-9]+/g) || []
const stop = new Set(
  'cho toi la gi cua va cac trong de co hay nay mot nhung the nao tai sao duoc ve'.split(' '),
)

export function excerpts(pages, query, limit = 5) {
  const terms = new Set(tokens(query).filter((w) => !stop.has(w)))
  const lines = pages.flatMap(({ location, text }) =>
    text
      .split(/(?<=[.!?])\s+|\n+/)
      .flatMap((s) => s.trim().match(/.{1,600}/gu) || [])
      .filter((s) => s.length > 10)
      .map((s) => ({ location, text: s })),
  )
  const freq = new Map()
  for (const row of lines) {
    row.words = new Set(tokens(row.text).filter((w) => !stop.has(w)))
    for (const w of row.words) freq.set(w, (freq.get(w) || 0) + 1)
  }
  for (const row of lines) {
    row.score =
      [...row.words].reduce(
        (a, w) =>
          a + (query.trim() ? (terms.has(w) ? Math.log(1 + lines.length / freq.get(w)) : 0) : freq.get(w)),
        0,
      ) / Math.sqrt(row.words.size || 1)
  }
  return lines
    .filter((r) => r.score > 0)
    .sort((a, b) => b.score - a.score)
    .slice(0, limit)
}

// A PDF stores a Vietnamese word in several pieces, and the real spaces are pieces of their own.
export const pageText = (items) => items.map((t) => t.str + (t.hasEOL ? ' ' : '')).join('').replace(/ {2,}/g, ' ')

export async function readStudyFile(file, progress, signal) {
  const checkAborted = () => {
    if (signal?.aborted) {
      const err = new Error('Đã dừng đọc tài liệu.')
      err.aborted = true
      throw err
    }
  }
  checkAborted()
  if (file.size > 10 * 1024 * 1024) throw Error('Mỗi tệp tối đa 10 MiB.')
  const bytes = new Uint8Array(await file.arrayBuffer())
  checkAborted()
  const pages = []
  let total = 0
  function add(location, text) {
    total += text.length
    if (total > 500000) throw Error('Tài liệu quá dài. Hãy chia nhỏ tệp.')
    if (text.trim()) pages.push({ location, text })
  }
  if (/\.pdf$/i.test(file.name)) {
    const pdf = await import('pdfjs-dist')
    pdf.GlobalWorkerOptions.workerSrc = (await import('pdfjs-dist/build/pdf.worker.min.mjs?url')).default
    const job = pdf.getDocument({ data: bytes, isEvalSupported: false, stopAtErrors: true })
    let ocr,
      scanned = 0
    try {
      const doc = await job.promise
      checkAborted()
      if (doc.numPages > 150) throw Error('Mỗi PDF tối đa 150 trang.')
      for (let i = 1; i <= doc.numPages; i++) {
        checkAborted()
        const page = await doc.getPage(i)
        try {
          checkAborted()
          let text = pageText((await page.getTextContent()).items)
          let label = 'Trang ' + i
          if (text.trim().length < 16 && progress) {
            checkAborted()
            if (++scanned > 10) throw Error('Tối đa 10 trang OCR mỗi PDF. Hãy chia nhỏ tệp.')
            progress('Đang nhận dạng chữ · trang ' + i + '/' + doc.numPages)
            ocr ??= await (await import('./localOcr.js')).localOcr()
            checkAborted()
            const recognized = await ocr.read(page)
            checkAborted()
            if (recognized.trim().length > text.trim().length) {
              text = recognized
              label += ' (OCR)'
            }
          }
          add(label, text)
        } finally {
          page.cleanup()
        }
      }
    } finally {
      await Promise.allSettled([ocr?.close(), job.destroy()])
    }
  } else if (/\.(docx|pptx)$/i.test(file.name)) {
    const { unzipSync, strFromU8 } = await import('fflate')
    let size = 0
    const xml = unzipSync(bytes, {
      filter: (f) => {
        if (!/^(word\/document|ppt\/slides\/slide\d+)\.xml$/.test(f.name)) return false
        size += f.originalSize
        if (size > 16 * 1024 * 1024) throw Error('Nội dung giải nén quá lớn.')
        return true
      },
    })
    for (const key of Object.keys(xml).sort((a, b) => a.localeCompare(b, 'en', { numeric: true }))) {
      const dom = new DOMParser().parseFromString(strFromU8(xml[key]), 'application/xml')
      if (dom.querySelector('parsererror')) throw Error('Không đọc được nội dung Office.')
      const lines = Array.from(dom.getElementsByTagNameNS('*', 'p'), (p) =>
        Array.from(p.getElementsByTagNameNS('*', 't'), (t) => t.textContent).join(''),
      )
      if (key.startsWith('ppt')) add('Slide ' + key.match(/\d+/)[0], lines.join('\n'))
      else lines.forEach((s, i) => add('Đoạn ' + (i + 1), s))
    }
  } else if (/\.(txt|md)$/i.test(file.name)) add('Văn bản', new TextDecoder().decode(bytes))
  else throw Error('Hãy chọn PDF, DOCX, PPTX, TXT hoặc Markdown.')
  if (!pages.length) throw Error('Không đọc được chữ. Hãy bật OCR cho PDF quét hoặc chọn bản rõ hơn.')
  return { name: file.name, pages }
}
