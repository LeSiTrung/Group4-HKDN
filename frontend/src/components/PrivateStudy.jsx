import { useEffect, useRef, useState } from 'react'
import { excerpts, readStudyFile } from '../utils/studyText.js'

export default function PrivateStudy() {
  const [docs, setDocs] = useState([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [query, setQuery] = useState('')
  const [result, setResult] = useState([])
  const [mode, setMode] = useState('')
  const [ocr, setOcr] = useState(false)
  const [progress, setProgress] = useState('')
  const abortRef = useRef(null)
  useEffect(() => () => abortRef.current?.abort(), [])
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
      {busy && <p role="status">{progress || 'Đang đọc trên thiết bị…'}</p>}
      {error && <p role="alert">{error}</p>}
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
                  const key = r.text.match(/[\p{L}]{4,}/u)?.[0] || r.text.split(' ')[0]
                  return mode === 'Thẻ ôn tập' ? (
                    <details key={j}>
                      <summary>
                        {r.location} · {r.text.replaceAll(key, '____')}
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
