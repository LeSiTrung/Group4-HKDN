import { useEffect, useRef, useState } from 'react'
import { api } from '../services/chatApi.js'
import { displayDate, Empty, ErrorNotice, Icon, Modal, Notice } from './UI.jsx'

const path = '/demo/reservations'
const actions = {
  reserve: { label: 'Đăng ký mượn', confirm: 'Xác nhận đăng ký', title: 'Xác nhận đăng ký giả lập', notice: 'Đã lưu đăng ký giả lập.', method: 'PUT' },
  cancel: { label: 'Hủy đăng ký', confirm: 'Xác nhận hủy', title: 'Xác nhận hủy giả lập', notice: 'Đã hủy đăng ký giả lập.', method: 'DELETE' },
  checkout: { label: 'Nhận sách', confirm: 'Xác nhận nhận sách', title: 'Nhận sách mẫu', notice: 'Đã nhận sách mẫu.', method: 'POST' },
  renew: { label: 'Gia hạn', confirm: 'Xác nhận gia hạn', title: 'Gia hạn sách mẫu', notice: 'Đã gia hạn khoản mượn mẫu.', method: 'POST' },
  return: { label: 'Trả sách', confirm: 'Xác nhận trả sách', title: 'Trả sách mẫu', notice: 'Đã trả sách mẫu.', method: 'POST' },
}

