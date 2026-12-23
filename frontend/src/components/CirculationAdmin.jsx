import { useCallback, useEffect, useRef, useState } from 'react'
import { api, downloadApiFile } from '../services/chatApi.js'
import { downloadBlob, localTodayIso } from '../utils/download.js'
import { safeFormula } from '../utils/formula.js'
import { feeIsOwed, feeText, formatVnd, loanBadge } from '../utils/loans.js'
import FeePayments from './FeePayments.jsx'
import { displayDate, Empty, ErrorNotice, Field, Icon, Modal, Notice } from './UI.jsx'
import './adminOperations.css'

const STATUS_FILTERS = [
  { id: 'all', label: 'Tất cả' },
  { id: 'active', label: 'Đang hoạt động' },
  { id: 'reserved', label: 'Đã đăng ký' },
  { id: 'checked_out', label: 'Đang mượn' },
  { id: 'overdue', label: 'Quá hạn' },
  { id: 'unpaid_fee', label: 'Chưa đóng phí' },
  { id: 'returned', label: 'Đã trả' },
  { id: 'cancelled', label: 'Đã hủy' },
]
const FEE_STATUS = { accruing: 'Đang tính', unpaid: 'Chưa đóng', paid: 'Đã đóng', waived: 'Đã miễn' }

const ACTION_META = {
  checkout: { label: 'Xác nhận nhận sách', title: 'Xác nhận bạn đọc đã nhận sách', notice: 'Đã ghi nhận bạn đọc nhận sách.' },
  renew: { label: 'Gia hạn', title: 'Gia hạn khoản mượn', notice: 'Đã gia hạn khoản mượn.' },
  return: { label: 'Xác nhận trả sách', title: 'Xác nhận bạn đọc đã trả sách', notice: 'Đã ghi nhận trả sách.' },
  cancel: { label: 'Hủy đăng ký', title: 'Hủy phiếu đăng ký mượn', notice: 'Đã hủy phiếu đăng ký mượn.' },
  paid: { label: 'Xác nhận đã thu', title: 'Thu phí trễ hạn', notice: 'Đã ghi nhận thu phí trễ hạn.' },
  waived: { label: 'Miễn phí trễ hạn', title: 'Miễn phí trễ hạn', notice: 'Đã miễn phí trễ hạn.' },
}

