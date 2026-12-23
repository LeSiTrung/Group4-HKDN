import { cloneElement, Component, useEffect, useId, useRef, useState } from 'react'
import { safeUrl } from '../services/chatApi.js'
import { resetLazyViews } from './lazyViews.js'

const paths = {
  code: 'M7 7l-5 5 5 5 M17 7l5 5-5 5 M14 4l-4 16',
  parcel: 'M3 7l9-5 9 5v10l-9 5-9-5z M3 7l9 5 9-5 M12 12v10 M8 4.5l9 5v4',
  loans: 'M4 4h12a2 2 0 0 1 2 2v4 M4 4v15h6 M4 15h6 M8 4v7l2-2 2 2V4 M22 17a5 5 0 1 1-10 0 5 5 0 1 1 10 0 M17 14v3l2 1',
  filters: 'M3 7h4m4 0h10M3 17h10m4 0h4 M11 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M17 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  mail: 'M3 5h18v14H3z M3 6l9 7 9-7',
  lock: 'M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3',
  book: 'M4 4h6a3 3 0 0 1 3 3v14a4 4 0 0 0-4-3H4z M20 4h-4a3 3 0 0 0-3 3v14a4 4 0 0 1 4-3h3z',
  chat: 'M21 11.5a8.5 8.5 0 0 1-8.5 8.5H4l-2 2v-9.5A8.5 8.5 0 0 1 10.5 4h2a8.5 8.5 0 0 1 8.5 7.5z M7 10h10 M7 14h6',
  search: 'M21 21l-5-5 M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0z',
  plus: 'M12 5v14 M5 12h14',
  arrow: 'M5 12h14 M13 6l6 6-6 6',
  send: 'M22 2L9 15 M22 2l-7 20-6-7-7-6z',
  clock: 'M12 8v5l3 2 M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0z',
  user: 'M20 21v-2a6 6 0 0 0-6-6h-4a6 6 0 0 0-6 6v2 M16 6a4 4 0 1 1-8 0 4 4 0 0 1 8 0z',
  shield: 'M12 3l8 4v5c0 5-8 9-8 9s-8-4-8-9V7z M8 12l3 3 5-6',
  link: 'M10 13a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-2 2 M14 11a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l2-2',
  trash: 'M3 6h18 M9 6V3h6v3 M5 6l1 15h12l1-15 M10 10v7 M14 10v7',
  mic: 'M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3z M5 10v2a7 7 0 0 0 14 0v-2 M12 19v3 M8 22h8',
  volume: 'M11 5L6 9H2v6h4l5 4z M15 8a6 6 0 0 1 0 8 M18 4a11 11 0 0 1 0 16',
  stop: 'M6 6h12v12H6z',
  close: 'M6 6l12 12 M6 18L18 6',
  menu: 'M4 6h16 M4 12h16 M4 18h16',
  download: 'M12 3v12 M7 10l5 5 5-5 M4 16v5h16v-5',
  check: 'M5 12l4 4L19 6',
  globe: 'M2 12h20 M12 2a17 17 0 0 1 0 20 17 17 0 0 1 0-20 M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0z',
  edit: 'M16 3l5 5-12 12H4v-5z M13 6l5 5',
  refresh: 'M20 7v5h-5 M4 17v-5h5 M5 8a8 8 0 0 1 13-3l2 3 M19 16a8 8 0 0 1-13 3l-2-3',
  info: 'M12 11v6 M12 7h.01 M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0z',
  thumb: 'M7 10v11H3V10z M7 10l5-8a3 3 0 0 1 2 4l-1 4h6a2 2 0 0 1 2 2l-2 8H7',
  copy: 'M9 9h10v12H9z M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1',
  bookmark: 'M6 3h12a1 1 0 0 1 1 1v17l-7-4-7 4V4a1 1 0 0 1 1-1z',
  sun: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z M12 2v2 M12 20v2 M4.93 4.93l1.41 1.41 M17.66 17.66l1.41 1.41 M2 12h2 M20 12h2 M6.34 17.66l-1.41 1.41 M19.07 4.93l-1.41 1.41',
  moon: 'M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z',
  monitor: 'M3 4h18v12H3z M8 20h8 M12 16v4',
  eye: 'M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6z M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z',
  eyeOff: 'M3 3l18 18 M10.6 10.6a3 3 0 0 0 4.2 4.2 M9.9 5.2A10.6 10.6 0 0 1 12 5c6.5 0 10 7 10 7a18 18 0 0 1-3.4 4.3 M6.6 6.6C3.9 8.4 2 12 2 12s3.5 7 10 7c1.6 0 3.1-.4 4.4-1',
  chevronDown: 'M6 9l6 6 6-6',
  sparkle: 'M12 3l2.2 6.8L21 12l-6.8 2.2L12 21l-2.2-6.8L3 12l6.8-2.2z',
  quote: 'M10 11H6a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1v6c0 2.5-1.5 4.2-4 5 M20 11h-4a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1v6c0 2.5-1.5 4.2-4 5',
  upload: 'M12 15V3 M7 8l5-5 5 5 M4 16v5h16v-5',
  file: 'M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z M14 2v6h6 M8 13h8 M8 17h5',
}

