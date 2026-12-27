import { displayDate } from './UI.jsx'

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

export default function AnswerOrigin({ item }) {
  const steps = STEPS[item.mode]
  const sources = Array.isArray(item.sources) ? item.sources : []
  if (!steps || item.incomplete || !['answered', 'reviewed_public', 'needs_confirmation'].includes(item.status)) return null
  if (item.mode !== 'circulation' && !sources.length) return null
  const checked = sources.map(source => source?.checked_at).filter(value => typeof value === 'string' && value).sort().at(-1)
  return (
    <details className="answer-origin">
      <summary>Câu trả lời này được tạo thế nào?</summary>
      <ol>
        {steps.map(step => <li key={step}>{step}</li>)}
        {checked && <li>Nguồn được đối chiếu gần nhất ngày {displayDate(checked)}.</li>}
        {item.status === 'needs_confirmation' && <li>Có phần thư viện chưa xác nhận. Bạn nên hỏi lại thủ thư.</li>}
      </ol>
    </details>
  )
}
