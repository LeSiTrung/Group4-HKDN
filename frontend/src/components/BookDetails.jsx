import { useEffect, useRef, useState } from 'react'
import { api, pickSafeUrl } from '../services/chatApi.js'
import { cleanBookDescription, displayDate, ErrorNotice, ExternalLink, formatCirculationBadge, Icon, Modal, Notice } from './UI.jsx'
import { CITATION_STYLES, formatCitation } from '../utils/citations.js'
import { subscribeBookmarks, isBookmarked, toggleBookmark } from '../utils/bookmarks.js'
import { copyText } from '../utils/clipboard.js'
import { deskHint, feeIsOwed, feeText, pickupText } from '../utils/loans.js'

export default function BookDetails({
  id,
  onClose,
  onSelectBook,
  onAskAssistant,
  user = null,
  circulationEnabled = false,
  onLogin,
  onCirculationChanged,
}) {
  const [book, setBook] = useState(null)
  const [circulation, setCirculation] = useState(null)
  const [circBusy, setCircBusy] = useState(false)
  const [circError, setCircError] = useState('')
  const [circNotice, setCircNotice] = useState('')
  const [error, setError] = useState('')
  const [copyError, setCopyError] = useState('')
  const [citeStyle, setCiteStyle] = useState('apa')
  const [copiedCite, setCopiedCite] = useState(false)
  const [saved, setSaved] = useState(() => isBookmarked(id))
  const [liveStatus, setLiveStatus] = useState('')
  const copyTimer = useRef(null)
  const tabRefs = useRef([])
  const mounted = useRef(true)
  const activeIdRef = useRef(id)
  const circPending = useRef(null)

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      clearTimeout(copyTimer.current)
    }
  }, [])

  useEffect(() => {
    let ignore = false
    const controller = new AbortController()
    activeIdRef.current = id
    circPending.current = null
    setCircBusy(false)
    clearTimeout(copyTimer.current)
    setBook(null); setCirculation(null); setCircError(''); setCircNotice('')
    setError(''); setCopyError(''); setCopiedCite(false); setLiveStatus(''); setSaved(isBookmarked(id))
    api(`/catalog/${id}`, { signal: controller.signal })
      .then(data => {
        if (!ignore) {
          setBook(data)
          if (data.circulation) {
            setCirculation(prev => prev ?? data.circulation)
          }
        }
      })
      .catch(err => { if (!ignore && !err.aborted) setError(err.message) })
    return () => { ignore = true; controller.abort() }
  }, [id])

  useEffect(() => {
    if (!circulationEnabled || !user) {
      circPending.current = null
      setCircBusy(false)
      setCirculation(null)
      setCircError('')
      setCircNotice('')
      return
    }
    let ignore = false
    const controller = new AbortController()
    api(`/circulation/books/${id}`, { signal: controller.signal })
      .then(data => { if (!ignore) setCirculation(data) })
      .catch(() => {})
    return () => { ignore = true; controller.abort() }
  }, [id, circulationEnabled, user])

  useEffect(() => subscribeBookmarks(() => setSaved(isBookmarked(id))), [id])

  const citation = book ? formatCitation(book, citeStyle) : null

  function switchCitationStyle(nextStyle) {
    clearTimeout(copyTimer.current)
    setCiteStyle(nextStyle)
    setCopiedCite(false)
    setCopyError('')
  }

  function handleCitationTabKeyDown(event) {
    const index = CITATION_STYLES.findIndex(item => item.id === citeStyle)
    const next = event.key === 'ArrowRight'
      ? (index + 1) % CITATION_STYLES.length
      : event.key === 'ArrowLeft'
        ? (index + CITATION_STYLES.length - 1) % CITATION_STYLES.length
        : event.key === 'Home'
          ? 0
          : event.key === 'End'
            ? CITATION_STYLES.length - 1
            : null
    if (next === null) return
    event.preventDefault()
    switchCitationStyle(CITATION_STYLES[next].id)
    tabRefs.current[next]?.focus()
  }

  async function copyCitation() {
    if (!citation) return
    setCopyError('')
    try {
      await copyText(citation.text)
      if (!mounted.current) return
      setCopiedCite(true)
      setLiveStatus('Đã sao chép trích dẫn.')
      clearTimeout(copyTimer.current)
      copyTimer.current = setTimeout(() => {
        if (mounted.current) setCopiedCite(false)
      }, 2000)
    } catch {
      if (mounted.current) setCopyError('Không sao chép được trích dẫn. Bạn có thể bôi đen và sao chép thủ công.')
    }
  }

  async function runCirculationAction(action, loanId = null) {
    if (circPending.current || !book) return
    if (!user) {
      onLogin?.()
      return
    }
    const targetId = id
    const bookId = book.id
    const lock = {}
    circPending.current = lock
    setCircBusy(true); setCircError(''); setCircNotice('')
    const messages = {
      reserve: 'Đã đăng ký mượn tài liệu thành công.',
      checkout: 'Đã xác nhận nhận sách.',
      renew: 'Đã gia hạn khoản mượn thành công.',
      return: 'Đã trả sách thành công.',
      cancel: 'Đã hủy đăng ký mượn.',
    }
    try {
      const endpoint = action === 'reserve'
        ? `/circulation/books/${bookId}/reserve`
        : `/circulation/loans/${loanId}/${action}`
      const payload = await api(endpoint, { method: 'POST' })
      if (!mounted.current || activeIdRef.current !== targetId || circPending.current !== lock) return
      if (payload.circulation) setCirculation(payload.circulation)
      setCircNotice(action === 'reserve' && payload.loan?.id && !payload.loan.can_checkout
        ? `Đã đăng ký mượn. Mã phiếu của bạn là #${payload.loan.id}.`
        : messages[action] || 'Đã cập nhật trạng thái mượn trả.')
      onCirculationChanged?.(bookId, payload)
    } catch (err) {
      if (mounted.current && activeIdRef.current === targetId && circPending.current === lock) setCircError(err.message)
    } finally {
      if (circPending.current === lock) {
        circPending.current = null
        if (mounted.current && activeIdRef.current === targetId) setCircBusy(false)
      }
    }
  }

  const isDigital = book?.kind === 'digital'
  const safeBookUrl = pickSafeUrl(book?.url, book?.source_url)
  const activeCirc = circulation || book?.circulation || null
  const circBadge = circulationEnabled && !isDigital && activeCirc
    ? formatCirculationBadge(activeCirc, { showZeroTotal: true })
    : null
  const userLoan = activeCirc?.user_loan || null
  const loanHint = userLoan ? deskHint(userLoan) : null

  return (
    <Modal title="Chi tiết tài liệu" onClose={onClose} focusResetKey={id}>
      <div className="sr-only" aria-live="polite" aria-atomic="true">{liveStatus}</div>
      <ErrorNotice>{error}</ErrorNotice>
      {!book && !error && <div className="loading-state" role="status">Đang mở thông tin tài liệu…</div>}
      {book && (
        <div className="book-details">
          <div className="inline-actions">
            <span className="badge">{isDigital ? 'Tài liệu trực tuyến' : 'Tài liệu giấy'}</span>
            {book.year && <span className="badge">{book.year}</span>}
            {circBadge && (
              <span className={`badge ${circBadge.tone}`} title={circBadge.title}>
                {circBadge.label}
              </span>
            )}
          </div>
          <h2>{book.title}</h2>
          <p className="subtle">{book.author || 'Chưa có tác giả'}{book.year ? ` · ${book.year}` : ''}</p>
          {!circulationEnabled && (
            <Notice>Thông tin được đối chiếu ngày {displayDate(book.checked_at)}. Chưa xác nhận tình trạng còn sách hiện tại; vui lòng kiểm tra với thư viện trước khi mượn.</Notice>
          )}
          {circulationEnabled && (
            <section className="circulation-panel" aria-label="Trạng thái mượn và đọc tài liệu">
              {isDigital ? (
                <div className="circulation-panel-row">
                  <p className="subtle">Tài liệu trực tuyến — mở liên kết để đọc online ngay, không cần đăng ký mượn bản giấy.</p>
                  {safeBookUrl ? (
                    <ExternalLink className="primary" href={safeBookUrl}>
                      Đọc trực tuyến <Icon name="link" size={16} />
                    </ExternalLink>
                  ) : (
                    <span className="subtle">Liên kết đọc trực tuyến chưa khả dụng.</span>
                  )}
                </div>
              ) : (
                <div className="stack">
                  <div className="circulation-panel-row">
                    <div>
                      <strong>{activeCirc?.read_on_site ? 'Đọc tại thư viện' : 'Mượn tài liệu giấy'}</strong>
                      <p className="subtle">
                        {activeCirc?.read_on_site
                          ? 'Tài liệu này không cho mượn về nhà. Bạn mang thẻ đến quầy và ghi mượn đọc tại chỗ.'
                          : activeCirc
                          ? (activeCirc.stock_default
                            ? (activeCirc.available > 0
                              ? 'Bạn đăng ký được trên website. Thủ thư kiểm tra bản sách trên kệ khi giao.'
                              : 'Đã hết lượt mượn trên website. Bạn có thể hỏi thủ thư để kiểm tra trên kệ.')
                            : (activeCirc.available > 0
                              ? `Hiện còn ${activeCirc.available}/${activeCirc.total_copies} bản giấy sẵn sàng phục vụ.`
                              : `Hiện đã hết bản giấy rỗi (0/${activeCirc.total_copies} bản).`))
                          : `Đối chiếu ngày ${displayDate(book.checked_at)}.`}
                      </p>
                      {userLoan && (
                        <p className="subtle">
                          {userLoan.status === 'reserved'
                            ? `Trạng thái của bạn: Đã đăng ký, ${pickupText(userLoan)}.`
                            : userLoan.overdue
                              ? `Trạng thái của bạn: Quá hạn ${userLoan.days_overdue} ngày (hạn trả ${displayDate(userLoan.due_date)}) — vui lòng trả sách.`
                              : `Trạng thái của bạn: Đang mượn · Hạn trả ${displayDate(userLoan.due_date)}${userLoan.renewed ? ' (đã gia hạn)' : ''}.`}
                        </p>
                      )}
                      {userLoan?.fee && <p className={`loan-fee ${feeIsOwed(userLoan.fee) ? 'owed' : ''}`}>{feeText(userLoan.fee)}</p>}
                      {loanHint && <p className="loan-hint"><Icon name="arrow" size={13} />{loanHint}</p>}
                    </div>
                    {loanHint && <div className="loan-slip"><span>Mã phiếu</span><strong>#{userLoan.id}</strong></div>}
                    <div className="inline-actions">
                      {!userLoan ? !activeCirc?.read_on_site && (
                        <button
                          type="button"
                          className="primary"
                          disabled={circBusy || (activeCirc && activeCirc.available <= 0)}
                          onClick={() => runCirculationAction('reserve')}
                        >
                          <Icon name="book" size={16} />
                          {!user ? 'Đăng nhập để mượn' : circBusy ? 'Đang xử lý…' : 'Đăng ký mượn'}
                        </button>
                      ) : userLoan.status === 'reserved' ? (
                        <>
                          {userLoan.can_checkout && <button type="button" className="primary" disabled={circBusy} onClick={() => runCirculationAction('checkout', userLoan.id)}>
                            Nhận sách
                          </button>}
                          <button type="button" className="secondary" disabled={circBusy} onClick={() => runCirculationAction('cancel', userLoan.id)}>
                            Hủy đăng ký
                          </button>
                        </>
                      ) : (
                        <>
                          {userLoan.can_renew && <button type="button" className="secondary" disabled={circBusy} onClick={() => runCirculationAction('renew', userLoan.id)}>
                            Gia hạn
                          </button>}
                          {userLoan.can_return && <button type="button" className="primary" disabled={circBusy} onClick={() => runCirculationAction('return', userLoan.id)}>
                            Trả sách
                          </button>}
                        </>
                      )}
                    </div>
                  </div>
                  <ErrorNotice>{circError}</ErrorNotice>
                  {circNotice && (
                    <div className="notice success-notice" role="status">
                      <Icon name="check" />
                      <span>{circNotice} <a href="#loans" onClick={onClose}>Xem sách đang mượn</a></span>
                    </div>
                  )}
                </div>
              )}
            </section>
          )}
          {book.subjects && <p className="subtle"><strong>Chủ đề: </strong>{book.subjects}</p>}
          {cleanBookDescription(book.description) && <p className="book-description">{cleanBookDescription(book.description)}</p>}
          {book.marc && (
            <section className="marc-section" aria-label="Thông tin chi tiết từ mục lục">
              <h3>Thông tin chi tiết từ mục lục</h3>
              <p className="subtle">Đối chiếu ngày {displayDate(book.marc.checked_at)}</p>
              {book.marc.subjects && <p><strong>Chủ đề OPAC</strong> · {book.marc.subjects}</p>}
              {book.marc.summary && <p className="book-description">{book.marc.summary}</p>}
              <p className="subtle">{book.marc.audience ? `Đối tượng đọc · ${book.marc.audience}` : 'Chưa có thông tin đối tượng đọc cho tài liệu này.'}</p>
            </section>
          )}
          <div className="inline-actions book-detail-actions">
            {safeBookUrl && (
              <ExternalLink className="secondary" href={safeBookUrl}>
                Xem thông tin tại nguồn <Icon name="link" size={16} />
              </ExternalLink>
            )}
            <button
              type="button"
              className="secondary"
              aria-pressed={saved}
              onClick={() => {
                const nextSaved = toggleBookmark(book).saved
                setSaved(nextSaved)
                setLiveStatus(nextSaved ? 'Đã lưu tài liệu vào tủ sách.' : 'Đã bỏ lưu tài liệu khỏi tủ sách.')
              }}
            >
              <Icon name="bookmark" size={16} filled={saved} />
              {saved ? 'Đã lưu vào tủ sách' : 'Lưu vào tủ sách'}
            </button>
            {user && book.id && (
              <a className="text-button" href={'#study?book=' + encodeURIComponent(book.id)} onClick={onClose}>
                Ghi chú trong Góc học tập <Icon name="arrow" size={14} />
              </a>
            )}
            {onAskAssistant && (
              <button type="button" className="primary" onClick={() => onAskAssistant(book)}>
                <Icon name="chat" size={16} />
                Hỏi trợ lý về tài liệu này
              </button>
            )}
          </div>
          <section className="citation-box" aria-label="Trích dẫn học thuật">
            <div className="citation-head">
              <h3><Icon name="quote" size={16} /> Trích dẫn tài liệu</h3>
              <div className="citation-tabs" role="tablist" aria-label="Định dạng trích dẫn" onKeyDown={handleCitationTabKeyDown}>
                {CITATION_STYLES.map((item, idx) => (
                  <button
                    key={item.id}
                    id={`cite-tab-${item.id}`}
                    ref={el => { tabRefs.current[idx] = el }}
                    type="button"
                    role="tab"
                    tabIndex={citeStyle === item.id ? 0 : -1}
                    aria-selected={citeStyle === item.id}
                    aria-controls="cite-panel"
                    className={`citation-tab ${citeStyle === item.id ? 'active' : ''}`}
                    onClick={() => switchCitationStyle(item.id)}
                  >
                    {item.label}
                  </button>
                ))}
              </div>
            </div>
            <pre id="cite-panel" role="tabpanel" aria-labelledby={`cite-tab-${citeStyle}`} className="citation-preview">{citation.text}</pre>
            <ErrorNotice>{copyError}</ErrorNotice>
            <div className="citation-foot">
              {citation.missingFields.length > 0 && (
                <small className="subtle">Nguồn chưa có {citation.missingFields.join(' và ')}; hãy bổ sung khi đưa vào bài viết.</small>
              )}
              <button type="button" className="secondary" onClick={copyCitation}>
                <Icon name={copiedCite ? 'check' : 'copy'} size={15} />
                {copiedCite ? 'Đã sao chép trích dẫn' : 'Sao chép trích dẫn'}
              </button>
            </div>
          </section>
          {book.related?.length > 0 && (
            <section className="related-books">
              <h3>{book.author?.split(';').some(value => value.trim()) ? 'Gợi ý theo tác giả' : 'Có thể bạn quan tâm'}</h3>
              {book.related.map((item, index) => (
                <article className="related-book" key={item.id || index}>
                  <Icon name="book" size={19} />
                  <div className="related-book-body">
                    <ExternalLink href={pickSafeUrl(item.url, item.source_url)}><strong>{item.title}</strong></ExternalLink>
                    <small>{item.author || 'Chưa có tác giả'}{item.year ? ` · ${item.year}` : ''}</small>
                    <small>Đối chiếu: {displayDate(item.checked_at)}</small>
                    {onSelectBook && item.id && (
                      <button type="button" className="text-button" onClick={() => onSelectBook(item.id)}>
                        Xem chi tiết <Icon name="arrow" size={14} />
                      </button>
                    )}
                  </div>
                </article>
              ))}
            </section>
          )}
        </div>
      )}
    </Modal>
  )
}
