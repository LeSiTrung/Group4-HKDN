import { useState } from 'react'
import { api } from '../services/chatApi.js'
import { ErrorNotice, Field } from './UI.jsx'

const fields = [
  ['major', 'Ngành học'], ['interests', 'Chủ đề quan tâm'],
  ['thesis', 'Đề tài nghiên cứu'], ['code', 'Mã đề tài'],
]

export default function ReaderMemory() {
  const [data, setData] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  async function request(body) {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const saved = await api('/memory', body ? { method: 'PUT', body } : {})
      setData(saved)
      if (body) setNotice(saved.enabled ? 'Đã lưu trí nhớ cá nhân.' : 'Đã tắt và xóa trí nhớ cá nhân.')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  function save(event) {
    event.preventDefault()
    const values = Object.fromEntries(new FormData(event.currentTarget))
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
          </div>
          <p>Thử hỏi “Tìm sách theo ngành của tôi” hoặc “Mã đề tài của tôi là gì?”</p>
          <div className="inline-actions">
            <button className="primary" disabled={busy}>{data.enabled ? 'Lưu thay đổi' : 'Bật và lưu trí nhớ'}</button>
            {data.enabled && <button className="secondary" type="button" disabled={busy} onClick={() => {
              if (window.confirm('Tắt và xóa toàn bộ thông tin trong hồ sơ trí nhớ cá nhân?')) request({ enabled: false })
            }}>Tắt và xóa trí nhớ</button>}
          </div>
        </form>
      )}
    </section>
  )
}
