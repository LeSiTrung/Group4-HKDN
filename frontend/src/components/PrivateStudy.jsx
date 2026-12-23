import { useEffect, useRef, useState } from 'react'
import { excerpts, readStudyFile } from '../utils/studyText.js'
import { ErrorNotice } from './UI.jsx'

const VI_FLASHCARD_STOPWORDS = new Set([
  'trong', 'những', 'nhiều', 'được', 'theo', 'không', 'cũng', 'người', 'nhưng',
  'rằng', 'bằng', 'giữa', 'trước', 'phần', 'cách', 'trên', 'dưới', 'hoặc', 'nhằm',
  'gồm', 'này', 'chỉ', 'đều', 'phải', 'đang', 'như', 'vào', 'đến', 'để', 'với',
  'của', 'các', 'cho', 'một', 'khi', 'sau', 'từ', 'về', 'nếu', 'thì', 'tuy',
  'rất', 'hơn', 'nhất', 'lại', 'còn', 'mỗi', 'mọi', 'nào', 'việc', 'điều', 'loại',
  'nhóm', 'mức', 'thể', 'khả', 'năng', 'thông', 'trường', 'sinh', 'viên', 'thư',
  'viện', 'tài', 'liệu', 'nội', 'dung', 'quy', 'định', 'hướng', 'dẫn', 'trình',
  'this', 'that', 'with', 'from', 'have', 'were', 'been', 'will', 'their', 'about',
  'which', 'there', 'where', 'when', 'what', 'into', 'than', 'then', 'also', 'such',
])

// Whole words only: hiding "07" must not touch "2007".
const hideKeyword = (text, key) => key
  ? text.replace(new RegExp(`(?<![\\p{L}\\p{N}])${key.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![\\p{L}\\p{N}])`, 'gu'), '____')
  : text

export function pickFlashcardKeyword(text) {
  const sentence = String(text || '')
  // An amount, a date or a limit makes the best card: "phạt ____/cuốn/ngày".
  const amount = sentence.match(/(?<![\p{L}\p{N}.,])(?:\d{1,3}(?:[.,]\d{3})+|\d{2,}|\d+(?:[.,]\d+)?(?=%|đ))(?:%|đ)?(?![\p{L}\p{N}])/u)
  if (amount) return amount[0]
  const words = sentence.match(/[\p{L}\p{N}-]{3,}/gu) || []
  if (!words.length) return String(text || '').split(' ')[0] || ''
  let best = ''
  let bestScore = -1
  for (let i = 0; i < words.length; i++) {
    const word = words[i]
    const lower = word.toLocaleLowerCase('vi')
    const isStop = VI_FLASHCARD_STOPWORDS.has(lower)
    // A heading typed in capitals holds no acronyms, and a word after "-" or "." only starts a sentence.
    const isShouting = [words[i - 1], words[i + 1]].some(near => near && near === near.toLocaleUpperCase('vi') && /\p{L}/u.test(near))
    const isAcronym = /^[A-Z0-9-]{2,}$/.test(word) && /[A-Z]/.test(word) && !isShouting
    const isMidCapitalized = /^\p{Lu}\p{Ll}{2,}/u.test(word) && new RegExp(`[\\p{Ll}\\p{N},] ${word}`, 'u').test(sentence)
    const hasDigit = /\d/.test(word)
    let score = Math.min(word.length, 14)
    if (isStop) score -= 20
    if (isAcronym) score += 8
    if (isMidCapitalized) score += 5
    if (hasDigit) score += 4
    if (word.length >= 5 && !isStop) score += 3
    if (score > bestScore) {
      bestScore = score
      best = word
    }
  }
  return best || words[0]
}

