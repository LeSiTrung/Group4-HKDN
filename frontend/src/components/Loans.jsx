import { Suspense, useEffect, useRef, useState } from 'react'
import { api, pickSafeUrl } from '../services/chatApi.js'
import { displayDate, Empty, ErrorNotice, ExternalLink, Field, formatCirculationBadge, Icon, Modal, Notice, Status } from './UI.jsx'
import { addDays, daysUntil, deskHint, feeIsOwed, feeText, formatVnd, loanBadge } from '../utils/loans.js'
import { clearReturnedPayment, openGateway, returnedPayment } from '../utils/payment.js'
import PaymentResult from './PaymentResult.jsx'
import { BookDetails } from '@views'

function createIdempotencyKey() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  if (typeof crypto !== 'undefined' && typeof crypto.getRandomValues === 'function') {
    const bytes = new Uint8Array(16)
    crypto.getRandomValues(bytes)
    bytes[6] = (bytes[6] & 0x0f) | 0x40
    bytes[8] = (bytes[8] & 0x3f) | 0x80
    const hex = [...bytes].map(b => b.toString(16).padStart(2, '0')).join('')
    return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`
  }
  return `loan-${Date.now()}-${Math.random().toString(16).slice(2, 14)}`
}

const LOAN_FILTERS = [
  { id: 'active', label: 'Đang hoạt động' },
  { id: 'reserved', label: 'Đã đăng ký' },
  { id: 'checked_out', label: 'Đang mượn' },
  { id: 'overdue', label: 'Quá hạn' },
  { id: 'history', label: 'Lịch sử mượn trả' },
]
const UNPAID_FILTER = { id: 'unpaid_fee', label: 'Chưa đóng phí' }

const CIRC_ACTIONS = {
  reserve: { label: 'Đăng ký mượn', confirm: 'Xác nhận đăng ký mượn', title: 'Xác nhận đăng ký mượn sách', notice: 'Đã đăng ký mượn tài liệu giấy thành công.' },
  checkout: { label: 'Nhận sách', confirm: 'Xác nhận nhận sách', title: 'Xác nhận nhận sách', notice: 'Đã ghi nhận nhận sách. Chúc bạn học tập hiệu quả.' },
  renew: { label: 'Gia hạn', confirm: 'Xác nhận gia hạn', title: 'Xác nhận gia hạn sách', notice: 'Đã gia hạn khoản mượn thành công.' },
  return: { label: 'Trả sách', confirm: 'Xác nhận trả sách', title: 'Xác nhận trả sách', notice: 'Đã trả sách thành công.' },
  cancel: { label: 'Hủy đăng ký', confirm: 'Xác nhận hủy đăng ký', title: 'Xác nhận hủy đăng ký mượn', notice: 'Đã hủy đăng ký mượn.' },
}

function dueText(loan) {
  const left = daysUntil(loan.due_date)
  if (loan.overdue || left === null || left < 0) return displayDate(loan.due_date)
  return `${displayDate(loan.due_date)} · ${left === 0 ? 'hôm nay là hạn trả' : `còn ${left} ngày`}`
}

/** What a confirmation changes, in the reader's terms. */
function consequence({ action, loan }, summary) {
  if (action === 'reserve') {
    return `Bạn đến quầy nhận sách ${summary?.hold_days ? `trong ${summary.hold_days} ngày, quá hạn phiếu tự hủy` : 'sau khi đăng ký'}.${summary?.loan_days ? ` Hạn trả là ${summary.loan_days} ngày kể từ hôm nhận.` : ''}`
  }
  if (action === 'renew' && loan?.due_date && summary?.renew_days) {
    return `Hạn trả mới: ${displayDate(addDays(loan.due_date, summary.renew_days))}. Mỗi cuốn chỉ gia hạn một lần.`
  }
  if (action === 'cancel') return 'Phiếu đăng ký sẽ được hủy để bạn đọc khác mượn cuốn này.'
  return 'Thao tác sẽ được cập nhật trực tiếp vào tài khoản thư viện của bạn.'
}

function LoanSteps({ summary }) {
  const steps = [
    ['Đăng ký trên web', summary?.max_active_loans ? `Tìm sách và bấm Đăng ký mượn. Tối đa ${summary.max_active_loans} cuốn cùng lúc.` : 'Tìm sách và bấm Đăng ký mượn.'],
    ['Nhận sách tại quầy', `${summary?.hold_days ? `Đến trong ${summary.hold_days} ngày. ` : ''}Mang thẻ, đọc mã phiếu cho thủ thư.${summary?.loan_days ? ` Mượn ${summary.loan_days} ngày.` : ''}`],
    ['Gia hạn khi cần', summary?.renew_days ? `Bấm Gia hạn trước ngày đến hạn để thêm ${summary.renew_days} ngày, 1 lần mỗi cuốn.` : 'Bấm Gia hạn trước ngày đến hạn.'],
    ['Trả sách tại quầy', summary?.late_fee_per_day ? `Trả trễ đóng ${formatVnd(summary.late_fee_per_day)} mỗi cuốn, mỗi ngày${summary.late_fee_max ? `, tối đa ${formatVnd(summary.late_fee_max)}` : ''}.` : 'Kiểm tra phiếu đã ghi Đã trả trước khi về.'],
  ]
  return <ol className="loan-steps">{steps.map(([title, text], index) => (
    <li key={title}><span className="loan-step-number" aria-hidden="true">{index + 1}</span><div><strong>{title}</strong><p>{text}</p></div></li>
  ))}</ol>
}

function IntegratedCirculation({ user, onLogin }) {
  const [filter, setFilter] = useState('active')
  const [page, setPage] = useState(1)
  const [data, setData] = useState(null)
  const [tabLoading, setTabLoading] = useState(false)
  const [loadError, setLoadError] = useState('')
  const [actionError, setActionError] = useState('')
  const [modalError, setModalError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [selected, setSelected] = useState(null)
  const [detailId, setDetailId] = useState(null)
  const [refreshTick, setRefreshTick] = useState(0)
  const [paying, setPaying] = useState(false)
  const [paymentRef, setPaymentRef] = useState(returnedPayment)

  const [quickQuery, setQuickQuery] = useState('')
  const [quickResults, setQuickResults] = useState(null)
  const [quickBusy, setQuickBusy] = useState(false)
  const [quickError, setQuickError] = useState('')

  const pending = useRef(false)
  const mounted = useRef(true)
  const lastQuickQuery = useRef('')
  const quickAbort = useRef(null)
  const filterTabRefs = useRef([])

  const summary = data?.summary || null
  const filters = summary?.unpaid_fees > 0 || filter === UNPAID_FILTER.id ? [...LOAN_FILTERS, UNPAID_FILTER] : LOAN_FILTERS

  function handleFilterTabKeyDown(event) {
    const index = filters.findIndex(item => item.id === filter)
    const next = event.key === 'ArrowRight'
      ? (index + 1) % filters.length
      : event.key === 'ArrowLeft'
        ? (index + filters.length - 1) % filters.length
        : event.key === 'Home'
          ? 0
          : event.key === 'End'
            ? filters.length - 1
            : null
    if (next === null) return
    event.preventDefault()
    setFilter(filters[next].id)
    setPage(1)
    filterTabRefs.current[next]?.focus()
  }

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      quickAbort.current?.abort()
    }
  }, [])

  useEffect(() => {
    if (!user) return
    let ignore = false
    const controller = new AbortController()
    setTabLoading(true)
    const qs = new URLSearchParams({ status: filter, page: String(page), page_size: '20' })
    api(`/circulation/loans?${qs}`, { signal: controller.signal })
      .then(payload => {
        if (!ignore) {
          setData(payload)
          setLoadError('')
        }
      })
      .catch(err => {
        if (!ignore && !err.aborted) setLoadError(err.message)
      })
      .finally(() => {
        if (!ignore) setTabLoading(false)
      })
    return () => { ignore = true; controller.abort() }
  }, [user, filter, page, refreshTick])

  // Coming back with the browser's Back button restores this page as it was left, still "opening VNPAY".
  useEffect(() => {
    const onShow = event => {
      if (!event.persisted) return
      setPaying(false)
      setRefreshTick(v => v + 1)
    }
    window.addEventListener('pageshow', onShow)
    return () => window.removeEventListener('pageshow', onShow)
  }, [])

  async function payOnline() {
    if (paying) return
    setPaying(true); setActionError(''); setNotice('')
    try {
      const payment = await api('/circulation/fees/pay', { method: 'POST' })
      if (mounted.current) openGateway(payment.url)
    } catch (err) {
      if (mounted.current) {
        setPaying(false)
        setActionError(err.message)
        setRefreshTick(v => v + 1)
      }
    }
  }

  async function searchCatalogToBorrow(event) {
    event.preventDefault()
    const needle = quickQuery.trim()
    if (!needle || quickBusy) return
    quickAbort.current?.abort()
    const controller = new AbortController()
    quickAbort.current = controller
    lastQuickQuery.current = needle
    setQuickBusy(true); setQuickError('')
    try {
      const qs = new URLSearchParams({ q: needle, source: 'local', kind: 'all', page: '1', page_size: '10' })
      const payload = await api(`/catalog?${qs}`, { signal: controller.signal })
      if (mounted.current && !controller.signal.aborted) setQuickResults(payload)
    } catch (err) {
      if (mounted.current && !controller.signal.aborted && !err.aborted) setQuickError(err.message)
    } finally {
      if (quickAbort.current === controller) quickAbort.current = null
      if (mounted.current && !controller.signal.aborted) setQuickBusy(false)
    }
  }

  async function confirmAction() {
    if (pending.current || !selected) return
    pending.current = true
    setBusy(true); setActionError(''); setModalError(''); setNotice('')
    const { action, loan, book } = selected
    try {
      const payload = action === 'reserve'
        ? await api(`/circulation/books/${book.id}/reserve`, { method: 'POST' })
        : await api(`/circulation/loans/${loan.id}/${action}`, { method: 'POST' })
      if (!mounted.current) return
      setSelected(null)
      const created = action === 'reserve' ? payload?.loan : null
      setNotice(created?.id && !created.can_checkout
        ? `Đã đăng ký mượn. Mã phiếu của bạn là #${created.id}. Mang thẻ đến quầy và đọc mã này để nhận sách.`
        : CIRC_ACTIONS[action].notice)
      setRefreshTick(v => v + 1)
      if (quickResults && lastQuickQuery.current) {
        quickAbort.current?.abort()
        const controller = new AbortController()
        quickAbort.current = controller
        const qs = new URLSearchParams({ q: lastQuickQuery.current, source: 'local', kind: 'all', page: '1', page_size: '10' })
        api(`/catalog?${qs}`, { signal: controller.signal })
          .then(payload => { if (mounted.current && !controller.signal.aborted) setQuickResults(payload) })
          .catch(() => {})
          .finally(() => { if (quickAbort.current === controller) quickAbort.current = null })
      }
    } catch (err) {
      if (mounted.current) {
        setModalError(err.message)
        setActionError(err.message)
        setRefreshTick(v => v + 1)
      }
    } finally {
      pending.current = false
      if (mounted.current) setBusy(false)
    }
  }

  const items = data?.items || []
  const total = data?.total || 0
  const pages = Math.max(1, Math.ceil(total / (data?.page_size || 20)))
  const error = actionError || loadError
  const owed = (summary?.unpaid_fees || 0) + (summary?.accruing_fees || 0)

  return (
    <div className="content-page">
      <div className="page-heading">
        <span className="eyebrow">DỊCH VỤ BẠN ĐỌC</span>
        <h1>Sách đang mượn</h1>
        <p>Đăng ký và gia hạn trên web. Nhận và trả sách tại quầy thư viện.</p>
      </div>

      {!user ? (
        <div className="panel">
          <Empty icon="user" title="Đăng nhập để quản lý sách mượn">
            Đăng nhập tài khoản bạn đọc để đăng ký mượn tài liệu giấy, theo dõi hạn trả và gia hạn trực tuyến.
          </Empty>
          <button className="primary center-button" onClick={onLogin}>Đăng nhập</button>
          <LoanSteps />
        </div>
      ) : (
        <>
          {paymentRef && <PaymentResult
            key={paymentRef}
            reference={paymentRef}
            canBorrow={!summary?.borrow_block}
            onLoaded={clearReturnedPayment}
            onSettled={() => setRefreshTick(v => v + 1)}
            onClose={() => { clearReturnedPayment(); setPaymentRef('') }}
          />}
          {summary?.borrow_block && <div className="panel fee-alert" role="status">
            <span className="fee-alert-icon" aria-hidden="true"><Icon name="info" size={20} /></span>
            <div>
              <strong>{owed > 0 ? `Phí trễ hạn: ${formatVnd(owed)}` : 'Bạn chưa thể mượn thêm sách'}</strong>
              {summary.unpaid_fees > 0 && summary.accruing_fees > 0 && (
                <p>Đã chốt {formatVnd(summary.unpaid_fees)} cho sách đã trả. Tạm tính {formatVnd(summary.accruing_fees)} cho sách chưa trả.</p>
              )}
              <p>{summary.borrow_block}</p>
              {summary.accruing_fees > 0 && <small>Phí tăng {formatVnd(summary.late_fee_per_day)} mỗi cuốn, mỗi ngày cho đến khi bạn trả sách{summary.late_fee_max ? `, tối đa ${formatVnd(summary.late_fee_max)} mỗi cuốn` : ''}.</small>}
              {summary.pay_online && <small>Cổng VNPAY đang ở chế độ thử nghiệm, không trừ tiền thật.</small>}
              {!summary.pay_online && summary.unpaid_fees > 0 && summary.pay_online_min > 0 && <small>VNPAY nhận từ {formatVnd(summary.pay_online_min)}. Khoản này bạn đóng tại quầy.</small>}
            </div>
            {summary.pay_online && <button type="button" className="primary compact-action" disabled={paying} onClick={payOnline}>
              {paying ? 'Đang mở VNPAY…' : `Đóng ${formatVnd(summary.unpaid_fees)} qua VNPAY`}
            </button>}
            {filter !== (summary.overdue > 0 ? 'overdue' : 'unpaid_fee') && <button type="button" className="secondary compact-action"
              onClick={() => { setFilter(summary.overdue > 0 ? 'overdue' : 'unpaid_fee'); setPage(1) }}>
              Xem sách cần xử lý
            </button>}
          </div>}
          {summary?.due_soon?.length > 0 && <div className="panel fee-alert due-alert" role="status">
            <span className="fee-alert-icon" aria-hidden="true"><Icon name="clock" size={20} /></span>
            <div>
              <strong>Có {summary.due_soon.length} sách đến hạn trong 3 ngày tới</strong>
              <ul>{summary.due_soon.map((book, i) => <li key={i}>{book.title} · {book.today ? 'Trả hôm nay' : `Hạn ${displayDate(book.due_date)}`}</li>)}</ul>
              <small>{summary.borrow_block ? 'Trả đúng hạn để không phát sinh thêm phí.' : 'Trả đúng hạn, hoặc bấm Gia hạn nếu sách còn lượt.'}</small>
            </div>
          </div>}
          {summary && (
            <div className="kpi-grid circulation-kpi-grid reader-kpi-grid">
              <article className="panel kpi-card">
                <span className="kpi-label">Đã đăng ký</span>
                <strong className="kpi-value">{summary.reserved ?? '—'}</strong>
                <small className="subtle">Chờ nhận sách</small>
              </article>
              <article className="panel kpi-card">
                <span className="kpi-label">Đang mượn</span>
                <strong className="kpi-value">{summary.checked_out ?? '—'}</strong>
                <small className="subtle">{summary.loan_days != null ? `Hạn ${summary.loan_days} ngày / lượt` : 'Theo quy định thư viện'}</small>
              </article>
              <article className="panel kpi-card">
                <span className="kpi-label">Quá hạn</span>
                <strong className={`kpi-value ${(summary.overdue ?? 0) > 0 ? 'destructive-text' : ''}`}>{summary.overdue ?? '—'}</strong>
                <small className="subtle">{summary.overdue == null ? 'Chưa có dữ liệu' : summary.accruing_fees > 0 ? `Phí đến hôm nay ${formatVnd(summary.accruing_fees)}` : summary.overdue > 0 ? 'Cần trả sớm' : 'Đúng hạn'}</small>
              </article>
              <article className="panel kpi-card">
                <span className="kpi-label">Hạn mức</span>
                <strong className="kpi-value">
                  {summary.active ?? '—'}{summary.max_active_loans != null ? ` / ${summary.max_active_loans}` : ''}
                </strong>
                <small className="subtle">{summary.renew_days != null ? `Gia hạn 1 lần (+${summary.renew_days} ngày)` : 'Gia hạn theo quy định'}</small>
              </article>
            </div>
          )}

          <div className="inline-actions loan-tabs" role="tablist" aria-label="Lọc danh sách khoản mượn" onKeyDown={handleFilterTabKeyDown}>
            {filters.map((tabItem, idx) => (
              <button
                key={tabItem.id}
                id={`loans-tab-${tabItem.id}`}
                ref={el => { filterTabRefs.current[idx] = el }}
                type="button"
                role="tab"
                tabIndex={filter === tabItem.id ? 0 : -1}
                aria-selected={filter === tabItem.id}
                aria-controls="loans-tabpanel"
                className={filter === tabItem.id ? 'primary' : 'secondary'}
                onClick={() => { setFilter(tabItem.id); setPage(1) }}
              >
                {tabItem.label}
              </button>
            ))}
          </div>

          <ErrorNotice>{error}</ErrorNotice>
          {notice && <div className="notice success-notice" role="status"><Icon name="check" /><span>{notice}</span></div>}
          <div id="loans-tabpanel" role="tabpanel" aria-labelledby={`loans-tab-${filter}`}>
          {!data && !error && <div className="loading-state" role="status">Đang tải phiếu mượn của bạn…</div>}
          {data && tabLoading && <p className="subtle inline-loading" role="status">Đang cập nhật danh sách…</p>}

          {data && (
            <div className={`results-list ${tabLoading ? 'is-refreshing' : ''}`}>
              {items.length === 0 ? (
                <div className="panel empty-panel">
                  <Empty icon="book" title="Chưa có tài liệu trong mục này">
                    {filter === 'history'
                      ? 'Các sách bạn đã trả hoặc hủy đăng ký sẽ xuất hiện tại đây.'
                      : 'Tra cứu tài liệu giấy hoặc nhờ trợ lý đăng ký mượn nhanh.'}
                  </Empty>
                  {filter !== 'history' && (
                    <div className="inline-actions center-actions empty-actions">
                      <a className="primary compact-action" href="#catalog"><Icon name="search" size={16} />Tra cứu danh mục</a>
                      <a className="secondary compact-action" href="#chat"><Icon name="chat" size={16} />Hỏi trợ lý</a>
                    </div>
                  )}
                </div>
              ) : items.map(loan => {
                const overdue = Boolean(loan.overdue)
                const badge = loanBadge(loan)
                const hint = deskHint(loan)
                return (
                  <article className={`panel loan-card ${overdue ? 'is-overdue' : ''}`} key={loan.id}>
                    <div className="book-spine" aria-hidden="true"><Icon name="book" size={24} /></div>
                    <div className="loan-card-body">
                      <div className="inline-actions">
                        <span className={`badge ${badge.tone}`}>{badge.label}</span>
                        {loan.renewed && <span className="badge">Đã gia hạn</span>}
                      </div>
                      <h3>{loan.book?.title || `Tài liệu #${loan.book_id}`}</h3>
                      <p className="subtle">
                        {loan.book?.author || 'Chưa có tác giả'}
                        {loan.book?.year ? ` · ${loan.book.year}` : ''}
                      </p>
                      {loan.status === 'reserved' && (
                        <>
                          {loan.pickup_by && <p className="loan-due"><strong>Nhận sách đến hết ngày:</strong> {displayDate(loan.pickup_by)}</p>}
                          <p className="subtle">Đăng ký ngày {displayDate(loan.reserved_at)}</p>
                        </>
                      )}
                      {loan.status === 'checked_out' && (
                        <>
                          <p className="loan-due"><strong>Hạn trả:</strong> {dueText(loan)}</p>
                          {!overdue && loan.renewed && <p className="subtle">Đã sử dụng lượt gia hạn cho khoản mượn này.</p>}
                        </>
                      )}
                      {loan.status === 'returned' && (
                        <p className="subtle">Đã trả ngày {displayDate(loan.returned_at)}{loan.due_date ? ` · Hạn trước đó ${displayDate(loan.due_date)}` : ''}</p>
                      )}
                      {loan.status === 'cancelled' && (
                        <p className="subtle">{loan.expired ? 'Phiếu tự hủy vì quá hạn nhận sách' : 'Đã hủy đăng ký'} ngày {displayDate(loan.returned_at || loan.reserved_at)}</p>
                      )}
                      {loan.fee && <p className={`loan-fee ${feeIsOwed(loan.fee) ? 'owed' : ''}`}>{feeText(loan.fee)}</p>}
                      {hint && <p className="loan-hint"><Icon name="arrow" size={13} />{hint}</p>}
                    </div>
                    {(hint || loan.fee?.status === 'unpaid') && <div className="loan-slip">
                      <span>Mã phiếu</span><strong>#{loan.id}</strong>
                    </div>}
                    <div className="inline-actions loan-card-actions">
                      {loan.can_checkout && (
                        <button type="button" className="primary" disabled={busy} onClick={() => setSelected({ action: 'checkout', loan, book: loan.book })}>
                          Nhận sách
                        </button>
                      )}
                      {loan.can_cancel && (
                        <button type="button" className="secondary" disabled={busy} onClick={() => setSelected({ action: 'cancel', loan, book: loan.book })}>
                          Hủy đăng ký
                        </button>
                      )}
                      {loan.status === 'checked_out' && (
                        <>
                          {loan.can_renew && <button type="button" className="secondary" disabled={busy} onClick={() => setSelected({ action: 'renew', loan, book: loan.book })}>
                            Gia hạn
                          </button>}
                          {loan.can_return && <button type="button" className="primary" disabled={busy} onClick={() => setSelected({ action: 'return', loan, book: loan.book })}>
                            Trả sách
                          </button>}
                        </>
                      )}
                      {(loan.status === 'returned' || loan.status === 'cancelled') && loan.book && (
                        <button type="button" className="secondary" disabled={busy || Boolean(summary?.borrow_block)} title={summary?.borrow_block || undefined}
                          onClick={() => setSelected({ action: 'reserve', book: loan.book })}>
                          Mượn lại
                        </button>
                      )}
                    </div>
                  </article>
                )
              })}
            </div>
          )}

          {pages > 1 && (
            <nav className="pagination" aria-label="Phân trang sách đang mượn">
              <button type="button" className="secondary" disabled={busy || page <= 1} onClick={() => setPage(p => Math.max(1, p - 1))}>Trang trước</button>
              <span aria-live="polite">Trang {page} / {pages}</span>
              <button type="button" className="secondary" disabled={busy || page >= pages} onClick={() => setPage(p => Math.min(pages, p + 1))}>Trang sau</button>
            </nav>
          )}
          </div>

          <section className="panel stack" aria-label="Tìm sách để đăng ký mượn">
            <div className="section-heading compact-heading">
              <h2>Tìm nhanh tài liệu để đăng ký mượn</h2>
              <a className="text-button" href="#catalog">Mở tra cứu đầy đủ <Icon name="arrow" size={14} /></a>
            </div>
            <form className="inline-actions circulation-toolbar" onSubmit={searchCatalogToBorrow}>
              <input
                type="search"
                aria-label="Tìm sách trong danh mục để mượn"
                placeholder="Tên sách, tác giả hoặc chủ đề…"
                value={quickQuery}
                onChange={event => setQuickQuery(event.target.value)}
                maxLength={200}
              />
              <button type="submit" className="primary" disabled={quickBusy || !quickQuery.trim()}>
                <Icon name="search" size={16} />{quickBusy ? 'Đang tìm…' : 'Tìm sách'}
              </button>
              {quickResults && (
                <button type="button" className="secondary" onClick={() => {
                  quickAbort.current?.abort()
                  quickAbort.current = null
                  lastQuickQuery.current = ''
                  setQuickQuery(''); setQuickResults(null); setQuickError(''); setQuickBusy(false)
                }}>
                  Đóng kết quả
                </button>
              )}
            </form>
            <ErrorNotice>{quickError}</ErrorNotice>
            {quickResults && (
              quickResults.items?.length ? (
                <div className="results-list">
                  {quickResults.items.map(book => {
                    const isDigital = book.kind === 'digital'
                    const safeBookUrl = pickSafeUrl(book.url, book.source_url)
                    const circ = book.circulation
                    const activeLoan = circ?.user_loan || items.find(entry => entry.book_id === book.id && ['reserved', 'checked_out'].includes(entry.status)) || null
                    const circBadge = !isDigital && circ ? formatCirculationBadge(circ, { showZeroTotal: true }) : null
                    return (
                      <article className="panel loan-card" key={book.id}>
                        <div className="book-spine" aria-hidden="true"><Icon name="book" size={22} /></div>
                        <div>
                          <div className="inline-actions">
                            <span className="badge">{isDigital ? 'Tài liệu trực tuyến' : 'Tài liệu giấy'}</span>
                            {activeLoan ? (
                              <span className="badge info">{activeLoan.status === 'reserved' ? 'Bạn đã đăng ký' : 'Bạn đang mượn'}</span>
                            ) : circBadge && (
                              <span className={`badge ${circBadge.tone}`} title={circBadge.title}>
                                {circBadge.label}
                              </span>
                            )}
                          </div>
                          <h3>{book.title}</h3>
                          <p className="subtle">{book.author || 'Chưa có tác giả'}{book.year ? ` · ${book.year}` : ''}</p>
                        </div>
                        <div className="inline-actions">
                          <button type="button" className="text-button" onClick={() => setDetailId(book.id)}>
                            Xem chi tiết <Icon name="arrow" size={14} />
                          </button>
                          {isDigital ? (
                            safeBookUrl ? (
                              <ExternalLink className="primary" href={safeBookUrl}>
                                Đọc trực tuyến <Icon name="link" size={15} />
                              </ExternalLink>
                            ) : (
                              <span className="subtle">Chưa có liên kết trực tuyến</span>
                            )
                          ) : activeLoan ? (
                            <span className="subtle">{activeLoan.status === 'reserved' ? 'Chờ nhận sách' : 'Đang trong danh sách mượn'}</span>
                          ) : circ?.read_on_site ? (
                            <span className="subtle">Không cho mượn về nhà</span>
                          ) : (
                            <button
                              type="button"
                              className="primary"
                              disabled={busy || (circ && circ.available <= 0) || Boolean(summary?.borrow_block)}
                              title={summary?.borrow_block || undefined}
                              onClick={() => { setModalError(''); setSelected({ action: 'reserve', book }) }}
                            >
                              Đăng ký mượn
                            </button>
                          )}
                        </div>
                      </article>
                    )
                  })}
                </div>
              ) : <p className="subtle">Không tìm thấy tài liệu phù hợp từ khóa này.</p>
            )}
          </section>

          {summary && <details className="panel loan-guide" open={summary.active === 0 || undefined}>
            <summary><Icon name="info" size={17} />Cách mượn và trả sách</summary>
            <LoanSteps summary={summary} />
          </details>}
        </>
      )}

      {selected && (
        <Modal title={CIRC_ACTIONS[selected.action].title} onClose={() => { if (!busy) { setModalError(''); setSelected(null) } }}>
          <p><strong>{selected.book?.title || selected.loan?.book?.title}</strong></p>
          <p>{consequence(selected, summary)}</p>
          {selected.action === 'return' && feeIsOwed(selected.loan?.fee) && <Notice>{feeText(selected.loan.fee)}. Bạn đóng phí tại quầy sau khi trả sách.</Notice>}
          <ErrorNotice>{modalError}</ErrorNotice>
          <div className="form-actions">
            <button type="button" className="secondary" disabled={busy} onClick={() => { setModalError(''); setSelected(null) }}>Quay lại</button>
            <button type="button" className="primary" disabled={busy} onClick={confirmAction}>
              {busy ? 'Đang xử lý…' : CIRC_ACTIONS[selected.action].confirm}
            </button>
          </div>
        </Modal>
      )}
      {detailId !== null && (
        <Suspense fallback={null}>
          <BookDetails
            id={detailId}
            user={user}
            circulationEnabled
            onLogin={onLogin}
            onCirculationChanged={() => setRefreshTick(v => v + 1)}
            onClose={() => setDetailId(null)}
            onSelectBook={setDetailId}
          />
        </Suspense>
      )}
    </div>
  )
}

