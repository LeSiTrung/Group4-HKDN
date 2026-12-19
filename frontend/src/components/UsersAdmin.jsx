import { useMemo, useState } from 'react'
import { displayDate, Empty, ErrorNotice, Field, Icon, Modal, Notice } from './UI.jsx'

const ROLE_META = {
  admin: { label: 'Quản trị viên', tone: 'info', desc: 'Toàn quyền hệ thống, phân quyền tài khoản, giám sát AI, nhật ký & sao lưu.' },
  librarian: { label: 'Thủ thư', tone: 'success', desc: 'Quản trị kho tri thức, danh mục tài liệu, biên mục MARC, lịch phục vụ, mượn trả & khoảng trống tri thức.' },
  reader: { label: 'Bạn đọc', tone: '', desc: 'Sử dụng trợ lý hỏi đáp, tra cứu danh mục, mượn/gia hạn sách giấy và quản lý tài khoản cá nhân.' },
}

const RBAC_MATRIX = [
  ['Kho tri thức, nhập tệp DOCX/PDF/Excel, gửi duyệt bản nháp', true, true, false],
  ['Phê duyệt và xuất bản tri thức', true, false, false],
  ['Danh mục tài liệu, duyệt gợi ý biên mục MARC, tồn kho', true, true, false],
  ['Quản lý mượn trả, gia hạn & lịch phục vụ 3 cơ sở', true, true, false],
  ['Rà soát phản hồi chatbot & khoảng trống tri thức', true, true, false],
  ['Tổng quan hệ thống, kiểm tra AI & cập nhật chỉ mục vector', true, false, false],
  ['Thu thập dữ liệu tự động (Crawler)', true, false, false],
  ['Quản lý tài khoản, tạo cán bộ & phân quyền vai trò', true, false, false],
  ['Nhật ký kiểm duyệt toàn hệ thống & sao lưu CSDL SQLite', true, false, false],
]

function generateStrongPassword() {
  const alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%&*'
  const bytes = new Uint8Array(16)
  if (typeof crypto !== 'undefined' && crypto.getRandomValues) {
    crypto.getRandomValues(bytes)
  } else {
    for (let i = 0; i < bytes.length; i++) bytes[i] = Math.floor(Math.random() * 256)
  }
  return Array.from(bytes, b => alphabet[b % alphabet.length]).join('')
}

