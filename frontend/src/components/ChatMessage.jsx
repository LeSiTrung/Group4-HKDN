import { memo, useEffect, useRef, useState } from 'react'
import { api, quoteBookTitle } from '../services/chatApi.js'
import { cleanBookDescription, displayDate, displayTime, ErrorNotice, ExternalLink, formatCirculationBadge, Icon, Status } from './UI.jsx'
import GuideImage from './GuideImage.jsx'
import CirculationActionCard from './CirculationActionCard.jsx'
import PinBook from './PinBook.jsx'
import { SafeMarkdown } from '../utils/safeMarkdown.jsx'
import { getBookmarks, isBookmarked, subscribeBookmarks, toggleBookmark } from '../utils/bookmarks.js'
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
  const [bookmarks, setBookmarks] = useState(() => hasBooks ? getBookmarks() : [])
  useEffect(() => {
    if (!hasBooks) return
    const sync = () => setBookmarks(getBookmarks())
    sync()
    return subscribeBookmarks(sync)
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
    <article className={`message ${assistant ? 'assistant' : 'user-message'}`}>
      <div className={`avatar ${assistant ? '' : 'reader-avatar'}`} aria-hidden="true">
        {assistant ? <Icon name="book" size={19} /> : <Icon name="user" size={18} />}
      </div>
      <div className="message-main">
        <div className="message-meta">
          <strong>{assistant ? 'Trợ lý Thư viện' : user?.name || 'Bạn'}</strong>
          {timestamp && <time className="message-time" dateTime={item.created_at}>{timestamp}</time>}
        </div>
        <div className="message-content">
          {assistant ? <SafeMarkdown text={item.content || ''} /> : item.content}
        </div>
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
              const saved = isBookmarked(book.id, bookmarks)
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
