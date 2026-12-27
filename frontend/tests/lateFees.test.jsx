// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import BookDetails from '../src/components/BookDetails.jsx'
import CirculationActionCard from '../src/components/CirculationActionCard.jsx'
import CirculationAdmin from '../src/components/CirculationAdmin.jsx'
import Loans from '../src/components/Loans.jsx'
import Study from '../src/components/Study.jsx'
import { addDays, daysUntil, deskHint, feeText, loanBadge, pickupText } from '../src/utils/loans.js'

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn())
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals() })

const json = (value, status = 200) => ({ ok: status < 400, status, json: async () => value })
const user = { id: 1, name: 'Bạn đọc' }
const book = { id: 101, title: 'Quản trị kho hàng', author: 'Tác giả A', year: '2024', kind: 'books' }
const overdue = {
  id: 12, book_id: 101, status: 'checked_out', due_date: '2026-12-10', renewed: false, overdue: true, days_overdue: 3,
  fee: { status: 'accruing', amount: 3000, days: 3, rate: 1000, settled_at: null },
  can_checkout: false, can_cancel: false, can_renew: false, can_return: false, book,
}
const returnedLate = {
  ...overdue, status: 'returned', returned_at: '2026-12-13T03:00:00Z', overdue: false, days_overdue: 0,
  fee: { status: 'unpaid', amount: 3000, days: 3, rate: 1000, settled_at: null },
}
const summary = {
  reserved: 0, checked_out: 1, active: 1, overdue: 1, returned: 0, max_active_loans: 5, loan_days: 14, renew_days: 7,
  late_fee_per_day: 1000, unpaid_fees: 0, accruing_fees: 3000, due_soon: [],
  borrow_block: 'Bạn có 1 cuốn quá hạn. Hãy trả sách tại quầy trước khi mượn thêm.',
}

describe('loan helpers', () => {
  it('counts calendar days in Vietnam, not in the browser time zone', () => {
    const lateEveningUtc = new Date('2026-12-10T18:30:00Z') // already 11 December in Vietnam
    expect(daysUntil('2026-12-11', lateEveningUtc)).toBe(0)
    expect(daysUntil('2026-12-13', lateEveningUtc)).toBe(2)
    expect(daysUntil('2026-12-10', lateEveningUtc)).toBe(-1)
    expect(daysUntil(null)).toBeNull()
    expect(addDays('2026-12-28', 7)).toBe('2027-01-04')
  })

  it('states each fee stage in plain words', () => {
    expect(feeText(null)).toBeNull()
    expect(feeText(overdue.fee)).toBe('Phí trễ hạn đến hôm nay: 3.000đ (3 ngày × 1.000đ)')
    expect(feeText(returnedLate.fee)).toBe('Phí trễ hạn chưa đóng: 3.000đ (trễ 3 ngày)')
    expect(feeText({ ...returnedLate.fee, status: 'paid' })).toBe('Đã đóng phí trễ hạn 3.000đ')
    expect(feeText({ ...returnedLate.fee, status: 'waived' })).toContain('miễn phí')
    expect(feeText({ ...overdue.fee, days: 40, amount: 20000 })).toBe('Phí trễ hạn đến hôm nay: 20.000đ (mức tối đa)')
  })

  it('sends the reader to the desk only when the site cannot finish the step', () => {
    expect(deskHint(overdue)).toContain('đóng phí')
    expect(deskHint({ ...overdue, can_return: true })).toBeNull()
    expect(deskHint({ status: 'reserved', can_checkout: false })).toContain('mã phiếu')
    expect(deskHint(returnedLate)).toBeNull()
  })
})

