import { useCallback, useEffect, useRef, useState } from 'react'
import { api, downloadApiFile } from '../services/chatApi.js'
import { downloadBlob, localTodayIso } from '../utils/download.js'
import { safeFormula } from '../utils/formula.js'
import { displayDate, Empty, ErrorNotice, Field, Icon, Modal, Notice } from './UI.jsx'
import './adminOperations.css'

const STATUS_FILTERS = [
  { id: 'all', label: 'Tất cả' },
  { id: 'active', label: 'Đang hoạt động' },
  { id: 'reserved', label: 'Đã đăng ký' },
  { id: 'checked_out', label: 'Đang mượn' },
  { id: 'overdue', label: 'Quá hạn' },
  { id: 'returned', label: 'Đã trả' },
  { id: 'cancelled', label: 'Đã hủy' },
]

const ACTION_META = {
  checkout: { label: 'Xác nhận nhận sách', title: 'Xác nhận bạn đọc đã nhận sách', notice: 'Đã ghi nhận bạn đọc nhận sách.' },
  renew: { label: 'Gia hạn', title: 'Gia hạn khoản mượn', notice: 'Đã gia hạn khoản mượn.' },
  return: { label: 'Xác nhận trả sách', title: 'Xác nhận bạn đọc đã trả sách', notice: 'Đã ghi nhận trả sách.' },
  cancel: { label: 'Hủy đăng ký', title: 'Hủy phiếu đăng ký mượn', notice: 'Đã hủy phiếu đăng ký mượn.' },
}

