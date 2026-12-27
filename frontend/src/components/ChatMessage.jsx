import { memo, Suspense, useEffect, useId, useMemo, useRef, useState } from 'react'
import { api, pickSafeUrl, quoteBookTitle } from '../services/chatApi.js'
import { cleanBookDescription, displayDate, displayTime, ErrorNotice, ExternalLink, formatCirculationBadge, Icon, Status } from './UI.jsx'
import { CirculationActionCard, GuideImage } from '@views'
import AnswerOrigin, { quotedSources } from './AnswerOrigin.jsx'
import PinBook from './PinBook.jsx'
import { renderSafeMarkdown } from '../utils/safeMarkdown.jsx'
import { getBookmarks, isBookmarked, subscribeBookmarks, toggleBookmark } from '../utils/bookmarks.js'
import { copyText } from '../utils/clipboard.js'
import { readableAnswer } from '../utils/readableAnswer.js'
import { hasFaqGuides } from '../utils/faqGuideIndex.js'

// A shelf record (publisher, format, Dewey number) belongs in book details, not in a list of suggestions.
const CATALOG_RECORD_RE = /^\s*Thông tin xuất bản:/

const SUPPORTING_STATUSES = new Set(['answered', 'reviewed_public', 'needs_confirmation'])
const SOURCE_LABEL = 'Nguồn đối chiếu bổ sung'

