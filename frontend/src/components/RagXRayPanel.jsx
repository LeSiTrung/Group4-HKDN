import { useCallback, useEffect, useId, useMemo, useRef } from 'react'
import { safeUrl } from '../services/chatApi.js'
import { displayDate, displayTime, Icon } from './UI.jsx'
import './ragXRay.css'

export const NO_DATA_LABEL = 'Chưa có dữ liệu'

const MODE_LABELS = Object.freeze({
  faq: 'Kho tri thức',
  rag: 'AI có nguồn',
  fallback: 'Tra cứu dự phòng',
  catalog: 'Tra cứu danh mục',
  catalog_ai: 'AI tìm tài liệu',
  circulation: 'Mượn trả tài liệu',
  demo_reservation: 'Thư viện mẫu',
})

const STATUS_LABELS = Object.freeze({
  answered: 'Đã có câu trả lời',
  reviewed_public: 'Nguồn công khai đã duyệt',
  needs_confirmation: 'Cần xác nhận',
  clarify: 'Cần làm rõ',
  not_found: 'Chưa đủ thông tin',
  failed: 'Thất bại',
})

const REVIEW_LABELS = Object.freeze({
  verified: 'Đã xác minh',
  reviewed_public: 'Nguồn công khai đã duyệt',
})

const TRANSPORT_LABELS = Object.freeze({
  sse: 'SSE (/api/chat/stream)',
  json: 'JSON (/api/chat)',
})

function lookupLabel(map, value) {
  if (typeof value !== 'string') return null
  const trimmed = value.trim()
  return trimmed && Object.hasOwn(map, trimmed) ? map[trimmed] : null
}

function cleanText(value) {
  return typeof value === 'string' && value.trim() ? value.trim() : null
}

function formatApiLatency(item) {
  const rawMs = typeof item?._xray?.apiLatencyMs === 'number'
    ? item._xray.apiLatencyMs
    : (typeof item?.latency_ms === 'number' ? item.latency_ms : null)
  if (typeof rawMs === 'number' && Number.isFinite(rawMs) && rawMs >= 0) {
    return rawMs >= 1000 ? `${Math.round(rawMs)} ms` : `${Number(rawMs.toFixed(1))} ms`
  }
  const serverTiming = cleanText(item?._xray?.serverTiming)
  if (serverTiming) return serverTiming
  return null
}