export function Icon({ name, size = 20, filled = false, ...props }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill={filled ? 'currentColor' : 'none'}
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      {...props}
    >
      <path d={paths[name] || paths.book} />
    </svg>
  )
}

export const ErrorNotice = ({ children }) => children ? <div className="notice error" role="alert"><Icon name="info" /><span>{children}</span></div> : null
export class ErrorBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { error: null }
  }
  static getDerivedStateFromError(error) {
    return { error }
  }
  componentDidUpdate(prevProps) {
    if (this.state.error && prevProps.resetKey !== this.props.resetKey) {
      this.resetContent()
      this.setState({ error: null })
    }
  }
  resetContent = () => (this.props.onReset || resetLazyViews)()
  handleRetry = () => {
    this.resetContent()
    this.setState({ error: null })
  }
  render() {
    if (this.state.error) {
      if (this.props.renderFallback) return this.props.renderFallback(this.handleRetry)
      return (
        <div className="content-page">
          <div className="panel stack">
            <ErrorNotice>{this.props.message || 'Không tải được nội dung này. Vui lòng thử lại.'}</ErrorNotice>
            <div className="inline-actions">
              <button type="button" className="primary" onClick={this.handleRetry}>Thử lại</button>
              <button type="button" className="secondary" onClick={() => window.location.reload()}>Tải lại trang</button>
              {this.props.onClose && (
                <button type="button" className="secondary" onClick={() => { this.resetContent(); this.setState({ error: null }); this.props.onClose() }}>Đóng</button>
              )}
            </div>
          </div>
        </div>
      )
    }
    return this.props.children
  }
}
export const Notice = ({ children }) => <div className="notice"><Icon name="info" /><span>{children}</span></div>
export function Empty({ icon = 'book', title, children }) {
  return <div className="empty"><div className="empty-icon"><Icon name={icon} size={30} /></div><h3>{title}</h3><p>{children}</p></div>
}
const INTERACTIVE_LINK_CLASSES = new Set(['primary', 'secondary', 'text-button', 'compact-action'])

