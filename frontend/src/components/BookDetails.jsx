import { useEffect, useRef, useState } from 'react'
import { api } from '../services/chatApi.js'
import { cleanBookDescription, displayDate, ErrorNotice, ExternalLink, Icon, Modal, Notice } from './UI.jsx'
import { CITATION_STYLES, formatCitation } from '../utils/citations.js'
import { BOOKMARKS_EVENT, BOOKMARKS_STORAGE_KEY, isBookmarked, toggleBookmark } from '../utils/bookmarks.js'
import { copyText } from '../utils/clipboard.js'

export default function BookDetails({ id, onClose, onSelectBook, onAskAssistant }) {
  const [book, setBook] = useState(null)
  const [error, setError] = useState('')
  const [copyError, setCopyError] = useState('')
  const [citeStyle, setCiteStyle] = useState('apa')
  const [copiedCite, setCopiedCite] = useState(false)
  const [saved, setSaved] = useState(() => isBookmarked(id))
  const copyTimer = useRef(null)
  const tabRefs = useRef([])
  const mounted = useRef(true)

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
    clearTimeout(copyTimer.current)
    setBook(null); setError(''); setCopyError(''); setCopiedCite(false); setSaved(isBookmarked(id))
    api(`/catalog/${id}`, { signal: controller.signal })
      .then(data => { if (!ignore) setBook(data) })
      .catch(err => { if (!ignore && !err.aborted) setError(err.message) })
    return () => { ignore = true; controller.abort() }
  }, [id])

  useEffect(() => {
    const sync = () => setSaved(isBookmarked(id))
    const onStorage = event => {
      if (event.key === BOOKMARKS_STORAGE_KEY || event.key === null) sync()
    }
    window.addEventListener(BOOKMARKS_EVENT, sync)
    window.addEventListener('storage', onStorage)
    return () => {
      window.removeEventListener(BOOKMARKS_EVENT, sync)
      window.removeEventListener('storage', onStorage)
    }
  }, [id])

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
      clearTimeout(copyTimer.current)
      copyTimer.current = setTimeout(() => {
        if (mounted.current) setCopiedCite(false)
      }, 2000)
    } catch {
      if (mounted.current) setCopyError('Không sao chép được trích dẫn. Bạn có thể bôi đen và sao chép thủ công.')
    }
  }

  return (
    <Modal title="Chi tiết tài liệu" onClose={onClose}>
      <ErrorNotice>{error}</ErrorNotice>
      {!book && !error && <div className="loading-state" role="status">Đang mở thông tin tài liệu…</div>}
      {book && (
        <div className="book-details">
          <div className="inline-actions">
            <span className="badge">{book.kind === 'digital' ? 'Tài liệu số' : 'Sách và tài liệu khác'}</span>
            {book.year && <span className="badge">{book.year}</span>}
          </div>
          <h2>{book.title}</h2>
          <p className="subtle">{book.author || 'Chưa có tác giả'}{book.year ? ` · ${book.year}` : ''}</p>
          <Notice>Thông tin được đối chiếu ngày {displayDate(book.checked_at)}. Chưa xác nhận tình trạng còn sách hiện tại; vui lòng kiểm tra với thư viện trước khi mượn.</Notice>
          {book.subjects && <p className="subtle"><strong>Chủ đề: </strong>{book.subjects}</p>}
          {cleanBookDescription(book.description) && <p className="book-description">{cleanBookDescription(book.description)}</p>}
          {book.marc && (
            <section className="marc-section" aria-label="Thông tin từ biểu ghi OPAC">
              <h3>Thông tin từ biểu ghi OPAC</h3>
              <p className="subtle">Đối chiếu ngày {displayDate(book.marc.checked_at)}</p>
              {book.marc.subjects && <p><strong>Chủ đề OPAC</strong> · {book.marc.subjects}</p>}
              {book.marc.summary && <p className="book-description">{book.marc.summary}</p>}
              <p className="subtle">{book.marc.audience ? `Đối tượng đọc · ${book.marc.audience}` : 'Chưa có thông tin đối tượng đọc trong biểu ghi.'}</p>
            </section>
          )}
          <div className="inline-actions book-detail-actions">
            <ExternalLink className="secondary" href={book.url || book.source_url}>
              Xem thông tin tại nguồn <Icon name="link" size={16} />
            </ExternalLink>
            <button
              type="button"
              className="secondary"
              aria-pressed={saved}
              onClick={() => setSaved(toggleBookmark(book).saved)}
            >
              <Icon name="bookmark" size={16} filled={saved} />
              {saved ? 'Đã lưu vào tủ sách' : 'Lưu vào tủ sách'}
            </button>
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
                    <ExternalLink href={item.url || item.source_url}><strong>{item.title}</strong></ExternalLink>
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