describe('pickup deadline', () => {
  const waiting = {
    id: 21, book_id: 101, status: 'reserved', reserved_at: '2026-12-20T03:00:00Z', pickup_by: '2026-12-23', expired: false,
    renewed: false, overdue: false, days_overdue: 0, fee: null,
    can_checkout: false, can_cancel: true, can_renew: false, can_return: false, book,
  }
  const expired = { ...waiting, id: 20, status: 'cancelled', returned_at: '2026-12-19T03:00:00Z', pickup_by: null, expired: true, can_cancel: false }

  it('names the last pickup day everywhere and says why a slip closed itself', async () => {
    expect(pickupText(waiting)).toBe('nhận sách đến hết ngày 23/12/2026')
    expect(pickupText({ ...waiting, pickup_by: null })).toBe('chờ nhận sách')
    expect(loanBadge(expired).label).toBe('Hết hạn nhận')
    expect(loanBadge({ ...expired, expired: false }).label).toBe('Đã hủy')

    fetch.mockImplementation(async () => json({
      items: [waiting, expired], total: 2, page: 1, page_size: 20,
      summary: { ...summary, reserved: 1, checked_out: 0, overdue: 0, accruing_fees: 0, borrow_block: null, hold_days: 3 },
    }))
    render(<Loans user={user} circulationEnabled />)
    expect((await screen.findByText('Nhận sách đến hết ngày:')).parentElement.textContent).toContain('23/12/2026')
    expect(screen.getByText('Phiếu tự hủy vì quá hạn nhận sách ngày 19/12/2026')).toBeTruthy()
    expect(screen.getByText(/Đến trong 3 ngày\. Mang thẻ/)).toBeTruthy()
    cleanup()

    render(<CirculationActionCard user={user} action={{ type: 'my_loans', loans: [waiting] }} />)
    expect(screen.getByText('Đã đăng ký · nhận sách đến hết ngày 23/12/2026')).toBeTruthy()
    cleanup()

    fetch.mockImplementation(async () => json({ items: [waiting], total: 1, page: 1, page_size: 20, summary: { reserved: 1 } }))
    render(<CirculationAdmin />)
    expect(await screen.findByText(/Giữ đến hết ngày 23\/12\/2026/)).toBeTruthy()
  })
})

describe('late fees for readers', () => {
  it('distinguishes payable fees from the running estimate in the total', async () => {
    fetch.mockResolvedValue(json({
      items: [overdue], total: 1, page: 1, page_size: 20,
      summary: { ...summary, unpaid_fees: 12000, pay_online: true },
    }))
    render(<Loans user={user} circulationEnabled />)
    expect(await screen.findByText('Phí trễ hạn: 15.000đ')).toBeTruthy()
    expect(screen.getByText('Đã chốt 12.000đ cho sách đã trả. Tạm tính 3.000đ cho sách chưa trả.')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Đóng 12.000đ qua VNPAY' })).toBeTruthy()
  })

  it('explains the running fee, blocks borrowing and never offers an online return', async () => {
    fetch.mockImplementation(async () => json({ items: [overdue], total: 1, page: 1, page_size: 20, summary }))
    render(<Loans user={user} circulationEnabled />)
    await screen.findByText('Quản trị kho hàng')
    expect(screen.getByText('Phí trễ hạn: 3.000đ')).toBeTruthy()
    expect(screen.getByText(summary.borrow_block)).toBeTruthy()
    expect(screen.getByText('Phí trễ hạn đến hôm nay: 3.000đ (3 ngày × 1.000đ)')).toBeTruthy()
    expect(screen.getByText('#12')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Trả sách' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Gia hạn' })).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: 'Xem sách cần xử lý' }))
    await waitFor(() => expect(fetch.mock.calls.at(-1)[0]).toContain('status=overdue'))
    expect(screen.queryByRole('tab', { name: 'Chưa đóng phí' })).toBeNull()
  })

  it('keeps an unpaid fee visible after the book is back', async () => {
    fetch.mockImplementation(async () => json({
      items: [returnedLate], total: 1, page: 1, page_size: 20,
      summary: { ...summary, checked_out: 0, active: 0, overdue: 0, accruing_fees: 0, unpaid_fees: 3000, borrow_block: 'Bạn còn 3.000đ phí trễ hạn chưa đóng.' },
    }))
    render(<Loans user={user} circulationEnabled />)
    await screen.findByText('Phí trễ hạn chưa đóng: 3.000đ (trễ 3 ngày)')
    expect(screen.getByRole('button', { name: 'Mượn lại' }).disabled).toBe(true)
    fireEvent.click(screen.getByRole('tab', { name: 'Chưa đóng phí' }))
    await waitFor(() => expect(fetch.mock.calls.at(-1)[0]).toContain('status=unpaid_fee'))
  })

  it('gives the slip code after reserving from chat', async () => {
    fetch.mockResolvedValueOnce(json({
      loan: { id: 77, book_id: 101, status: 'reserved', can_checkout: false, can_cancel: true, can_renew: false, can_return: false, fee: null },
      circulation: { available: 2, total_copies: 3 },
    }, 201))
    render(<CirculationActionCard user={user} action={{ type: 'reserve', book_id: 101, title: book.title, available: 3, total_copies: 3 }} />)
    fireEvent.click(screen.getByRole('button', { name: 'Xác nhận đăng ký mượn' }))
    expect(await screen.findByText('Đã đăng ký mượn. Mã phiếu của bạn là #77.')).toBeTruthy()
    expect(screen.getByText('Mang thẻ đến quầy và đọc mã phiếu để nhận sách.')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Nhận sách' })).toBeNull()
  })

  it('shows the same slip and fee in book details', async () => {
    const circulation = { borrowable: true, available: 2, total_copies: 3, user_loan: overdue }
    fetch.mockImplementation(async url => json(url.includes('/circulation/') ? circulation : { ...book, checked_at: '2026-12-01', circulation }))
    render(<BookDetails id={101} user={user} circulationEnabled onClose={() => {}} />)
    await screen.findByText('Phí trễ hạn đến hôm nay: 3.000đ (3 ngày × 1.000đ)')
    expect(screen.getByText('#12')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Trả sách' })).toBeNull()
  })
})