export function buildXRaySnapshot(item) {
  if (!item || item.role !== 'assistant') {
    return {
      hasData: false,
      origin: null,
      mode: null,
      modeLabel: null,
      status: null,
      statusLabel: null,
      transport: null,
      transportLabel: null,
      apiLatency: null,
      requestId: null,
      messageId: null,
      conversationId: null,
      contextQuery: null,
      createdAt: null,
      stages: [],
      sources: [],
      books: [],
      listBookIds: [],
      suggestions: [],
      circulationActionType: null,
      unreturnedFields: [],
    }
  }

  const xray = item._xray && typeof item._xray === 'object' ? item._xray : null
  const origin = xray?.origin === 'live' ? 'live' : 'history'
  const mode = cleanText(item.mode)
  const status = cleanText(item.status)
  const transport = cleanText(xray?.transport)
  const apiLatency = formatApiLatency(item)
  const requestId = cleanText(xray?.requestId)
  const messageId = Number.isSafeInteger(item.id) && item.id > 0 ? item.id : null
  const conversationId = Number.isSafeInteger(item.conversation_id) && item.conversation_id > 0
    ? item.conversation_id
    : (Number.isSafeInteger(xray?.conversationId) && xray.conversationId > 0 ? xray.conversationId : null)
  const contextQuery = cleanText(item.context_query)
  const createdAt = cleanText(item.created_at)

  const stages = Array.isArray(xray?.stages)
    ? xray.stages
        .filter(entry => entry && (cleanText(entry.stage) || cleanText(entry.label)))
        .map(entry => ({
          stage: cleanText(entry.stage) || 'status',
          label: cleanText(entry.label) || cleanText(entry.stage) || '',
        }))
    : []

  const sources = Array.isArray(item.sources)
    ? item.sources
        .filter(entry => entry && typeof entry === 'object')
        .map(entry => {
          const rawUrl = cleanText(entry.url) || ''
          const href = rawUrl ? (safeUrl(rawUrl) || null) : null
          const review = cleanText(entry.review)
          return {
            title: cleanText(entry.title) || 'Nguồn không tiêu đề',
            rawUrl,
            href,
            unsafeUrl: Boolean(rawUrl && !href),
            checkedAt: cleanText(entry.checked_at),
            validUntil: cleanText(entry.valid_until),
            review,
            reviewLabel: lookupLabel(REVIEW_LABELS, review),
            excerpt: cleanText(entry.excerpt),
          }
        })
    : []

  const books = Array.isArray(item.books)
    ? item.books
        .filter(entry => entry && typeof entry === 'object')
        .map(entry => {
          const rawUrl = cleanText(entry.url) || cleanText(entry.source_url) || ''
          const href = rawUrl ? (safeUrl(rawUrl) || null) : null
          const circ = entry.circulation && typeof entry.circulation === 'object' ? entry.circulation : null
          return {
            id: Number.isSafeInteger(entry.id) && entry.id > 0 ? entry.id : null,
            title: cleanText(entry.title) || 'Tài liệu không tiêu đề',
            kind: entry.kind === 'digital' ? 'Tài liệu số' : entry.kind === 'books' ? 'Sách in' : null,
            checkedAt: cleanText(entry.checked_at),
            href,
            hasMarc: Boolean(entry.marc && typeof entry.marc === 'object'),
            recommendationReason: cleanText(entry.recommendation_reason),
            circulation: circ && typeof circ.available === 'number' && typeof circ.total_copies === 'number'
              ? {
                  available: circ.available,
                  total: circ.total_copies,
                  stockDefault: Boolean(circ.stock_default),
                }
              : null,
          }
        })
    : []

  const listBookIds = Array.isArray(item.list_book_ids)
    ? item.list_book_ids.filter(id => Number.isSafeInteger(id) && id > 0)
    : []

  const suggestions = Array.isArray(xray?.suggestions)
    ? xray.suggestions.map(cleanText).filter(Boolean)
    : []

  const circulationActionType = cleanText(item.circulation_action?.type)

  const unreturnedFields = [
    ...(apiLatency ? [] : [{ id: 'api_latency', label: 'Độ trễ (API)', value: NO_DATA_LABEL }]),
    { id: 'retrieval_score', label: 'Điểm truy xuất / Độ tương đồng', value: NO_DATA_LABEL },
    { id: 'retrieval_method', label: 'Phương thức truy xuất (Vector / FTS / Hybrid)', value: NO_DATA_LABEL },
    { id: 'top_k', label: 'Top-K ứng viên / Chunks trước lọc', value: NO_DATA_LABEL },
    { id: 'model_name', label: 'Mô hình LLM / Provider lượt này', value: NO_DATA_LABEL },
    { id: 'token_usage', label: 'Số token (Prompt / Output)', value: NO_DATA_LABEL },
  ]

  return {
    hasData: true,
    origin,
    mode,
    modeLabel: lookupLabel(MODE_LABELS, mode),
    status,
    statusLabel: lookupLabel(STATUS_LABELS, status),
    transport,
    transportLabel: lookupLabel(TRANSPORT_LABELS, transport),
    apiLatency,
    requestId,
    messageId,
    conversationId,
    contextQuery,
    createdAt,
    stages,
    sources,
    books,
    listBookIds,
    suggestions,
    circulationActionType,
    unreturnedFields,
  }
}

function MissingValue() {
  return <span className="xray-missing">{NO_DATA_LABEL}</span>
}

