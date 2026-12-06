import { memo, useEffect, useRef, useState } from 'react'
import { api, quoteBookTitle } from '../services/chatApi.js'
import { cleanBookDescription, displayDate, displayTime, ErrorNotice, ExternalLink, Icon, Status } from './UI.jsx'
import GuideImage from './GuideImage.jsx'
import { SafeMarkdown } from '../utils/safeMarkdown.jsx'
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

const ChatMessage = memo(function ChatMessage({
  item,
  user,
  onSpeak,
  isSpeaking,
  speechControl,
  onOpenBook,
  onFollowUp,
  onRetry,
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
        <div className="message-content">
          {assistant ? <SafeMarkdown text={item.content} /> : item.content}
        </div>
        {assistant && item.mode === 'demo_reservation' && <p className="guide-note"><a href="#demo-library">Mở Thư viện mẫu</a></p>}
        {assistant && item.mode === 'faq' && item.status === 'answered' && [...new Set((item.sources || []).map(source => source.url))].map(url => <GuideImage key={url} sourceUrl={url} />)}
        {item.books?.length > 0 && (
          <div className="chat-books">
            <p className="chat-books-note">
              {checkedAvailability
                ? 'Với tài liệu có kết quả kiểm tra, tình trạng sách được ghi nhận tại thời điểm kèm theo; có thể thay đổi và chưa phải xác nhận đặt mượn.'
                : 'Thông tin tài liệu có nguồn đối chiếu; chưa xác nhận tình trạng còn sách hiện tại.'}
            </p>
            {item.books.map((book, index) => {
              const availability = availabilityBadge(book.availability_snapshot)
              const saved = book.id ? isBookmarked(book.id) : false
              const displayDesc = isSummaryReply ? '' : cleanBookDescription(book.description)
              const showSummaryChip = Boolean(onFollowUp && book.has_summary !== false && !isSummaryReply)
              const showAvailChip = Boolean(onFollowUp && book.kind !== 'digital')
              const hasBookActions = Boolean(book.id || showSummaryChip || showAvailChip)
              return (
                <article className="chat-book-card" key={book.id || index}>
                  <div className="chat-book-head">
                    <div className="inline-actions">
                      <Icon name="book" size={17} />
                      <ExternalLink href={book.url || book.source_url}><strong>{book.title}</strong></ExternalLink>
                    </div>
                    {book.kind && <span className="badge">{book.kind === 'digital' ? 'Tài liệu số' : 'Sách in'}</span>}
                  </div>
                  <p>{book.author || 'Chưa có tác giả'}{book.year ? ` · ${book.year}` : ''}</p>
                  {availability && <p className="chat-book-availability"><span className={`badge ${availability.tone}`}>{availability.text}</span></p>}
                  {book.recommendation_reason && <p className="catalog-description"><strong>Vì sao gợi ý:</strong> {book.recommendation_reason}</p>}
                  {displayDesc && <p className="catalog-description">{displayDesc}</p>}
                  {book.checked_at && <small className="block">Đối chiếu: {displayDate(book.checked_at)}</small>}
                  {hasBookActions && (
                    <div className="inline-actions chat-book-actions">
                      {book.id && onOpenBook && (
                        <button type="button" className="text-button" onClick={() => onOpenBook(book.id)}>
                          Xem chi tiết <Icon name="arrow" size={14} />
                        </button>
                      )}
                      {book.id && (
                        <button
                          type="button"
                          className="text-button"
                          aria-pressed={saved}
                          onClick={() => toggleBookmark(book)}
                        >
                          <Icon name="bookmark" size={14} filled={saved} />
                          {saved ? 'Đã lưu' : 'Lưu sách'}
                        </button>
                      )}
                      {showSummaryChip && (
                        <button type="button" className="chip-button" disabled={busy} onClick={() => onFollowUp(`Tóm tắt nội dung tài liệu ${quoteBookTitle(book.title)}`, book.id)}>
                          Tóm tắt nội dung
                        </button>
                      )}
                      {showAvailChip && (
                        <button type="button" className="chip-button" disabled={busy} onClick={() => onFollowUp(`Kiểm tra tình trạng mượn của ${quoteBookTitle(book.title)}`, book.id)}>
                          Kiểm tra tình trạng mượn
                        </button>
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
            <button className="text-button" type="button" onClick={() => onSpeak(item)}>
              <Icon name={isSpeaking ? 'stop' : 'volume'} size={16} /> {isSpeaking ? 'Dừng đọc' : 'Đọc câu trả lời'}
            </button>
            <button className="text-button" type="button" onClick={copyContent}>
              <Icon name={copied ? 'check' : 'copy'} size={15} /> {copied ? 'Đã sao chép' : 'Sao chép'}
            </button>
            {onRetry && (
              <button className="text-button" type="button" disabled={busy} onClick={onRetry}>
                <Icon name="refresh" size={15} /> Thử lại
              </button>
            )}
            {user && item.id && (
              <>
                <button type="button" className="icon-button" title="Câu trả lời hữu ích" aria-label="Câu trả lời hữu ích" aria-pressed={feedback.rating === 1} disabled={ratingBusy} onClick={() => rate(1)}>
                  <Icon name="thumb" size={16} />
                </button>
                <button type="button" className="icon-button" title="Câu trả lời chưa hữu ích" aria-label="Câu trả lời chưa hữu ích" aria-pressed={feedback.rating === -1} aria-expanded={draft !== null} disabled={ratingBusy} onClick={chooseNegativeRating}>
                  <Icon name="thumb" size={16} style={{ transform: 'rotate(180deg)' }} />
                </button>
                {feedback.rating && <small role="status">Đã gửi đánh giá</small>}
              </>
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
