import { useEffect, useRef, useState } from 'react'
import { api } from '../services/chatApi.js'
import { displayDate, Empty, ErrorNotice, ExternalLink, Modal, Notice } from './UI.jsx'

const labels = { subjects: 'Từ khóa', summary: 'Tóm tắt từ nguồn' }

function existingFieldText(book, field) {
  if (field === 'subjects') return book?.subjects?.trim() || 'Chưa có từ khóa trên biểu ghi.'
  if (field === 'summary') return book?.description?.trim() || 'Chưa có mô tả trên biểu ghi.'
  return 'Chưa có dữ liệu.'
}

export default function IndexingReview({ book, busy, error, onClearError, onMutate, onClose }) {
  const [preview, setPreview] = useState(null)
  const [loadError, setLoadError] = useState('')
  const [version, setVersion] = useState(0)
  const [fields, setFields] = useState([])
  const pending = useRef(false)
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  useEffect(() => {
    let ignore = false
    const controller = new AbortController()
    setPreview(null); setLoadError(''); setFields([])
    api(`/admin/books/${book.id}/indexing`, { signal: controller.signal })
      .then(data => { if (!ignore) setPreview(data) })
      .catch(err => { if (!ignore && !err.aborted) setLoadError(err.message) })
    return () => { ignore = true; controller.abort() }
  }, [book.id, version])

  async function approve(event) {
    event.preventDefault()
    if (pending.current || busy || !preview || !fields.length) return
    pending.current = true
    try {
      const saved = await onMutate(`books/${book.id}/indexing`, {
        body: { revision: preview.revision, fields },
        message: 'Đã duyệt và ghép thông tin từ nguồn vào biểu ghi.',
        inModal: true,
      })
      if (saved && mounted.current) onClose()
    } finally {
      pending.current = false
    }
  }

  const allFields = preview?.suggestions?.map(s => s.field) || []
  const allSelected = allFields.length > 0 && allFields.every(f => fields.includes(f))

  function toggleAll() {
    setFields(allSelected ? [] : allFields)
  }

  return (
    <Modal title="Duyệt gợi ý biên mục" onClose={() => { if (!busy) onClose() }}>
      <h3>{book.title}</h3>
      <Notice>Gợi ý lấy từ thông tin đã có trong nguồn. Chọn từng mục sau khi đối chiếu. Nội dung được ghép vào biểu ghi khi bạn duyệt, giữ nguyên trạng thái xuất bản.</Notice>
      <ErrorNotice>{loadError || error}</ErrorNotice>
      {!preview && !loadError && <p role="status">Đang đọc thông tin nguồn…</p>}
      {preview && (
        <form className="stack" onSubmit={approve}>
          <div className="inline-actions space-between">
            <ExternalLink href={preview.source_url} fallback={null}>Đối chiếu nguồn</ExternalLink>
            {allFields.length > 1 && (
              <button type="button" className="text-button" disabled={busy} onClick={toggleAll}>
                {allSelected ? 'Bỏ chọn tất cả' : 'Chọn tất cả'}
              </button>
            )}
          </div>
          {preview.classification && <p>Mã phân loại DDC trong nguồn · {preview.classification} · Đối chiếu {displayDate(preview.checked_at)}</p>}
          {preview.suggestions.length ? preview.suggestions.map(suggestion => (
            <div className="panel stack" key={suggestion.field}>
              <label className="checkbox-field">
                <input
                  type="checkbox"
                  disabled={busy}
                  checked={fields.includes(suggestion.field)}
                  onChange={({ target: { checked } }) => setFields(current => checked ? [...current, suggestion.field] : current.filter(field => field !== suggestion.field))}
                />
                <strong>{labels[suggestion.field]}</strong>
              </label>
              <div className="diff-grid">
                <div className="diff-pane">
                  <span className="eyebrow">HIỆN TẠI</span>
                  <p className="subtle">{existingFieldText(book, suggestion.field)}</p>
                </div>
                <div className="diff-pane diff-proposed">
                  <span className="eyebrow">ĐỀ XUẤT TỪ BIÊN MỤC</span>
                  <p>{suggestion.value}</p>
                </div>
              </div>
              <small>{suggestion.source_field} · Đối chiếu {displayDate(suggestion.checked_at)}</small>
            </div>
          )) : <Empty title="Chưa có gợi ý mới từ nguồn">Kiểm tra hoặc bổ sung thông tin nguồn trước khi biên mục.</Empty>}
          <button className="primary" disabled={busy || !fields.length}>{busy ? 'Đang lưu…' : 'Duyệt và ghép vào biểu ghi'}</button>
        </form>
      )}
      <div className="form-actions">
        <button className="secondary" disabled={busy || (!preview && !loadError)} onClick={() => { onClearError?.(); setVersion(current => current + 1) }}>Đọc lại nguồn</button>
        <button className="secondary" disabled={busy} onClick={onClose}>Đóng</button>
      </div>
    </Modal>
  )
}
