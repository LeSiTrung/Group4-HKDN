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

export async function readStudyFile(file) {
  if (file.size > 10 * 1024 * 1024) throw Error('Mỗi tệp tối đa 10 MiB.')
  const bytes = new Uint8Array(await file.arrayBuffer())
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
    try {
      const doc = await job.promise
      if (doc.numPages > 150) throw Error('Mỗi PDF tối đa 150 trang.')
      for (let i = 1; i <= doc.numPages; i++) {
        const page = await doc.getPage(i)
        add('Trang ' + i, (await page.getTextContent()).items.map((t) => t.str).join(' '))
        page.cleanup()
      }
    } finally {
      await job.destroy()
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
  if (!pages.length) throw Error('Không có lớp chữ. Hãy dùng bản có văn bản hoặc OCR trước.')
  return { name: file.name, pages }
}
