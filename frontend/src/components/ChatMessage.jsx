import { memo, useEffect, useRef, useState } from 'react'
import { api, quoteBookTitle } from '../services/chatApi.js'
import { cleanBookDescription, displayDate, displayTime, ErrorNotice, ExternalLink, formatCirculationBadge, Icon, Status } from './UI.jsx'
import GuideImage from './GuideImage.jsx'
import AnswerPresentation, { PinBook } from './AnswerPresentation.jsx'
import { BOOKMARKS_EVENT, BOOKMARKS_STORAGE_KEY, isBookmarked, toggleBookmark } from '../utils/bookmarks.js'
import { copyText } from '../utils/clipboard.js'

function availabilityBadge(snapshot) {
  if (!snapshot || snapshot.status === 'unknown') return null
  const checkedTime = displayTime(snapshot.checked_at)
  const suffix = checkedTime ? ` · lúc ${checkedTime}` : ''
  if (snapshot.status === 'available') {
    const counts = typeof snapshot.available === 'number' && typeof snapshot.total === 'number'
      ? `Còn ${snapshot.available}/${snapshot.total} bản tham khảo`
      : 'Có bản tham khảo trên OPAC'
    return { tone: 'success', text: `${counts}${suffix} — kiểm tra OPAC khi mượn` }
  }
  if (snapshot.status === 'unavailable') {
    const counts = typeof snapshot.total === 'number'
      ? `Hiện chưa còn bản tham khảo (0/${snapshot.total})`
      : 'Hiện chưa còn bản tham khảo trên OPAC'
    return { tone: 'warning', text: `${counts}${suffix}` }
  }
  return null
}

function resolveMessageStatus(item) {
  const status = item?.status
  if (!status || ['answered', 'reviewed_public'].includes(status)) return null
  const text = String(item.content || '').toLocaleLowerCase('vi')
  if (
    status === 'not_found' && (
      text.includes('ngoài phạm vi')
      || text.includes('dành riêng cho thư viện')
      || text.includes('không thể xem hoặc tiết lộ')
    )
  ) {
    return 'out_of_scope'
  }
  if (status === 'clarify' && text.includes('chatbot chưa thực hiện giao dịch')) {
    return 'out_of_scope'
  }
  if (status === 'not_found' && item.mode === 'catalog') {
    return 'catalog_not_found'
  }
  if (status === 'needs_confirmation' && item.mode === 'catalog' && text.includes('đây là phần mô tả trong biểu ghi')) {
    return 'record_summary'
  }
  return status
}

function CirculationActionCard({ action, user, onLogin }) {
  const [state, setState] = useState(action)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  useEffect(() => {
    setState(action)
    setError('')
    setNotice('')
  }, [action])

  if (!state) return null

  const effectiveType = state.type === 'login_required' && user && state.book_id
    ? (state.loan ? 'manage_loan' : 'reserve')
    : state.type

  async function executeReserve(bookId) {
    if (busy) return
    if (!user) { onLogin?.(); return }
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
        opac_checked_at: payload.circulation?.opac_checked_at ?? current.opac_checked_at,
      }))
      setNotice('Đã đăng ký mượn tài liệu thành công.')
    } catch (err) {
      if (mounted.current) setError(err.message)
    } finally {
      if (mounted.current) setBusy(false)
    }
  }

  async function executeLoanAction(loanId, verb, inList = false) {
    if (busy) return
    if (!user) { onLogin?.(); return }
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
      if (mounted.current) setBusy(false)
    }
  }

  if (effectiveType === 'read_online') {
    return (
      <div className="chat-circulation-card">
        <div className="chat-circulation-head">
          <span className="badge">Tài liệu trực tuyến</span>
          <strong>{state.title}</strong>
        </div>
        <div className="inline-actions">
          <ExternalLink className="primary compact-action" href={state.read_online_url}>
            Đọc trực tuyến <Icon name="link" size={15} />
          </ExternalLink>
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
            <button type="button" className="secondary compact-action" disabled={busy} onClick={() => executeLoanAction(loan.id, 'cancel')}>
              Hủy đăng ký
            </button>
          )}
          {loan.status === 'checked_out' && (
            <>
              <button type="button" className="secondary compact-action" disabled={busy || !loan.can_renew} onClick={() => executeLoanAction(loan.id, 'renew')}>
                Gia hạn
              </button>
              <button type="button" className="primary compact-action" disabled={busy} onClick={() => executeLoanAction(loan.id, 'return')}>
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
                <button type="button" className="secondary compact-action" disabled={busy} onClick={() => executeLoanAction(loan.id, 'cancel', true)}>
                  Hủy
                </button>
              )}
              {loan.status === 'checked_out' && (
                <>
                  <button type="button" className="secondary compact-action" disabled={busy || !loan.can_renew} onClick={() => executeLoanAction(loan.id, 'renew', true)}>
                    Gia hạn
                  </button>
                  <button type="button" className="primary compact-action" disabled={busy} onClick={() => executeLoanAction(loan.id, 'return', true)}>
                    Trả sách
                  </button>
                </>
              )}
            </div>
          </div>
        ))}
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

