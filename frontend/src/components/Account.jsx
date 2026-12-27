import { useEffect, useRef, useState } from 'react'
import { api } from '../services/chatApi.js'
import { downloadBlob } from '../utils/download.js'
import { firstInitial } from '../utils/text.js'
import ReaderMemory from './ReaderMemory.jsx'
import { ErrorNotice, Field, Icon, Modal, Notice } from './UI.jsx'
export { AuthModal } from './AuthModal.jsx'

export default function Account({ user, onLogout, onDeleted, health: publicHealth }) {
  const [details, setDetails] = useState(null) // staff only, the public reply leaves these out
  const health = details || publicHealth
  const [error, setError] = useState('')
  const [deleteError, setDeleteError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const accountVersion = useRef(0)
  const pending = useRef(false)

  useEffect(() => {
    accountVersion.current++
    pending.current = false
    setError(''); setDeleteError(''); setNotice(''); setBusy(false); setDeleting(false)
    return () => { accountVersion.current++ }
  }, [user.id])

  useEffect(() => {
    if (user.role !== 'admin') return
    let ignore = false
    api('/admin/health').then(data => { if (!ignore && data?.capabilities) setDetails(data) }).catch(() => {})
    return () => { ignore = true }
  }, [user.id, user.role])

  async function changePassword(event) {
    event.preventDefault()
    if (pending.current) return
    pending.current = true
    const version = accountVersion.current
    setBusy(true); setError(''); setNotice('')
    const form = event.currentTarget
    try {
      await api('/auth/password', { method: 'POST', body: Object.fromEntries(new FormData(form)) })
      if (version !== accountVersion.current) return
      form.reset()
      setNotice('Đã đổi mật khẩu. Vui lòng đăng nhập lại.')
      await onLogout()
    } catch (err) {
      if (version === accountVersion.current) setError(err.message)
    } finally {
      if (version === accountVersion.current) {
        pending.current = false
        setBusy(false)
      }
    }
  }

  async function exportData() {
    if (pending.current) return
    pending.current = true
    const version = accountVersion.current
    setBusy(true); setError('')
    try {
      const data = await api('/export')
      if (version !== accountVersion.current) return
      downloadBlob(
        new Blob([JSON.stringify(data, null, 2)], { type: 'application/json;charset=utf-8' }),
        `thu-vien-lich-su-${new Date().toISOString().slice(0, 10)}.json`,
      )
      setNotice('Đã xuất dữ liệu của bạn. Giữ tệp này ở nơi riêng tư.')
    } catch (err) {
      if (version === accountVersion.current) setError(err.message)
    } finally {
      if (version === accountVersion.current) {
        pending.current = false
        setBusy(false)
      }
    }
  }

  async function deleteAccount(event) {
    event.preventDefault()
    if (pending.current) return
    pending.current = true
    const version = accountVersion.current
    setBusy(true); setDeleteError('')
    try {
      await api('/auth/me', { method: 'DELETE', body: { password: new FormData(event.currentTarget).get('password') } })
      if (version !== accountVersion.current) return
      onDeleted()
    } catch (err) {
      if (version === accountVersion.current) setDeleteError(err.message)
    } finally {
      if (version === accountVersion.current) {
        pending.current = false
        setBusy(false)
      }
    }
  }

  const capabilities = health?.capabilities
  const services = [
    ['Tài khoản và lịch sử', capabilities?.accounts && capabilities?.history, 'Sẵn sàng'],
    ['Mượn trả sách giấy', capabilities?.circulation, 'Sẵn sàng'],
    ['Giọng đọc tiếng Việt (Piper TTS)', capabilities?.speech_configured, 'Sẵn sàng'],
    ['Tìm kiếm ngữ nghĩa', capabilities?.vectors?.ready, capabilities?.vectors?.ready ? 'Sẵn sàng' : capabilities?.vectors?.configured ? 'Chưa nạp mô hình' : 'Chưa cấu hình'],
    ['Sinh câu trả lời bằng AI', Boolean(capabilities?.llm_provider && capabilities.llm_provider !== 'none'), 'Sẵn sàng'],
    ['Kết nối khoản mượn', capabilities?.library_loans_configured, 'Sẵn sàng'],
    ['Kênh Messenger', capabilities?.messenger_configured, 'Sẵn sàng'],
    ['Kênh Zalo', capabilities?.zalo_configured, 'Sẵn sàng'],
  ]

  const isAdmin = user.role === 'admin'
  const isLibrarian = user.role === 'librarian'
  const isStaff = isAdmin || isLibrarian
  const roleLabel = isAdmin ? 'Quản trị viên' : isLibrarian ? 'Thủ thư' : 'Bạn đọc'

  return (
    <div className="content-page" key={user.id}>
      <div className="page-heading">
        <span className="eyebrow">{isAdmin ? 'TÀI KHOẢN QUẢN TRỊ' : isLibrarian ? 'TÀI KHOẢN THỦ THƯ' : 'KHÔNG GIAN CÁ NHÂN'}</span>
        <h1>{isAdmin ? 'Tài khoản quản trị viên' : isLibrarian ? 'Tài khoản thủ thư' : 'Tài khoản của bạn'}</h1>
        <p>{isAdmin ? 'Quản lý bảo mật tài khoản quản trị và theo dõi trạng thái dịch vụ.' : isLibrarian ? 'Quản lý bảo mật tài khoản nghiệp vụ thư viện (biên mục, tri thức, mượn trả và lịch phục vụ).' : 'Quản lý bảo mật và dữ liệu đã lưu trên hệ thống.'}</p>
      </div>
      <ErrorNotice>{error}</ErrorNotice>
      {notice && <div className="notice success-notice" role="status"><Icon name="check" /><span>{notice}</span></div>}
      <div className="account-grid">
        <section className="panel">
          <div className="profile-header">
            <div className="profile-avatar">{firstInitial(user.name || user.email)}</div>
            <div>
              <h2>{user.name}</h2>
              <p>{user.email}</p>
              <span className={`badge ${isStaff ? 'info' : ''}`}>{roleLabel}</span>
            </div>
          </div>
          {!isStaff && (
            <>
              <div className="divider" />
              <h3>Dữ liệu của bạn</h3>
              <p className="subtle">Tải bản sao tài khoản và những cuộc trò chuyện chỉ thuộc về bạn.</p>
              <button className="secondary" onClick={exportData} disabled={busy}><Icon name="download" size={18} />Xuất dữ liệu JSON</button>
            </>
          )}
          <div className="divider" />
          <button className="secondary" onClick={onLogout} disabled={busy}>Đăng xuất</button>
        </section>
        <section className="panel">
          <h2>Đổi mật khẩu</h2>
          <p className="subtle">Bạn sẽ đăng nhập lại sau khi đổi mật khẩu.</p>
          <form className="stack" onSubmit={changePassword}>
            <Field label="Mật khẩu hiện tại"><input name="current_password" type="password" autoComplete="current-password" required maxLength={128} /></Field>
            <Field label="Mật khẩu mới" hint="Ít nhất 12 ký tự."><input name="new_password" type="password" autoComplete="new-password" required minLength={12} maxLength={128} /></Field>
            <button className="primary" disabled={busy}>Cập nhật mật khẩu</button>
          </form>
        </section>
      </div>
      {!isStaff && <ReaderMemory key={user.id} />}
      {!isStaff && (
        <section className="panel danger-zone">
          <div>
            <h2>Xóa tài khoản</h2>
            <p>Xóa vĩnh viễn tài khoản và lịch sử của bạn. Hãy xuất dữ liệu cần giữ trước khi xóa.</p>
          </div>
          <button className="danger-outline" disabled={busy} onClick={() => { setDeleteError(''); setDeleting(true) }}>Xóa tài khoản của tôi</button>
        </section>
      )}
      {isLibrarian && (
        <section className="panel stack">
          <h2>Phạm vi phân quyền Thủ thư</h2>
          <p className="subtle">Tài khoản Thủ thư phụ trách nghiệp vụ hằng ngày và được tách biệt khỏi cấu hình hệ thống.</p>
          <div className="capability-list">
            <div><strong>Kho tri thức & Khoảng trống</strong><span>Soạn bản nháp, nhập DOCX/PDF/Excel, gửi quản trị viên duyệt và xử lý câu hỏi tồn đọng</span></div>
            <div><strong>Danh mục & Biên mục MARC</strong><span>Quản lý đầu sách, nhập hàng loạt, duyệt gợi ý biên mục và chỉnh tồn kho</span></div>
            <div><strong>Mượn trả, Gia hạn & Lịch phục vụ</strong><span>Xác nhận mượn/trả, đối soát gia hạn, cập nhật giờ phục vụ 3 cơ sở</span></div>
            <div><strong>Quản trị hệ thống & Tài khoản</strong><span>Chỉ Quản trị viên (Admin) được phân quyền tài khoản, sao lưu và cấu hình AI</span></div>
          </div>
        </section>
      )}
      {isAdmin && (
        <section className="panel">
          <h2>Trạng thái dịch vụ</h2>
          <p className="subtle">Phiên bản {health?.version || 'chưa xác định'} · {health?.knowledge_count ?? '—'} mục tri thức</p>
          <div className="capability-list">
            {services.map(([label, ready, detail]) => (
              <div key={label}>
                <strong>{label}</strong>
                <span>{!health ? 'Chưa kiểm tra được' : ready ? detail : label === 'Tìm kiếm ngữ nghĩa' ? detail : 'Chưa cấu hình'}</span>
              </div>
            ))}
          </div>
        </section>
      )}
      {deleting && (
        <Modal title="Xóa vĩnh viễn tài khoản?" onClose={() => { if (!busy) { setDeleting(false); setDeleteError('') } }}>
          <Notice>Thao tác này không thể hoàn tác. Toàn bộ lịch sử trò chuyện của bạn sẽ bị xóa.</Notice>
          <form className="stack" onSubmit={deleteAccount}>
            <Field label="Xác nhận bằng mật khẩu hiện tại"><input name="password" type="password" autoComplete="current-password" required maxLength={128} /></Field>
            <ErrorNotice>{deleteError}</ErrorNotice>
            <div className="form-actions">
              <button type="button" className="secondary" disabled={busy} onClick={() => { setDeleting(false); setDeleteError('') }}>Giữ tài khoản</button>
              <button className="danger" disabled={busy}>{busy ? 'Đang xóa…' : 'Xóa vĩnh viễn'}</button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  )
}