export default function CirculationAdmin({ refreshVersion = 0 }) {
  const [data, setData] = useState(null)
  const [statusFilter, setStatusFilter] = useState('all')
  const [queryInput, setQueryInput] = useState('')
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(1)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [pendingAction, setPendingAction] = useState(null)
  const [stockEdit, setStockEdit] = useState(null)
  const [stockValue, setStockValue] = useState('3')
  const [stockError, setStockError] = useState('')
  const [refreshTick, setRefreshTick] = useState(0)
  const mounted = useRef(true)
  const pending = useRef(false)

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  const load = useCallback(async (signal) => {
    setBusy(true)
    try {
      const qs = new URLSearchParams({
        status: statusFilter,
        page: String(page),
        page_size: '20',
        ...(query ? { q: query } : {}),
      })
      const payload = await api(`/admin/circulation/loans?${qs}`, { signal })
      if (mounted.current && !signal.aborted) {
        setData(payload)
        setError('')
      }
    } catch (err) {
      if (mounted.current && !signal.aborted && !err.aborted) {
        setData(null)
        setError(err.message)
      }
    } finally {
      if (mounted.current && !signal.aborted) setBusy(false)
    }
  }, [statusFilter, page, query])

  useEffect(() => {
    const controller = new AbortController()
    void load(controller.signal)
    return () => controller.abort()
  }, [load, refreshTick, refreshVersion])

  async function runAction() {
    if (pending.current || !pendingAction) return
    pending.current = true
    setBusy(true); setError(''); setNotice('')
    const { loan, action } = pendingAction
    try {
      await api(`/admin/circulation/loans/${loan.id}/${action}`, { method: 'POST' })
      if (!mounted.current) return
      setPendingAction(null)
      setNotice(ACTION_META[action].notice)
      setRefreshTick(v => v + 1)
    } catch (err) {
      if (mounted.current) {
        setPendingAction(null)
        setError(err.message)
      }
    } finally {
      pending.current = false
      if (mounted.current) setBusy(false)
    }
  }

  async function saveStock(event) {
    event.preventDefault()
    if (pending.current || !stockEdit) return
    const parsed = Number(stockValue)
    if (!stockValue.trim() || !Number.isInteger(parsed) || parsed < 0 || parsed > 999) {
      setStockError('Số bản phải nằm trong khoảng từ 0 đến 999.')
      return
    }
    pending.current = true
    setBusy(true); setStockError(''); setNotice('')
    try {
      await api(`/admin/circulation/books/${stockEdit.bookId}/stock`, {
        method: 'PUT',
        body: { total_copies: parsed },
      })
      if (!mounted.current) return
      setStockEdit(null)
      setNotice(`Đã cập nhật số bản của “${stockEdit.title}” thành ${parsed}.`)
      setRefreshTick(v => v + 1)
    } catch (err) {
      if (mounted.current) setStockError(err.message)
    } finally {
      pending.current = false
      if (mounted.current) setBusy(false)
    }
  }

  const summary = data?.summary || { reserved: '—', checked_out: '—', overdue: '—', returned: '—' }
  const currentPage = data?.page ?? page
  const items = data?.items || []
  const total = data?.total || 0
  const pages = Math.max(1, Math.ceil(total / (data?.page_size || 20)))

  const [exportingCsv, setExportingCsv] = useState(false)

  async function exportLoansCsv() {
    if (!total || exportingCsv) return
    if (items.length >= total && items.length > 0) {
      const escape = value => `"${safeFormula(value).replace(/"/g, '""')}"`
      const header = ['MaPhieu', 'TrangThai', 'QuaHan', 'TenSach', 'BanDoc', 'Email', 'HanTra', 'NgayTra'].join(',')
      const lines = items.map(loan => [
        loan.id,
        loan.status,
        loan.overdue ? `Quá hạn ${loan.days_overdue} ngày` : '',
        loan.book?.title || `Tài liệu #${loan.book_id}`,
        loan.reader?.name || `#${loan.user_id}`,
        loan.reader?.email || '',
        loan.due_date || '',
        loan.returned_at || '',
      ].map(escape).join(','))
      downloadBlob(
        new Blob([`\uFEFF${header}\n${lines.join('\n')}\n`], { type: 'text/csv;charset=utf-8' }),
        `uth-muon-tra-${localTodayIso()}.csv`,
      )
      return
    }
    setExportingCsv(true)
    setError('')
    try {
      const qs = new URLSearchParams({ status: statusFilter, ...(query ? { q: query } : {}) })
      await downloadApiFile(`/admin/circulation/loans/export?${qs}`, `uth-muon-tra-${localTodayIso()}.csv`)
      if (mounted.current) setNotice('Đã xuất toàn bộ danh sách mượn trả theo bộ lọc ra tệp CSV.')
    } catch (err) {
      if (mounted.current) setError(err.message)
    } finally {
      if (mounted.current) setExportingCsv(false)
    }
  }

  return (
    <div className="stack">
      <div className="kpi-grid circulation-kpi-grid">
        <button
          type="button"
          aria-pressed={statusFilter === 'reserved'}
          className={`panel kpi-card kpi-interactive ${statusFilter === 'reserved' ? 'is-selected-kpi' : ''}`}
          onClick={() => { setStatusFilter(statusFilter === 'reserved' ? 'all' : 'reserved'); setPage(1) }}
        >
          <span className="kpi-label">Đang đăng ký</span>
          <strong className="kpi-value">{summary.reserved}</strong>
          <small className="subtle">Chờ bạn đọc nhận sách</small>
        </button>
        <button
          type="button"
          aria-pressed={statusFilter === 'checked_out'}
          className={`panel kpi-card kpi-interactive ${statusFilter === 'checked_out' ? 'is-selected-kpi' : ''}`}
          onClick={() => { setStatusFilter(statusFilter === 'checked_out' ? 'all' : 'checked_out'); setPage(1) }}
        >
          <span className="kpi-label">Đang mượn</span>
          <strong className="kpi-value">{summary.checked_out}</strong>
          <small className="subtle">Đang lưu hành</small>
        </button>
        <button
          type="button"
          aria-pressed={statusFilter === 'overdue'}
          className={`panel kpi-card kpi-interactive ${summary.overdue > 0 ? 'kpi-warn' : ''} ${statusFilter === 'overdue' ? 'is-selected-kpi' : ''}`}
          onClick={() => { setStatusFilter(statusFilter === 'overdue' ? 'all' : 'overdue'); setPage(1) }}
        >
          <span className="kpi-label">Quá hạn</span>
          <strong className={`kpi-value ${summary.overdue > 0 ? 'destructive-text' : ''}`}>{summary.overdue}</strong>
          <small className="subtle">Cần nhắc trả sách</small>
        </button>
        <button
          type="button"
          aria-pressed={statusFilter === 'returned'}
          className={`panel kpi-card kpi-interactive ${statusFilter === 'returned' ? 'is-selected-kpi' : ''}`}
          onClick={() => { setStatusFilter(statusFilter === 'returned' ? 'all' : 'returned'); setPage(1) }}
        >
          <span className="kpi-label">Đã trả</span>
          <strong className="kpi-value">{summary.returned}</strong>
          <small className="subtle">Hoàn tất lưu thông</small>
        </button>
      </div>

      <form
        className="panel inline-actions circulation-toolbar"
        onSubmit={event => {
          event.preventDefault()
          setPage(1)
          setQuery(queryInput.trim())
        }}
      >
        <input
          type="search"
          aria-label="Tìm theo tên sách hoặc bạn đọc"
          placeholder="Tìm theo tên sách, tác giả, tên hoặc email bạn đọc…"
          maxLength={200}
          value={queryInput}
          onChange={event => setQueryInput(event.target.value)}
        />
        <button type="submit" className="primary" disabled={busy}>Tìm kiếm</button>
        {(query || queryInput || statusFilter !== 'all') && (
          <button
            type="button"
            className="secondary"
            onClick={() => { setQueryInput(''); setQuery(''); setStatusFilter('all'); setPage(1) }}
          >
            Đặt lại
          </button>
        )}
        {total > 0 && (
          <button type="button" className="secondary" disabled={busy || exportingCsv} onClick={exportLoansCsv}>
            <Icon name="download" size={15} /> {exportingCsv ? 'Đang xuất…' : 'Xuất CSV toàn bộ'}
          </button>
        )}
      </form>

      <div className="inline-actions admin-pills" role="group" aria-label="Lọc trạng thái mượn trả">
        {STATUS_FILTERS.map(filter => (
          <button
            key={filter.id}
            type="button"
            aria-pressed={statusFilter === filter.id}
            className={statusFilter === filter.id ? 'pill-button active' : 'pill-button'}
            onClick={() => { setStatusFilter(filter.id); setPage(1) }}
          >
            {filter.label}
          </button>
        ))}
      </div>

      <ErrorNotice>{error}</ErrorNotice>
      {notice && <div className="notice success-notice" role="status"><Icon name="check" /><span>{notice}</span></div>}

      {busy && !data && !pendingAction && !stockEdit && <div className="loading-state" role="status">Đang tải danh sách mượn trả…</div>}
      {data && <div className="ops-summary" role="status">
        <span>{total.toLocaleString('vi')} phiếu{query && ` khớp “${query}”`}{busy ? ' · Đang cập nhật…' : ''}</span>
        <span>Thống kê phía trên áp dụng cho toàn bộ kho</span>
      </div>}

      {data && items.length === 0 && (
        <div className="panel">
          {query || statusFilter !== 'all'
            ? <Empty icon="search" title="Không có phiếu phù hợp">Thử từ khóa khác hoặc đặt lại bộ lọc.</Empty>
            : <Empty icon="book" title="Chưa có phiếu mượn trả nào">Các yêu cầu đăng ký, nhận sách, gia hạn và trả sách của bạn đọc sẽ hiển thị tại đây.</Empty>}
        </div>
      )}

      <div className={`results-list ${busy ? 'is-refreshing' : ''}`} aria-busy={busy}>
        {items.map(loan => {
          const tone = loan.overdue
            ? 'warning'
            : loan.status === 'checked_out' || loan.status === 'returned'
              ? 'success'
              : loan.status === 'reserved'
                ? 'warning'
                : ''
          const statusLabel = loan.overdue
            ? `Quá hạn ${loan.days_overdue} ngày`
            : loan.status === 'reserved'
              ? 'Đã đăng ký'
              : loan.status === 'checked_out'
                ? 'Đang mượn'
                : loan.status === 'returned'
                  ? 'Đã trả'
                  : 'Đã hủy'
          return (
            <article className="panel circulation-admin-card" key={loan.id}>
              <div className="circulation-card-main">
                <div className="inline-actions">
                  <span className={`badge ${tone}`}>{statusLabel}</span>
                  {loan.renewed && <span className="badge">Đã gia hạn</span>}
                  {loan.stock && (
                    <span className="badge">Kho: còn {loan.stock.available}/{loan.stock.total_copies} bản</span>
                  )}
                </div>
                <h3>{loan.book?.title || `Tài liệu #${loan.book_id}`}</h3>
                <p className="subtle">
                  Bạn đọc: <strong>{loan.reader?.name || `#${loan.user_id}`}</strong>
                  {loan.reader?.email ? ` (${loan.reader.email})` : ''}
                </p>
                <p className="subtle">
                  Mã phiếu #{loan.id}
                  {loan.due_date ? ` · Hạn trả ${displayDate(loan.due_date)}` : ''}
                  {loan.returned_at ? ` · Hoàn tất ${displayDate(loan.returned_at)}` : ''}
                </p>
              </div>
              <div className="inline-actions">
                {loan.can_checkout && (
                  <button type="button" className="primary" disabled={busy} onClick={() => setPendingAction({ loan, action: 'checkout' })}>
                    Xác nhận nhận sách
                  </button>
                )}
                {loan.can_renew && (
                  <button type="button" className="secondary" disabled={busy} onClick={() => setPendingAction({ loan, action: 'renew' })}>
                    Gia hạn
                  </button>
                )}
                {loan.can_return && (
                  <button type="button" className="primary" disabled={busy} onClick={() => setPendingAction({ loan, action: 'return' })}>
                    Xác nhận trả sách
                  </button>
                )}
                {loan.can_cancel && (
                  <button type="button" className="secondary" disabled={busy} onClick={() => setPendingAction({ loan, action: 'cancel' })}>
                    Hủy đăng ký
                  </button>
                )}
                <button
                  type="button"
                  className="secondary"
                  disabled={busy}
                  onClick={() => {
                    setStockError('')
                    setStockEdit({
                      bookId: loan.book_id,
                      title: loan.book?.title || `Tài liệu #${loan.book_id}`,
                      activeLoans: Number(loan.stock?.active_loans || 0),
                    })
                    setStockValue(String(loan.stock?.total_copies ?? 3))
                  }}
                >
                  Chỉnh số bản
                </button>
              </div>
            </article>
          )
        })}
      </div>

      {pages > 1 && (
        <nav className="pagination" aria-label="Phân trang mượn trả">
          <button type="button" className="secondary" disabled={busy || currentPage <= 1} onClick={() => setPage(currentPage - 1)}>Trang trước</button>
          <span aria-live="polite">Trang {currentPage} / {pages}</span>
          <button type="button" className="secondary" disabled={busy || currentPage >= pages} onClick={() => setPage(currentPage + 1)}>Trang sau</button>
        </nav>
      )}

      {pendingAction && (
        <Modal title={ACTION_META[pendingAction.action].title} onClose={() => { if (!busy) setPendingAction(null) }}>
          <p><strong>{pendingAction.loan.book?.title}</strong></p>
          <p className="subtle">Mã phiếu #{pendingAction.loan.id}{pendingAction.loan.due_date && ` · Hạn trả ${displayDate(pendingAction.loan.due_date)}`}</p>
          <p>Bạn đọc: {pendingAction.loan.reader?.name} ({pendingAction.loan.reader?.email})</p>
          <div className="form-actions">
            <button type="button" className="secondary" disabled={busy} onClick={() => setPendingAction(null)}>Quay lại</button>
            <button type="button" className="primary" disabled={busy} onClick={runAction}>
              {busy ? 'Đang xử lý…' : ACTION_META[pendingAction.action].label}
            </button>
          </div>
        </Modal>
      )}

      {stockEdit && (
        <Modal title="Cập nhật số bản tài liệu giấy" onClose={() => { if (!busy) { setStockError(''); setStockEdit(null) } }}>
          <form className="stack" onSubmit={saveStock}>
            <p><strong>{stockEdit.title}</strong></p>
            {stockEdit.activeLoans > 0 && (
              <Notice>Hiện có {stockEdit.activeLoans} bản đang mượn/đăng ký. Tổng số bản tối thiểu là {stockEdit.activeLoans}.</Notice>
            )}
            <Field label="Tổng số bản giấy trong kho" hint="Nhập từ 0 đến 999 bản.">
              <input
                type="number"
                min={stockEdit.activeLoans || 0}
                max={999}
                value={stockValue}
                onChange={event => setStockValue(event.target.value)}
                required
              />
            </Field>
            <ErrorNotice>{stockError}</ErrorNotice>
            <div className="form-actions">
              <button type="button" className="secondary" disabled={busy} onClick={() => { setStockError(''); setStockEdit(null) }}>Hủy</button>
              <button type="submit" className="primary" disabled={busy}>{busy ? 'Đang lưu…' : 'Lưu số bản'}</button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  )
}
