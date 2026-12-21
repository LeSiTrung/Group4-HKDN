import { useState } from 'react'
import { Empty, ErrorNotice, Field, Icon, Modal, Notice, Status } from './UI.jsx'
import './adminOperations.css'

export default function RenewalAdmin({ rows, busy = false, error = '', modalError, clearModalError, query, onQuery, onMutate }) {
  const serverPaginated = Boolean(rows && !Array.isArray(rows) && Array.isArray(rows.items) && onQuery)
  const [selected, setSelected] = useState(null)
  const [state, setState] = useState('')
  const [filter, setFilter] = useState(query?.state || 'all')
  const [search, setSearch] = useState(query?.q || '')
  const needle = search.trim().toLowerCase()
  const dialogError = modalError !== undefined ? modalError : error
  const allRows = Array.isArray(rows) ? rows : (Array.isArray(rows?.items) ? rows.items : [])
  const totalSummary = serverPaginated ? Number(rows.summary?.total ?? rows.total ?? allRows.length) : allRows.length
  const pendingCount = serverPaginated
    ? Number(rows.summary?.pending ?? 0)
    : allRows.filter(row => ['pending', 'uncertain'].includes(row.state)).length
  const completedCount = serverPaginated
    ? Number(rows.summary?.completed ?? Math.max(0, totalSummary - pendingCount))
    : allRows.length - pendingCount
  const filteredRows = serverPaginated
    ? allRows
    : allRows.filter(row => {
      if (needle.startsWith('#')) {
        if (needle !== `#${row.user_id}`) return false
      } else if (needle && ![row.idempotency_key, row.loan_id].some(value => String(value ?? '').toLowerCase().includes(needle))) return false
      if (filter === 'pending') return ['pending', 'uncertain'].includes(row.state)
      if (filter === 'completed') return !['pending', 'uncertain'].includes(row.state)
      return true
    })
  const currentPage = serverPaginated ? Number(rows.page || query?.page || 1) : 1
  const totalFiltered = serverPaginated ? Number(rows.total ?? filteredRows.length) : filteredRows.length
  const pages = serverPaginated ? Math.max(1, Math.ceil(totalFiltered / Number(rows.page_size || 20))) : 1

  function applyFilter(next) {
    setFilter(next)
    if (serverPaginated) onQuery({ state: next, q: search.trim(), page: 1 })
  }

  function applySearch(next) {
    setSearch(next)
    if (serverPaginated) onQuery({ state: filter, q: next.trim(), page: 1 })
  }

  function openReconcile(row) {
    clearModalError?.()
    setSelected(row)
    setState('')
  }

  function closeReconcile() {
    if (busy) return
    clearModalError?.()
    setSelected(null)
  }

  async function reconcile(event) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const body = { state, confirmation: form.get('confirmation') === 'on', reference: form.get('reference') }
    if (state === 'succeeded') body.due_date = form.get('due_date')
    const result = await onMutate(`renewals/${encodeURIComponent(selected.idempotency_key)}/reconcile`, {
      body,
      message: 'Đã ghi nhận kết quả đối soát và tham chiếu kiểm tra.',
      inModal: true,
    })
    if (result) {
      clearModalError?.()
      setSelected(null)
    }
  }

  return (
    <>
      {rows && (
        <div className="kpi-grid renewal-kpi-grid">
          <article className="panel kpi-card">
            <span className="kpi-label">Tổng yêu cầu</span>
            <strong className="kpi-value">{totalSummary}</strong>
            <small className="subtle">Đã ghi nhận từ thư viện</small>
          </article>
          <article className={`panel kpi-card ${pendingCount > 0 ? 'kpi-warn' : ''}`}>
            <span className="kpi-label">Chờ đối soát</span>
            <strong className="kpi-value">{pendingCount}</strong>
            <small className="subtle">Cần xác minh kết quả thực tế</small>
          </article>
          <article className="panel kpi-card">
            <span className="kpi-label">Đã kết thúc</span>
            <strong className="kpi-value">{completedCount}</strong>
            <small className="subtle">Hoàn tất đối soát</small>
          </article>
        </div>
      )}
      <Notice>Chỉ đối soát sau khi xác minh kết quả thực tế với thư viện; thao tác tại đây không gửi lại giao dịch gia hạn.</Notice>
      {rows && totalSummary > 0 && (
        <div className="inline-actions admin-pills" role="group" aria-label="Lọc trạng thái gia hạn">
          {[
            ['all', `Tất cả (${totalSummary})`],
            ['pending', `Chờ đối soát (${pendingCount})`],
            ['completed', `Đã kết thúc (${completedCount})`],
          ].map(([key, label]) => (
            <button
              key={key}
              type="button"
              className={`pill-button ${filter === key ? 'active' : ''}`}
              aria-pressed={filter === key}
              onClick={() => applyFilter(key)}
            >
              {label}
            </button>
          ))}
        </div>
      )}
      {totalSummary > 0 && <div className="ops-summary">
        <label className="input-with-icon">
          <Icon name="search" />
          <input type="search" value={search} onChange={event => applySearch(event.target.value)} aria-label="Tìm yêu cầu gia hạn" placeholder="Mã yêu cầu, khoản mượn hoặc #ID bạn đọc…" />
        </label>
        <span role="status">{totalFiltered} kết quả trong {totalSummary} yêu cầu</span>
        {(filter !== 'all' || search) && <button type="button" className="text-button" onClick={() => {
          setFilter('all'); setSearch('')
          if (serverPaginated) onQuery({ state: 'all', q: '', page: 1 })
        }}>Đặt lại</button>}
      </div>}
      {rows && (filteredRows.length ? (
        <div className="panel table-wrap mobile-records ops-table" role="region" aria-label="Bảng yêu cầu gia hạn và trạng thái đối soát" tabIndex={0}>
          <table>
            <caption className="sr-only">Yêu cầu gia hạn và trạng thái đối soát</caption>
            <thead><tr><th scope="col">Yêu cầu</th><th scope="col">Bạn đọc / khoản mượn</th><th scope="col">Kết quả</th><th scope="col">Thao tác</th></tr></thead>
            <tbody>
              {filteredRows.map(row => (
                <tr key={row.idempotency_key}>
                  <td><code className="renewal-key">{row.idempotency_key}</code></td>
                  <td><strong>Bạn đọc #{row.user_id}</strong><small className="block">Khoản mượn: {row.loan_id}</small></td>
                  <td><Status value={row.state} />{row.result?.due_date && <small className="block">Hạn trả: {row.result.due_date}</small>}</td>
                  <td>{['pending', 'uncertain'].includes(row.state) ? <button type="button" className="secondary" disabled={busy} onClick={() => openReconcile(row)}>Đối soát</button> : <small className="subtle">Đã kết thúc</small>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : totalSummary ? (
        <div className="panel empty-panel">
          <Empty icon="search" title="Không có yêu cầu phù hợp">Thử mã khác hoặc đặt lại bộ lọc.</Empty>
        </div>
      ) : (
        <div className="panel empty-panel">
          <Empty icon="check" title="Chưa có yêu cầu gia hạn">Các giao dịch được thư viện ghi nhận sẽ xuất hiện tại đây để theo dõi kết quả.</Empty>
        </div>
      ))}
      {serverPaginated && pages > 1 && (
        <nav className="pagination" aria-label="Phân trang yêu cầu gia hạn">
          <button type="button" className="secondary" disabled={busy || currentPage <= 1} onClick={() => onQuery({ ...(query || {}), page: currentPage - 1 })}>Trang trước</button>
          <span aria-live="polite">Trang {currentPage} / {pages}</span>
          <button type="button" className="secondary" disabled={busy || currentPage >= pages} onClick={() => onQuery({ ...(query || {}), page: currentPage + 1 })}>Trang sau</button>
        </nav>
      )}
      {selected && (
        <Modal title="Ghi nhận đối soát gia hạn" onClose={closeReconcile}>
          <p>Khoản mượn <strong>{selected.loan_id}</strong> của bạn đọc #{selected.user_id}.</p>
          <Notice>Không chọn thành công nếu chưa có xác nhận thực tế và hạn trả mới từ thư viện. Không dùng câu trả lời chatbot làm bằng chứng đối soát.</Notice>
          <form className="stack" key={selected.idempotency_key} onSubmit={reconcile}>
            <Field label="Kết quả đã xác nhận">
              <select value={state} onChange={event => setState(event.target.value)} required>
                <option value="" disabled>Chọn sau khi đối soát</option>
                <option value="succeeded">Thư viện xác nhận gia hạn thành công</option>
                <option value="failed">Thư viện xác nhận không gia hạn</option>
              </select>
            </Field>
            <Field label="Hạn trả được thư viện xác nhận"><input name="due_date" type="date" required={state === 'succeeded'} disabled={state !== 'succeeded'} /></Field>
            <Field label="Tham chiếu đối soát" hint="Ghi mã phản hồi hoặc đầu mối, thời gian kiểm tra; không nhập mật khẩu hay mã truy cập."><textarea name="reference" rows={3} required maxLength={500} /></Field>
            <label className="checkbox-field"><input key={state} name="confirmation" type="checkbox" required /><span>Tôi đã kiểm tra kết quả thực tế với thư viện và chịu trách nhiệm về thông tin đối soát.</span></label>
            <ErrorNotice>{dialogError}</ErrorNotice>
            <div className="form-actions">
              <button type="button" className="secondary" disabled={busy} onClick={closeReconcile}>Hủy</button>
              <button className="primary" disabled={busy || !state}>{busy ? 'Đang ghi nhận…' : 'Ghi nhận kết quả đối soát'}</button>
            </div>
          </form>
        </Modal>
      )}
    </>
  )
}
