import { useEffect, useRef, useState } from 'react'
import { api, safeUrl } from '../services/chatApi.js'
import { displayDate, ErrorNotice, ExternalLink, formatCirculationBadge, Icon } from './UI.jsx'

export default function CirculationActionCard({ action, user, onLogin }) {
  const [state, setState] = useState(action)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [confirming, setConfirming] = useState(null)
  const mounted = useRef(true)
  const pending = useRef(false)

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  useEffect(() => {
    setState(action)
    setError('')
    setNotice('')
    setConfirming(null)
  }, [action])

  if (!state) return null

  const effectiveType = state.type === 'login_required' && user && state.book_id
    ? (state.loan ? 'manage_loan' : 'reserve')
    : state.type

  async function executeReserve(bookId) {
    if (pending.current || busy) return
    if (!user) { onLogin?.(); return }
    pending.current = true
    setBusy(true); setError(''); setNotice('')
    try {
      const payload = await api(`/circulation/books/${bookId}/reserve`, { method: 'POST' })
      if (!mounted.current) return
      setState(current => ({
        ...current,
        type: 'manage_loan',
        loan: payload.loan,
        available: payload.circulation?.available ?? current.available,
        total_copies: payload.circulation?.total_copies ?? current.total_copies,
        stock_source: payload.circulation?.stock_source ?? current.stock_source,
        stock_default: payload.circulation?.stock_default ?? current.stock_default,
      }))
      setNotice('Đã đăng ký mượn tài liệu thành công.')
    } catch (err) {
      if (mounted.current) setError(err.message)
    } finally {
      pending.current = false
      if (mounted.current) setBusy(false)
    }
  }

  async function executeLoanAction(loanId, verb, inList = false) {
    if (pending.current || busy) return
    if (!user) { onLogin?.(); return }
    pending.current = true
    setBusy(true); setError(''); setNotice('')
    const noticeLabels = {
      checkout: 'Đã xác nhận nhận sách.',
      renew: 'Đã gia hạn khoản mượn thành công.',
      return: 'Đã trả sách thành công.',
      cancel: 'Đã hủy đăng ký mượn.',
    }
    try {
      const payload = await api(`/circulation/loans/${loanId}/${verb}`, { method: 'POST' })
      if (!mounted.current) return
      setConfirming(null)
      if (inList) {
        setState(current => ({
          ...current,
          loans: (current.loans || [])
            .map(item => (item.id === loanId ? payload.loan : item))
            .filter(item => ['reserved', 'checked_out'].includes(item.status)),
          summary: payload.summary || current.summary,
        }))
      } else {
        setState(current => ({
          ...current,
          loan: payload.loan,
          available: payload.circulation?.available ?? current.available,
          total_copies: payload.circulation?.total_copies ?? current.total_copies,
        }))
      }
      setNotice(noticeLabels[verb] || 'Đã cập nhật trạng thái mượn trả.')
    } catch (err) {
      if (mounted.current) setError(err.message)
    } finally {
      pending.current = false
      if (mounted.current) setBusy(false)
    }
  }

  if (effectiveType === 'read_online') {
    const readOnlineUrl = safeUrl(state.read_online_url)
    return (
      <div className="chat-circulation-card">
        <div className="chat-circulation-head">
          <span className="badge">Tài liệu trực tuyến</span>
          <strong>{state.title}</strong>
        </div>
        <div className="inline-actions">
          {readOnlineUrl ? (
            <ExternalLink className="primary compact-action" href={readOnlineUrl}>
              Đọc trực tuyến <Icon name="link" size={15} />
            </ExternalLink>
          ) : (
            <span className="subtle">Liên kết đọc trực tuyến chưa khả dụng.</span>
          )}
        </div>
      </div>
    )
  }

  if (effectiveType === 'login_required') {
    const badge = typeof state.available === 'number' && typeof state.total_copies === 'number'
      ? formatCirculationBadge(state, { showZeroTotal: true })
      : null
    return (
      <div className="chat-circulation-card">
        <div className="chat-circulation-head">
          {state.title && <strong>{state.title}</strong>}
          {badge && (
            <span className={`badge ${state.available > 0 ? 'success' : 'warning'}`} title={badge.title}>{badge.label}</span>
          )}
        </div>
        <div className="inline-actions">
          <button type="button" className="primary compact-action" onClick={() => onLogin?.()}>
            <Icon name="user" size={15} /> Đăng nhập để tiếp tục
          </button>
          <a className="secondary compact-action" href="#loans">Mở Sách đang mượn</a>
        </div>
      </div>
    )
  }

  if (effectiveType === 'unavailable') {
    const badge = formatCirculationBadge({ ...state, available: 0 }, { showZeroTotal: true })
    return (
      <div className="chat-circulation-card">
        <div className="chat-circulation-head">
          <strong>{state.title}</strong>
          <span className="badge warning" title={badge.title}>{badge.label}</span>
        </div>
      </div>
    )
  }

  if (effectiveType === 'reserve') {
    const badge = typeof state.available === 'number' && typeof state.total_copies === 'number'
      ? formatCirculationBadge(state, { showZeroTotal: true })
      : null
    return (
      <div className="chat-circulation-card">
        <div className="chat-circulation-head">
          <strong>{state.title}</strong>
          {badge && (
            <span className={`badge ${state.available > 0 ? 'success' : 'warning'}`} title={badge.title}>{badge.label}</span>
          )}
        </div>
        <div className="inline-actions">
          <button
            type="button"
            className="primary compact-action"
            disabled={busy}
            onClick={() => executeReserve(state.book_id)}
          >
            <Icon name="book" size={15} /> {busy ? 'Đang đăng ký…' : 'Xác nhận đăng ký mượn'}
          </button>
          <a className="secondary compact-action" href="#loans">Mở Sách đang mượn</a>
        </div>
        <ErrorNotice>{error}</ErrorNotice>
        {notice && <div className="notice success-notice" role="status"><Icon name="check" /><span>{notice}</span></div>}
      </div>
    )
  }

  if (effectiveType === 'manage_loan' && state.loan) {
    const loan = state.loan
    const tone = loan.overdue
      ? 'warning'
      : loan.status === 'checked_out' || loan.status === 'returned'
        ? 'success'
        : loan.status === 'reserved'
          ? 'warning'
          : ''
    const label = loan.overdue
      ? `Quá hạn ${loan.days_overdue} ngày`
      : loan.status === 'reserved'
        ? 'Đã đăng ký'
        : loan.status === 'checked_out'
          ? `Đang mượn · hạn ${displayDate(loan.due_date)}`
          : loan.status === 'returned'
            ? 'Đã trả sách'
            : 'Đã hủy đăng ký'
    return (
      <div className="chat-circulation-card">
        <div className="chat-circulation-head">
          <strong>{state.title || loan.book?.title}</strong>
          <span className={`badge ${tone}`}>{label}</span>
          {loan.renewed && <span className="badge">Đã gia hạn</span>}
        </div>
        <div className="inline-actions">
          {loan.can_checkout && (
            <button type="button" className="primary compact-action" disabled={busy} onClick={() => executeLoanAction(loan.id, 'checkout')}>
              Nhận sách
            </button>
          )}
          {loan.can_cancel && (
            <button type="button" className="secondary compact-action" disabled={busy} onClick={() => setConfirming({ loanId: loan.id, verb: 'cancel', inList: false, title: state.title || loan.book?.title })}>
              Hủy đăng ký
            </button>
          )}
          {loan.status === 'checked_out' && (
            <>
              <button type="button" className="secondary compact-action" disabled={busy || !loan.can_renew} onClick={() => executeLoanAction(loan.id, 'renew')}>
                Gia hạn
              </button>
              <button type="button" className="primary compact-action" disabled={busy} onClick={() => setConfirming({ loanId: loan.id, verb: 'return', inList: false, title: state.title || loan.book?.title })}>
                Trả sách
              </button>
            </>
          )}
          {(loan.status === 'returned' || loan.status === 'cancelled') && state.book_id && (
            <button type="button" className="secondary compact-action" disabled={busy} onClick={() => executeReserve(state.book_id)}>
              Đăng ký mượn lại
            </button>
          )}
          <a className="text-button" href="#loans">Mở Sách đang mượn <Icon name="arrow" size={14} /></a>
        </div>
        {confirming && !confirming.inList && confirming.loanId === loan.id && (
          <div className="notice warning-notice inline-confirm-bar" role="alert">
            <span>{confirming.verb === 'return' ? 'Xác nhận trả tài liệu này?' : 'Xác nhận hủy đăng ký mượn tài liệu này?'}</span>
            <div className="inline-actions">
              <button type="button" className="secondary compact-action" disabled={busy} onClick={() => setConfirming(null)}>Quay lại</button>
              <button type="button" className="primary compact-action" disabled={busy} onClick={() => executeLoanAction(confirming.loanId, confirming.verb, false)}>
                {busy ? 'Đang xử lý…' : confirming.verb === 'return' ? 'Xác nhận trả sách' : 'Xác nhận hủy'}
              </button>
            </div>
          </div>
        )}
        <ErrorNotice>{error}</ErrorNotice>
        {notice && <div className="notice success-notice" role="status"><Icon name="check" /><span>{notice}</span></div>}
      </div>
    )
  }

  if (effectiveType === 'my_loans') {
    const loans = state.loans || []
    return (
      <div className="chat-circulation-card stack">
        {loans.map(loan => (
          <div className="chat-circulation-loan-row" key={loan.id}>
            <div>
              <strong>{loan.book?.title || `Tài liệu #${loan.book_id}`}</strong>
              <small className="subtle block">
                {loan.status === 'reserved'
                  ? 'Đã đăng ký · Chờ nhận sách'
                  : loan.overdue
                    ? `Quá hạn ${loan.days_overdue} ngày · Hạn trả ${displayDate(loan.due_date)}`
                    : `Đang mượn · Hạn trả ${displayDate(loan.due_date)}${loan.renewed ? ' (đã gia hạn)' : ''}`}
              </small>
            </div>
            <div className="inline-actions">
              {loan.can_checkout && (
                <button type="button" className="primary compact-action" disabled={busy} onClick={() => executeLoanAction(loan.id, 'checkout', true)}>
                  Nhận sách
                </button>
              )}
              {loan.can_cancel && (
                <button type="button" className="secondary compact-action" disabled={busy} onClick={() => setConfirming({ loanId: loan.id, verb: 'cancel', inList: true, title: loan.book?.title || `Tài liệu #${loan.book_id}` })}>
                  Hủy
                </button>
              )}
              {loan.status === 'checked_out' && (
                <>
                  <button type="button" className="secondary compact-action" disabled={busy || !loan.can_renew} onClick={() => executeLoanAction(loan.id, 'renew', true)}>
                    Gia hạn
                  </button>
                  <button type="button" className="primary compact-action" disabled={busy} onClick={() => setConfirming({ loanId: loan.id, verb: 'return', inList: true, title: loan.book?.title || `Tài liệu #${loan.book_id}` })}>
                    Trả sách
                  </button>
                </>
              )}
            </div>
          </div>
        ))}
        {confirming?.inList && (
          <div className="notice warning-notice inline-confirm-bar" role="alert">
            <span>{confirming.verb === 'return' ? `Xác nhận trả “${confirming.title}”?` : `Xác nhận hủy đăng ký “${confirming.title}”?`}</span>
            <div className="inline-actions">
              <button type="button" className="secondary compact-action" disabled={busy} onClick={() => setConfirming(null)}>Quay lại</button>
              <button type="button" className="primary compact-action" disabled={busy} onClick={() => executeLoanAction(confirming.loanId, confirming.verb, true)}>
                {busy ? 'Đang xử lý…' : confirming.verb === 'return' ? 'Xác nhận trả sách' : 'Xác nhận hủy'}
              </button>
            </div>
          </div>
        )}
        <div className="inline-actions">
          <a className="secondary compact-action" href="#loans">Mở trang Sách đang mượn <Icon name="arrow" size={14} /></a>
        </div>
        <ErrorNotice>{error}</ErrorNotice>
        {notice && <div className="notice success-notice" role="status"><Icon name="check" /><span>{notice}</span></div>}
      </div>
    )
  }

  return null
}
