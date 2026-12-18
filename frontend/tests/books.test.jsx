// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import Catalog from '../src/components/Catalog.jsx'
import BookAdmin from '../src/components/BookAdmin.jsx'
import ChatMessage from '../src/components/ChatMessage.jsx'

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn())
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals() })
const response = value => ({ ok: true, status: 200, json: async () => value })

it.each(['available', 'unavailable', 'unknown'])('ignores legacy OPAC snapshots: %s', status => {
  render(<ChatMessage item={{ role: 'assistant', content: 'Thông tin từ nguồn.', books: [{ id: 1, title: 'Sách thử nghiệm', url: 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=1', availability_snapshot: { status } }] }} onSpeak={() => {}} />)
  expect(screen.getByText(/chưa xác nhận tình trạng còn sách hiện tại/)).toBeTruthy()
  expect(fetch).not.toHaveBeenCalled()
})

it('labels local catalog snapshots and paginates the submitted query', async () => {
  fetch.mockResolvedValueOnce(response({ source: 'local', total: 21, page: 1, page_size: 20, items: [{ id: 1, title: 'Python từ nguồn thật', author: 'Tác giả', checked_at: '2026-10-28', url: 'https://example.edu/book/1' }] })).mockResolvedValueOnce(response({ source: 'local', total: 21, page: 2, page_size: 20, items: [{ id: 2, title: 'Biểu ghi trang hai', url: 'https://example.edu/book/2' }] }))
  render(<Catalog />)
  fireEvent.change(screen.getByLabelText('Từ khóa tìm kiếm'), { target: { value: 'Python' } })
  fireEvent.click(screen.getByRole('button', { name: 'Tra cứu', exact: true }))
  await screen.findByText('Python từ nguồn thật')
  expect(screen.getByText(/không phản ánh tình trạng mượn hiện tại/)).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Từ khóa tìm kiếm'), { target: { value: 'Đã sửa nhưng chưa tìm' } })
  fireEvent.click(screen.getByRole('button', { name: 'Trang sau' }))
  await screen.findByText('Biểu ghi trang hai')
  expect(fetch.mock.calls[1][0]).toContain('q=Python')
  expect(fetch.mock.calls[1][0]).toContain('page=2')
  expect(fetch.mock.calls[1][0]).toContain('source=local')
})

it('searches the selected metadata field locally and keeps it on subsequent pages', async () => {
  fetch.mockResolvedValueOnce(response({ source: 'local', total: 21, page: 1, page_size: 20, items: [{ id: 1, title: 'Tài liệu tác giả', url: 'https://lic.ut.edu.vn/record/1' }] })).mockResolvedValueOnce(response({ source: 'local', total: 21, page: 2, page_size: 20, items: [] }))
  render(<Catalog />)
  fireEvent.change(screen.getByLabelText('Từ khóa tìm kiếm'), { target: { value: 'Nguyễn Văn An' } })
  fireEvent.change(screen.getByLabelText('Tìm theo'), { target: { value: 'author' } })
  expect(screen.queryByLabelText('Nguồn tra cứu')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Tra cứu', exact: true }))
  await screen.findByText('Tài liệu tác giả')
  expect(fetch.mock.calls[0][0]).toContain('field=author')
  fireEvent.change(screen.getByLabelText('Tìm theo'), { target: { value: 'title' } })
  fireEvent.click(screen.getByRole('button', { name: 'Trang sau' }))
  await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2))
  expect(fetch.mock.calls[1][0]).toContain('field=author')
  expect(fetch.mock.calls[1][0]).toContain('page=2')
})

it('shows matching titles in results and only offers related keywords as suggestions', async () => {
  const title = 'Giáo trình quản lý kho'
  const url = 'https://lic.ut.edu.vn/record/1'
  fetch.mockResolvedValueOnce(response({
    source: 'local', total: 1, items: [{ id: 1, title, url }],
    interpretation: { field: 'all', query: 'quan ly kho' },
    suggested_titles: [title], suggested_keywords: ['Quản lý tồn kho'],
  }))
  render(<Catalog />)
  fireEvent.change(screen.getByLabelText('Tìm theo'), { target: { value: 'smart' } })
  fireEvent.change(screen.getByLabelText('Từ khóa tìm kiếm'), { target: { value: 'Tìm sách về quản lý kho' } })
  fireEvent.click(screen.getByRole('button', { name: 'Tra cứu', exact: true }))
  expect(await screen.findByText(/quan ly kho/)).toBeTruthy()
  expect(screen.getByRole('link', { name: title }).href).toBe(url)
  expect(screen.getByRole('button', { name: 'Quản lý tồn kho' })).toBeTruthy()
  expect(screen.queryByRole('button', { name: title })).toBeNull()
})

it('offers the assistant for a question about library procedures', async () => {
  fetch.mockResolvedValueOnce(response({ source: 'local', total: 0, items: [], guidance: true }))
  render(<Catalog />)
  fireEvent.change(screen.getByLabelText('Tìm theo'), { target: { value: 'smart' } })
  fireEvent.change(screen.getByLabelText('Từ khóa tìm kiếm'), { target: { value: 'Làm sao để mượn sách?' } })
  fireEvent.click(screen.getByRole('button', { name: 'Tra cứu', exact: true }))
  expect((await screen.findByRole('link', { name: 'Hỏi Trợ lý thư viện' })).getAttribute('href')).toBe('#chat')
})

it('explains delayed semantic search and retries with the submitted filters', async () => {
  fetch.mockResolvedValueOnce(response({ source: 'local', items: [], semantic_status: 'preparing' }))
    .mockResolvedValueOnce(response({ source: 'local', items: [], total: 0 }))
  render(<Catalog />)
  fireEvent.change(screen.getByLabelText('Từ khóa tìm kiếm'), { target: { value: 'quản lý kho' } })
  fireEvent.change(screen.getByLabelText('Loại tài liệu'), { target: { value: 'digital' } })
  fireEvent.click(screen.getByRole('button', { name: 'Tra cứu', exact: true }))
  expect(await screen.findByText(/Đang chuẩn bị tìm kiếm theo nội dung/)).toBeTruthy()
  expect(screen.queryByText('Chưa tìm thấy tài liệu phù hợp')).toBeNull()
  fireEvent.change(screen.getByLabelText('Từ khóa tìm kiếm'), { target: { value: 'Từ khóa mới' } })
  fireEvent.click(screen.getByRole('button', { name: 'Thử lại lượt tra cứu' }))
  await screen.findByText('Chưa tìm thấy tài liệu phù hợp')
  expect(fetch.mock.calls[1][0]).toBe(fetch.mock.calls[0][0])
})

it('uses a suggested subject as a new local keyword search', async () => {
  fetch.mockResolvedValueOnce(response({ source: 'local', items: [], suggested_keywords: ['Quản lý tồn kho'] }))
    .mockResolvedValueOnce(response({ source: 'local', items: [] }))
  render(<Catalog />)
  fireEvent.change(screen.getByLabelText('Từ khóa tìm kiếm'), { target: { value: 'Kiểm kê chu kỳ' } })
  fireEvent.click(screen.getByRole('button', { name: 'Tra cứu', exact: true }))
  fireEvent.click(await screen.findByRole('button', { name: 'Quản lý tồn kho' }))
  await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2))
  const params = new URLSearchParams(fetch.mock.calls[1][0].split('?')[1])
  expect(params.get('field')).toBe('smart')
  expect(params.get('q')).toBe('Quản lý tồn kho')
})

it('shows OPAC match evidence and opens bibliographic details', async () => {
  const marc = { subjects: 'Quản lý kho', summary: 'Hướng dẫn kiểm kê chu kỳ.', checked_at: '2026-10-29' }
  const row = { id: 321, title: 'Nghiệp vụ kho vận', url: 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=321', marc }
  fetch.mockResolvedValueOnce(response({ source: 'local', items: [{ ...row, marc_match: 'summary' }] }))
    .mockResolvedValueOnce(response(row))
  render(<Catalog />)
  fireEvent.change(screen.getByLabelText('Từ khóa tìm kiếm'), { target: { value: 'Kiểm kê chu kỳ' } })
  fireEvent.click(screen.getByRole('button', { name: 'Tra cứu', exact: true }))
  expect(await screen.findByText(/Khớp mô tả nội dung OPAC/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Xem chi tiết' }))
  expect(await screen.findByText('Hướng dẫn kiểm kê chu kỳ.')).toBeTruthy()
  expect(screen.getByText(/Chưa có thông tin đối tượng đọc/)).toBeTruthy()
})

it('creates an unpublished catalog record with source and review date', async () => {
  const mutate = vi.fn().mockResolvedValue({ id: 1 })
  render(<BookAdmin rows={{ items: [], total: 0, page: 1, page_size: 20 }} onMutate={mutate} />)
  fireEvent.click(screen.getByRole('button', { name: 'Thêm tài liệu' }))
  fireEvent.change(screen.getByLabelText('Nhan đề'), { target: { value: 'Tài liệu thử' } })
  fireEvent.change(screen.getByLabelText('URL biểu ghi / nguồn'), { target: { value: 'https://example.edu/book/1' } })
  fireEvent.change(screen.getByLabelText('Ngày đối chiếu'), { target: { value: '2026-10-28' } })
  fireEvent.click(screen.getByRole('button', { name: 'Lưu tài liệu' }))
  await waitFor(() => expect(mutate).toHaveBeenCalled())
  expect(mutate.mock.calls[0]).toMatchObject(['books', { method: 'POST', body: { title: 'Tài liệu thử', source_url: 'https://example.edu/book/1', published: false, kind: 'books' } }])
})

it('rejects invalid import JSON before network and imports a valid array atomically', async () => {
  const mutate = vi.fn().mockResolvedValue({ imported: 1 })
  render(<BookAdmin rows={{ items: [], total: 0, page: 1, page_size: 20 }} onMutate={mutate} />)
  fireEvent.click(screen.getByRole('button', { name: 'Nhập JSON' }))
  fireEvent.change(screen.getByLabelText('Dữ liệu JSON'), { target: { value: '{broken' } })
  fireEvent.click(screen.getByRole('button', { name: 'Nhập danh mục' }))
  await screen.findByRole('alert')
  expect(mutate).not.toHaveBeenCalled()
  const items = [{ title: 'Nguồn thử', source_url: 'https://example.edu/book/1', checked_at: '2026-10-28', published: false, kind: 'books' }]
  fireEvent.change(screen.getByLabelText('Dữ liệu JSON'), { target: { value: JSON.stringify(items) } })
  fireEvent.click(screen.getByRole('button', { name: 'Nhập danh mục' }))
  await waitFor(() => expect(mutate).toHaveBeenCalledWith('books/import', expect.objectContaining({ body: { items } })))
})

it('renders only supplied book records in the chat answer', () => {
  render(<ChatMessage item={{ role: 'assistant', content: 'Tài liệu có trong danh mục đã đối chiếu.', books: [{ id: 1, title: 'Sách có nguồn', author: 'Tác giả thật', url: 'https://example.edu/real-record', checked_at: '2026-10-28' }] }} onSpeak={() => {}} />)
  expect(screen.getByRole('link', { name: /Sách có nguồn/ }).href).toBe('https://example.edu/real-record')
  expect(screen.getByText(/chưa xác nhận tình trạng còn sách hiện tại/)).toBeTruthy()
})

it('does not render a separate reference sources section in chat messages', () => {
  render(<ChatMessage item={{ role: 'assistant', content: 'Chưa tìm thấy bản ghi.', sources: [{ title: 'Tìm trên OPAC', url: 'https://example.edu/search', checked_at: null }] }} onSpeak={() => {}} />)
  expect(screen.queryByText('NGUỒN THAM KHẢO')).toBeNull()
  expect(screen.queryByText(/Đối chiếu:/)).toBeNull()
})

it('labels author-based suggestions in the local book detail', async () => {
  fetch.mockResolvedValueOnce(response({ source: 'local', total: 1, items: [{ id: 7, title: 'Biểu ghi có chi tiết', url: 'https://example.edu/7' }] })).mockResolvedValueOnce(response({ id: 7, title: 'Biểu ghi có chi tiết', author: 'Nguyễn Văn An', description: 'Mô tả đã đối chiếu từ nguồn.', checked_at: '2026-10-28', url: 'https://example.edu/7', related: [{ id: 8, title: 'Tài liệu liên quan thật', author: 'Nguyễn Văn An', url: 'https://example.edu/8' }] }))
  render(<Catalog />)
  fireEvent.change(screen.getByLabelText('Từ khóa tìm kiếm'), { target: { value: 'chi tiết' } })
  fireEvent.click(screen.getByRole('button', { name: 'Tra cứu', exact: true }))
  fireEvent.click(await screen.findByRole('button', { name: 'Xem chi tiết' }))
  expect(await screen.findByText('Mô tả đã đối chiếu từ nguồn.')).toBeTruthy()
  expect(screen.getByRole('heading', { name: 'Gợi ý theo tác giả' })).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Tài liệu liên quan thật' }).href).toBe('https://example.edu/8')
  expect(fetch.mock.calls[1][0]).toBe('/api/catalog/7')
})

it('keeps focus in the dialog when a related book replaces its body', async () => {
  let replyToRelated
  fetch.mockResolvedValueOnce(response({ source: 'local', total: 1, items: [{ id: 7, title: 'Biểu ghi ban đầu' }] }))
    .mockResolvedValueOnce(response({ id: 7, title: 'Biểu ghi ban đầu', related: [{ id: 8, title: 'Biểu ghi liên quan', url: 'https://example.edu/8' }] }))
    .mockImplementationOnce(() => new Promise(resolve => { replyToRelated = resolve }))
  render(<Catalog />)
  fireEvent.change(screen.getByLabelText('Từ khóa tìm kiếm'), { target: { value: 'biểu ghi' } })
  fireEvent.click(screen.getByRole('button', { name: 'Tra cứu', exact: true }))
  const launcher = await screen.findByRole('button', { name: 'Xem chi tiết' })
  launcher.focus()
  fireEvent.click(launcher)
  const dialog = screen.getByRole('dialog', { name: 'Chi tiết tài liệu' })
  const related = await within(dialog).findByRole('button', { name: 'Xem chi tiết' })
  const close = within(dialog).getByRole('button', { name: 'Đóng hộp thoại' })
  related.focus()
  fireEvent.click(related)
  expect(document.activeElement).toBe(close)
  expect(within(dialog).queryByRole('heading', { name: 'Biểu ghi ban đầu' })).toBeNull()
  replyToRelated(response({ id: 8, title: 'Biểu ghi thứ hai' }))
  await within(dialog).findByRole('heading', { name: 'Biểu ghi thứ hai' })
  expect(document.activeElement).toBe(close)
  fireEvent(dialog, new Event('cancel', { cancelable: true }))
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(document.activeElement).toBe(launcher)
})

it('rejects imports larger than the 200-record backend limit', async () => {
  const mutate = vi.fn()
  render(<BookAdmin rows={{ items: [], total: 0, page: 1, page_size: 20 }} onMutate={mutate} />)
  fireEvent.click(screen.getByRole('button', { name: 'Nhập JSON' }))
  fireEvent.change(screen.getByLabelText('Dữ liệu JSON'), { target: { value: JSON.stringify(Array.from({ length: 201 }, () => ({ title: 'record' }))) } })
  fireEvent.click(screen.getByRole('button', { name: 'Nhập danh mục' }))
  expect(await screen.findByRole('alert')).toBeTruthy()
  expect(mutate).not.toHaveBeenCalled()
})
