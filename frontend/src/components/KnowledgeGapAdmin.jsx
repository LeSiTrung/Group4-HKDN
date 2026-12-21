import ReviewMatches from './ReviewMatches.jsx'
import { useState } from 'react'
import { displayDate, displayTime, Empty, ExternalLink, Field, Icon, Notice, Status } from './UI.jsx'

export default function KnowledgeGapAdmin({
  rows,
  loading,
  busy = false,
  query,
  onQuery,
  onCreateKnowledge,
  onResolveGap,
  onReopenGap,
}) {
  const [searchInput, setSearchInput] = useState(query.q || '')
  const [dismissingId, setDismissingId] = useState(null)
  const [dismissNote, setDismissNote] = useState('')
  const pages = rows ? Math.max(1, Math.ceil(rows.total / rows.page_size)) : 1
  const hasSummary = Boolean(rows?.summary)
  const summary = rows?.summary || {
    total: 0,
    open: 0,
    resolved: 0,
    dismissed: 0,
    not_found: 0,
    needs_confirmation: 0,
    clarify: 0,
    fallback: 0,
  }
  const openCount = summary.open ?? summary.total ?? 0
  const resolvedCount = (summary.resolved ?? 0) + (summary.dismissed ?? 0)
  const topQuestions = Array.isArray(rows?.top_questions) ? rows.top_questions : []

  const summaryItems = [
    { key: 'all', label: 'Chưa xử lý', value: openCount },
    { key: 'not_found', label: 'Chưa đủ thông tin', value: summary.not_found },
    { key: 'needs_confirmation', label: 'Cần xác nhận', value: summary.needs_confirmation },
    { key: 'clarify', label: 'Cần làm rõ', value: summary.clarify },
    { key: 'fallback', label: 'Dự phòng AI', value: summary.fallback },
  ]

  function submitSearch(event) {
    event.preventDefault()
    onQuery({ ...query, q: searchInput.trim(), page: 1 })
  }

  return (
    <>
      <Notice>Hiển thị các lượt chatbot chưa trả lời dứt điểm, cần xác nhận hoặc dùng chế độ dự phòng cùng câu hỏi liền trước để bổ sung kho tri thức. Không kèm thông tin tài khoản hay toàn bộ hội thoại.</Notice>
      {rows && (
        <section className="gap-summary-grid" aria-label="Tổng hợp khoảng trống tri thức">
          {summaryItems.map(entry => {
            const active = query.kind === entry.key && (query.state || 'open') === 'open'
            return (
            <button
              type="button"
              key={entry.key}
              aria-pressed={active}
              className={`panel gap-summary-card ${active ? 'is-active' : ''}`}
              disabled={loading || busy}
              onClick={() => onQuery({ q: searchInput.trim(), state: 'open', kind: entry.key, page: 1 })}
            >
              <span className="kpi-label">{entry.label}</span>
              <strong className="gap-summary-value">{Number(entry.value ?? 0).toLocaleString('vi-VN')}</strong>
            </button>
            )
          })}
        </section>
      )}
      {topQuestions.length > 0 && (
        <section className="panel stack" aria-label="Câu hỏi thường gặp cần bổ sung">
          <div className="inline-actions space-between">
            <h3>Câu hỏi lặp lại cần bổ sung tri thức</h3>
            <span className="badge info">Top {topQuestions.length}</span>
          </div>
          <div className="top-gap-list">
            {topQuestions.map((item, index) => (
              <div className="top-gap-row" key={`${item.question}-${index}`}>
                <div className="top-gap-copy">
                  <div className="inline-actions">
                    <span className="badge warning">{item.count} lượt</span>
                    <Status value={item.latest_status} />
                  </div>
                  <p className="message-content">{item.question}</p>
                </div>
                {onCreateKnowledge && (
                  <button
                    type="button"
                    className="secondary fit"
                    disabled={busy}
                    onClick={() => onCreateKnowledge({ question: item.question, answer: '', sources: [] })}
                  >
                    <Icon name="plus" size={15} />Tạo bản nháp
                  </button>
                )}
              </div>
            ))}
          </div>
        </section>
      )}
      <form className="filter-row gap-filter-row" onSubmit={submitSearch}>
        <label className="input-with-icon">
          <Icon name="search" />
          <input
            aria-label="Tìm câu hỏi trong khoảng trống tri thức"
            value={searchInput}
            maxLength={200}
            disabled={loading}
            onChange={event => setSearchInput(event.target.value)}
            placeholder="Tìm từ khóa câu hỏi hoặc câu trả lời…"
          />
        </label>
        <Field label="Trạng thái xử lý">
          <select
            aria-label="Lọc trạng thái xử lý khoảng trống"
            value={query.state || 'open'}
            disabled={loading}
            onChange={event => onQuery({ ...query, q: searchInput.trim(), state: event.target.value, page: 1 })}
          >
            <option value="open">Chưa xử lý{hasSummary ? ` (${openCount})` : ''}</option>
            <option value="resolved">Đã xử lý / Bỏ qua{hasSummary ? ` (${resolvedCount})` : ''}</option>
            <option value="all">Tất cả{hasSummary ? ` (${summary.total})` : ''}</option>
          </select>
        </Field>
        <Field label="Lọc loại khoảng trống">
          <select
            aria-label="Lọc loại khoảng trống"
            value={query.kind}
            disabled={loading}
            onChange={event => onQuery({ ...query, q: searchInput.trim(), kind: event.target.value, page: 1 })}
          >
            <option value="all">Tất cả loại{hasSummary ? ` (${openCount})` : ''}</option>
            <option value="not_found">Chưa đủ thông tin{hasSummary ? ` (${summary.not_found})` : ''}</option>
            <option value="needs_confirmation">Cần xác nhận{hasSummary ? ` (${summary.needs_confirmation})` : ''}</option>
            <option value="clarify">Cần làm rõ{hasSummary ? ` (${summary.clarify})` : ''}</option>
            <option value="fallback">Dự phòng AI{hasSummary ? ` (${summary.fallback})` : ''}</option>
          </select>
        </Field>
        <button type="submit" className="secondary fit" disabled={loading}>Lọc</button>
        {(searchInput || query.q || query.kind !== 'all' || (query.state || 'open') !== 'open') && (
          <button type="button" className="text-button" disabled={loading} onClick={() => {
            setSearchInput('')
            onQuery({ q: '', kind: 'all', state: 'open', page: 1 })
          }}>Đặt lại bộ lọc</button>
        )}
      </form>
      {rows && (
        <div className={`results-list ${loading ? 'is-refreshing' : ''}`}>
          {rows.items.length ? rows.items.map(item => {
            const resolved = item.resolution
            return (
              <article className="panel stack" key={item.message_id}>
                <div className="inline-actions space-between">
                  <div className="inline-actions">
                    <Status value={item.status} />
                    <Status value={item.mode} />
                    {resolved && (
                      <span className={`badge ${resolved.resolution === 'resolved' ? 'success' : ''}`}>
                        {resolved.resolution === 'resolved'
                          ? (resolved.knowledge_id ? `Đã liên kết tri thức #${resolved.knowledge_id}` : 'Đã xử lý')
                          : 'Đã bỏ qua (ngoài phạm vi)'}
                      </span>
                    )}
                    {item.created_at && (
                      <small className="subtle">
                        {displayDate(item.created_at)} {displayTime(item.created_at)}
                      </small>
                    )}
                  </div>
                  <div className="inline-actions">
                    {!resolved && onCreateKnowledge && item.question && (
                      <button type="button" className="secondary" disabled={busy} onClick={() => onCreateKnowledge(item)}>
                        <Icon name="plus" size={15} />Tạo tri thức từ câu hỏi
                      </button>
                    )}
                    {!resolved && onResolveGap && (
                      <>
                        <button
                          type="button"
                          className="secondary"
                          disabled={busy}
                          onClick={() => onResolveGap(item.message_id, 'resolved')}
                        >
                          <Icon name="check" size={15} />Đánh dấu đã xử lý
                        </button>
                        <button
                          type="button"
                          className="text-button"
                          disabled={busy}
                          onClick={() => onResolveGap(item.message_id, 'dismissed')}
                        >
                          Bỏ qua
                        </button>
                        <button
                          type="button"
                          className="text-button"
                          disabled={busy}
                          onClick={() => { setDismissingId(item.message_id); setDismissNote('') }}
                        >
                          Bỏ qua kèm ghi chú
                        </button>
                      </>
                    )}
                    {resolved && onReopenGap && (
                      <button
                        type="button"
                        className="secondary"
                        disabled={busy}
                        onClick={() => onReopenGap(item.message_id)}
                      >
                        <Icon name="refresh" size={15} />Mở lại
                      </button>
                    )}
                  </div>
                </div>
                {!resolved && dismissingId === item.message_id && onResolveGap && (
                  <form
                    className="notice warning-notice stack"
                    onSubmit={async event => {
                      event.preventDefault()
                      await onResolveGap(item.message_id, 'dismissed', null, dismissNote.trim())
                      setDismissingId(null)
                      setDismissNote('')
                    }}
                  >
                    <strong>Xác nhận bỏ qua câu hỏi này khỏi hàng đợi?</strong>
                    <input
                      type="text"
                      aria-label="Ghi chú lý do bỏ qua"
                      maxLength={300}
                      placeholder="Ghi chú lý do bỏ qua (tùy chọn, VD: ngoài phạm vi thư viện)…"
                      value={dismissNote}
                      onChange={event => setDismissNote(event.target.value)}
                    />
                    <div className="inline-actions">
                      <button type="button" className="secondary compact-action" disabled={busy} onClick={() => { setDismissingId(null); setDismissNote('') }}>Hủy</button>
                      <button type="submit" className="primary compact-action" disabled={busy}>Xác nhận bỏ qua</button>
                    </div>
                  </form>
                )}
                <div><h3>Câu hỏi của bạn đọc</h3><p className="message-content">{item.question || 'Không có câu hỏi liền trước.'}</p></div>
                <div><h3>Câu trả lời đã gửi</h3><p className="message-content">{item.answer}</p></div>
                {resolved?.note && <div><h3>Ghi chú xử lý</h3><p className="message-content">{resolved.note}</p></div>}
                {item.sources?.length > 0 && (
                  <div className="sources">
                    <span className="eyebrow">NGUỒN ĐÃ ĐỐI CHIẾU</span>
                    {item.sources.map((source, index) => (
                      <ExternalLink className="source-link" key={index} href={source.url}>
                        {source.title || 'Nguồn thư viện'}
                      </ExternalLink>
                    ))}
                  </div>
                )}
                {item.question && <ReviewMatches item={item} busy={busy} onLink={!resolved && onResolveGap ? match => onResolveGap(item.message_id, 'resolved', match) : undefined} />}
              </article>
            )
          }) : <Empty title="Chưa ghi nhận khoảng trống tri thức">Các câu hỏi chưa có câu trả lời dứt điểm sẽ xuất hiện tại đây để thư viện bổ sung FAQ.</Empty>}
        </div>
      )}
      <nav className="inline-actions pagination" aria-label="Phân trang khoảng trống tri thức">
        <button className="secondary" disabled={loading || query.page <= 1} onClick={() => onQuery({ ...query, page: query.page - 1 })}>Trang trước</button>
        <span aria-live="polite">Trang {query.page}{rows ? ` / ${pages}` : ''}</span>
        <button className="secondary" disabled={loading || !rows || query.page >= pages} onClick={() => onQuery({ ...query, page: query.page + 1 })}>Trang sau</button>
      </nav>
    </>
  )
}
