// @vitest-environment jsdom
import React from 'react'
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import BookAdmin from '../src/components/BookAdmin.jsx'
import CirculationAdmin from '../src/components/CirculationAdmin.jsx'
import RenewalAdmin from '../src/components/RenewalAdmin.jsx'
import UsersAdmin from '../src/components/UsersAdmin.jsx'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

it('paginates users, matches accents and IDs, and sorts without mutating source rows', () => {
  const rows = Array.from({ length: 50 }, (_, i) => ({
    id: i + 1, name: i === 49 ? 'Đỗ Hương' : `User ${i + 1}`, email: `u${i}@example.test`,
    role: 'reader', active: true, active_loans: i,
  }))
  render(<UsersAdmin rows={rows} currentUser={{ id: 50 }} />)
  expect(screen.queryByText('Đỗ Hương')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Trang sau' }))
  expect(screen.getByText('Đỗ Hương')).toBeTruthy()
  const search = screen.getByLabelText('Tìm tài khoản người dùng')
  for (const value of ['do huong', '#50']) {
    fireEvent.change(search, { target: { value } })
    expect(screen.getByText('Đỗ Hương')).toBeTruthy()
    expect(screen.queryByText('User 49')).toBeNull()
  }
  fireEvent.click(screen.getByText('Đặt lại'))
  fireEvent.change(screen.getByLabelText('Sắp xếp tài khoản'), { target: { value: 'loans' } })
  expect(screen.getByText('Tài khoản của bạn').disabled).toBe(true)
  expect(rows[0].id).toBe(1)
})

it('jumps to a server page without submitting a pending search and resets filters together', () => {
  const onQuery = vi.fn()
  const query = { q: 'abc', page: 1, kind: 'digital', published: 'draft' }
  render(<BookAdmin query={query} onQuery={onQuery} rows={{ total: 200, items: [], page: 1 }} />)
  fireEvent.change(screen.getByLabelText('Tìm trong danh mục quản trị'), { target: { value: 'pending' } })
  fireEvent.change(screen.getByLabelText('Số trang danh mục'), { target: { value: '9' } })
  fireEvent.click(screen.getByText('Đến trang'))
  expect(onQuery).toHaveBeenLastCalledWith({ ...query, page: 9 })
  fireEvent.click(screen.getByText('Xóa tất cả bộ lọc'))
  expect(onQuery).toHaveBeenLastCalledWith({ q: '', page: 1, kind: 'all', published: 'all' })
})

it('searches renewal identifiers within the chosen status and restores all results', () => {
  render(<RenewalAdmin rows={[
    { state: 'succeeded', user_id: 21, loan_id: 'ABC', idempotency_key: 'first' },
    { state: 'pending', user_id: 211, loan_id: 'XYZ', idempotency_key: 'second' },
  ]} />)
  fireEvent.change(screen.getByLabelText('Tìm yêu cầu gia hạn'), { target: { value: '#21' } })
  expect(screen.getByText('first')).toBeTruthy()
  expect(screen.queryByText('second')).toBeNull()
  fireEvent.click(screen.getByText('Chờ đối soát (1)'))
  fireEvent.change(screen.getByLabelText('Tìm yêu cầu gia hạn'), { target: { value: 'abc' } })
  expect(screen.getByText('Không có yêu cầu phù hợp')).toBeTruthy()
  fireEvent.click(screen.getByText('Đặt lại'))
  expect(screen.getByText('first')).toBeTruthy()
  expect(screen.getByText('second')).toBeTruthy()
})

it('removes stale loan actions and export when fetching a filtered page fails', async () => {
  vi.stubGlobal('fetch', vi.fn()
    .mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({
      items: [{ id: 1, book_id: 2, book: { title: 'Bản ghi cũ' }, status: 'reserved' }], total: 1,
    }) })
    .mockResolvedValueOnce({ ok: false, status: 503, json: async () => ({ detail: 'Không thể tải' }) }))
  render(<CirculationAdmin />)
  await screen.findByText('Bản ghi cũ')
  fireEvent.click(screen.getByRole('button', { name: 'Đã trả' }))
  await screen.findByRole('alert')
  expect(screen.queryByText('Bản ghi cũ')).toBeNull()
  expect(screen.queryByText(/Xuất CSV/)).toBeNull()
})
