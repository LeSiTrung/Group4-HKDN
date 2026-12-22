import { useEffect, useMemo, useRef, useState } from 'react'
import { copyText } from '../utils/clipboard.js'
import { displayDate, Empty, ErrorNotice, Field, Icon, Modal, Notice } from './UI.jsx'
import './adminOperations.css'

const PAGE_SIZE = 25
const fold = text => text.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '').replaceAll('đ', 'd')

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
  ['Quản lý tài khoản, cấp mã đặt lại mật khẩu, tạo cán bộ & phân quyền', true, false, false],
  ['Nhật ký kiểm duyệt toàn hệ thống & sao lưu CSDL', true, false, false],
]

function generateStrongPassword() {
  const alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%&*'
  const bytes = new Uint8Array(16)
  crypto.getRandomValues(bytes)
  return Array.from(bytes, b => alphabet[b % alphabet.length]).join('')
}

export default function UsersAdmin({ rows, currentUser, busy = false, modalError = '', clearModalError, query, onQuery, onMutate }) {
  const serverPaginated = Boolean(rows && !Array.isArray(rows) && Array.isArray(rows.items) && onQuery)
  const [search, setSearch] = useState(query?.q || '')
  const [filter, setFilter] = useState(() => (
    query?.role && query.role !== 'all' ? query.role : (query?.active && query.active !== 'all' ? query.active : 'all')
  ))
  const [sort, setSort] = useState('default')
  const [page, setPage] = useState(1)
  const [creating, setCreating] = useState(false)
  const [newPassword, setNewPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [copiedPwd, setCopiedPwd] = useState(false)
  const copyTimer = useRef(null)
  const [roleEditing, setRoleEditing] = useState(null)
  const [selectedRole, setSelectedRole] = useState('librarian')
  const [locking, setLocking] = useState(null)
  const [resetting, setResetting] = useState(null)
  const [resetCode, setResetCode] = useState(null)

  useEffect(() => () => clearTimeout(copyTimer.current), [])

  const allUsers = Array.isArray(rows) ? rows : (Array.isArray(rows?.items) ? rows.items : [])

  const counts = useMemo(() => {
    if (rows && !Array.isArray(rows) && rows.summary) {
      return {
        total: Number(rows.summary.total ?? 0),
        admin: Number(rows.summary.admin ?? 0),
        librarian: Number(rows.summary.librarian ?? 0),
        reader: Number(rows.summary.reader ?? 0),
        active: Number(rows.summary.active ?? 0),
        inactive: Number(rows.summary.inactive ?? 0),
        lockedReaders: Number(rows.summary.locked_readers ?? 0),
      }
    }
    return {
      total: allUsers.length,
      admin: allUsers.filter(r => r.role === 'admin').length,
      librarian: allUsers.filter(r => r.role === 'librarian').length,
      reader: allUsers.filter(r => r.role === 'reader').length,
      active: allUsers.filter(r => r.active).length,
      inactive: allUsers.filter(r => !r.active).length,
      lockedReaders: allUsers.filter(r => r.role === 'reader' && !r.active).length,
    }
  }, [rows, allUsers])

  const indexed = useMemo(() => allUsers.map(row => ({
    row, text: fold(`${row.name} ${row.email}`),
  })), [allUsers])
  const filteredUsers = useMemo(() => {
    const needle = fold(search.trim())
    const results = serverPaginated
      ? [...allUsers]
      : indexed.filter(({ row, text }) => {
        if (ROLE_META[filter] && row.role !== filter) return false
        if (filter === 'active' && !row.active) return false
        if (filter === 'inactive' && row.active) return false
        return text.includes(needle) || needle === `#${row.id}`
      }).map(item => item.row)
    if (sort === 'name') {
      const collator = new Intl.Collator('vi')
      results.sort((a, b) => collator.compare(a.name, b.name))
    }
    if (sort === 'loans') results.sort((a, b) => (b.active_loans || 0) - (a.active_loans || 0))
    return results
  }, [serverPaginated, allUsers, indexed, filter, search, sort])
  const totalCount = serverPaginated ? Number(rows.total ?? filteredUsers.length) : filteredUsers.length
  const pageSize = serverPaginated ? Number(rows.page_size || PAGE_SIZE) : PAGE_SIZE
  const pages = Math.max(1, Math.ceil(totalCount / pageSize))
  const current = serverPaginated ? Number(rows.page || query?.page || 1) : Math.min(page, pages)
  const visible = serverPaginated ? filteredUsers : filteredUsers.slice((current - 1) * PAGE_SIZE, current * PAGE_SIZE)

  function applyFilter(nextFilter) {
    setFilter(nextFilter)
    if (serverPaginated) {
      const nextRole = ROLE_META[nextFilter] ? nextFilter : 'all'
      const nextActive = nextFilter === 'active' || nextFilter === 'inactive' ? nextFilter : 'all'
      onQuery({ q: search.trim(), role: nextRole, active: nextActive, page: 1 })
    } else {
      setPage(1)
    }
  }

  function applySearch(nextSearch) {
    setSearch(nextSearch)
    if (serverPaginated) {
      onQuery({
        q: nextSearch.trim(),
        role: ROLE_META[filter] ? filter : 'all',
        active: filter === 'active' || filter === 'inactive' ? filter : 'all',
        page: 1,
      })
    } else {
      setPage(1)
    }
  }

  function turnPage(nextPage) {
    if (serverPaginated) onQuery({ ...(query || {}), page: nextPage })
    else setPage(nextPage)
  }

  function closeCreate() {
    if (busy) return
    clearModalError?.()
    setCreating(false)
    setNewPassword('')
    setShowPassword(false)
    setCopiedPwd(false)
  }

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

  function closeReset() {
    if (busy) return
    clearModalError?.()
    setResetting(null)
    setResetCode(null)
    setCopiedPwd(false)
  }

  async function handleResetCode() {
    const result = await onMutate(`users/${resetting.id}/reset-code`, {
      message: `Đã cấp mã đặt lại mật khẩu cho ${resetting.name}.`,
      inModal: true,
    })
    if (result?.code) setResetCode(result)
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
          ['reader', 'Bạn đọc', counts.reader, counts.lockedReaders > 0 ? `${counts.lockedReaders} đã khóa` : 'Không có tài khoản khóa'],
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
              type="search"
              onChange={event => applySearch(event.target.value)}
              placeholder="Tên, email hoặc #ID…"
            />
          </label>
          <select aria-label="Lọc vai trò hoặc trạng thái tài khoản" value={filter} onChange={event => applyFilter(event.target.value)}>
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

      <div className="ops-summary">
        <span role="status">{totalCount.toLocaleString('vi')} tài khoản</span>
        {(search || filter !== 'all' || sort !== 'default') && <button type="button" className="text-button" onClick={() => {
          setSearch(''); setFilter('all'); setSort('default'); setPage(1)
          if (serverPaginated) onQuery({ q: '', role: 'all', active: 'all', page: 1 })
        }}>Đặt lại</button>}
        <select aria-label="Sắp xếp tài khoản" value={sort} onChange={event => { setSort(event.target.value); setPage(1) }}>
          <option value="default">Mã tăng dần</option>
          <option value="name">Họ tên A–Z</option>
          <option value="loans">Nhiều phiếu nhất</option>
        </select>
      </div>
      <div className="panel table-wrap mobile-records ops-table account-records" role="region" aria-label="Danh sách tài khoản người dùng" tabIndex={0}>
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
            {visible.map(row => {
              const roleInfo = ROLE_META[row.role] || ROLE_META.reader
              const isSelf = row.id === currentUser?.id
              const sessions = Number(row.active_sessions || 0)
              const loans = Number(row.active_loans || 0)
              return (
                <tr key={row.id}>
                  <td>
                    <strong>{row.name}</strong>
                    <small className="subtle"> #{row.id}</small>
                    <small className="block">{row.email}</small>
                    {(sessions > 0 || loans > 0) && (
                      <div className="inline-actions user-meta-pills">
                        {sessions > 0 && <small className="subtle">{sessions} phiên đang mở</small>}
                        {loans > 0 && <small className="subtle">{loans} phiếu mượn đang mở</small>}
                      </div>
                    )}
                  </td>
                  <td><span className={`badge ${roleInfo.tone}`}>{roleInfo.label}</span></td>
                  <td><span className="mobile-date-label">Ngày tạo </span>{row.created_at ? displayDate(row.created_at) : '—'}</td>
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
                        {row.active && <button
                          type="button"
                          className="secondary compact-action"
                          disabled={busy}
                          onClick={() => {
                            clearModalError?.()
                            setResetting(row)
                          }}
                        >
                          Cấp mã đặt lại
                        </button>}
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

      {pages > 1 && <nav className="pagination" aria-label="Phân trang tài khoản">
        <button type="button" className="secondary" disabled={busy || current <= 1} onClick={() => turnPage(current - 1)}>Trang trước</button>
        <span aria-live="polite">Trang {current} / {pages}</span>
        <button type="button" className="secondary" disabled={busy || current >= pages} onClick={() => turnPage(current + 1)}>Trang sau</button>
      </nav>}
      {creating && (
        <Modal title="Tạo tài khoản mới" onClose={closeCreate}>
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
                  disabled={!globalThis.crypto?.getRandomValues || busy}
                  onClick={() => { setNewPassword(generateStrongPassword()); setShowPassword(true); setCopiedPwd(false) }}
                >
                  Tạo ngẫu nhiên
                </button>
                {newPassword && (
                  <button
                    type="button"
                    className="secondary compact-action"
                    disabled={busy}
                    onClick={async () => {
                      try {
                        await copyText(newPassword)
                        setCopiedPwd(true)
                        clearTimeout(copyTimer.current)
                        copyTimer.current = setTimeout(() => setCopiedPwd(false), 2000)
                      } catch { /* ignore clipboard errors */ }
                    }}
                  >
                    <Icon name={copiedPwd ? 'check' : 'copy'} size={14} />{copiedPwd ? 'Đã chép' : 'Sao chép'}
                  </button>
                )}
              </div>
            </Field>
            <ErrorNotice>{modalError}</ErrorNotice>
            <div className="form-actions">
              <button type="button" className="secondary" disabled={busy} onClick={closeCreate}>Hủy</button>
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

      {resetting && (
        <Modal title="Cấp mã đặt lại mật khẩu" onClose={closeReset} focusResetKey={Boolean(resetCode)}>
          <p><strong>{resetting.name}</strong> ({resetting.email})</p>
          {resetCode ? <div className="stack">
            <p className="fee-total" role="status"><span>Mã dùng một lần, hết hạn sau {resetCode.expires_in_minutes} phút</span>
              <strong>{resetCode.code.slice(0, 4)} {resetCode.code.slice(4)}</strong></p>
            <p>Đưa mã cho chủ tài khoản. Trên website, họ chọn <strong>Đăng nhập</strong>, rồi <strong>Quên mật khẩu?</strong> và nhập mã. Mã chỉ hiện một lần tại đây.</p>
          </div> : <Notice>Chỉ cấp mã sau khi đã kiểm tra thẻ hoặc giấy tờ của chủ tài khoản. Mã mới thay mã cũ. Mật khẩu hiện tại vẫn dùng được cho đến khi mã được sử dụng.</Notice>}
          <ErrorNotice>{modalError}</ErrorNotice>
          <div className="form-actions">
            <button type="button" className="secondary" disabled={busy} onClick={closeReset}>{resetCode ? 'Đóng' : 'Hủy'}</button>
            {resetCode
              ? <button type="button" className="primary" onClick={async () => {
                try {
                  await copyText(resetCode.code)
                  setCopiedPwd(true)
                } catch { /* the code stays on screen to be read out */ }
              }}><Icon name={copiedPwd ? 'check' : 'copy'} size={16} />{copiedPwd ? 'Đã chép' : 'Sao chép mã'}</button>
              : <button type="button" className="primary" disabled={busy} onClick={handleResetCode}>{busy ? 'Đang tạo…' : 'Tạo mã'}</button>}
          </div>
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
