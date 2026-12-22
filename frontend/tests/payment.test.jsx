// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import Loans from '../src/components/Loans.jsx'
import FeePayments from '../src/components/FeePayments.jsx'
import * as payment from '../src/utils/payment.js'

const jsonResp = (value, status = 200) => ({ ok: status < 400, status, json: async () => value })
const REF = 'UTH1797920000A1B2C3D4'
const owing = {
  reserved: 0, checked_out: 0, active: 0, overdue: 0, returned: 2, max_active_loans: 5, loan_days: 14, renew_days: 7,
  late_fee_per_day: 1000, unpaid_fees: 12000, accruing_fees: 0, pay_online: true, pay_online_min: 10000,
  borrow_block: 'Bạn còn 12.000đ phí trễ hạn chưa đóng. Hãy đóng phí qua VNPAY hoặc tại quầy thư viện trước khi mượn thêm hoặc gia hạn.',
}
const clear = { ...owing, unpaid_fees: 0, pay_online: false, borrow_block: null }
const page = summary => jsonResp({ items: [], total: 0, page: 1, page_size: 20, summary })
const result = (status, extra) => jsonResp({ ref: REF, amount: 12000, status, reason: null, sandbox: true, ...extra })

function serve(routes) {
  fetch.mockImplementation(async url => {
    const key = Object.keys(routes).find(prefix => url.startsWith(prefix))
    const answer = routes[key]
    return typeof answer === 'function' ? answer() : answer
  })
}

beforeEach(() => { vi.stubGlobal('fetch', vi.fn()); window.history.replaceState(null, '', '/#loans') })
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals() })
const open = () => render(<Loans user={{ id: 1, name: 'Bạn đọc' }} circulationEnabled />)

describe('Paying late fees through the VNPAY sandbox', () => {
  it('opens the gateway once and says that no real money moves', async () => {
    const go = vi.spyOn(payment, 'openGateway').mockImplementation(() => {})
    serve({ '/api/circulation/fees/pay': jsonResp({ ref: REF, amount: 12000, url: 'https://sandbox.vnpayment.vn/x' }, 201), '/api/circulation/loans': () => page(owing) })
    open()
    const button = await screen.findByRole('button', { name: 'Đóng 12.000đ qua VNPAY' })
    expect(screen.getByText(/không trừ tiền thật/)).toBeTruthy()
    fireEvent.click(button); fireEvent.click(button)
    await waitFor(() => expect(go).toHaveBeenCalledWith('https://sandbox.vnpayment.vn/x'))
    expect(fetch.mock.calls.filter(([url]) => url.endsWith('/fees/pay'))).toHaveLength(1)
    // The browser's Back button brings the page back; the button must work again.
    expect(screen.getByRole('button', { name: 'Đang mở VNPAY…' }).disabled).toBe(true)
    const back = new Event('pageshow'); Object.defineProperty(back, 'persisted', { value: true })
    fireEvent(window, back)
    expect((await screen.findByRole('button', { name: 'Đóng 12.000đ qua VNPAY' })).disabled).toBe(false)
  })

  it('shows the reason when the server refuses, and sends small fees to the desk', async () => {
    serve({ '/api/circulation/fees/pay': jsonResp({ detail: 'Bạn vừa mở nhiều giao dịch liên tiếp.' }, 429), '/api/circulation/loans': () => page(owing) })
    const { unmount } = open()
    fireEvent.click(await screen.findByRole('button', { name: /qua VNPAY/ }))
    expect(await screen.findByText(/nhiều giao dịch liên tiếp/)).toBeTruthy()
    unmount()
    serve({ '/api/circulation/loans': () => page({ ...owing, unpaid_fees: 3000, pay_online: false }) })
    open()
    expect(await screen.findByText(/VNPAY nhận từ 10\.000đ\. Khoản này bạn đóng tại quầy/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: /qua VNPAY/ })).toBeNull()
  })

  it('waits for the server confirmation, then refreshes the loans and cleans the address', async () => {
    window.history.replaceState(null, '', `/?vnpay=${REF}#loans`)
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let asked = 0
    serve({
      '/api/circulation/fees/payments/': () => result(asked++ ? 'paid' : 'pending'),
      '/api/circulation/loans': () => page(asked > 1 ? clear : owing),
    })
    open()
    expect(await screen.findByText('Đang chờ VNPAY xác nhận 12.000đ')).toBeTruthy()
    expect(window.location.search).toBe(''); expect(window.location.hash).toBe('#loans')
    await vi.advanceTimersByTimeAsync(2100)
    expect(await screen.findByText('Đã đóng 12.000đ qua VNPAY')).toBeTruthy()
    expect(await screen.findByText(/đăng ký mượn và gia hạn tiếp/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: /qua VNPAY/ })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Đóng kết quả thanh toán' }))
    expect(screen.queryByText('Đã đóng 12.000đ qua VNPAY')).toBeNull()
  })

  it('never claims success while the confirmation is missing', async () => {
    window.history.replaceState(null, '', `/?vnpay=${REF}#loans`)
    vi.useFakeTimers({ shouldAdvanceTime: true })
    serve({ '/api/circulation/fees/payments/': () => result('pending'), '/api/circulation/loans': () => page(owing) })
    open()
    await screen.findByText(/Đang chờ VNPAY/)
    await vi.advanceTimersByTimeAsync(32000)
    expect(await screen.findByText('VNPAY chưa gửi xác nhận')).toBeTruthy()
    expect(screen.getByText(/đừng thanh toán lại/)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Kiểm tra lại' })).toBeTruthy()
  })

  it.each([
    ['failed', { reason: 'Bạn đã hủy giao dịch.' }, /Bạn đã hủy giao dịch\. Phí trễ hạn vẫn giữ nguyên/],
    ['expired', {}, /VNPAY giữ giao dịch 15 phút/],
    ['review', {}, new RegExp(`đọc mã giao dịch ${REF}`)],
  ])('explains a payment that ended as %s', async (status, extra, text) => {
    window.history.replaceState(null, '', `/?vnpay=${REF}#loans`)
    serve({ '/api/circulation/fees/payments/': () => result(status, extra), '/api/circulation/loans': () => page(owing) })
    open()
    expect(await screen.findByText(text)).toBeTruthy()
  })

  it('ignores a reference that is not one of ours', () => {
    for (const bad of ['', 'abc', '<img>', '../../admin']) {
      window.history.replaceState(null, '', `/?vnpay=${encodeURIComponent(bad)}#loans`)
      expect(payment.returnedPayment()).toBe('')
    }
  })

  it('loads the staff list on demand and opens it when money needs a person', async () => {
    const item = { ref: REF, amount: 12000, status: 'review', created_at: '2026-12-22T03:00:00Z', settled_at: '2026-12-22T03:05:00Z', reason: null, reader: { name: 'An', email: 'an@example.test' }, transaction_no: '14226112', bank_code: 'NCB', loans: [7, 9] }
    fetch.mockImplementation(async () => jsonResp({ items: [item], total: 1, page: 1, page_size: 10, counts: { review: { count: 1, amount: 12000 } } }))
    const { unmount } = render(<FeePayments online={{ total: 4, review: 0 }} />)
    expect(screen.getByText('4 giao dịch')).toBeTruthy()
    expect(fetch).not.toHaveBeenCalled()
    unmount()
    render(<FeePayments online={{ total: 4, review: 1 }} />)
    expect(await screen.findByText('Cần đối soát')).toBeTruthy()
    expect(screen.getByText(/Phiếu #7, #9/)).toBeTruthy()
    expect(screen.getByText(/không nhận tiền thật/)).toBeTruthy()
  })
})
