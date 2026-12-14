import { useEffect, useRef, useState } from 'react'
import { api } from '../services/chatApi.js'
import { displayDate, ExternalLink } from './UI.jsx'

export default function ReviewMatches({ item, busy, onLink }) {
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const request = useRef(null)
  useEffect(() => () => request.current?.abort(), [])

  async function compare() {
    const controller = new AbortController()
    request.current = controller
    setError('')
    setResult(null)
    setLoading(true)
    try {
      const data = await api(`/admin/review/${item.message_id}/matches`, {
        method: 'POST', signal: controller.signal,
      })
      if (!controller.signal.aborted) setResult(data)
    } catch (err) {
      if (!controller.signal.aborted) setError(err.message)
    } finally {
      if (!controller.signal.aborted) setLoading(false)
    }
  }

  return (
    <div>
      <div className="inline-actions">
        <button type="button" className="secondary" disabled={loading || busy} onClick={compare}>
          {loading ? 'Đang đối chiếu…' : result || error ? 'Đối chiếu lại' : 'Đối chiếu kho tri thức'}
        </button>
        {result && <button type="button" className="secondary" onClick={() => setResult(null)}>Thu gọn</button>}
      </div>
      {error && <p role="alert">{error}</p>}
      <div aria-live="polite" aria-busy={loading}>
        {result?.degraded && <p>Chỉ đối chiếu theo từ khóa vì tìm kiếm ngữ nghĩa chưa khả dụng.</p>}
        {result?.matches.length === 0 && <p>Chưa tìm thấy FAQ đã duyệt phù hợp và còn hiệu lực.</p>}
        {result?.matches.length > 0 && <p>Đây là gợi ý từ kho đã duyệt. Hãy kiểm tra nội dung và nguồn trước khi sử dụng.</p>}
        {result?.matches.map(match => (
          <section className="notice review-content" key={match.id}>
            <h3>#{match.id} · {match.question}</h3>
            <p className="message-content">{match.answer}</p>
            <div className="sources">
              <ExternalLink className="source-link" href={match.source_url}>{match.source_title}</ExternalLink>
              <span>Kiểm tra ngày {displayDate(match.checked_at)}</span>
              {item.sources?.some(source => source.url === match.source_url) && <span className="badge">Trùng URL nguồn đã gửi</span>}
            </div>
            {onLink && <button type="button" className="secondary" disabled={busy} onClick={() => onLink(match)}>
              Liên kết #{match.id} và đánh dấu đã xử lý
            </button>}
          </section>
        ))}
      </div>
    </div>
  )
}