export default function UsersAdmin({ rows, currentUser, busy = false, modalError = '', clearModalError, onMutate }) {
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState('all')
  const [creating, setCreating] = useState(false)
  const [newPassword, setNewPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [roleEditing, setRoleEditing] = useState(null)
  const [selectedRole, setSelectedRole] = useState('librarian')
  const [locking, setLocking] = useState(null)

  const allUsers = Array.isArray(rows) ? rows : []

  const counts = useMemo(() => ({
    total: allUsers.length,
    admin: allUsers.filter(r => r.role === 'admin').length,
    librarian: allUsers.filter(r => r.role === 'librarian').length,
    reader: allUsers.filter(r => r.role === 'reader').length,
    active: allUsers.filter(r => r.active).length,
    inactive: allUsers.filter(r => !r.active).length,
  }), [allUsers])

  const filteredUsers = useMemo(() => allUsers.filter(row => {
    if (filter === 'admin' && row.role !== 'admin') return false
    if (filter === 'librarian' && row.role !== 'librarian') return false
    if (filter === 'reader' && row.role !== 'reader') return false
    if (filter === 'active' && !row.active) return false
    if (filter === 'inactive' && row.active) return false
    const needle = search.trim().toLocaleLowerCase('vi')
    if (!needle) return true
    return `${row.name} ${row.email}`.toLocaleLowerCase('vi').includes(needle)
  }), [allUsers, filter, search])

  async function handleCreate(event) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const body = {
      name: String(form.get('name') || '').trim(),
      email: String(form.get('email') || '').trim(),
      password: String(form.get('password') || ''),
      role: String(form.get('role') || 'librarian'),
    }
    const result = await onMutate('users', {
      method: 'POST',
      body,
      message: `Đã tạo tài khoản ${ROLE_META[body.role]?.label || body.role} cho ${body.name}.`,
      inModal: true,
    })
    if (result) {
      clearModalError?.()
      setCreating(false)
      setNewPassword('')
      setShowPassword(false)
    }
  }

  async function handleRoleSave(event) {
    event.preventDefault()
    if (!roleEditing) return
    const result = await onMutate(`users/${roleEditing.id}`, {
      method: 'PATCH',
      body: { role: selectedRole },
      message: `Đã đổi vai trò của ${roleEditing.name} thành ${ROLE_META[selectedRole]?.label || selectedRole} và thu hồi phiên đăng nhập cũ.`,
      inModal: true,
    })
    if (result) {
      clearModalError?.()
      setRoleEditing(null)
    }
  }

  async function handleLockConfirm() {
    if (!locking) return
    const nextActive = !locking.active
    const result = await onMutate(`users/${locking.id}`, {
      method: 'PATCH',
      body: { active: nextActive },
      message: nextActive ? 'Đã mở lại tài khoản.' : 'Đã khóa tài khoản và thu hồi phiên truy cập.',
      inModal: true,
    })
    if (result) {
      clearModalError?.()
      setLocking(null)
    }
  }

  return (
    <div className="stack">
      <div className="kpi-grid users-kpi-grid">
        {[
          ['all', 'Tổng tài khoản', counts.total, `${counts.active} hoạt động`],
          ['admin', 'Quản trị viên', counts.admin, 'Toàn quyền hệ thống'],
          ['librarian', 'Thủ thư', counts.librarian, 'Nghiệp vụ thư viện'],
          ['reader', 'Bạn đọc', counts.reader, counts.inactive > 0 ? `${counts.inactive} đã khóa` : 'Không có tài khoản khóa'],
        ].map(([key, label, value, sub]) => (
          <article key={key} className="panel kpi-card">
            <span className="kpi-label">{label}</span>
            <strong className="kpi-value">{value}</strong>
            <small className="kpi-sub">{sub}</small>
          </article>
        ))}
      </div>

      <details className="panel rbac-matrix-disclosure">
        <summary>Xem ma trận phân quyền (Quản trị viên · Thủ thư · Bạn đọc)</summary>
        <p className="subtle">Mọi thay đổi vai trò hoặc khóa tài khoản đều tự động thu hồi phiên đăng nhập hiện có và ghi vào Nhật ký kiểm duyệt.</p>
        <div className="table-wrap rbac-matrix-wrap" role="region" aria-label="Ma trận phân quyền theo vai trò" tabIndex={0}>
          <table>
            <caption className="sr-only">Ma trận phân quyền theo vai trò</caption>
            <thead>
              <tr>
                <th scope="col">Chức năng</th>
                <th scope="col">Quản trị viên</th>
                <th scope="col">Thủ thư</th>
                <th scope="col">Bạn đọc</th>
              </tr>
            </thead>
            <tbody>
              {RBAC_MATRIX.map(([feature, allowAdmin, allowLibrarian, allowReader]) => (
                <tr key={feature}>
                  <td>{feature}</td>
                  <td><span className={`badge ${allowAdmin ? 'success' : ''}`}>{allowAdmin ? 'Có' : 'Không'}</span></td>
                  <td><span className={`badge ${allowLibrarian ? 'success' : ''}`}>{allowLibrarian ? 'Có' : 'Không'}</span></td>
                  <td><span className={`badge ${allowReader ? 'success' : ''}`}>{allowReader ? 'Có' : 'Không'}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>

      <div className="catalog-admin-toolbar">
        <div className="filter-row users-filter-row">
          <label className="input-with-icon">
            <Icon name="search" />
            <input
              aria-label="Tìm tài khoản người dùng"
              value={search}
              onChange={event => setSearch(event.target.value)}
              placeholder="Tìm theo tên hoặc email…"
            />
          </label>
          <select aria-label="Lọc vai trò hoặc trạng thái tài khoản" value={filter} onChange={event => setFilter(event.target.value)}>
            <option value="all">Tất cả tài khoản ({counts.total})</option>
            <option value="admin">Quản trị viên ({counts.admin})</option>
            <option value="librarian">Thủ thư ({counts.librarian})</option>
            <option value="reader">Bạn đọc ({counts.reader})</option>
            <option value="active">Đang hoạt động ({counts.active})</option>
            <option value="inactive">Đã khóa ({counts.inactive})</option>
          </select>
        </div>
        <button
          type="button"
          className="primary"
          disabled={busy}
          onClick={() => {
            clearModalError?.()
            setNewPassword('')
            setShowPassword(false)
            setCreating(true)
          }}
        >
          <Icon name="plus" size={16} />Tạo tài khoản cán bộ
        </button>
      </div>

      <div className="panel table-wrap" role="region" aria-label="Danh sách tài khoản người dùng" tabIndex={0}>
        <table>
          <caption className="sr-only">Danh sách tài khoản người dùng</caption>
          <thead>
            <tr>
              <th scope="col">Tài khoản</th>
              <th scope="col">Vai trò</th>
              <th scope="col">Ngày tạo</th>
              <th scope="col">Trạng thái</th>
              <th scope="col">Thao tác</th>
            </tr>
          </thead>
          <tbody>
            {filteredUsers.map(row => {
              const roleInfo = ROLE_META[row.role] || ROLE_META.reader
              const isSelf = row.id === currentUser?.id
              const sessions = Number(row.active_sessions || 0)
              const loans = Number(row.active_loans || 0)
              return (
                <tr key={row.id}>
                  <td>
                    <strong>{row.name}</strong>
                    <small className="block">{row.email}</small>
                    {(sessions > 0 || loans > 0) && (
                      <div className="inline-actions user-meta-pills">
                        {sessions > 0 && <small className="subtle">{sessions} phiên đang mở</small>}
                        {loans > 0 && <small className="subtle">{loans} sách đang mượn</small>}
                      </div>
                    )}
                  </td>
                  <td><span className={`badge ${roleInfo.tone}`}>{roleInfo.label}</span></td>
                  <td>{row.created_at ? displayDate(row.created_at) : '—'}</td>
                  <td><span className={`badge ${row.active ? 'success' : 'warning'}`}>{row.active ? 'Hoạt động' : 'Đã khóa'}</span></td>
                  <td>
                    {isSelf ? (
                      <button className="secondary compact-action" disabled>Tài khoản của bạn</button>
                    ) : (
                      <div className="inline-actions">
                        <button
                          type="button"
                          className="secondary compact-action"
                          disabled={busy}
                          onClick={() => {
                            clearModalError?.()
                            setSelectedRole(row.role || 'reader')
                            setRoleEditing(row)
                          }}
                        >
                          Đổi vai trò
                        </button>
                        <button
                          type="button"
                          className={row.active ? 'danger-outline compact-action' : 'secondary compact-action'}
                          disabled={busy}
                          onClick={() => {
                            clearModalError?.()
                            setLocking(row)
                          }}
                        >
                          {row.active ? 'Khóa tài khoản' : 'Mở khóa'}
                        </button>
                      </div>
                    )}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
        {!filteredUsers.length && <Empty icon="user" title="Không có tài khoản phù hợp">Thay đổi từ khóa hoặc bộ lọc để xem tài khoản.</Empty>}
      </div>

      {creating && (
        <Modal title="Tạo tài khoản mới" onClose={() => { if (!busy) { clearModalError?.(); setCreating(false) } }}>
          <Notice>Cấp tài khoản Thủ thư cho cán bộ biên mục/lưu thông để tách biệt với quyền Quản trị hệ thống.</Notice>
          <form className="stack" onSubmit={handleCreate}>
            <Field label="Họ và tên">
              <input name="name" required maxLength={100} placeholder="VD: Nguyễn Thị Lan" />
            </Field>
            <Field label="Email đăng nhập">
              <input name="email" type="email" required maxLength={254} placeholder="canbo@ut.edu.vn" />
            </Field>
            <Field label="Vai trò phân quyền">
              <select name="role" defaultValue="librarian">
                <option value="librarian">Thủ thư — Tri thức, Danh mục, Lịch & Mượn trả</option>
                <option value="admin">Quản trị viên — Toàn quyền hệ thống & Phân quyền</option>
                <option value="reader">Bạn đọc — Tra cứu & Mượn sách</option>
              </select>
            </Field>
            <Field label="Mật khẩu ban đầu" hint="Tối thiểu 12 ký tự. Yêu cầu cán bộ đổi mật khẩu sau lần đăng nhập đầu tiên.">
              <div className="password-generate-row">
                <input
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  value={newPassword}
                  onChange={event => setNewPassword(event.target.value)}
                  required
                  minLength={12}
                  maxLength={128}
                  autoComplete="new-password"
                />
                <button
                  type="button"
                  className="icon-button"
                  aria-label={showPassword ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}
                  onClick={() => setShowPassword(cur => !cur)}
                >
                  <Icon name={showPassword ? 'eyeOff' : 'eye'} size={18} />
                </button>
                <button
                  type="button"
                  className="secondary compact-action"
                  onClick={() => { setNewPassword(generateStrongPassword()); setShowPassword(true) }}
                >
                  Tạo ngẫu nhiên
                </button>
              </div>
            </Field>
            <ErrorNotice>{modalError}</ErrorNotice>
            <div className="form-actions">
              <button type="button" className="secondary" disabled={busy} onClick={() => { clearModalError?.(); setCreating(false) }}>Hủy</button>
              <button type="submit" className="primary" disabled={busy}>{busy ? 'Đang tạo…' : 'Tạo tài khoản'}</button>
            </div>
          </form>
        </Modal>
      )}

      {roleEditing && (
        <Modal title="Thay đổi vai trò phân quyền" onClose={() => { if (!busy) { clearModalError?.(); setRoleEditing(null) } }}>
          <p><strong>{roleEditing.name}</strong> ({roleEditing.email})</p>
          <Notice>Khi thay đổi vai trò, hệ thống sẽ tự động đăng xuất các phiên đang mở của tài khoản này để áp dụng quyền mới ngay lập tức.</Notice>
          <form className="stack" onSubmit={handleRoleSave}>
            <Field label="Chọn vai trò mới">
              <select value={selectedRole} onChange={event => setSelectedRole(event.target.value)}>
                <option value="reader">Bạn đọc</option>
                <option value="librarian">Thủ thư</option>
                <option value="admin">Quản trị viên</option>
              </select>
            </Field>
            <p className="subtle">{ROLE_META[selectedRole]?.desc}</p>
            <ErrorNotice>{modalError}</ErrorNotice>
            <div className="form-actions">
              <button type="button" className="secondary" disabled={busy} onClick={() => { clearModalError?.(); setRoleEditing(null) }}>Hủy</button>
              <button type="submit" className="primary" disabled={busy || selectedRole === roleEditing.role}>
                {busy ? 'Đang lưu…' : 'Xác nhận đổi vai trò'}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {locking && (
        <Modal title={locking.active ? 'Khóa tài khoản người dùng?' : 'Mở khóa tài khoản?'} onClose={() => { if (!busy) { clearModalError?.(); setLocking(null) } }}>
          <p><strong>{locking.name}</strong> ({locking.email})</p>
          <p>
            {locking.active
              ? 'Tài khoản sẽ bị đăng xuất ngay khỏi tất cả thiết bị và không thể đăng nhập cho đến khi được mở khóa lại.'
              : 'Tài khoản sẽ được phép đăng nhập trở lại theo đúng vai trò hiện tại.'}
          </p>
          {locking.active && Number(locking.active_loans || 0) > 0 && (
            <Notice>Lưu ý: Tài khoản này hiện có {locking.active_loans} phiếu mượn/đăng ký sách giấy đang hoạt động.</Notice>
          )}
          <ErrorNotice>{modalError}</ErrorNotice>
          <div className="form-actions">
            <button type="button" className="secondary" disabled={busy} onClick={() => { clearModalError?.(); setLocking(null) }}>Hủy</button>
            <button
              type="button"
              className={locking.active ? 'danger' : 'primary'}
              disabled={busy}
              onClick={handleLockConfirm}
            >
              {busy ? 'Đang xử lý…' : locking.active ? 'Xác nhận khóa' : 'Xác nhận mở khóa'}
            </button>
          </div>
        </Modal>
      )}
    </div>
  )
}
