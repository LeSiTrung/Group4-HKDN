import ReviewMatches from './ReviewMatches.jsx'
import { Empty, ExternalLink, Field, Icon, Notice, Status } from './UI.jsx'

function reviewAction(row) {
  if (row.unconfirmed) return 'Xác minh quy định và ngày hiệu lực.'
  if (row.clarify) return 'Kiểm tra thông tin cần hỏi thêm.'
  if (row.no_source) return 'Đối chiếu với FAQ và bổ sung nguồn nếu cần.'
  if (row.fallback) return 'Kiểm tra tìm kiếm và chế độ dự phòng.'
  return 'Đọc nhận xét và so sánh câu trả lời với nguồn.'
}

function FeedbackInsights({ rows }) {
  if (!rows?.length) return null
  const total = rows.reduce((sum, row) => sum + row.total, 0)
  return (
    <section className="panel stack" aria-label="Phân tích chất lượng câu trả lời">
      <h3>Chủ đề cần rà soát</h3>
      <p className="subtle">{total} lượt gần nhất có đánh giá chưa hữu ích hoặc câu hỏi còn mở (tối đa 500, độc lập với bộ lọc).
        Chủ đề được suy đoán từ từ khóa. Một lượt có thể có nhiều dấu hiệu. Thiếu nguồn trích dẫn chưa đủ để kết luận câu trả lời sai.</p>
      {rows.map(row => (
        <details key={row.topic} className="feedback-topic">
          <summary><strong>{row.topic} · {row.total} lượt</strong> — {row.negative} chưa hữu ích · {row.no_source} thiếu nguồn</summary>
          <p>{row.pending} còn mở · {row.clarify} cần làm rõ · {row.unconfirmed} cần xác nhận · {row.fallback} dùng dự phòng</p>
          <p>{reviewAction(row)}</p>
        </details>
      ))}
    </section>
  )
}

export default function FeedbackAdmin({ rows, loading, query, onQuery, onCreateKnowledge }) {
  const pages = rows ? Math.max(1, Math.ceil(rows.total / rows.page_size)) : 1
  const positive = rows?.summary?.positive ?? 0
  const negative = rows?.summary?.negative ?? 0
  const ratedTotal = positive + negative
  const positiveRate = ratedTotal > 0 ? Math.round((positive / ratedTotal) * 100) : 0

  return (
    <>
      <Notice>Chỉ hiển thị câu trả lời được đánh giá, câu hỏi liền trước, nhận xét và nguồn kèm theo. Không kèm thông tin tài khoản hoặc toàn bộ hội thoại.</Notice>
      <FeedbackInsights rows={rows?.insights} />
      <div className="filter-row feedback-filter-row">
        <Field label="Lọc đánh giá">
          <select aria-label="Lọc đánh giá" value={query.rating} disabled={loading} onChange={event => onQuery({ rating: event.target.value, page: 1 })}>
            <option value="">Tất cả đánh giá</option>
            <option value="1">Hữu ích</option>
            <option value="-1">Chưa hữu ích</option>
          </select>
        </Field>
        {rows && (
          <div className="panel satisfaction-card">
            <div className="satisfaction-head">
              <strong>Tỷ lệ hài lòng</strong>
              <span>{ratedTotal > 0 ? `${positiveRate}%` : 'Chưa có dữ liệu'}</span>
            </div>
            <div className={`satisfaction-bar ${ratedTotal > 0 ? 'has-ratings' : ''}`} aria-hidden="true">
              <div className="satisfaction-fill" style={{ width: `${positiveRate}%` }} />
            </div>
            <small className="subtle">Tổng đánh giá: Hữu ích: {positive} · Chưa hữu ích: {negative}. Kết quả theo bộ lọc: {rows.total}.</small>
            {negative > 0 && (
              <button type="button" className="text-button fit" disabled={loading}
                onClick={() => onQuery({ rating: query.rating === '-1' ? '' : '-1', page: 1 })}>
                {query.rating === '-1' ? 'Xem tất cả phản hồi' : `Rà soát ${negative} đánh giá chưa hữu ích`}
              </button>
            )}
          </div>
        )}
      </div>
      {rows && (
        <div className={`results-list ${loading ? 'is-refreshing' : ''}`}>
          {rows.items.length ? rows.items.map(item => (
            <article className="panel stack" key={item.message_id}>
              <div className="inline-actions space-between">
                <div className="inline-actions">
                  <span className={`badge ${item.rating === 1 ? 'success' : 'warning'}`}>{item.rating === 1 ? 'Hữu ích' : 'Chưa hữu ích'}</span>
                  <Status value={item.status} />
                  <Status value={item.mode} />
                </div>
                {onCreateKnowledge && item.question && (
                  <button type="button" className="secondary" onClick={() => onCreateKnowledge(item)}>
                    <Icon name="plus" size={15} />Tạo tri thức từ phản hồi
                  </button>
                )}
              </div>
              <div><h3>Câu hỏi</h3><p className="message-content">{item.question || 'Không có câu hỏi liền trước.'}</p></div>
              <div><h3>Câu trả lời</h3><p className="message-content">{item.answer}</p></div>
              {item.comment && <div><h3>Nhận xét</h3><p className="message-content">{item.comment}</p></div>}
              {item.sources.length > 0 && (
                <div className="sources">
                  <span className="eyebrow">NGUỒN KÈM CÂU TRẢ LỜI</span>
                  {item.sources.map((source, index) => <ExternalLink className="source-link" key={index} href={source.url}>{source.title || 'Nguồn thư viện'}</ExternalLink>)}
                </div>
              )}
              {item.question && <ReviewMatches item={item} />}
            </article>
          )) : <Empty title="Chưa có phản hồi phù hợp">Đánh giá do bạn đọc chủ động gửi sẽ xuất hiện tại đây.</Empty>}
        </div>
      )}
      <nav className="inline-actions pagination" aria-label="Phân trang phản hồi">
        <button className="secondary" disabled={loading || query.page <= 1} onClick={() => onQuery({ ...query, page: query.page - 1 })}>Trang trước</button>
        <span aria-live="polite">Trang {query.page}{rows ? ` / ${pages}` : ''}</span>
        <button className="secondary" disabled={loading || !rows || query.page >= pages} onClick={() => onQuery({ ...query, page: query.page + 1 })}>Trang sau</button>
      </nav>
    </>
  )
}