export function ExternalLink({ href, children, fallback, className, target: _target, rel: _rel, ...props }) {
  const url = safeUrl(href)
  if (!url) {
    if (fallback !== undefined) return fallback
    const inertClass = className
      ? className.split(/\s+/).filter(token => token && !INTERACTIVE_LINK_CLASSES.has(token)).join(' ')
      : ''
    return <span {...props} className={inertClass || undefined}>{children}</span>
  }
  return <a {...props} className={className} href={url} target="_blank" rel="noopener noreferrer">{children}</a>
}
export function Modal({ title, onClose, className = '', children, overline, focusResetKey, unsavedChanges = false }) {
  const titleId = useId()
  const ref = useRef(null)
  const pointerDownInside = useRef(false)
  const heading = useRef(null)
  const closeButton = useRef(null)
  const previousTitle = useRef(title)
  const previousFocusResetKey = useRef(focusResetKey)
  const [confirmDiscard, setConfirmDiscard] = useState(false)
  useEffect(() => {
    if (!unsavedChanges) setConfirmDiscard(false)
  }, [unsavedChanges])
  const requestClose = () => {
    if (unsavedChanges && !confirmDiscard) {
      setConfirmDiscard(true)
      ref.current?.scrollTo?.({ top: 0, behavior: 'smooth' })
      return
    }
    setConfirmDiscard(false)
    onClose()
  }
  useEffect(() => {
    // Keep focus in this dialog when its body changes without remounting it.
    if (previousFocusResetKey.current !== focusResetKey) {
      previousFocusResetKey.current = focusResetKey
      setConfirmDiscard(false)
      ref.current.scrollTop = 0
      closeButton.current?.focus({ preventScroll: true })
    }
  }, [focusResetKey])
  useEffect(() => {
    if (previousTitle.current !== title && heading.current) {
      setConfirmDiscard(false)
      ref.current.scrollTop = 0
      heading.current.focus({ preventScroll: true })
    }
    previousTitle.current = title
  }, [title])
  useEffect(() => {
    const node = ref.current
    const trigger = document.activeElement
    if (!node.open) node.showModal()
    const autoFocusTarget = node.querySelector('[data-autofocus], [autofocus]')
    if (autoFocusTarget && typeof autoFocusTarget.focus === 'function') {
      autoFocusTarget.focus({ preventScroll: true })
    }
    const viewport = window.visualViewport
    let frame
    function fitDialog() {
      if (!viewport || viewport.scale !== 1 || !viewport.height) return
      node.style.setProperty('--dialog-height', viewport.height + 'px')
      node.style.setProperty('--dialog-top', viewport.offsetTop + 'px')
      node.classList.toggle('is-short', viewport.height < 500)
    }
    function resizeDialog() {
      fitDialog()
      if (frame != null) cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        const field = document.activeElement
        if (node.contains(field) && field.matches('input,textarea,select')) {
          field.scrollIntoView({ block: 'nearest' })
        }
      })
    }
    fitDialog()
    viewport?.addEventListener('resize', resizeDialog)
    viewport?.addEventListener('scroll', fitDialog)
    return () => {
      if (frame != null) cancelAnimationFrame(frame)
      viewport?.removeEventListener('resize', resizeDialog)
      viewport?.removeEventListener('scroll', fitDialog)
      if (node.open) node.close()
      if (trigger && trigger.isConnected && typeof trigger.focus === 'function') trigger.focus()
    }
  }, [])
  return (
    <dialog
      ref={ref}
      className={`modal ${className}`.trim()}
      aria-labelledby={titleId}
      onCancel={event => { event.preventDefault(); requestClose() }}
      onMouseDown={event => { pointerDownInside.current = event.target !== ref.current }}
      onClick={event => {
        const startedInside = pointerDownInside.current
        pointerDownInside.current = false
        if (!startedInside && event.target === ref.current) {
          const rect = ref.current.getBoundingClientRect()
          if (!event.detail || event.clientX < rect.left || event.clientX > rect.right ||
              event.clientY < rect.top || event.clientY > rect.bottom) requestClose()
        }
      }}
    >
      <div className="modal-head">
        {overline ? <div>{overline}<h2 id={titleId} ref={heading} tabIndex={-1}>{title}</h2></div> : <h2 id={titleId} ref={heading} tabIndex={-1}>{title}</h2>}
        <button ref={closeButton} type="button" className="icon-button" aria-label="Đóng hộp thoại" onClick={requestClose}><Icon name="close" /></button>
      </div>
      {confirmDiscard && (
        <div className="notice warning-notice modal-discard-bar" role="alert">
          <span>Bạn có thay đổi chưa lưu. Vẫn đóng hộp thoại?</span>
          <div className="inline-actions">
            <button type="button" className="secondary compact-action" onClick={() => setConfirmDiscard(false)}>Tiếp tục sửa</button>
            <button type="button" className="danger compact-action" onClick={() => { setConfirmDiscard(false); onClose() }}>Đóng và bỏ thay đổi</button>
          </div>
        </div>
      )}
      <div className="modal-body">{children}</div>
    </dialog>
  )
}
export function Field({ label, children, hint, error }) {
  const id = useId()
  const described = [error && `${id}-error`, hint && `${id}-hint`].filter(Boolean).join(' ')
  const control = described ? cloneElement(children, { 'aria-describedby': described, ...(error ? { 'aria-invalid': true } : {}) }) : children
  return <div className="field"><label className="field-control"><span>{label}</span>{control}</label>{error && <small id={`${id}-error`} className="field-error">{error}</small>}{hint && <small id={`${id}-hint`}>{hint}</small>}</div>
}
export function Status({ value }) {
  if (value === 'closed') return <span className="badge warning">Nghỉ phục vụ cả ngày</span>
  if (value === 'succeeded') return <span className="badge success">Đã xác nhận thành công</span>
  const labels = { answered: 'Đã có câu trả lời', clarify: 'Cần làm rõ', not_found: 'Chưa đủ thông tin', out_of_scope: 'Ngoài phạm vi hỗ trợ', catalog_not_found: 'Không tìm thấy tài liệu', record_summary: 'Mô tả từ biểu ghi', stopped: 'Đã dừng giữa chừng', interrupted: 'Phản hồi bị gián đoạn', verified: 'Đã xác minh', reviewed_public: 'Nguồn công khai đã duyệt', needs_confirmation: 'Cần xác nhận', draft: 'Bản nháp', fallback: 'Tra cứu dự phòng', faq: 'Kho tri thức', rag: 'AI có nguồn', catalog: 'Tra cứu danh mục', catalog_ai: 'AI tìm tài liệu', circulation: 'Mượn trả tài liệu', reserved: 'Đã đăng ký', checked_out: 'Đang mượn', returned: 'Đã trả', cancelled: 'Đã hủy', demo_reservation: 'Thư viện mẫu', confirmed: 'Đã xác nhận', renewed: 'Đã gia hạn theo phản hồi thư viện', pending: 'Chờ đối soát', uncertain: 'Chờ đối soát', failed: 'Thất bại', completed: 'Hoàn tất', done: 'Hoàn tất', running: 'Đang chạy', queued: 'Đang chờ' }
  return <span className={`badge ${['verified', 'confirmed', 'renewed', 'done', 'completed', 'checked_out', 'returned'].includes(value) ? 'success' : ['needs_confirmation', 'pending', 'uncertain', 'failed', 'not_found', 'catalog_not_found', 'reserved', 'stopped', 'interrupted', 'fallback'].includes(value) ? 'warning' : ''}`}>{labels[value] || value || 'Chưa có trạng thái'}</span>
}
const SNAPSHOT_DISCLAIMER_RE = /(?:^|\s+)(?:Metadata được đọc trực tiếp từ bản ghi|Đây là bản chụp thông tin thư mục)[^\n]*?(?:\.(?=\s|$)|$)/gi

