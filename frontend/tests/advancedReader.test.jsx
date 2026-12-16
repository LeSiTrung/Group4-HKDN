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
  expect(query.value).toBe('')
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