const ChatMessage = memo(function ChatMessage({
  item,
  user,
  onSpeak,
  isSpeaking,
  speechControl,
  onOpenBook,
  onFollowUp,
  onRetry,
  circulationEnabled = false,
  onLogin,
  busy = false,
}) {
  const [feedback, setFeedback] = useState({ rating: item.feedback_rating, comment: item.feedback_comment || '' })
  const [draft, setDraft] = useState(null)
  const [error, setError] = useState('')
  const [ratingBusy, setRatingBusy] = useState(false)
  const [copied, setCopied] = useState(false)
  const [bookmarkTick, setBookmarkTick] = useState(0)
  const copyTimer = useRef(null)
  const ratingPending = useRef(false)
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      clearTimeout(copyTimer.current)
    }
  }, [])

  useEffect(() => {
    setFeedback({ rating: item.feedback_rating, comment: item.feedback_comment || '' })
  }, [item.id, item.feedback_rating, item.feedback_comment])

  const hasBooks = Boolean(item.books?.length)
  useEffect(() => {
    if (!hasBooks) return
    const sync = () => setBookmarkTick(value => value + 1)
    const onStorage = event => {
      if (event.key === BOOKMARKS_STORAGE_KEY || event.key === null) sync()
    }
    window.addEventListener(BOOKMARKS_EVENT, sync)
    window.addEventListener('storage', onStorage)
    return () => {
      window.removeEventListener(BOOKMARKS_EVENT, sync)
      window.removeEventListener('storage', onStorage)
    }
  }, [hasBooks])

  async function rate(rating, comment = '', offerComment = false) {
    if (ratingPending.current) return
    ratingPending.current = true
    setRatingBusy(true); setError('')
    try {
      await api('/feedback', { method: 'POST', body: { message_id: item.id, rating, ...(comment ? { comment } : {}) } })
      if (!mounted.current) return
      setFeedback({ rating, comment })
      setDraft(offerComment ? '' : null)
    } catch (err) {
      if (mounted.current) setError(err.message)
    } finally {
      ratingPending.current = false
      if (mounted.current) setRatingBusy(false)
    }
  }

  function chooseNegativeRating() {
    if (feedback.rating === 1) { void rate(-1, '', true); return }
    setError('')
    setDraft(feedback.comment)
  }

  async function copyContent() {
    setError('')
    try {
      await copyText(item.content)
      if (!mounted.current) return
      setCopied(true)
      clearTimeout(copyTimer.current)
      copyTimer.current = setTimeout(() => {
        if (mounted.current) setCopied(false)
      }, 2000)
    } catch {
      if (mounted.current) setError('Không sao chép được câu trả lời. Bạn có thể chọn văn bản trực tiếp.')
    }
  }

  const assistant = item.role === 'assistant'
  const statusBadge = assistant ? resolveMessageStatus(item) : null
  const isSummaryReply = assistant && item.books?.length === 1 && /Tóm tắt nội dung(?:\s*\(theo mô tả biểu ghi\))?:/i.test(item.content || '')
  const checkedAvailability = item.books?.some(book => book.availability_snapshot && book.availability_snapshot.status !== 'unknown')
  const timestamp = displayTime(item.created_at)

  return (
    <article className={`message ${assistant ? 'assistant' : 'user-message'}`} data-bookmark-tick={bookmarkTick}>
      <div className={`avatar ${assistant ? '' : 'reader-avatar'}`} aria-hidden="true">
        {assistant ? <Icon name="book" size={19} /> : <Icon name="user" size={18} />}
      </div>
      <div className="message-main">
        <div className="message-meta">
          <strong>{assistant ? 'Trợ lý Thư viện' : user?.name || 'Bạn'}</strong>
          {timestamp && <time className="message-time" dateTime={item.created_at}>{timestamp}</time>}
        </div>
        {assistant ? <AnswerPresentation item={item} /> : <div className="message-content">{item.content}</div>}
        {assistant && item.circulation_action && (
          <CirculationActionCard action={item.circulation_action} user={user} onLogin={onLogin} />
        )}
        {assistant && item.mode === 'demo_reservation' && <p className="guide-note"><a href="#demo-library">Mở Thư viện mẫu</a></p>}
        {assistant && item.mode === 'faq' && item.status === 'answered' && [...new Set((item.sources || []).map(source => source.url))].map(url => <GuideImage key={url} sourceUrl={url} />)}
        {item.books?.length > 0 && (
          <div className={`chat-books ${item.books.length === 1 ? 'chat-books--single' : ''}`}>
            {!circulationEnabled && (
              <p className="chat-books-note">
                {checkedAvailability
                  ? 'Với tài liệu có kết quả kiểm tra, tình trạng sách được ghi nhận tại thời điểm kèm theo; có thể thay đổi và chưa phải xác nhận đặt mượn.'
                  : 'Thông tin tài liệu có nguồn đối chiếu; chưa xác nhận tình trạng còn sách hiện tại.'}
              </p>
            )}
            {item.books.map((book, index) => {
              const availability = availabilityBadge(book.availability_snapshot)
              const saved = book.id ? isBookmarked(book.id) : false
              const isDigital = book.kind === 'digital'
              const circ = book.circulation
              const circBadge = circulationEnabled && !isDigital && circ ? formatCirculationBadge(circ) : null
              const displayDesc = isSummaryReply ? '' : cleanBookDescription(book.description)
              const showSummaryChip = Boolean(onFollowUp && book.has_summary !== false && !isSummaryReply)
              const showAvailChip = Boolean(onFollowUp && !isDigital)
              const showBorrowChip = Boolean(circulationEnabled && onFollowUp && book.id && !isDigital && item.circulation_action?.book_id !== book.id)
              const showReadOnline = Boolean(circulationEnabled && isDigital && (book.url || book.source_url) && item.circulation_action?.book_id !== book.id)
              const hasPrimaryActions = Boolean(book.id || showBorrowChip || showReadOnline)
              const hasFollowupChips = Boolean(showSummaryChip || showAvailChip)
              return (
                <article className="chat-book-card" key={book.id || index}>
                  <div className="chat-book-head">
                    <div className="chat-book-title-wrap">
                      <span className="chat-book-icon" aria-hidden="true"><Icon name="book" size={16} /></span>
                      <ExternalLink className="chat-book-title" href={book.url || book.source_url}><strong>{book.title}</strong></ExternalLink>
                    </div>
                    {(book.kind || circBadge) && (
                      <div className="chat-book-badges">
                        {book.kind && <span className="badge">{isDigital ? 'Tài liệu trực tuyến' : 'Sách in'}</span>}
                        {circBadge && (
                          <span className={`badge ${circ.available > 0 ? 'success' : 'warning'}`} title={circBadge.title}>
                            {circBadge.label}
                          </span>
                        )}
                      </div>
                    )}
                  </div>
                  <p className="chat-book-meta">{book.author || 'Chưa có tác giả'}{book.year ? ` · ${book.year}` : ''}</p>
                  {availability && <p className="chat-book-availability"><span className={`badge ${availability.tone}`}>{availability.text}</span></p>}
                  {book.recommendation_reason && <p className="catalog-description"><strong>Vì sao gợi ý:</strong> {book.recommendation_reason}</p>}
                  {displayDesc && <p className="catalog-description">{displayDesc}</p>}
                  {(book.checked_at || (circBadge?.isOpac && circBadge.checked)) && (
                    <small className="chat-book-checked block">
                      {book.checked_at ? `Đối chiếu: ${displayDate(book.checked_at)}` : ''}
                      {book.checked_at && circBadge?.isOpac && circBadge.checked ? ' · ' : ''}
                      {circBadge?.isOpac && circBadge.checked ? `Đồng bộ OPAC lúc ${circBadge.checked}` : ''}
                    </small>
                  )}
                  {(hasPrimaryActions || hasFollowupChips) && (
                    <div className="chat-book-footer">
                      {hasPrimaryActions && (
                        <div className="inline-actions chat-book-actions">
                          {showReadOnline && (
                            <ExternalLink className="primary compact-action" href={book.url || book.source_url}>
                              Đọc trực tuyến <Icon name="link" size={14} />
                            </ExternalLink>
                          )}
                          {showBorrowChip && (
                            <button
                              type="button"
                              className="primary compact-action"
                              disabled={busy || (circ && circ.available <= 0)}
                              onClick={() => onFollowUp(`Mượn giúp tôi tài liệu ${quoteBookTitle(book.title)}`, book.id)}
                            >
                              Đăng ký mượn
                            </button>
                          )}
                          {book.id && onOpenBook && (
                            <button type="button" className="text-button chat-book-link" onClick={() => onOpenBook(book.id)}>
                              Xem chi tiết <Icon name="arrow" size={14} />
                            </button>
                          )}
                          {user && book.id > 0 && <PinBook id={book.id} />}
                          {book.id && (
                            <button
                              type="button"
                              className="text-button chat-book-link"
                              aria-pressed={saved}
                              onClick={() => toggleBookmark(book)}
                            >
                              <Icon name="bookmark" size={14} filled={saved} />
                              {saved ? 'Đã lưu' : 'Lưu sách'}
                            </button>
                          )}
                        </div>
                      )}
                      {hasFollowupChips && (
                        <div className="inline-actions chat-book-followups">
                          {showSummaryChip && (
                            <button type="button" className="chip-button" disabled={busy} onClick={() => onFollowUp(`Tóm tắt nội dung tài liệu ${quoteBookTitle(book.title)}`, book.id)}>
                              <Icon name="sparkle" size={13} />Tóm tắt nội dung
                            </button>
                          )}
                          {showAvailChip && (
                            <button type="button" className="chip-button" disabled={busy} onClick={() => onFollowUp(`Kiểm tra tình trạng mượn của ${quoteBookTitle(book.title)}`, book.id)}>
                              <Icon name="clock" size={13} />Kiểm tra tình trạng mượn
                            </button>
                          )}
                        </div>
                      )}
                    </div>
                  )}
                </article>
              )
            })}
          </div>
        )}
        {statusBadge && (
          <div className="message-status"><Status value={statusBadge} /></div>
        )}
        {assistant && (
          <div className="message-actions">
            <button className={`text-button ${isSpeaking ? 'is-active' : ''}`} type="button" onClick={() => onSpeak(item)}>
              <Icon name={isSpeaking ? 'stop' : 'volume'} size={15} /> {isSpeaking ? 'Dừng đọc' : 'Đọc câu trả lời'}
            </button>
            <button className={`text-button ${copied ? 'is-active' : ''}`} type="button" onClick={copyContent}>
              <Icon name={copied ? 'check' : 'copy'} size={15} /> {copied ? 'Đã sao chép' : 'Sao chép'}
            </button>
            {onRetry && (
              <button className="text-button" type="button" disabled={busy} onClick={onRetry}>
                <Icon name="refresh" size={15} /> Thử lại
              </button>
            )}
            {user && item.id && (
              <span className="message-feedback-group">
                <button type="button" className="icon-button" title="Câu trả lời hữu ích" aria-label="Câu trả lời hữu ích" aria-pressed={feedback.rating === 1} disabled={ratingBusy} onClick={() => rate(1)}>
                  <Icon name="thumb" size={15} />
                </button>
                <button type="button" className="icon-button" title="Câu trả lời chưa hữu ích" aria-label="Câu trả lời chưa hữu ích" aria-pressed={feedback.rating === -1} aria-expanded={draft !== null} disabled={ratingBusy} onClick={chooseNegativeRating}>
                  <Icon name="thumb" size={15} style={{ transform: 'rotate(180deg)' }} />
                </button>
                {feedback.rating && <small role="status">Đã gửi đánh giá</small>}
              </span>
            )}
          </div>
        )}
        {speechControl}
        {draft !== null && (
          <form className="feedback-form" onSubmit={event => { event.preventDefault(); if (!ratingBusy) void rate(-1, draft.trim()) }}>
            <label>Góp ý (tùy chọn)<textarea rows={2} maxLength={1000} value={draft} disabled={ratingBusy} onChange={event => setDraft(event.target.value)} /></label>
            <div className="form-actions">
              <button type="button" className="secondary" disabled={ratingBusy} onClick={() => { setDraft(null); setError('') }}>{feedback.rating === -1 ? 'Đóng' : 'Hủy'}</button>
              <button type="submit" className="primary" disabled={ratingBusy}>{ratingBusy ? 'Đang gửi…' : feedback.rating === -1 ? 'Lưu góp ý' : 'Gửi đánh giá'}</button>
            </div>
          </form>
        )}
        <ErrorNotice>{error}</ErrorNotice>
      </div>
    </article>
  )
})

export default ChatMessage