describe('late fees at the desk', () => {
  const staffLoan = { ...overdue, can_return: true, can_settle_fee: false, reader: { id: 1, name: 'Bạn đọc', email: 'reader@example.test' } }
  const owed = { ...staffLoan, ...returnedLate, can_return: false, can_settle_fee: true }
  const list = loan => ({
    items: [loan], total: 1, page: 1, page_size: 20, summary,
    fees: { unpaid: { count: 1, amount: 3000 }, paid: { count: 2, amount: 7000 }, waived: { count: 0, amount: 0 }, late_fee_per_day: 1000 },
  })

  it('moves straight from a late return to collecting the fee', async () => {
    let current = staffLoan
    fetch.mockImplementation(async (url, options) => {
      if (url.endsWith('/loans/12/return')) { current = owed; return json({ loan: owed }) }
      if (url.endsWith('/loans/12/fee')) {
        expect(JSON.parse(options.body)).toEqual({ outcome: 'paid', note: '' })
        current = { ...owed, can_settle_fee: false, fee: { ...owed.fee, status: 'paid' } }
        return json({ loan: current })
      }
      return json(list(current))
    })
    render(<CirculationAdmin />)
    await screen.findByText('1 phiếu · đã thu 7.000đ')
    fireEvent.click(screen.getByRole('button', { name: 'Xác nhận trả sách' }))
    const returning = screen.getByRole('dialog', { name: 'Xác nhận bạn đọc đã trả sách' })
    expect(within(returning).getByText(/Phí trễ hạn là 3\.000đ/)).toBeTruthy()
    fireEvent.click(within(returning).getByRole('button', { name: 'Xác nhận trả sách' }))

    const collecting = await screen.findByRole('dialog', { name: 'Thu phí trễ hạn' })
    expect(within(collecting).getByText('3.000đ')).toBeTruthy()
    fireEvent.click(within(collecting).getByRole('button', { name: 'Xác nhận đã thu' }))
    expect(await screen.findByText('Đã ghi nhận thu phí trễ hạn.')).toBeTruthy()
    expect(await screen.findByText('Đã đóng phí trễ hạn 3.000đ')).toBeTruthy()
  })

  it('needs a reason to waive a fee and keeps it when the request fails', async () => {
    fetch.mockImplementation(async url => url.endsWith('/fee')
      ? json({ detail: 'Khoản phí này đã được xử lý.' }, 409)
      : json(list(owed)))
    render(<CirculationAdmin />)
    fireEvent.click(await screen.findByRole('button', { name: 'Miễn phí' }))
    const dialog = screen.getByRole('dialog', { name: 'Miễn phí trễ hạn' })
    const reason = within(dialog).getByLabelText('Lý do miễn 3.000đ')
    fireEvent.submit(reason.form)
    expect(await within(dialog).findByText('Hãy ghi lý do miễn phí để đối chiếu sau này.')).toBeTruthy()
    expect(fetch.mock.calls.some(([url]) => url.endsWith('/fee'))).toBe(false)

    fireEvent.change(reason, { target: { value: 'Thư viện đóng cửa ngày hẹn' } })
    fireEvent.submit(reason.form)
    expect(await within(dialog).findByText('Khoản phí này đã được xử lý.')).toBeTruthy()
    expect(reason.value).toBe('Thư viện đóng cửa ngày hẹn')
  })
})

describe('study corner', () => {
  it('says why borrowing is blocked and links to the loans page', async () => {
    fetch.mockImplementation(async url => {
      if (url.includes('/circulation/loans')) return json({ items: [], summary })
      if (url.endsWith('/study-updates')) return json({ topics: [], news: [], schedules: [], fields: [] })
      return json([])
    })
    render(<Study user={user} circulation />)
    const notice = await screen.findByText(/Bạn có 1 cuốn quá hạn/)
    expect(within(notice).getByRole('link', { name: 'Xem sách cần xử lý' }).getAttribute('href')).toBe('#loans')
    expect(screen.getByRole('button', { name: /Quá hạn/ }).textContent).toBe('1Quá hạn')
    expect(screen.queryByText('Sắp đến hạn')).toBeNull()
  })
})
