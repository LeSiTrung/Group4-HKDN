// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import Loans from '../src/components/Loans.jsx'
import Catalog from '../src/components/Catalog.jsx'
import BookDetails from '../src/components/BookDetails.jsx'
import ChatMessage from '../src/components/ChatMessage.jsx'
import CirculationAdmin from '../src/components/CirculationAdmin.jsx'

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn())
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals() })

const jsonResp = (value, ok = true, status = 200) => ({ ok, status, json: async () => value })

describe('Integrated physical book circulation UI', () => {
  it('supports full reader self-service lifecycle on Loans without any simulation wording', async () => {
    const reservedLoan = {
      id: 11,
      book_id: 101,
      status: 'reserved',
      reserved_at: '2026-12-05T08:00:00Z',
      due_date: null,
      renewed: false,
      overdue: false,
      days_overdue: 0,
      can_checkout: true,
      can_cancel: true,
      can_renew: false,
      can_return: false,
      book: { id: 101, title: 'Giáo trình lập trình Python', author: 'Nguyễn Văn A', year: '2024', kind: 'books', url: 'https://opacthuvien.ut.edu.vn/opac/101' },
    }
    const overdueLoan = {
      ...reservedLoan,
      id: 12,
      status: 'checked_out',
      due_date: '2026-11-20',
      overdue: true,
      days_overdue: 15,
      can_checkout: false,
      can_cancel: false,
      can_renew: false,
      can_return: true,
      book: { id: 102, title: 'Cơ học đất nâng cao', author: 'Lê Văn C', year: '2022', kind: 'books', url: 'https://opacthuvien.ut.edu.vn/opac/102' },
    }
    fetch
      .mockResolvedValueOnce(jsonResp({
        items: [reservedLoan, overdueLoan],
        total: 2,
        page: 1,
        page_size: 20,
        summary: { reserved: 1, checked_out: 1, active: 2, overdue: 1, returned: 0, max_active_loans: 5, loan_days: 14, renew_days: 7 },
      }))
      .mockResolvedValueOnce(jsonResp({ loan: { ...reservedLoan, status: 'checked_out', due_date: '2026-12-19', can_checkout: false, can_return: true, can_renew: true } }))
      .mockResolvedValueOnce(jsonResp({
        items: [{ ...reservedLoan, status: 'checked_out', due_date: '2026-12-19', can_checkout: false, can_cancel: false, can_renew: true, can_return: true }, overdueLoan],
        total: 2,
        page: 1,
        page_size: 20,
        summary: { reserved: 0, checked_out: 2, active: 2, overdue: 1, returned: 0, max_active_loans: 5, loan_days: 14, renew_days: 7 },
      }))

    const { container } = render(<Loans user={{ id: 1, name: 'Bạn đọc' }} circulationEnabled />)
    await screen.findByText('Giáo trình lập trình Python')
    expect(container.textContent).not.toMatch(/mô phỏng|giả lập|thư viện mẫu/i)
    expect(screen.getByText('Quá hạn 15 ngày')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Gia hạn' })).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: 'Nhận sách' }))
    fireEvent.click(screen.getByRole('button', { name: 'Xác nhận nhận sách' }))
    await waitFor(() => expect(fetch.mock.calls.some(call => call[0] === '/api/circulation/loans/11/checkout')).toBe(true))
    expect(await screen.findByText(/Đã ghi nhận nhận sách/)).toBeTruthy()
  })

  it('shows Đăng ký mượn for print books and Đọc trực tuyến for digital books in Catalog', async () => {
    const printBook = {
      id: 101,
      title: 'Sách giấy Python',
      author: 'Tác giả A',
      year: '2024',
      kind: 'books',
      url: 'https://opacthuvien.ut.edu.vn/opac/101',
      checked_at: '2026-12-01',
      circulation: { borrowable: true, kind: 'books', available: 2, total_copies: 3, user_loan: null },
    }
    const digitalBook = {
      id: 102,
      title: 'Tài liệu số AI',
      author: 'Tác giả B',
      year: '2024',
      kind: 'digital',
      url: 'https://thuvienso.ut.edu.vn/items/102',
      checked_at: '2026-12-01',
      circulation: { borrowable: false, kind: 'digital', read_online_url: 'https://thuvienso.ut.edu.vn/items/102', available: 0, total_copies: 0, user_loan: null },
    }
    fetch
      .mockResolvedValueOnce(jsonResp({ items: [], total: 0, page: 1, page_size: 50, summary: {} }))
      .mockResolvedValueOnce(jsonResp({ source: 'local', total: 2, page: 1, page_size: 20, items: [printBook, digitalBook] }))
      .mockResolvedValueOnce(jsonResp({
        loan: { id: 55, book_id: 101, status: 'reserved' },
        circulation: { borrowable: true, kind: 'books', available: 1, total_copies: 3, user_loan: { id: 55, status: 'reserved' } },
      }, true, 201))

    const { container } = render(<Catalog user={{ id: 1, name: 'Bạn đọc' }} circulationEnabled />)
    fireEvent.change(screen.getByLabelText('Từ khóa tìm kiếm'), { target: { value: 'Python' } })
    fireEvent.click(screen.getByRole('button', { name: 'Tra cứu', exact: true }))
    await screen.findByText('Sách giấy Python')
    expect(container.textContent).not.toMatch(/mô phỏng|giả lập/i)
    expect(screen.getByText('Còn 2/3 bản')).toBeTruthy()
    expect(screen.getByRole('link', { name: /Đọc trực tuyến/ }).href).toBe('https://thuvienso.ut.edu.vn/items/102')
    expect(screen.getAllByRole('button', { name: 'Đăng ký mượn' })).toHaveLength(1)

    fireEvent.click(screen.getByRole('button', { name: 'Đăng ký mượn' }))
    fireEvent.click(screen.getByRole('button', { name: 'Xác nhận đăng ký mượn' }))
    await waitFor(() => expect(fetch.mock.calls.some(call => call[0] === '/api/circulation/books/101/reserve')).toBe(true))
    expect(await screen.findByText(/Đã đăng ký mượn “Sách giấy Python”/)).toBeTruthy()
  })

  describe('a thesis that is read on site only', () => {
    const thesis = {
      id: 103,
      title: 'Luận văn logistics',
      author: 'Tác giả C',
      year: '2021',
      kind: 'books',
      url: 'https://opacthuvien.ut.edu.vn/opac/103',
      checked_at: '2026-12-01',
      circulation: { borrowable: false, read_on_site: true, kind: 'books', available: 1, total_copies: 1, stock_default: true, user_loan: null },
    }

    it('shows the label and no borrow button in Catalog', async () => {
      fetch
        .mockResolvedValueOnce(jsonResp({ items: [], total: 0, page: 1, page_size: 50, summary: {} }))
        .mockResolvedValueOnce(jsonResp({ source: 'local', total: 1, page: 1, page_size: 20, items: [thesis] }))
      render(<Catalog user={{ id: 1, name: 'Bạn đọc' }} circulationEnabled />)
      fireEvent.change(screen.getByLabelText('Từ khóa tìm kiếm'), { target: { value: 'logistics' } })
      fireEvent.click(screen.getByRole('button', { name: 'Tra cứu', exact: true }))
      expect((await screen.findByText('Đọc tại thư viện')).className).toBe('badge info')
      expect(screen.queryByText('Có thể mượn')).toBeNull()
      expect(screen.queryByRole('button', { name: 'Đăng ký mượn' })).toBeNull()
      expect(screen.getByRole('button', { name: /Xem chi tiết/ })).toBeTruthy()
    })

    it('explains the rule in BookDetails instead of offering a loan', async () => {
      fetch.mockImplementation(async url => jsonResp(String(url).includes('/circulation/') ? thesis.circulation : { ...thesis, related: [] }))
      render(<BookDetails id={103} user={{ id: 1, name: 'Bạn đọc' }} circulationEnabled onClose={vi.fn()} />)
      expect(await screen.findByText(/không cho mượn về nhà\. Bạn mang thẻ đến quầy/)).toBeTruthy()
      expect(screen.queryByRole('button', { name: /Đăng ký mượn/ })).toBeNull()
    })

    it('offers no borrow or stock question under a chat answer', () => {
      render(
        <ChatMessage
          item={{ role: 'assistant', content: 'Mình tìm được 1 luận văn.', mode: 'catalog', status: 'answered', books: [thesis] }}
          user={{ id: 1, name: 'Bạn đọc' }}
          circulationEnabled
          onFollowUp={vi.fn()}
          onSpeak={() => {}}
        />,
      )
      expect(screen.getByText('Đọc tại thư viện').className).toBe('badge info')
      expect(screen.queryByRole('button', { name: /mượn/i })).toBeNull()
      expect(screen.queryByRole('button', { name: /còn sách/i })).toBeNull()
    })
  })

  it('allows one-click reservation and read-online inside ChatMessage circulation cards', async () => {
    fetch.mockResolvedValueOnce(jsonResp({
      loan: {
        id: 77,
        book_id: 101,
        status: 'reserved',
        can_checkout: true,
        can_cancel: true,
        can_renew: false,
        can_return: false,
      },
      circulation: { available: 2, total_copies: 3 },
    }, true, 201))

    const { rerender } = render(
      <ChatMessage
        item={{
          role: 'assistant',
          content: 'Tài liệu giấy hiện còn 3/3 bản.',
          mode: 'circulation',
          status: 'answered',
          circulation_action: { type: 'reserve', book_id: 101, title: 'Giáo trình Python', available: 3, total_copies: 3 },
        }}
        user={{ id: 1, name: 'Bạn đọc' }}
        circulationEnabled
        onSpeak={() => {}}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: /Xác nhận đăng ký mượn/ }))
    await screen.findByText('Đã đăng ký mượn tài liệu thành công.')
    expect(screen.getByRole('button', { name: 'Nhận sách' })).toBeTruthy()

    rerender(
      <ChatMessage
        item={{
          role: 'assistant',
          content: 'Đây là tài liệu trực tuyến.',
          mode: 'circulation',
          status: 'answered',
          circulation_action: { type: 'read_online', book_id: 102, title: 'Ebook AI', read_online_url: 'https://thuvienso.ut.edu.vn/items/102' },
        }}
        user={{ id: 1, name: 'Bạn đọc' }}
        circulationEnabled
        onSpeak={() => {}}
      />,
    )
    expect(screen.getByRole('link', { name: /Đọc trực tuyến/ }).href).toBe('https://thuvienso.ut.edu.vn/items/102')
  })

  it('lets admin inspect loans and update book stock in CirculationAdmin', async () => {
    fetch
      .mockResolvedValueOnce(jsonResp({
        items: [{
          id: 90,
          book_id: 101,
          user_id: 2,
          status: 'checked_out',
          due_date: '2026-12-19',
          renewed: false,
          overdue: false,
          days_overdue: 0,
          can_checkout: false,
          can_cancel: false,
          can_renew: true,
          can_return: true,
          book: { id: 101, title: 'Giáo trình Python' },
          reader: { id: 2, name: 'Sinh viên A', email: 'sva@example.test' },
          stock: { total_copies: 3, active_loans: 1, available: 2 },
        }],
        total: 1,
        page: 1,
        page_size: 20,
        summary: { reserved: 0, checked_out: 1, active: 1, overdue: 0, returned: 0 },
      }))
      .mockResolvedValueOnce(jsonResp({ book_id: 101, total_copies: 5, available: 4 }))
      .mockResolvedValueOnce(jsonResp({ items: [], total: 0, page: 1, page_size: 20, summary: { reserved: 0, checked_out: 1, active: 1, overdue: 0, returned: 0 } }))

    render(<CirculationAdmin />)
    await screen.findByText('Giáo trình Python')
    expect(screen.getByText('Kho: còn 2/3 bản')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Chỉnh số bản' }))
    fireEvent.change(screen.getByLabelText('Tổng số bản giấy trong kho'), { target: { value: '5' } })
    fireEvent.click(screen.getByRole('button', { name: 'Lưu số bản' }))
    await waitFor(() => expect(fetch.mock.calls.some(call => call[0] === '/api/admin/circulation/books/101/stock')).toBe(true))
    expect(await screen.findByText(/Đã cập nhật số bản/)).toBeTruthy()
  })
})
