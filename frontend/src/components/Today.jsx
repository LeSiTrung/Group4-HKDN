import { Icon } from './UI.jsx'
import './today.css'

// The four things staff do most. Each one opens its form directly.
export function QuickActions({ onStart, isAdmin, circulationEnabled }) {
  const actions = [
    ['Viết câu trả lời mới', 'edit', 'knowledge', { open: 'write' }],
    ['Đăng nội dung từ tệp', 'upload', 'knowledge', { open: 'import' }],
    circulationEnabled ? ['Mượn trả tại quầy', 'loans', 'circulation'] : null,
    ['Sửa giờ mở cửa', 'clock', 'schedules'],
    isAdmin ? ['Thêm tài khoản', 'user', 'users'] : null,
  ].filter(Boolean)
  return (
    <nav className="quick-actions" aria-label="Làm nhanh">
      {actions.map(([label, icon, tab, start]) => (
        <button type="button" key={label} onClick={() => onStart(tab, start)}><Icon name={icon} size={18} /><span>{label}</span></button>
      ))}
    </nav>
  )
}

export default function Today({ today, expiring = 0, onStart, isAdmin, circulationEnabled }) {
  const cards = [
    ['Câu hỏi chatbot chưa trả lời được', today.gaps, 'Viết câu trả lời', 'gaps'],
    isAdmin ? ['Mục chờ duyệt', today.pending, 'Xem và duyệt', 'knowledge', { filter: 'pending' }] : null,
    ['Mục bị trả lại', today.returned, 'Sửa rồi gửi lại', 'knowledge', { filter: 'returned' }],
    ['Bản nháp chưa gửi', today.drafts, isAdmin ? 'Hoàn thiện và xuất bản' : 'Hoàn thiện và gửi duyệt', 'knowledge', { filter: 'unsent' }],
    isAdmin ? null : ['Mục đang chờ duyệt', today.pending, 'Quản trị viên đang xem', 'knowledge', { filter: 'pending' }],
    ['Mục sắp hoặc đã hết hiệu lực', expiring, 'Rà soát và gia hạn', 'knowledge', { filter: 'expiring' }],
    circulationEnabled ? ['Phiếu chờ giao sách', today.reserved, 'Giao sách tại quầy', 'circulation', { loans: 'reserved' }] : null,
    circulationEnabled ? ['Sách quá hạn', today.overdue, 'Nhận trả và nhắc bạn đọc', 'circulation', { loans: 'overdue' }] : null,
    ['Yêu cầu gia hạn', today.renewals, 'Đối soát', 'renewals'],
  ].filter(Boolean)
  const waiting = cards.filter(([, count]) => count > 0)
  return (
    <section className="today" aria-label="Việc đang chờ">
      <QuickActions onStart={onStart} isAdmin={isAdmin} circulationEnabled={circulationEnabled} />
      {waiting.length > 0
        ? <div className="today-cards">
          {waiting.map(([label, count, next, tab, start]) => (
            <button type="button" className="panel today-card" key={label} onClick={() => onStart(tab, start)}>
              <strong>{Number(count).toLocaleString('vi-VN')}</strong>
              <span>{label}</span>
              <small>{next}<Icon name="arrow" size={14} /></small>
            </button>
          ))}
        </div>
        : <p className="panel today-clear"><Icon name="check" />Không còn việc tồn. Mọi câu hỏi, bản nháp và phiếu mượn đều đã xử lý.</p>}
    </section>
  )
}