function additionalSourceLinks(sources, books, linkedUrls) {
  if (!Array.isArray(sources) || !sources.length) return []
  for (const book of Array.isArray(books) ? books : []) {
    const url = pickSafeUrl(book?.url, book?.source_url)
    if (url) linkedUrls.add(url)
  }

  const references = []
  for (const source of sources) {
    const href = pickSafeUrl(source?.url)
    if (!href || linkedUrls.has(href)) continue
    linkedUrls.add(href)
    const { host, pathname } = new URL(href)
    const location = host + (pathname === '/' ? '' : pathname)
    const title = typeof source.title === 'string' ? source.title.trim() : ''
    references.push({ href, title: title || location, location: title ? location : '' })
  }
  return references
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
  const feedbackFormId = useId()
  const [feedback, setFeedback] = useState({ rating: item.feedback_rating, comment: item.feedback_comment || '' })
  const [draft, setDraft] = useState(null)
  const [error, setError] = useState('')
  const [ratingBusy, setRatingBusy] = useState(false)
  const [copied, setCopied] = useState(false)
  const [copyAnnouncement, setCopyAnnouncement] = useState('')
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
      setCopyAnnouncement('Đã sao chép câu trả lời vào bộ nhớ tạm.')
      clearTimeout(copyTimer.current)
      copyTimer.current = setTimeout(() => {
        if (mounted.current) {
          setCopied(false)
          setCopyAnnouncement('')
        }
      }, 2000)
    } catch {
      if (mounted.current) setError('Không sao chép được câu trả lời. Bạn có thể chọn văn bản trực tiếp.')
    }
  }

  const assistant = item.role === 'assistant'
  const { content, sourceLinks } = useMemo(() => {
    if (!assistant) return { content: item.content, sourceLinks: [] }
    const showSources = !item.incomplete && SUPPORTING_STATUSES.has(item.status) &&
      Array.isArray(item.sources) && item.sources.length > 0
    const linkedUrls = showSources ? new Set(quotedSources(item).map(source => pickSafeUrl(source.url))) : undefined
    // The live loan card lists the same books with their buttons; reopened history has no card and keeps the text list.
    const text = item.circulation_action?.type === 'my_loans' && item.circulation_action.loans?.length
      ? item.content.replace(/^\d+\. .*\n?/gm, '') : item.mode === 'faq' ? readableAnswer(item.content) : item.content
    const content = renderSafeMarkdown(text, linkedUrls)
    return {
      content,
      sourceLinks: linkedUrls ? additionalSourceLinks(item.sources, item.books, linkedUrls) : [],
    }
  }, [assistant, item.content, item.mode, item.status, item.incomplete, item.sources, item.books, item.circulation_action])
  const statusBadge = assistant ? resolveMessageStatus(item) : null
  const isSummaryReply = assistant && item.books?.length === 1 && /Tóm tắt nội dung(?:\s*\(theo mô tả biểu ghi\))?:/i.test(item.content || '')
  const timestamp = displayTime(item.created_at)
  // The borrowing card already names this one book; a second card for it only pushes the buttons apart.
  const actionShowsBook = Boolean(assistant && item.books?.length === 1 && item.circulation_action?.title &&
    item.circulation_action.book_id === item.books[0].id)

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
          {content}
        </div>
        {assistant && item.circulation_action && (
          <Suspense fallback={null}>
            <CirculationActionCard action={item.circulation_action} user={user} onLogin={onLogin}
              book={actionShowsBook ? item.books[0] : null} onOpenBook={onOpenBook} />
          </Suspense>
        )}
        {assistant && !item.incomplete && item.mode === 'faq' && (item.status === 'answered' || item.status === 'reviewed_public') && hasFaqGuides(item.sources, item.content) && (
          <Suspense fallback={null}>
            <GuideImage sources={item.sources} answerText={item.content} />
          </Suspense>
        )}
        {item.books?.length > 0 && !actionShowsBook && (
          <div className={`chat-books ${item.books.length === 1 ? 'chat-books--single' : ''}`}>
            {!circulationEnabled && (
              <p className="chat-books-note">
                Thông tin tài liệu có nguồn đối chiếu, chưa xác nhận tình trạng còn sách hiện tại.
              </p>
            )}
            {item.books.map((book, index) => {
              const saved = isBookmarked(book.id, bookmarks)
              const many = item.books.length > 1
              const isDigital = book.kind === 'digital'
              const circ = book.circulation
              const circBadge = circulationEnabled && !isDigital && circ ? formatCirculationBadge(circ, { showZeroTotal: true }) : null
              const displayDesc = isSummaryReply || (many && CATALOG_RECORD_RE.test(book.description || '')) ? '' : cleanBookDescription(book.description)
              const showSummaryChip = Boolean(onFollowUp && book.has_summary !== false && !isSummaryReply)
              const showAvailChip = Boolean(onFollowUp && !isDigital && !circ?.read_on_site)
              const showBorrowChip = Boolean(circulationEnabled && onFollowUp && book.id && !isDigital && !circ?.read_on_site && item.circulation_action?.book_id !== book.id)
              const safeBookUrl = pickSafeUrl(book.url, book.source_url)
              const showReadOnline = Boolean(circulationEnabled && isDigital && safeBookUrl && item.circulation_action?.book_id !== book.id)
              const hasPrimaryActions = Boolean(book.id || showBorrowChip || showReadOnline)
              const hasFollowupChips = Boolean(showSummaryChip || showAvailChip)
              return (
                <article className="chat-book-card" key={book.id || index}>
                  <div className="chat-book-head">
                    <div className="chat-book-title-wrap">
                      <span className="chat-book-icon" aria-hidden={many ? undefined : 'true'}>{many ? index + 1 : <Icon name="book" size={16} />}</span>
                      <ExternalLink className="chat-book-title" href={safeBookUrl}><strong>{book.title}</strong></ExternalLink>
                    </div>
                    {(book.kind || circBadge) && (
                      <div className="chat-book-badges">
                        {book.kind && <span className="badge">{isDigital ? 'Tài liệu trực tuyến' : 'Sách in'}</span>}
                        {circBadge && (
                          <span className={`badge ${circBadge.tone}`} title={circBadge.title}>
                            {circBadge.label}
                          </span>
                        )}
                      </div>
                    )}
                  </div>
                  <p className="chat-book-meta">{book.author || 'Chưa có tác giả'}{book.year ? ` · ${book.year}` : ''}</p>
                  {book.recommendation_reason && <p className="catalog-description"><strong>Vì sao gợi ý:</strong> {book.recommendation_reason}</p>}
                  {displayDesc && <p className="catalog-description">{displayDesc}</p>}
                  {book.checked_at && (
                    <small className="chat-book-checked block">
                      {book.checked_at ? `Đối chiếu: ${displayDate(book.checked_at)}` : ''}
                    </small>
                  )}
                  {(hasPrimaryActions || hasFollowupChips) && (
                    <div className="chat-book-footer">
                      {hasPrimaryActions && (
                        <div className="inline-actions chat-book-actions">
                          {showReadOnline && (
                            <ExternalLink className="primary compact-action" href={safeBookUrl}>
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
                            <button type="button" className="text-button chat-book-link" aria-label="Xem chi tiết" onClick={() => onOpenBook(book.id)}>
                              {many ? 'Chi tiết' : 'Xem chi tiết'} <Icon name="arrow" size={14} />
                            </button>
                          )}
                          {!many && user && book.id > 0 && <PinBook id={book.id} />}
                          {book.id && (
                            <button
                              type="button"
                              className="text-button chat-book-link chat-book-save"
                              aria-pressed={saved}
                              aria-label={saved ? 'Đã lưu' : 'Lưu sách'}
                              title={saved ? 'Đã lưu' : 'Lưu sách'}
                              onClick={() => toggleBookmark(book)}
                            >
                              <Icon name="bookmark" size={many ? 17 : 14} filled={saved} />
                              {!many && (saved ? 'Đã lưu' : 'Lưu sách')}
                            </button>
                          )}
                        </div>
                      )}
                      {hasFollowupChips && (
                        <div className="inline-actions chat-book-followups">
                          {showSummaryChip && (
                            <button type="button" className="chip-button" aria-label="Tóm tắt nội dung" disabled={busy} onClick={() => onFollowUp(`Tóm tắt nội dung tài liệu ${quoteBookTitle(book.title)}`, book.id)}>
                              <Icon name="sparkle" size={13} />{many ? 'Tóm tắt' : 'Tóm tắt nội dung'}
                            </button>
                          )}
                          {showAvailChip && (
                            <button type="button" className="chip-button" aria-label="Kiểm tra tình trạng mượn" disabled={busy} onClick={() => onFollowUp(`Kiểm tra tình trạng mượn của ${quoteBookTitle(book.title)}`, book.id)}>
                              <Icon name="clock" size={13} />{many ? 'Tình trạng mượn' : 'Kiểm tra tình trạng mượn'}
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
          <div className="message-status">
            <Status value={statusBadge} />
            {item.mode === 'fallback' && (
              <small className="subtle">Trích đoạn đối chiếu trực tiếp từ nguồn thư viện.</small>
            )}
          </div>
        )}
        {sourceLinks.length > 0 && (
          <div className="chat-source-group" role="group" aria-label={SOURCE_LABEL}>
            <p>{SOURCE_LABEL}</p>
            <ul>
              {sourceLinks.map(source => (
                <li key={source.href}>
                  <ExternalLink href={source.href}>
                    <span>{source.title}</span>
                    {source.location && <small>{source.location}</small>}
                    <span className="sr-only"> (mở trong thẻ mới)</span>
                  </ExternalLink>
                </li>
              ))}
            </ul>
          </div>
        )}
        {assistant && <AnswerOrigin item={item} />}
        {assistant && (
          <div className="message-actions">
            <button className={`text-button ${isSpeaking ? 'is-active' : ''}`} type="button" onClick={() => onSpeak(item)}>
              <Icon name={isSpeaking ? 'stop' : 'volume'} size={15} /> {isSpeaking ? 'Dừng đọc' : <span>Đọc{' '}<span className="message-action-detail">câu trả lời</span></span>}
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
                <button type="button" className="icon-button" title="Câu trả lời chưa hữu ích" aria-label="Câu trả lời chưa hữu ích" aria-pressed={feedback.rating === -1} aria-expanded={draft !== null} aria-controls={feedbackFormId} disabled={ratingBusy} onClick={chooseNegativeRating}>
                  <Icon name="thumb" size={15} style={{ transform: 'rotate(180deg)' }} />
                </button>
                {feedback.rating && <small role="status">Đã gửi đánh giá</small>}
              </span>
            )}
            <span className="sr-only" aria-live="polite" aria-atomic="true">{copyAnnouncement}</span>
          </div>
        )}
        {speechControl}
        {draft !== null && (
          <form id={feedbackFormId} className="feedback-form" onSubmit={event => { event.preventDefault(); if (!ratingBusy) void rate(-1, draft.trim()) }}>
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