export default function DemoLibrary({ enabled, user, sessionLoading, onLogin }) {
  const [books, setBooks] = useState(null)
  const [selected, setSelected] = useState(null)
  const [loadError, setLoadError] = useState('')
  const [actionError, setActionError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const pending = useRef(false)
  const mounted = useRef(true)
  const [refresh, setRefresh] = useState(0)

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  useEffect(() => {
    setActionError('')
    setNotice('')
  }, [user?.id])

  useEffect(() => {
    if (!enabled || !user) return
    let ignore = false
    const controller = new AbortController()
    api(path, { signal: controller.signal })
      .then(data => { if (!ignore) { setBooks(data.books); setLoadError('') } })
      .catch(err => { if (!ignore && !err.aborted) setLoadError(err.message) })
    return () => { ignore = true; controller.abort() }
  }, [enabled, user, refresh])

  async function confirm() {
    if (pending.current || !selected) return
    pending.current = true
    setBusy(true); setLoadError(''); setActionError(''); setNotice('')
    const { book, action } = selected
    const details = actions[action]
    try {
      const endpoint = `${path}/${book.id}${details.method === 'POST' ? `/${action}` : ''}`
      const data = await api(endpoint, { method: details.method })
      if (!mounted.current) return
      if (action === 'cancel') setRefresh(value => value + 1)
      else setBooks(data.books)
      setSelected(null)
      setNotice(details.notice)
    } catch (err) {
      if (!mounted.current) return
      setSelected(null)
      setActionError(err.message)
      setRefresh(value => value + 1)
    } finally {
      pending.current = false
      if (mounted.current) setBusy(false)
    }
  }

  const error = actionError || loadError

  function actionButton(book, action, disabled = false) {
    const label = actions[action].label
    return (
      <button
        className={action === 'cancel' ? 'secondary' : 'primary'}
        disabled={busy || disabled}
        aria-label={`${label} ${book.title}`}
        onClick={() => setSelected({ book, action })}
      >
        {label}
      </button>
    )
  }

  return (
    <section className="content-page">
      <div className="page-heading">
        <span className="eyebrow">MÔ PHỎNG LƯU THÔNG</span>
        <h1>Thư viện mẫu</h1>
        <p>Trải nghiệm quy trình đăng ký, nhận, gia hạn và trả tài liệu trên dữ liệu mẫu độc lập với OPAC thực tế.</p>
      </div>
      <Notice>Thử đăng ký, nhận, gia hạn và trả sách trong kho giả lập. Hạn mượn mẫu là 7 ngày và có thể gia hạn một lần thêm 7 ngày trước khi quá hạn.</Notice>
      {enabled === undefined ? (
        <div className="loading-state" role="status">Đang kiểm tra tính năng…</div>
      ) : !enabled ? (
        <div className="panel">
          <Empty icon="book" title="Thư viện mẫu hiện chưa được bật">
            Chế độ mô phỏng cũ đang tắt vì hệ thống đã bật mượn trả trực tiếp trên toàn danh mục tài liệu giấy.
          </Empty>
          <div className="inline-actions center-actions">
            <a className="primary" href="#loans">Mở Sách đang mượn</a>
            <a className="secondary" href="#catalog">Tra cứu tài liệu</a>
          </div>
        </div>
      ) : sessionLoading ? (
        <div className="loading-state" role="status">Đang kiểm tra phiên…</div>
      ) : !user ? (
        <div className="panel">
          <Empty icon="user" title="Đăng nhập để trải nghiệm">Đăng nhập tài khoản bạn đọc để lưu trạng thái đăng ký mượn mẫu của bạn.</Empty>
          <button className="primary center-button" onClick={onLogin}>Đăng nhập để đăng ký mượn</button>
        </div>
      ) : (
        <>
          <ErrorNotice>{error}</ErrorNotice>
          {error && <button className="secondary" onClick={() => { setLoadError(''); setActionError(''); setRefresh(value => value + 1) }}>Tải lại danh mục mẫu</button>}
          {notice && <div className="notice success-notice" role="status"><Icon name="check" /><span>{notice}</span></div>}
          {!books && !error && <div className="loading-state" role="status">Đang tải danh mục mẫu…</div>}
          <div className="demo-grid">
            {books?.map(book => {
              const overdue = Boolean(book.due_date && book.overdue)
              const statusTone = overdue ? 'warning' : book.due_date ? 'success' : book.reserved ? 'warning' : book.available > 0 ? 'success' : 'warning'
              const statusLabel = overdue ? 'Quá hạn' : book.due_date ? 'Đang mượn mẫu' : book.reserved ? 'Đã đăng ký' : book.available > 0 ? `Còn ${book.available} bản mẫu` : 'Hết bản mẫu'
              return (
                <article className="panel demo-book-card" key={book.id}>
                  <div className="demo-card-head">
                    <span className={`badge ${statusTone}`}>{statusLabel}</span>
                    {book.renewed && <span className="badge">Đã gia hạn</span>}
                  </div>
                  <h3>{book.title}</h3>
                  <p className="subtle">{book.available > 0 ? `Còn ${book.available} bản mẫu` : 'Hết bản mẫu'}</p>
                  {book.due_date ? (
                    <>
                      <p><strong>{overdue ? 'Quá hạn mẫu' : 'Đang mượn mẫu'}</strong> · Hạn trả {displayDate(book.due_date)}</p>
                      {overdue
                        ? <p className="subtle">Khoản mượn mẫu đã quá hạn — không thể gia hạn, hãy trả sách mẫu.</p>
                        : book.renewed && <p className="subtle">Đã dùng lượt gia hạn mẫu.</p>}
                      <div className="form-actions">{actionButton(book, 'renew', book.renewed || overdue)}{actionButton(book, 'return')}</div>
                    </>
                  ) : book.reserved ? (
                    <>
                      <p><strong>Bạn đã đăng ký</strong></p>
                      <div className="form-actions">{actionButton(book, 'checkout')}{actionButton(book, 'cancel')}</div>
                    </>
                  ) : (
                    <div className="form-actions">{actionButton(book, 'reserve', book.available === 0)}</div>
                  )}
                </article>
              )
            })}
          </div>
        </>
      )}
      {selected && (
        <Modal title={actions[selected.action].title} onClose={() => { if (!busy) setSelected(null) }}>
          <p><strong>{selected.book.title}</strong></p>
          <p>Thao tác áp dụng cho tài khoản của bạn trong Thư viện mẫu.</p>
          <div className="form-actions">
            <button className="secondary" disabled={busy} onClick={() => setSelected(null)}>Quay lại</button>
            <button className="primary" disabled={busy} onClick={confirm}>{busy ? 'Đang xử lý…' : actions[selected.action].confirm}</button>
          </div>
        </Modal>
      )}
    </section>
  )
}
