import { useEffect, useRef, useState } from 'react'
import { api } from '../services/chatApi.js'
import { ErrorNotice, Field, Modal } from './UI.jsx'

const fields = [
  ['goal', 'Mục tiêu học tập'],
  ['major', 'Ngành học'], ['interests', 'Chủ đề quan tâm'],
  ['thesis', 'Đề tài nghiên cứu'], ['code', 'Mã đề tài'],
]

export default function ReaderMemory() {
  const [data, setData] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [confirmClear, setConfirmClear] = useState(false)
  const pending = useRef(false)
  const abortRef = useRef(null)

  useEffect(() => () => abortRef.current?.abort(), [])

  async function request(body) {
    if (pending.current) return
    pending.current = true
    const controller = new AbortController()
    abortRef.current = controller
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const saved = await api('/memory', { ...(body ? { method: 'PUT', body } : {}), signal: controller.signal })
      if (controller.signal.aborted) return
      setData(prev => ({ ...saved, favorites: saved.favorites || prev?.favorites?.filter(book => saved.favorite_ids?.includes(book.id)) || [] }))
      if (body) setNotice(saved.enabled ? 'Đã lưu trí nhớ cá nhân.' : 'Đã tắt và xóa trí nhớ cá nhân.')
    } catch (err) {
      if (!controller.signal.aborted && !err.aborted) setError(err.message)
    } finally {
      if (abortRef.current === controller) abortRef.current = null
      pending.current = false
      if (!controller.signal.aborted) setBusy(false)
    }
  }

  function save(event) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const values = Object.fromEntries(form)
    values.favorite_ids = form.getAll('favorite_ids').map(Number)
    values.expires ||= null
    for (const key of ['projects', 'pins']) values[key] = values[key].split('\n').map(line => line.trim()).filter(Boolean)
    return request({ ...values, enabled: true })
  }

  return (
    <section className="panel stack" aria-label="Trí nhớ cá nhân">
      <h2>Trí nhớ cá nhân</h2>
      <p>Mặc định tắt. Khi bạn bật, chatbot có thể dùng các mục dưới đây trong những cuộc trò chuyện mới của tài khoản này.</p>
      <p className="subtle">Trong từng cuộc trò chuyện, chatbot vẫn ghi nhận sách, cơ sở và đề tài bạn yêu cầu nhớ. Xóa hội thoại để xóa cả tóm tắt của hội thoại đó. Tắt trí nhớ cá nhân chỉ xóa hồ sơ bên dưới.</p>
      <ErrorNotice>{error}</ErrorNotice>
      {notice && <p role="status">{notice}</p>}
      {!data ? (
        <button type="button" className="secondary" disabled={busy} onClick={() => request()}>
          {busy ? 'Đang tải…' : 'Quản lý trí nhớ'}
        </button>
      ) : (
        <form className="stack" onSubmit={save}>
          <strong>{data.enabled ? 'Đang bật' : 'Đang tắt'}</strong>
          <p className="subtle">Chỉ điền thông tin muốn chia sẻ. Để trống một mục và lưu để xóa mục đó. Không nhập mật khẩu hoặc thông tin nhạy cảm.</p>
          <div className="form-grid" key={JSON.stringify(data)}>
            {fields.map(([key, label]) => (
              <Field label={label} key={key}>
                <input name={key} disabled={busy} defaultValue={data[key] || ''} maxLength={120} autoComplete="off" />
              </Field>
            ))}
            <Field label="Dùng trí nhớ đến hết ngày">
              <input type="date" name="expires" disabled={busy} defaultValue={data.expires || ''} />
            </Field>
            {[['projects','Đề tài bổ sung',6],['pins','Ghi chú đã ghim',10]].map(([name,label,count]) =>
              <Field key={name} label={label}>
                <textarea name={name} disabled={busy} rows={4} defaultValue={data[name]?.join('\n') || ''}
                  placeholder={`Mỗi dòng tối đa 120 ký tự, tối đa ${count} dòng`} />
              </Field>)}
            {data.favorites?.length > 0 && <fieldset className="memory-books">
              <legend>Sách đã ghim · bỏ chọn và lưu để xóa</legend>
              {data.favorites.map(book => <label key={book.id}><input type="checkbox" name="favorite_ids" disabled={busy} value={book.id} defaultChecked /> {book.title}</label>)}
            </fieldset>}
          </div>
          <p className="subtle">Để trống ngày nếu muốn lưu lâu dài. Sau ngày đã chọn, hồ sơ sẽ bị xóa khi được truy cập lại. Lịch sử trò chuyện vẫn được giữ.</p>
          <p>Thử hỏi “Tìm sách theo ngành của tôi”, “Mã đề tài của tôi là gì?” hoặc “Tìm sách cho đề tài số 2”.</p>
          <div className="inline-actions">
            <button className="primary" disabled={busy}>{data.enabled ? 'Lưu thay đổi' : 'Bật và lưu trí nhớ'}</button>
            {data.enabled && (
              <button
                className="secondary"
                type="button"
                disabled={busy}
                onClick={() => setConfirmClear(true)}
              >
                Tắt và xóa trí nhớ
              </button>
            )}
          </div>
        </form>
      )}
      {confirmClear && (
        <Modal
          title="Tắt và xóa trí nhớ cá nhân?"
          onClose={() => { if (!busy) setConfirmClear(false) }}
        >
          <p>Tắt và xóa toàn bộ thông tin trong hồ sơ trí nhớ cá nhân? Lịch sử trò chuyện vẫn được giữ nguyên.</p>
          <div className="form-actions">
            <button
              type="button"
              className="secondary"
              disabled={busy}
              onClick={() => setConfirmClear(false)}
            >
              Hủy
            </button>
            <button
              type="button"
              className="danger"
              disabled={busy}
              onClick={() => {
                setConfirmClear(false)
                void request({ enabled: false })
              }}
            >
              Xác nhận tắt và xóa
            </button>
          </div>
        </Modal>
      )}
    </section>
  )
}