export function cleanBookDescription(text) {
  if (!text) return ''
  return String(text)
    .split('\n')
    .map(line => line.replace(SNAPSHOT_DISCLAIMER_RE, '').trim())
    .filter(Boolean)
    .join('\n')
    .trim()
}

export function displayDate(value) {
  if (!value) return 'Chưa cập nhật'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return 'Chưa cập nhật'
  const options = /^\d{4}-\d{2}-\d{2}$/.test(value) ? { timeZone: 'UTC' } : undefined
  return parsed.toLocaleDateString('vi-VN', options)
}
export function displayTime(value) {
  if (!value || /^\d{4}-\d{2}-\d{2}$/.test(value)) return ''
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return ''
  return parsed.toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })
}
export function formatCirculationBadge(circ, { showZeroTotal = false } = {}) {
  if (!circ) return null
  if (circ.read_on_site) {
    return { label: 'Đọc tại thư viện', title: 'Tài liệu này không cho mượn về nhà.', tone: 'info' }
  }
  const available = Number(circ.available ?? 0)
  const tone = available > 0 ? 'success' : 'warning'
  const total = Number(circ.total_copies ?? 0)
  if (circ.stock_default) {
    // The shelf count is not confirmed here, so say whether borrowing is open instead of a number.
    return { label: available > 0 ? 'Có thể mượn' : 'Hết lượt mượn', title: 'Thủ thư kiểm tra bản sách trên kệ khi giao.', tone }
  }
  const label = available > 0
    ? `Còn ${available}/${total} bản`
    : (showZeroTotal ? `Hết bản (0/${total})` : 'Hết bản')
  return { label, title: 'Tồn kho trên website', tone }
}
