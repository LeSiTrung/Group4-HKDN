import { useState } from 'react'
import { SafeMarkdown } from '../utils/safeMarkdown.jsx'
import { displayDate, ExternalLink } from './UI.jsx'
import { api } from '../services/chatApi.js'
import { formatCitation } from '../utils/citations.js'

const glossary = [
  [/\bOPAC\b/i, 'OPAC là mục lục trực tuyến để tra cứu tài liệu thư viện.'],
  [/\bDDC\b/i, 'DDC là hệ thống phân loại theo chủ đề, giúp tìm vị trí sách.'],
  [/\bISBN\b/i, 'ISBN là mã định danh của một ấn bản sách.'],
  [/ĐKCB\b|đăng ký cá biệt/i, 'Số đăng ký cá biệt giúp phân biệt từng bản sách trong thư viện.'],
  [/\bMARC\b/i, 'MARC là định dạng lưu các thông tin mô tả tài liệu như tác giả, nhan đề và chủ đề.'],
]

export function PinBook({ id }) {
  const [state, setState] = useState('')
  async function pin() {
    setState('pending')
    try {
      await api('/memory/books/' + id, { method: 'POST' })
      setState('saved')
    } catch (err) {
      setState(err.message)
    }
  }
  return <>
    <button type="button" className="text-button chat-book-link" disabled={['pending','saved'].includes(state)} onClick={pin}>
      {state === 'saved' ? 'Đã ghim vào trí nhớ' : state === 'pending' ? 'Đang ghim…' : 'Ghim vào trí nhớ'}
    </button>
    {state && !['pending','saved'].includes(state) && <small role="alert">{state}</small>}
  </>
}

export default function AnswerPresentation({ item }) {
  const [style, setStyle] = useState('full')
  const [expanded, setExpanded] = useState(false)
  const content = item.content || ''
  const sources = item.sources || []
  const today = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Ho_Chi_Minh' }).format(new Date())
  const uncertain = item.status === 'needs_confirmation' || sources.some(s => s.valid_until && s.valid_until < today)
  const verified = sources.length > 0 && sources.every(s => s.review === 'verified' && s.checked_at)
  const parts = content.trim().split(/\n\s*\n/)
  const short = !uncertain && parts.length > 1 && style === 'short'
  const keyPoints = parts.filter((part,i) => i === 0 || /lưu ý|ngoại lệ|điều kiện|chỉ áp dụng|không áp dụng|cần xác nhận/i.test(part))
  const brief = item.mode === 'catalog' && item.books?.length
    ? [parts[0], ...item.books.map(book => '• ' + [book.title, book.author, book.year].filter(Boolean).join(' — ')), ...keyPoints.slice(1)]
    : keyPoints
  const definitions = glossary.filter(([term]) => term.test(content))
  return <>
    <div className="message-content">
      {style === 'steps' && parts.length > 1
        ? <ol>{parts.map((part,i) => <li key={i}><SafeMarkdown text={part} /></li>)}</ol>
        : <SafeMarkdown text={short ? brief.join('\n\n') : content} />}
      {short && <button type="button" className="text-button" onClick={() => setStyle('full')}>Xem đầy đủ các điều kiện và lưu ý</button>}
      {style === 'beginner' && definitions.map(([,text]) => <p key={text} className="subtle">{text}</p>)}
    </div>
    {(parts.length > 1 || definitions.length > 0 || sources.length > 0) && <div className="answer-options">
      <select aria-label="Cách trình bày câu trả lời" value={style} onChange={e => {
        setStyle(e.target.value)
        setExpanded(e.target.value === 'academic')
      }}>
        <option value="full">Chi tiết</option>
        {parts.length > 1 && !uncertain && <option value="short">Ngắn gọn</option>}
        {parts.length > 1 && <option value="steps">{item.mode === 'catalog' ? 'Theo từng ý' : 'Từng bước'}</option>}
        {definitions.length > 0 && <option value="beginner">Người mới · giải thích thuật ngữ</option>}
        {sources.length > 0 && <option value="academic">Học thuật · kèm nguồn</option>}
      </select>
    </div>}
    {sources.length > 0 && <details className="answer-evidence" open={expanded} onToggle={event => setExpanded(event.currentTarget.open)}>
      <summary>{uncertain ? 'Cần thư viện xác nhận' : verified ? 'Nguồn đã xác minh' : 'Thông tin tham khảo'} · {sources.length} nguồn</summary>
      {expanded && <ol>{sources.map((source,i) => <li key={i}>
        <ExternalLink aria-label={`Nguồn ${i + 1} · ${source.title || 'Thư viện'}`} href={source.url}>{source.title || 'Nguồn thư viện'}</ExternalLink>
        {source.checked_at && <small> · Đối chiếu {displayDate(source.checked_at)}</small>}
        {source.valid_until && <small> · Hiệu lực đến {displayDate(source.valid_until)}</small>}
        {style === 'academic' && item.books?.filter(book => source.url && (book.url || book.source_url) === source.url).map(book =>
          <p key={book.id}>{formatCitation(book, 'apa').text}</p>)}
        {source.excerpt && <blockquote>{source.excerpt}</blockquote>}
      </li>)}</ol>}
    </details>}
  </>
}
