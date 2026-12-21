// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import BookAdmin from '../src/components/BookAdmin.jsx'
import CirculationAdmin from '../src/components/CirculationAdmin.jsx'
import Editorial from '../src/components/Editorial.jsx'
import KnowledgeGapAdmin from '../src/components/KnowledgeGapAdmin.jsx'
import RenewalAdmin from '../src/components/RenewalAdmin.jsx'
import Tasks from '../src/components/Tasks.jsx'
import UsersAdmin from '../src/components/UsersAdmin.jsx'

function jsonResponse(body, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: new Headers({ 'content-type': 'application/json' }),
    json: async () => body,
    text: async () => JSON.stringify(body),
  }
}

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn())
  if (!HTMLDialogElement.prototype.showModal) {
    HTMLDialogElement.prototype.showModal = function () { this.open = true }
    HTMLDialogElement.prototype.close = function () { this.open = false }
  }
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('Package 2 Admin scalability and workflow UX', () => {
  it('supports server pagination in RenewalAdmin and UsersAdmin plus copy password button', async () => {
    const onRenewalQuery = vi.fn()
    render(
      <RenewalAdmin
        rows={{
          items: [{ idempotency_key: 'rk-1', user_id: 5, loan_id: 'LN-1', state: 'pending', result: null }],
          total: 45,
          page: 1,
          page_size: 20,
          summary: { total: 45, pending: 12, completed: 33 },
        }}
        query={{ state: 'all', q: '', page: 1 }}
        onQuery={onRenewalQuery}
        onMutate={vi.fn()}
      />,
    )
    expect(screen.getByText('Trang 1 / 3')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Trang sau' }))
    expect(onRenewalQuery).toHaveBeenCalledWith(expect.objectContaining({ page: 2 }))

    cleanup()
    const writeText = vi.fn().mockResolvedValue()
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    const onUserQuery = vi.fn()
    render(
      <UsersAdmin
        rows={{
          items: [{ id: 1, name: 'Admin', email: 'a@ut.edu.vn', role: 'admin', active: 1, created_at: '2026-12-01T00:00:00Z' }],
          total: 30,
          page: 1,
          page_size: 25,
          summary: { total: 30, admin: 1, librarian: 2, reader: 27, active: 29, inactive: 1, locked_readers: 1 },
        }}
        currentUser={{ id: 1, role: 'admin' }}
        query={{ q: '', role: 'all', active: 'all', page: 1 }}
        onQuery={onUserQuery}
        onMutate={vi.fn()}
      />,
    )
    expect(screen.getByText('Trang 1 / 2')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Tạo tài khoản cán bộ' }))
    fireEvent.click(screen.getByRole('button', { name: 'Tạo ngẫu nhiên' }))
    const copyBtn = screen.getByRole('button', { name: 'Sao chép' })
    fireEvent.click(copyBtn)
    await waitFor(() => expect(writeText).toHaveBeenCalledTimes(1))
  })

  it('requires confirmation and allows note input before dismissing a knowledge gap', async () => {
    const onResolveGap = vi.fn().mockResolvedValue(true)
    render(
      <KnowledgeGapAdmin
        rows={{
          items: [{ message_id: 99, question: 'Hỏi ngoài phạm vi?', answer: 'Chưa hỗ trợ.', status: 'not_found', mode: 'faq', sources: [] }],
          total: 1,
          page: 1,
          page_size: 20,
          summary: { total: 1, open: 1, resolved: 0, dismissed: 0, not_found: 1, needs_confirmation: 0, clarify: 0, fallback: 0 },
        }}
        query={{ kind: 'all', state: 'open', q: '', page: 1 }}
        onQuery={vi.fn()}
        onResolveGap={onResolveGap}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Bỏ qua kèm ghi chú' }))
    expect(onResolveGap).not.toHaveBeenCalled()
    fireEvent.change(screen.getByLabelText('Ghi chú lý do bỏ qua'), { target: { value: 'Câu hỏi cá nhân' } })
    fireEvent.click(screen.getByRole('button', { name: 'Xác nhận bỏ qua' }))
    await waitFor(() => expect(onResolveGap).toHaveBeenCalledWith(99, 'dismissed', null, 'Câu hỏi cá nhân'))
  })

  it('shows active loan warning inside BookAdmin stock modal and self-approval explanation in Editorial', () => {
    render(
      <BookAdmin
        circulationEnabled
        rows={{
          items: [{ id: 10, title: 'Sách Mạng', kind: 'books', published: true, source_url: 'https://opac.ut.edu.vn/10', checked_at: '2026-12-20', stock_total_copies: 4, active_loans: 2 }],
          total: 1,
          page: 1,
          page_size: 20,
        }}
        onMutate={vi.fn()}
      />,
    )
    expect(screen.getByRole('button', { name: 'Xuất Excel' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Tồn kho' }))
    expect(screen.getByText(/Hiện có 2 bản đang được mượn\/đăng ký/)).toBeTruthy()

    cleanup()
    render(
      <Editorial
        panel={{ kind: 'review', row: { id: 1, question: 'Q?', answer: 'A', review_state: 'pending', submitter: 7 } }}
        isAdmin
        userId={7}
        mutate={vi.fn()}
        onClose={vi.fn()}
      />,
    )
    expect(screen.getByText(/Người gửi duyệt không thể tự phê duyệt/)).toBeTruthy()
  })

  it('filters tasks by status and formats ISO dates cleanly in Tasks', () => {
    render(
      <Tasks
        user={{ id: 1, role: 'admin' }}
        busy={false}
        mutate={vi.fn()}
        data={{
          items: [
            { id: 1, title: 'Việc đang mở', name: 'Mai', deadline: '2026-12-28', done: false },
            { id: 2, title: 'Việc đã xong', name: 'Nam', deadline: '2026-12-20', done: true, resolution: 'Xong' },
          ],
          staff: [{ id: 1, name: 'Mai' }],
          expiry: { summary: { expiring_total: 0, expired_total: 0 }, knowledge_expired: [], knowledge_expiring: [] },
          conflicts: [],
          pending: 0,
        }}
      />,
    )
    expect(screen.getByText(/28\/12\/2026/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Chưa xong \(1\)/ }))
    expect(screen.getByText('Việc đang mở')).toBeTruthy()
    expect(screen.queryByText('Việc đã xong')).toBeNull()
  })

  it('exports full filtered loans CSV in CirculationAdmin without duplicate refresh button', async () => {
    fetch.mockResolvedValueOnce(jsonResponse({
      items: [{
        id: 1, book_id: 5, user_id: 2, status: 'checked_out', due_date: '2026-12-30',
        book: { id: 5, title: 'Python' }, reader: { id: 2, name: 'SV' },
        stock: { total_copies: 3, active_loans: 2, available: 1 },
      }],
      total: 25,
      page: 1,
      page_size: 20,
      summary: { reserved: 0, checked_out: 25, overdue: 0, returned: 0 },
    }))
    render(<CirculationAdmin />)
    expect(await screen.findByRole('button', { name: /Xuất CSV toàn bộ/ })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Làm mới' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Chỉnh số bản' }))
    expect(screen.getByText(/Hiện có 2 bản đang mượn\/đăng ký/)).toBeTruthy()
  })
})
