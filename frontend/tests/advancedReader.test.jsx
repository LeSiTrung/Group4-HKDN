// @vitest-environment jsdom
import React from 'react'
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import ChatMessage from '../src/components/ChatMessage.jsx'
import PinBook from '../src/components/PinBook.jsx'
import ReaderMemory from '../src/components/ReaderMemory.jsx'
import Catalog from '../src/components/Catalog.jsx'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

it('sends combined catalog filters and clears them together', async () => {
  const request = vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ items: [], total: 0, source: 'local', page: 1 }) }))
  vi.stubGlobal('fetch', request)
  render(<Catalog />)
  const query = screen.getByLabelText('Từ khóa tìm kiếm')
  fireEvent.change(query, { target: { value: 'Logistics' } })
  fireEvent.click(screen.getByText(/Bộ lọc nâng cao/))
  const author = screen.getByLabelText('Tên tác giả')
  fireEvent.change(author, { target: { value: 'Bình' } })
  fireEvent.change(screen.getByLabelText('Ngôn ngữ'), { target: { value: 'vi' } })
  fireEvent.click(screen.getByLabelText(/Chỉ sách có số bản/))
  fireEvent.submit(query.form)
  const params = new URL(request.mock.calls.at(-1)[0], location.href).searchParams
  expect(Object.fromEntries(params)).toMatchObject({ q: 'Logistics', author: 'Bình', language: 'vi', available: 'true' })
  fireEvent.click(await screen.findByText(/Xóa bộ lọc/))
  expect(author.value).toBe('')
  expect(query.value).toBe('Logistics')
  expect(document.activeElement).toBe(query)
  expect(request).toHaveBeenCalledTimes(2)
  const resetParams = new URL(request.mock.calls.at(-1)[0], location.href).searchParams
  expect(Object.fromEntries(resetParams)).toEqual({
    q: 'Logistics', kind: 'all', source: 'local', field: 'all', page: '1', page_size: '20',
  })
  await screen.findByText(/không tìm thấy|chưa tìm thấy|Danh mục chưa có kết quả/i)
  expect(screen.queryByRole('button', { name: 'Xóa bộ lọc' })).toBeNull()
})

it('clears draft catalog filters without firing an unasked search or resetting page', async () => {
  const request = vi.fn(async () => ({
    ok: true,
    status: 200,
    json: async () => ({ items: [{ id: 1, title: 'Sách mẫu' }], total: 45, source: 'local', page: 2, page_size: 20 }),
  }))
  vi.stubGlobal('fetch', request)
  render(<Catalog />)
  const query = screen.getByLabelText('Từ khóa tìm kiếm')
  fireEvent.change(query, { target: { value: 'Python' } })
  fireEvent.change(screen.getByLabelText('Loại tài liệu'), { target: { value: 'digital' } })
  fireEvent.click(screen.getByRole('button', { name: 'Xóa bộ lọc' }))
  expect(request).not.toHaveBeenCalled()
  expect(query.value).toBe('Python')
  expect(screen.getByLabelText('Loại tài liệu').value).toBe('all')
  expect(document.activeElement).toBe(query)

  fireEvent.submit(query.form)
  await screen.findByText('Sách mẫu')
  expect(request).toHaveBeenCalledTimes(1)
  fireEvent.change(screen.getByLabelText('Từ năm'), { target: { value: '2025' } })
  fireEvent.change(screen.getByLabelText('Đến năm'), { target: { value: '2020' } })
  fireEvent.submit(query.form)
  await screen.findByText(/Năm bắt đầu không thể lớn hơn/)
  fireEvent.click(screen.getByRole('button', { name: 'Xóa bộ lọc' }))
  expect(request).toHaveBeenCalledTimes(1)
  expect(screen.getByText('Sách mẫu')).toBeTruthy()
  expect(screen.queryByText(/Năm bắt đầu không thể lớn hơn/)).toBeNull()
  expect(screen.getByLabelText('Từ năm').value).toBe('')
  expect(screen.getByLabelText('Đến năm').value).toBe('')

  fireEvent.change(screen.getByLabelText('Từ năm'), { target: { value: '   ' } })
  expect(screen.queryByRole('button', { name: 'Xóa bộ lọc' })).toBeNull()
})

it('shows the full answer and actions without presentation or reference controls', () => {
  const item = {
    role: 'assistant',
    status: 'answered',
    content: 'Xem OPAC.\n\n**Chi tiết bổ sung.**\n\nLưu ý hạn mượn.',
    sources: [{ title: 'Trang 3', url: 'https://lic.ut.edu.vn/a.pdf#page=3' }],
  }
  const { container, rerender } = render(<ChatMessage item={item} onRetry={vi.fn()} />)
  expect(screen.queryByRole('combobox')).toBeNull()
  expect(container.querySelector('details')).toBeNull()
  expect(screen.queryByText(/Thông tin tham khảo/)).toBeNull()
  expect(screen.getByText('Chi tiết bổ sung.').tagName).toBe('STRONG')
  screen.getByText('Lưu ý hạn mượn.')
  for (const name of ['Đọc câu trả lời', 'Sao chép', 'Thử lại']) {
    screen.getByRole('button', { name })
  }
  rerender(<ChatMessage item={{ ...item, status: 'needs_confirmation' }} />)
  screen.getByText('Cần xác nhận')
})

it('pins a book and removes it while editing projects', async () => {
  const request = vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ enabled: true, favorites: [{id: 4, title: 'Quản lý kho'}] }) }))
  vi.stubGlobal('fetch', request)
  render(<><PinBook id={4} /><ReaderMemory /></>)
  fireEvent.click(screen.getByText('Ghim vào trí nhớ'))
  await screen.findByText('Đã ghim vào trí nhớ')
  expect(request.mock.calls[0][0]).toContain('/memory/books/4')
  fireEvent.click(screen.getByText('Quản lý trí nhớ'))
  fireEvent.click(await screen.findByLabelText('Quản lý kho'))
  fireEvent.change(screen.getByLabelText('Đề tài bổ sung'), { target: { value: 'Kho\n\n Vận tải ' } })
  fireEvent.click(screen.getByText('Lưu thay đổi'))
  await screen.findByText('Đã lưu trí nhớ cá nhân.')
  expect(JSON.parse(request.mock.calls[2][1].body)).toMatchObject({ projects: ['Kho','Vận tải'], favorite_ids: [], expires: null })
})