function shortPreview(text, max = 46) {
  const clean = String(text || '').replace(/\s+/g, ' ').trim()
  if (!clean) return 'Câu trả lời không có nội dung'
  return clean.length > max ? `${clean.slice(0, max - 1)}…` : clean
}

const FOCUSABLE_SELECTOR = 'a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), summary, [tabindex]:not([tabindex="-1"])'

function getFocusableControls(container) {
  if (!container) return []
  return [...container.querySelectorAll(FOCUSABLE_SELECTOR)].filter(el => {
    if (el.closest('[hidden], [inert]')) return false
    const closedDetails = el.closest('details:not([open])')
    if (closedDetails && !el.closest('summary')) return false
    return true
  })
}

export default function RagXRayPanel({
  open,
  isOverlay = false,
  assistantEntries = [],
  selectedKey = null,
  onSelectKey,
  onClose,
  busy = false,
  liveStages = [],
}) {
  const panelRef = useRef(null)
  const headingRef = useRef(null)
  const turnSelectId = useId()

  const activeEntry = useMemo(() => {
    if (!assistantEntries.length) return null
    if (selectedKey !== null) {
      const found = assistantEntries.find(entry => entry.key === selectedKey)
      if (found) return found
    }
    return assistantEntries.at(-1) || null
  }, [assistantEntries, selectedKey])

  const snapshot = useMemo(
    () => buildXRaySnapshot(activeEntry?.item || null),
    [activeEntry],
  )

  const closeAndRestoreFocus = useCallback(() => {
    onClose?.(true)
  }, [onClose])

  useEffect(() => {
    if (!open) return
    headingRef.current?.focus({ preventScroll: true })
  }, [open])

  useEffect(() => {
    if (!open) return
    const onKeyDown = event => {
      if (document.querySelector('dialog[open]')) return
      if (event.key === 'Escape') {
        event.preventDefault()
        closeAndRestoreFocus()
        return
      }
      if (isOverlay && event.key === 'Tab') {
        const panel = panelRef.current
        if (!panel) return
        const controls = getFocusableControls(panel)
        if (!controls.length) {
          event.preventDefault()
          headingRef.current?.focus({ preventScroll: true })
          return
        }
        const first = controls[0]
        const last = controls.at(-1)
        const active = document.activeElement
        if (event.shiftKey) {
          if (active === first || active === headingRef.current || !panel.contains(active)) {
            event.preventDefault()
            last.focus()
          }
        } else if (active === last || !panel.contains(active)) {
          event.preventDefault()
          first.focus()
        }
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [open, isOverlay, closeAndRestoreFocus])

  if (!open) return null

  const activeTime = snapshot.createdAt ? displayTime(snapshot.createdAt) : ''

  return (
    <aside
      ref={panelRef}
      id="rag-xray-panel"
      className="xray-panel"
      role={isOverlay ? 'dialog' : undefined}
      aria-modal={isOverlay ? 'true' : undefined}
      aria-labelledby="rag-xray-title"
    >
      <div className="xray-header">
        <div className="xray-header-copy">
          <div className="xray-title-row">
            <h2 ref={headingRef} id="rag-xray-title" className="xray-title" tabIndex={-1}>
              RAG X-Ray Inspector
            </h2>
            {snapshot.hasData && (
              <span className={`badge ${snapshot.origin === 'live' ? 'info' : ''}`}>
                {snapshot.origin === 'live' ? 'Phản hồi trực tiếp' : 'Lịch sử đã lưu'}
              </span>
            )}
          </div>
          <p className="xray-subtitle">
            Chỉ hiển thị trường thật có trong phản hồi API hiện tại.
          </p>
        </div>
        <button
          type="button"
          className="icon-button xray-close"
          aria-label="Đóng RAG X-Ray Inspector"
          onClick={closeAndRestoreFocus}
        >
          <Icon name="close" size={18} />
        </button>
      </div>

      <div className="xray-body">
        {busy && liveStages.length > 0 && (
          <section className="xray-section" aria-label="Tiến trình SSE đang nhận">
            <div className="xray-section-head">
              <h3 className="xray-section-title">Tiến trình SSE đang nhận</h3>
              <span className="badge info">Đang xử lý</span>
            </div>
            <ol className="xray-stages">
              {liveStages.map((entry, idx) => (
                <li className="xray-stage-item" key={`${entry.stage}-${idx}`}>
                  <span className="xray-stage-step" aria-hidden="true">{idx + 1}</span>
                  <span>
                    <code className="xray-code">{entry.stage}</code>
                    {entry.label ? ` — ${entry.label}` : ''}
                  </span>
                </li>
              ))}
            </ol>
          </section>
        )}

        {assistantEntries.length > 1 && (
          <div className="xray-turn-bar">
            <label htmlFor={turnSelectId}>Chọn lượt trả lời cần soi</label>
            <select
              id={turnSelectId}
              className="xray-turn-select"
              value={activeEntry?.key || ''}
              onChange={event => onSelectKey?.(event.target.value)}
            >
              {assistantEntries.map(entry => (
                <option key={entry.key} value={entry.key}>
                  {`Lượt #${entry.turnNumber}${entry.item.mode ? ` (${entry.item.mode})` : ''}: ${shortPreview(entry.promptText || entry.item.content)}`}
                </option>
              ))}
            </select>
          </div>
        )}

        {!snapshot.hasData ? (
          <div className="xray-empty">
            <strong>Chưa có lượt trả lời nào để soi</strong>
            Hãy gửi câu hỏi cho Trợ lý thư viện hoặc mở một hội thoại đã lưu. Bảng X-Ray sẽ hiển thị chế độ định tuyến, nguồn trích dẫn, dữ liệu tài liệu và các trường API chưa trả ({NO_DATA_LABEL}).
          </div>
        ) : (
          <>
            <section className="xray-section" aria-labelledby="xray-routing-heading">
              <div className="xray-section-head">
                <h3 id="xray-routing-heading" className="xray-section-title">
                  Định tuyến &amp; Phản hồi (API)
                </h3>
                {activeTime && <span className="badge">{activeTime}</span>}
              </div>
              <dl className="xray-kv-list">
                <div className="xray-kv-row">
                  <dt>Chế độ (mode)</dt>
                  <dd>
                    {snapshot.mode ? (
                      <>
                        {snapshot.modeLabel && <span>{snapshot.modeLabel}</span>}
                        <code className="xray-code">{snapshot.mode}</code>
                      </>
                    ) : <MissingValue />}
                  </dd>
                </div>

                <div className="xray-kv-row">
                  <dt>Trạng thái (status)</dt>
                  <dd>
                    {snapshot.status ? (
                      <>
                        {snapshot.statusLabel && <span>{snapshot.statusLabel}</span>}
                        <code className="xray-code">{snapshot.status}</code>
                      </>
                    ) : <MissingValue />}
                  </dd>
                </div>

                <div className="xray-kv-row">
                  <dt>Độ trễ (API)</dt>
                  <dd>
                    {snapshot.apiLatency ? (
                      <code className="xray-code">{snapshot.apiLatency}</code>
                    ) : <MissingValue />}
                  </dd>
                </div>

                <div className="xray-kv-row">
                  <dt>Kênh truyền phản hồi</dt>
                  <dd>
                    {snapshot.transportLabel ? (
                      <span>{snapshot.transportLabel}</span>
                    ) : <MissingValue />}
                  </dd>
                </div>

                <div className="xray-kv-row">
                  <dt>Các bước xử lý SSE (status)</dt>
                  <dd>
                    {snapshot.stages.length > 0 ? (
                      <ol className="xray-stages">
                        {snapshot.stages.map((entry, idx) => (
                          <li className="xray-stage-item" key={`${entry.stage}-${idx}`}>
                            <span className="xray-stage-step" aria-hidden="true">{idx + 1}</span>
                            <span>
                              <code className="xray-code">{entry.stage}</code>
                              {entry.label && entry.label !== entry.stage ? ` — ${entry.label}` : ''}
                            </span>
                          </li>
                        ))}
                      </ol>
                    ) : <MissingValue />}
                  </dd>
                </div>

                <div className="xray-kv-row">
                  <dt>Mã yêu cầu (X-Request-Id)</dt>
                  <dd>
                    {snapshot.requestId ? (
                      <code className="xray-code">{snapshot.requestId}</code>
                    ) : <MissingValue />}
                  </dd>
                </div>

                <div className="xray-kv-row">
                  <dt>ID tin nhắn / Hội thoại</dt>
                  <dd>
                    {snapshot.messageId !== null || snapshot.conversationId !== null ? (
                      <>
                        <code className="xray-code">
                          {`msg: ${snapshot.messageId ?? NO_DATA_LABEL}`}
                        </code>
                        <code className="xray-code">
                          {`conv: ${snapshot.conversationId ?? NO_DATA_LABEL}`}
                        </code>
                      </>
                    ) : <MissingValue />}
                  </dd>
                </div>

                <div className="xray-kv-row">
                  <dt>Truy vấn ngữ cảnh (context_query)</dt>
                  <dd>
                    {snapshot.contextQuery ? (
                      <code className="xray-code">{snapshot.contextQuery}</code>
                    ) : <MissingValue />}
                  </dd>
                </div>
              </dl>
            </section>

            <section className="xray-section" aria-labelledby="xray-sources-heading">
              <div className="xray-section-head">
                <h3 id="xray-sources-heading" className="xray-section-title">
                  Nguồn trích dẫn (sources)
                </h3>
                <span className="badge">{`${snapshot.sources.length} nguồn`}</span>
              </div>
              {snapshot.sources.length === 0 ? (
                <MissingValue />
              ) : (
                <ul className="xray-item-list">
                  {snapshot.sources.map((src, idx) => (
                    <li className="xray-card" key={`${src.title}-${idx}`}>
                      <div className="xray-card-title">
                        {src.href ? (
                          <a
                            className="xray-card-link"
                            href={src.href}
                            target="_blank"
                            rel="noopener noreferrer"
                          >
                            <span>{src.title}</span>
                            <Icon name="link" size={13} />
                          </a>
                        ) : (
                          <span>{src.title}</span>
                        )}
                      </div>
                      <div className="xray-card-meta">
                        {src.review ? (
                          <span className="badge success">{src.reviewLabel || src.review}</span>
                        ) : (
                          <span className="xray-missing">{`Duyệt: ${NO_DATA_LABEL}`}</span>
                        )}
                        <span>
                          {src.checkedAt
                            ? `Đối chiếu: ${displayDate(src.checkedAt)}`
                            : `Đối chiếu: ${NO_DATA_LABEL}`}
                        </span>
                        {src.validUntil && (
                          <span>{`Hiệu lực đến: ${displayDate(src.validUntil)}`}</span>
                        )}
                        {src.unsafeUrl && (
                          <span className="badge warning">Liên kết không hợp lệ đã bị chặn</span>
                        )}
                      </div>
                      {src.excerpt ? (
                        <details className="xray-excerpt">
                          <summary>Xem trích đoạn nguồn</summary>
                          <p className="xray-excerpt-body">{src.excerpt}</p>
                        </details>
                      ) : (
                        <div className="xray-card-meta">
                          <span>Trích đoạn:</span>
                          <MissingValue />
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="xray-section" aria-labelledby="xray-context-heading">
              <div className="xray-section-head">
                <h3 id="xray-context-heading" className="xray-section-title">
                  Tài liệu &amp; Ngữ cảnh kèm theo
                </h3>
                <span className="badge">{`${snapshot.books.length} tài liệu`}</span>
              </div>
              <dl className="xray-kv-list">
                <div className="xray-kv-row">
                  <dt>Tài liệu trả về (books)</dt>
                  <dd>
                    {snapshot.books.length === 0 ? (
                      <MissingValue />
                    ) : (
                      <ul className="xray-item-list full-width">
                        {snapshot.books.map((book, idx) => (
                          <li className="xray-card" key={`${book.id ?? 'book'}-${idx}`}>
                            <div className="xray-card-title">
                              {book.href ? (
                                <a
                                  className="xray-card-link"
                                  href={book.href}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                >
                                  <span>{book.title}</span>
                                  <Icon name="link" size={13} />
                                </a>
                              ) : (
                                <span>{book.title}</span>
                              )}
                            </div>
                            <div className="xray-card-meta">
                              {book.id !== null && <code className="xray-code">{`#${book.id}`}</code>}
                              {book.kind && <span className="badge">{book.kind}</span>}
                              {book.hasMarc && <span className="badge info">Có MARC</span>}
                              {book.circulation && (
                                <span className={`badge ${book.circulation.available > 0 ? 'success' : 'warning'}`}>
                                  {book.circulation.stockDefault
                                    ? `Hạn mức mặc định: ${book.circulation.total}`
                                    : `Bản rỗi: ${book.circulation.available}/${book.circulation.total}`}
                                </span>
                              )}
                              {book.checkedAt && <span>{`Đối chiếu: ${displayDate(book.checkedAt)}`}</span>}
                            </div>
                            {book.recommendationReason && (
                              <div className="xray-card-meta">
                                <span>{`Lý do gợi ý: ${book.recommendationReason}`}</span>
                              </div>
                            )}
                          </li>
                        ))}
                      </ul>
                    )}
                  </dd>
                </div>

                <div className="xray-kv-row">
                  <dt>Gợi ý tiếp theo (suggestions)</dt>
                  <dd>
                    {snapshot.suggestions.length > 0 ? (
                      <ul className="xray-chip-list">
                        {snapshot.suggestions.map((text, idx) => (
                          <li className="xray-chip" key={`${text}-${idx}`}>{text}</li>
                        ))}
                      </ul>
                    ) : <MissingValue />}
                  </dd>
                </div>

                <div className="xray-kv-row">
                  <dt>Thẻ nghiệp vụ (circulation_action)</dt>
                  <dd>
                    {snapshot.circulationActionType ? (
                      <code className="xray-code">{snapshot.circulationActionType}</code>
                    ) : <MissingValue />}
                  </dd>
                </div>

                <div className="xray-kv-row">
                  <dt>ID danh sách theo dõi (list_book_ids)</dt>
                  <dd>
                    {snapshot.listBookIds.length > 0 ? (
                      <code className="xray-code">{snapshot.listBookIds.join(', ')}</code>
                    ) : <MissingValue />}
                  </dd>
                </div>
              </dl>
            </section>

            <section className="xray-section" aria-labelledby="xray-gaps-heading">
              <div className="xray-section-head">
                <h3 id="xray-gaps-heading" className="xray-section-title">
                  Trường API chưa trả về
                </h3>
              </div>
              <dl className="xray-kv-list">
                {snapshot.unreturnedFields.map(field => (
                  <div className="xray-kv-row" key={field.id}>
                    <dt>{field.label}</dt>
                    <dd><span className="xray-missing">{field.value}</span></dd>
                  </div>
                ))}
              </dl>
              <p className="xray-honesty-note">
                Bảng RAG X-Ray chỉ hiển thị dữ liệu thực tế có trong phản hồi JSON, sự kiện SSE và header HTTP của API hiện tại; không tự ước lượng hay bổ sung số liệu ngoài hợp đồng API.
              </p>
            </section>
          </>
        )}
      </div>
    </aside>
  )
}
