// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import App from '../src/App.jsx'
import Admin from '../src/components/Admin.jsx'
import AdminOverview from '../src/components/AdminOverview.jsx'
import AuditAdmin from '../src/components/AuditAdmin.jsx'
import UsersAdmin from '../src/components/UsersAdmin.jsx'

const jsonResponse = (value, ok = true) => ({
  ok,
  status: ok ? 200 : 403,
  headers: { get: () => '' },
  json: async () => value,
})

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
  vi.stubGlobal('fetch', vi.fn())
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  window.location.hash = ''
})

describe('RBAC Portal (Admin vs Librarian), User Management & Audit Explorer', () => {
  it('isolates Librarian portal to operational modules and blocks admin-only routes', async () => {
    window.location.hash = '#chat'
    fetch.mockImplementation(async url => {
      if (url === '/api/auth/me') {
        return jsonResponse({ user: { id: 2, name: 'Nguyễn Thị Thủ Thư', email: 'thuthu@ut.edu.vn', role: 'librarian' } })
      }
      if (url === '/health') {
        return jsonResponse({ status: 'ok', version: '1.0.0', knowledge_count: 10, capabilities: { circulation: true } })
      }
      if (url === '/api/admin/knowledge') {
        return jsonResponse([])
      }
      return jsonResponse([])
    })

    render(<App />)

    // Librarian lands on today's work, NOT Tổng quan & Hệ thống
    expect(await screen.findByRole('heading', { name: 'Hôm nay ở thư viện' })).toBeTruthy()
    expect(screen.getByText('Không gian nghiệp vụ thủ thư')).toBeTruthy()

    // Operational links visible, admin-only links hidden
    expect(screen.getByRole('link', { name: 'Kho tri thức' })).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Danh mục tài liệu' })).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Quản lý mượn trả' })).toBeTruthy()
    expect(screen.queryByRole('link', { name: 'Tổng quan & Hệ thống' })).toBeNull()
    expect(screen.queryByRole('link', { name: 'Tài khoản người dùng' })).toBeNull()
    expect(screen.queryByRole('link', { name: 'Nhật ký kiểm duyệt' })).toBeNull()
    expect(screen.queryByRole('link', { name: 'Thu thập dữ liệu' })).toBeNull()

    // Never fetched admin-only /api/admin/status
    expect(fetch.mock.calls.some(([url]) => url === '/api/admin/status')).toBe(false)

    // Librarian Account page shows role scope & hides self-delete
    fireEvent.click(screen.getByRole('button', { name: /Nguyễn Thị Thủ Thư/ }))
    expect(await screen.findByRole('heading', { name: 'Tài khoản thủ thư' })).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Phạm vi phân quyền Thủ thư' })).toBeTruthy()
    expect(screen.queryByRole('heading', { name: 'Xóa tài khoản' })).toBeNull()

    // Direct render of Admin on an admin-only tab for librarian shows guard without fetching
    cleanup()
    fetch.mockClear()
    render(<Admin user={{ id: 2, role: 'librarian' }} activeTab="users" onTabChange={vi.fn()} />)
    expect(screen.getByText('Chỉ dành cho quản trị viên')).toBeTruthy()
    expect(fetch).not.toHaveBeenCalled()
  })

  it('allows Admin to create staff accounts, change roles, and lock accounts with confirmation', async () => {
    const mutate = vi.fn().mockResolvedValue({ ok: true })
    const usersRows = [
      { id: 1, name: 'Admin Chính', email: 'admin@ut.edu.vn', role: 'admin', active: 1, created_at: '2026-12-01T00:00:00Z', active_sessions: 1, active_loans: 0 },
      { id: 2, name: 'Trần Văn Bạn Đọc', email: 'sv@ut.edu.vn', role: 'reader', active: 1, created_at: '2026-12-02T00:00:00Z', active_sessions: 2, active_loans: 1 },
    ]
    render(<UsersAdmin rows={usersRows} currentUser={{ id: 1, role: 'admin' }} onMutate={mutate} />)

    // 1. Create a new Librarian
    fireEvent.click(screen.getByRole('button', { name: 'Tạo tài khoản cán bộ' }))
    const createModal = screen.getByRole('dialog', { name: 'Tạo tài khoản mới' })
    fireEvent.change(within(createModal).getByLabelText('Họ và tên'), { target: { value: 'Lê Thị Thủ Thư' } })
    fireEvent.change(within(createModal).getByLabelText('Email đăng nhập'), { target: { value: 'le.thuthu@ut.edu.vn' } })
    fireEvent.change(within(createModal).getByLabelText('Mật khẩu ban đầu'), { target: { value: 'StrongStaffPass123!' } })
    fireEvent.click(within(createModal).getByRole('button', { name: 'Tạo tài khoản' }))

    await waitFor(() => {
      expect(mutate).toHaveBeenCalledWith('users', expect.objectContaining({
        method: 'POST',
        body: expect.objectContaining({ email: 'le.thuthu@ut.edu.vn', role: 'librarian' }),
      }))
    })

    // 2. Promote Reader -> Librarian
    mutate.mockClear()
    fireEvent.click(screen.getByRole('button', { name: 'Đổi vai trò' }))
    const roleModal = screen.getByRole('dialog', { name: 'Thay đổi vai trò phân quyền' })
    fireEvent.change(within(roleModal).getByLabelText('Chọn vai trò mới'), { target: { value: 'librarian' } })
    fireEvent.click(within(roleModal).getByRole('button', { name: 'Xác nhận đổi vai trò' }))
    await waitFor(() => {
      expect(mutate).toHaveBeenCalledWith('users/2', expect.objectContaining({
        method: 'PATCH',
        body: { role: 'librarian' },
      }))
    })

    // 3. Lock account with active-loan warning confirmation
    mutate.mockClear()
    fireEvent.click(screen.getByRole('button', { name: 'Khóa tài khoản' }))
    const lockModal = screen.getByRole('dialog', { name: 'Khóa tài khoản người dùng?' })
    expect(within(lockModal).getByText(/1 phiếu mượn/)).toBeTruthy()
    fireEvent.click(within(lockModal).getByRole('button', { name: 'Xác nhận khóa' }))
    await waitFor(() => {
      expect(mutate).toHaveBeenCalledWith('users/2', expect.objectContaining({
        method: 'PATCH',
        body: { active: false },
      }))
    })
  })

  it('explains desk activity while preserving audit identifiers and unfamiliar events', () => {
    render(<AuditAdmin query={{ page: 1 }} rows={{ total: 4, items: [
      { id: 1, action: 'circulation.hold.expired', target: 'loan:9:book:123' },
      { id: 2, actor_id: 8, action: 'circulation.fee.paid', target: 'loan:9:amount:5000' },
      { id: 3, actor_id: 8, action: 'circulation.stock.update', target: 'book:123:copies:0' },
      { id: 4, actor_id: null, action: 'custom.event', target: 'loan:1:book:2' },
    ] }} />)
    expect(screen.getByText('Hệ thống')).toBeTruthy()
    expect(screen.getByText('Không rõ người thực hiện')).toBeTruthy()
    expect(screen.getByText('Phiếu #9 · Sách #123')).toBeTruthy()
    expect(screen.getByText('Phiếu #9 · 5.000đ').title).toBe('loan:9:amount:5000')
    expect(screen.getByText('Thu phí trễ hạn').title).toBe('circulation.fee.paid')
    expect(screen.getByText('Sách #123 · 0 bản')).toBeTruthy()
    expect(screen.getByText('custom.event')).toBeTruthy()
    expect(screen.getByText('loan:1:book:2')).toBeTruthy()
  })

  it('filters audit log entries and renders expiring banner in AdminOverview', async () => {
    const onQuery = vi.fn()
    render(
      <AuditAdmin
        rows={{
          items: [
            { id: 9, actor_id: 1, actor_name: 'Admin Chính', actor_role: 'admin', action: 'user.role', target: '2:reader->librarian', created_at: '2026-12-12T08:00:00Z' },
          ],
          total: 1,
          page: 1,
          page_size: 25,
          actors: [{ id: 1, name: 'Admin Chính', role: 'admin' }],
        }}
        query={{ q: '', category: 'all', actor_id: '', date_from: '', date_to: '', page: 1 }}
        onQuery={onQuery}
      />,
    )
    expect(screen.getByText('Thay đổi vai trò phân quyền')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Lọc phân hệ nhật ký'), { target: { value: 'user' } })
    expect(onQuery).toHaveBeenCalledWith(expect.objectContaining({ category: 'user', page: 1 }))

    cleanup()
    const onNavigate = vi.fn()
    render(
      <AdminOverview
        rows={{
          counts: { books: 10, knowledge: 5, users: 3 },
          drafts: 0,
          audit: [{ id: 1, actor_id: 1, actor_name: 'Admin', action: 'system.backup', target: '2026-12-13', created_at: '2026-12-13T01:00:00Z' }],
          overview: {
            expiring: { knowledge_expired: 1, knowledge_expiring: 2, schedules_expired: 1, schedules_expiring: 0, expired_total: 2, expiring_total: 2 },
          },
        }}
        busy={false}
        onReindex={vi.fn()}
        onNavigateTab={onNavigate}
      />,
    )
    expect(screen.getByText('Cảnh báo hiệu lực dữ liệu thư viện')).toBeTruthy()
    expect(screen.getByText(/1 mục tri thức đã hết hiệu lực/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Xem toàn bộ nhật ký' }))
    expect(onNavigate).toHaveBeenCalledWith('audit')
  })
})
