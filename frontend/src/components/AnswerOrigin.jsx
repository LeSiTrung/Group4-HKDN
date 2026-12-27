import { displayDate, ExternalLink } from './UI.jsx'

// What the server did for each way of answering. Keep these in step with `mode` in backend/app/services/assistant.py.
const STEPS = {
  catalog: ['Máy chủ tìm trong danh mục sách in và tài liệu số.', 'Không dùng AI để viết câu trả lời này.'],
  catalog_ai: ['Máy chủ tìm các tài liệu phù hợp trong danh mục.', 'AI chỉ được chọn trong số tài liệu đó, không tự thêm nhan đề.'],
  circulation: ['Máy chủ đọc phiếu mượn và số bản trong kho của website.', 'Không dùng AI để viết câu trả lời này.'],
  faq: ['Máy chủ lấy nội dung từ hướng dẫn và lịch phục vụ đã nhập.', 'Không dùng AI để viết câu trả lời này.'],
  rag: [
    'Máy chủ tìm các đoạn hướng dẫn liên quan và đánh số từng câu.',
    'AI chỉ trả về số thứ tự, không tự viết nội dung.',
    'Máy chủ lấy lại nguyên văn từ nguồn và kiểm tra trước khi gửi.',
  ],
  fallback: ['AI chưa phản hồi kịp.', 'Máy chủ gửi thẳng đoạn hướng dẫn tìm được từ nguồn.'],
}

export function quotedSources(item) {
  if (!Object.hasOwn(STEPS, item.mode) || !Array.isArray(item.sources)) return []
  return item.sources.filter(source => typeof source?.excerpt === 'string' && source.excerpt.trim())
}

function checkedDate(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}(?:T.*)?$/.test(value)) return false
  const day = new Date(value.slice(0, 10))
  return Number.isFinite(Date.parse(value)) && day.toISOString().slice(0, 10) === value.slice(0, 10)
}

// The excerpt is the library's knowledge entry, worded by the team from the linked page. Never present it as that page's own words.
function SourceQuote({ source, answer }) {
  const title = typeof source.title === 'string' && source.title.trim() || 'Nguồn trích dẫn'
  return (
    <figure className="source-quote">
      {!answer.includes(source.excerpt.trim()) && <>
        <p>Đoạn trong kho kiến thức mà câu trả lời dựa vào:</p>
        <blockquote>{source.excerpt}</blockquote>
      </>}
      <figcaption>
        <span>Biên soạn từ:</span>
        <ExternalLink href={source.url}>{title}</ExternalLink>
        {source.review === 'reviewed_public' && <span>Nhóm đã đối chiếu với trang công khai.</span>}
        {source.review === 'verified' && <span>Thư viện đã xác nhận.</span>}
        {checkedDate(source.checked_at) && <span>Ngày đối chiếu: <time dateTime={source.checked_at}>{displayDate(source.checked_at)}</time></span>}
      </figcaption>
    </figure>
  )
}

export default function AnswerOrigin({ item }) {
  const steps = STEPS[item.mode]
  const sources = Array.isArray(item.sources) ? item.sources : []
  if (!Array.isArray(steps) || item.incomplete || !['answered', 'reviewed_public', 'needs_confirmation'].includes(item.status)) return null
  if (item.mode !== 'circulation' && !sources.length) return null
  const quotes = quotedSources(item)
  const checked = !quotes.length && sources.map(source => source?.checked_at).filter(checkedDate).sort().at(-1)
  return (
    <details className="answer-origin" onToggle={event => {
      if (event.currentTarget.open) event.currentTarget.scrollIntoView({ block: 'nearest' })
    }}>
      <summary>Câu trả lời này được tạo thế nào?</summary>
      <ol>
        {steps.map(step => <li key={step}>{step}</li>)}
        {checked && <li>Nguồn được đối chiếu gần nhất ngày {displayDate(checked)}.</li>}
        {item.status === 'needs_confirmation' && <li>Có phần thư viện chưa xác nhận. Bạn nên hỏi lại thủ thư.</li>}
      </ol>
      {quotes.map((source, index) => <SourceQuote key={index} source={source} answer={item.content || ''} />)}
    </details>
  )
}