export default function PrivateStudy() {
  const [docs, setDocs] = useState([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [query, setQuery] = useState('')
  const [result, setResult] = useState([])
  const [mode, setMode] = useState('')
  const [ocr, setOcr] = useState(false)
  const [progress, setProgress] = useState('')
  const abortRef = useRef(null)
  useEffect(() => () => abortRef.current?.abort(), [])
  function cancelLoad() {
    if (!abortRef.current) return
    abortRef.current.abort()
    abortRef.current = null
    setBusy(false)
    setProgress('')
    setNotice('Đã dừng đọc tài liệu.')
  }
  async function load(e) {
    const files = Array.from(e.target.files)
    e.target.value = ''
    if (!files.length) return
    if (files.length > 2) return setError('Chọn tối đa hai tệp để đối chiếu.')
    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller
    setBusy(true)
    setError('')
    setNotice('')
    setResult([])
    setDocs([])
    setQuery('')
    try {
      const results = []
      const onProgress = ocr ? (msg) => { if (!controller.signal.aborted) setProgress(msg) } : null
      for (const file of files) {
        if (controller.signal.aborted) return
        results.push(await readStudyFile(file, onProgress, controller.signal))
      }
      if (!controller.signal.aborted) setDocs(results)
    } catch (err) {
      if (!controller.signal.aborted && !err.aborted) setError(err.message)
    } finally {
      if (abortRef.current === controller) abortRef.current = null
      if (!controller.signal.aborted) {
        setBusy(false)
        setProgress('')
      }
    }
  }
  function show(type) {
    setMode(type)
    setResult(
      docs.map((doc) =>
        excerpts(doc.pages, type === 'Tìm đoạn trả lời' ? query : '', type === 'Thẻ ôn tập' ? 20 : 5),
      ),
    )
  }
  return (
    <section className="panel">
      <h2>Đọc và đối chiếu tài liệu</h2>
      <p>
        Chọn một hoặc hai tệp. Nội dung chỉ ở bộ nhớ trình duyệt và được bỏ khi rời Góc học tập. Kết quả là
        trích đoạn theo từ khóa.
      </p>
      <label className="checkbox-field">
        <input type="checkbox" checked={ocr} disabled={busy} onChange={(e) => setOcr(e.target.checked)} />
        <span>OCR tiếng Việt trên thiết bị · tối đa 10 trang quét mỗi PDF. Hãy kiểm tra lại số liệu.</span>
      </label>
      <label>
        PDF, DOCX, PPTX, TXT hoặc MD · tối đa 10 MiB mỗi tệp
        <input type="file" multiple disabled={busy} accept=".pdf,.pptx,.docx,.md,.txt" onChange={load} />
      </label>
      {busy && (
        <div className="inline-actions" role="status">
          <span>{progress || 'Đang đọc trên thiết bị…'}</span>
          <button type="button" className="secondary compact-action" onClick={cancelLoad}>Dừng đọc</button>
        </div>
      )}
      {notice && <p role="status" className="subtle">{notice}</p>}
      <ErrorNotice>{error}</ErrorNotice>
      {docs.length > 0 && (
        <>
          <p>{docs.map((d) => d.name).join(' · ')}</p>
          <form
            onSubmit={(e) => {
              e.preventDefault()
              show('Tìm đoạn trả lời')
            }}
          >
            <label>
              Câu hỏi về nội dung
              <input
                maxLength={300}
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value)
                  setResult([])
                }}
              />
            </label>
            <div className="inline-actions">
              <button className="primary" disabled={!query.trim()}>
                Tìm đoạn trả lời
              </button>
              {['Tóm tắt trích đoạn', 'Thẻ ôn tập'].map((t) => (
                <button key={t} type="button" className="secondary" onClick={() => show(t)}>
                  {t}
                </button>
              ))}
              <button
                type="button"
                className="text-button"
                onClick={() => {
                  setDocs([])
                  setResult([])
                  setQuery('')
                }}
              >
                Xóa tài liệu
              </button>
            </div>
          </form>
          <div className="study-grid">
            {result.map((rows, i) => (
              <div key={i}>
                <h3>
                  {docs[i].name} · {mode}
                </h3>
                {!rows.length && <p>Không tìm thấy đoạn liên quan.</p>}
                {rows.map((r, j) => {
                  const key = pickFlashcardKeyword(r.text)
                  return mode === 'Thẻ ôn tập' ? (
                    <details key={j}>
                      <summary>
                        {r.location} · {hideKeyword(r.text, key)}
                      </summary>
                      <p>{key}</p>
                    </details>
                  ) : (
                    <p key={j}>
                      <strong>{r.location}</strong> · {r.text}
                    </p>
                  )
                })}
              </div>
            ))}
          </div>
        </>
      )}
    </section>
  )
}