export default function Loans({ user, onLogin, circulationEnabled = false, configured = true, renewalConfigured = true }) {
  const [token, setToken] = useState('')
  const [showToken, setShowToken] = useState(false)
  const [loans, setLoans] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [confirm, setConfirm] = useState(null)
  const [outcome, setOutcome] = useState(null)
  const [blocked, setBlocked] = useState([])
  const pending = useRef(false)
  const requestVersion = useRef(0)
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  if (circulationEnabled) {
    return <IntegratedCirculation user={user} onLogin={onLogin} />
  }

  function clearTokenState() {
    requestVersion.current++
    setToken('')
    setShowToken(false)
    setLoans(null)
    setConfirm(null)
    setOutcome(null)
    setError('')
  }

  async function load(event) {
    event.preventDefault()
    if (pending.current || !token.trim()) return
    const version = requestVersion.current
    pending.current = true
    setBusy(true); setError(''); setOutcome(null)
    try {
      const data = await api('/library/loans', { method: 'POST', body: { access_token: token } })
      if (mounted.current && version === requestVersion.current) {
        setLoans(data.loans || data.items || [])
        if (data.warning) setError(data.warning)
      }
    } catch (err) {
      if (mounted.current && version === requestVersion.current) setError(err.message)
    } finally {
      pending.current = false
      if (mounted.current) setBusy(false)
    }
  }

  async function renew() {
    if (pending.current || !confirm) return
    const selected = confirm
    const version = requestVersion.current
    pending.current = true
    setBusy(true); setError('')
    // An uncertain renewal must be reconciled; a new key must never blindly retry it.
    setBlocked(current => [...current, selected.id])
    try {
      const data = await api('/library/renew', { method: 'POST', body: { access_token: token, loan_id: String(selected.id), confirmation: true, idempotency_key: selected.key } })
      if (mounted.current && version === requestVersion.current) setOutcome(data)
    } catch (err) {
      if (mounted.current && version === requestVersion.current) setError(`${err.message} Không gửi lại gia hạn khoản mượn này; hãy kiểm tra với thư viện để đối soát.`)
    } finally {
      pending.current = false
      if (mounted.current) {
        if (version === requestVersion.current) setConfirm(null)
        setBusy(false)
      }
    }
  }

  return (
    <div className="content-page">
      <div className="page-heading">
        <span className="eyebrow">DỊCH VỤ BẠN ĐỌC</span>
        <h1>Sách đang mượn</h1>
        <p>Theo dõi khoản mượn và gửi yêu cầu gia hạn có xác nhận.</p>
      </div>
      {!configured ? (
        <div className="panel">
          <Empty title="Dịch vụ mượn trực tuyến chưa được kết nối">Bạn vẫn có thể tìm và xem tài liệu trong danh mục của website.</Empty>
          <div className="inline-actions center-actions">
            <a className="secondary" href="#catalog">Tra cứu tài liệu</a>
          </div>
        </div>
      ) : !user ? (
        <div className="panel">
          <Empty icon="user" title="Đăng nhập để tiếp tục">Tài khoản chatbot giúp bảo vệ thông tin khoản mượn của bạn.</Empty>
          <button className="primary center-button" onClick={onLogin}>Đăng nhập</button>
        </div>
      ) : (
        <>
          <Notice>Kết nối chỉ hoạt động khi thư viện đã cấu hình dịch vụ tích hợp. Mã truy cập chỉ ở trong bộ nhớ của trang này và được xóa khi bạn rời trang. Không nhập mật khẩu thư viện.</Notice>
          {!renewalConfigured && <Notice>Gia hạn trực tuyến chưa được kết nối. Hãy liên hệ thư viện để kiểm tra quyền gia hạn.</Notice>}
          <form className="panel loan-connect" onSubmit={load}>
            <Field label="Mã truy cập thư viện" hint="Dùng mã truy cập được hệ thống thư viện cấp.">
              <input
                type={showToken ? 'text' : 'password'}
                value={token}
                onChange={event => {
                  requestVersion.current++
                  setToken(event.target.value)
                  setLoans(null); setConfirm(null); setOutcome(null); setError('')
                }}
                autoComplete="off"
                required
                maxLength={4096}
              />
            </Field>
            <div className="loan-connect-actions">
              <button
                type="button"
                className="icon-button"
                aria-label={showToken ? 'Ẩn mã truy cập' : 'Hiện mã truy cập'}
                aria-pressed={showToken}
                onClick={() => setShowToken(visible => !visible)}
              >
                <Icon name={showToken ? 'eyeOff' : 'eye'} size={18} />
              </button>
              {token && (
                <button type="button" className="secondary" disabled={busy} onClick={clearTokenState}>
                  Xóa mã
                </button>
              )}
              <button className="primary" disabled={busy || !token.trim()}>
                <Icon name="link" size={18} />{busy ? 'Đang xử lý…' : 'Xem sách đang mượn'}
              </button>
            </div>
          </form>
          <ErrorNotice>{error}</ErrorNotice>
          {outcome && (
            <div className="panel outcome">
              <Status value={outcome.status || 'pending'} />
              <h3>Kết quả từ dịch vụ thư viện</h3>
              <p>{outcome.message || 'Yêu cầu đã nhận được phản hồi. Kiểm tra trạng thái trước khi thực hiện thao tác khác.'}</p>
              {(outcome.due_date || outcome.due_at) && <p>Hạn trả do thư viện phản hồi: {outcome.due_date || outcome.due_at}</p>}
              <small>Chỉ phản hồi xác nhận thực tế từ thư viện mới chứng minh gia hạn thành công.</small>
            </div>
          )}
          {loans !== null && (
            <div className="results-list">
              {loans.length === 0 ? (
                <Empty title="Chưa có khoản mượn">Dịch vụ thư viện không trả về khoản mượn nào cho mã truy cập này.</Empty>
              ) : loans.map((loan, index) => {
                const id = loan.loan_id ?? loan.id
                return (
                  <article className="panel loan-card" key={id ?? index}>
                    <div className="book-spine" aria-hidden="true"><Icon name="book" size={25} /></div>
                    <div>
                      <h3>{loan.title || loan.book_title || 'Tài liệu đang mượn'}</h3>
                      <p>Hạn trả: {loan.due_date || loan.due_at || 'Chưa có dữ liệu'}{loan.author ? ` · ${loan.author}` : ''}</p>
                      <small>Mã khoản mượn: {id ?? 'Chưa được cung cấp'}</small>
                    </div>
                    <button
                      className="secondary"
                      disabled={busy || !renewalConfigured || !id || blocked.includes(id)}
                      onClick={() => setConfirm({ id, title: loan.title || loan.book_title || 'Tài liệu', key: createIdempotencyKey() })}
                    >
                      {blocked.includes(id) ? 'Đã gửi · cần đối soát' : 'Gia hạn'}
                    </button>
                  </article>
                )
              })}
            </div>
          )}
          {confirm && (
            <Modal title="Xác nhận gia hạn" onClose={() => { if (!busy) setConfirm(null) }}>
              <p>Bạn đang yêu cầu gia hạn <strong>{confirm.title}</strong> (mã {confirm.id}). Thư viện quyết định điều kiện và hạn trả mới.</p>
              <Notice>Khi phản hồi chưa rõ hoặc hết thời gian chờ, ứng dụng sẽ giữ thao tác để đối soát và không tự gửi lại.</Notice>
              <div className="form-actions">
                <button className="secondary" disabled={busy} onClick={() => setConfirm(null)}>Hủy</button>
                <button className="primary" disabled={busy} onClick={renew}>{busy ? 'Đang gửi…' : 'Xác nhận gia hạn'}</button>
              </div>
            </Modal>
          )}
        </>
      )}
    </div>
  )
}