export default function CirculationAdmin({ refreshVersion = 0, initialFilter = 'all' }) {
  const [data, setData] = useState(null)
  const [statusFilter, setStatusFilter] = useState(initialFilter)
  const [queryInput, setQueryInput] = useState('')
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(1)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [pendingAction, setPendingAction] = useState(null)
  const [waiveReason, setWaiveReason] = useState('')
  const [actionError, setActionError] = useState('')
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

  function openAction(loan, action) {
    setWaiveReason(''); setActionError('')
    setPendingAction({ loan, action })
  }

  async function runAction(event) {
    event?.preventDefault()
    if (pending.current || !pendingAction) return
    const { loan, action } = pendingAction
    const settling = action === 'paid' || action === 'waived'
    if (action === 'waived' && !waiveReason.trim()) {
      setActionError('Hãy ghi lý do miễn phí để đối chiếu sau này.')
      return
    }
    pending.current = true
    setBusy(true); setError(''); setNotice(''); setActionError('')
    try {
      const payload = settling
        ? await api(`/admin/circulation/loans/${loan.id}/fee`, { method: 'POST', body: { outcome: action, note: waiveReason.trim() } })
        : await api(`/admin/circulation/loans/${loan.id}/${action}`, { method: 'POST' })
      if (!mounted.current) return
      setPendingAction(null)
      setNotice(ACTION_META[action].notice)
      // A late return leaves a fee to collect while the reader is still at the desk.
      if (action === 'return' && payload?.loan?.can_settle_fee) openAction({ ...loan, ...payload.loan }, 'paid')
      setRefreshTick(v => v + 1)
    } catch (err) {
      if (mounted.current && settling) setActionError(err.message)
      else if (mounted.current) {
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
  const unpaid = data?.fees?.unpaid
  const currentPage = data?.page ?? page
  const items = data?.items || []
  const total = data?.total || 0
  const pages = Math.max(1, Math.ceil(total / (data?.page_size || 20)))

  const [exportingCsv, setExportingCsv] = useState(false)

  async function exportLoansCsv() {
    if (!total || exportingCsv) return
    if (items.length >= total && items.length > 0) {
      const escape = value => `"${safeFormula(value).replace(/"/g, '""')}"`
      const header = ['MaPhieu', 'TrangThai', 'QuaHan', 'TenSach', 'BanDoc', 'Email', 'HanTra', 'NgayTra', 'PhiTreHan', 'TrangThaiPhi', 'GhiChuPhi'].join(',')
      const lines = items.map(loan => [
        loan.id,
        loan.status,
        loan.overdue ? `Quá hạn ${loan.days_overdue} ngày` : '',
        loan.book?.title || `Tài liệu #${loan.book_id}`,
        loan.reader?.name || `#${loan.user_id}`,
        loan.reader?.email || '',
        loan.due_date || '',
        loan.returned_at || '',
        loan.fee?.amount || '',
        loan.fee ? FEE_STATUS[loan.fee.status] : '',
        loan.fee_note || '',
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
          aria-pressed={statusFilter === 'unpaid_fee'}
          className={`panel kpi-card kpi-interactive ${unpaid?.count > 0 ? 'kpi-warn' : ''} ${statusFilter === 'unpaid_fee' ? 'is-selected-kpi' : ''}`}
          onClick={() => { setStatusFilter(statusFilter === 'unpaid_fee' ? 'all' : 'unpaid_fee'); setPage(1) }}
        >
          <span className="kpi-label">Phí chưa thu</span>
          <strong className="kpi-value">{unpaid ? formatVnd(unpaid.amount) : '—'}</strong>
          <small className="subtle">{unpaid ? `${unpaid.count} phiếu · đã thu ${formatVnd(data.fees.paid?.amount)}` : 'Phí trễ hạn'}</small>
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
          aria-label="Tìm theo mã phiếu, tên sách hoặc bạn đọc"
          placeholder="Mã phiếu (#12), tên sách, tên hoặc email bạn đọc…"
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
          const badge = loanBadge(loan)
          return (
            <article className="panel circulation-admin-card" key={loan.id}>
              <div className="circulation-card-main">
                <div className="inline-actions">
                  <span className={`badge ${badge.tone}`}>{badge.label}</span>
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
                  {loan.pickup_by ? ` · Giữ đến hết ngày ${displayDate(loan.pickup_by)}` : ''}
                  {loan.due_date ? ` · Hạn trả ${displayDate(loan.due_date)}` : ''}
                  {loan.returned_at ? ` · Hoàn tất ${displayDate(loan.returned_at)}` : ''}
                </p>
                {loan.fee && <p className={`loan-fee ${feeIsOwed(loan.fee) ? 'owed' : ''}`}>
                  {feeText(loan.fee)}{loan.fee_note ? `. ${loan.fee.status === 'waived' ? 'Lý do: ' : ''}${loan.fee_note}` : ''}
                </p>}
              </div>
              <div className="inline-actions">
                {loan.can_settle_fee && <>
                  <button type="button" className="primary" disabled={busy} onClick={() => openAction(loan, 'paid')}>
                    Thu {formatVnd(loan.fee?.amount)}
                  </button>
                  <button type="button" className="secondary" disabled={busy} onClick={() => openAction(loan, 'waived')}>
                    Miễn phí
                  </button>
                </>}
                {loan.can_checkout && (
                  <button type="button" className="primary" disabled={busy} onClick={() => openAction(loan, 'checkout')}>
                    Xác nhận nhận sách
                  </button>
                )}
                {loan.can_renew && (
                  <button type="button" className="secondary" disabled={busy} onClick={() => openAction(loan, 'renew')}>
                    Gia hạn
                  </button>
                )}
                {loan.can_return && (
                  <button type="button" className="primary" disabled={busy} onClick={() => openAction(loan, 'return')}>
                    Xác nhận trả sách
                  </button>
                )}
                {loan.can_cancel && (
                  <button type="button" className="secondary" disabled={busy} onClick={() => openAction(loan, 'cancel')}>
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

      {data?.fees?.online && <FeePayments online={data.fees.online} refreshVersion={refreshVersion + refreshTick} />}

      {pendingAction && (
        <Modal title={ACTION_META[pendingAction.action].title} onClose={() => { if (!busy) setPendingAction(null) }}>
          <p><strong>{pendingAction.loan.book?.title}</strong></p>
          <p className="subtle">Mã phiếu #{pendingAction.loan.id}{pendingAction.loan.due_date && ` · Hạn trả ${displayDate(pendingAction.loan.due_date)}`}</p>
          <p>Bạn đọc: {pendingAction.loan.reader?.name} ({pendingAction.loan.reader?.email})</p>
          <form className="stack" onSubmit={runAction}>
            {pendingAction.action === 'return' && feeIsOwed(pendingAction.loan.fee) && <Notice>
              Sách trễ {pendingAction.loan.fee.days} ngày. Phí trễ hạn là {formatVnd(pendingAction.loan.fee.amount)}, thu sau khi xác nhận trả sách.
            </Notice>}
            {pendingAction.action === 'checkout' && <p className="subtle">Kiểm tra thẻ bạn đọc và tình trạng sách trước khi giao.</p>}
            {pendingAction.action === 'paid' && <p className="fee-total">
              <span>Cần thu (trễ {pendingAction.loan.fee?.days} ngày)</span><strong>{formatVnd(pendingAction.loan.fee?.amount)}</strong>
            </p>}
            {pendingAction.action === 'waived' && <Field label={`Lý do miễn ${formatVnd(pendingAction.loan.fee?.amount)}`} hint="Lý do được lưu cùng phiếu và nhật ký quản trị.">
              <input value={waiveReason} maxLength={300} onChange={event => setWaiveReason(event.target.value)} placeholder="Ví dụ: thư viện nghỉ đột xuất" required />
            </Field>}
            <ErrorNotice>{actionError}</ErrorNotice>
            <div className="form-actions">
              <button type="button" className="secondary" disabled={busy} onClick={() => setPendingAction(null)}>
                {pendingAction.action === 'paid' ? 'Để sau' : 'Quay lại'}
              </button>
              <button type="submit" className="primary" disabled={busy}>
                {busy ? 'Đang xử lý…' : ACTION_META[pendingAction.action].label}
              </button>
            </div>
          </form>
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
