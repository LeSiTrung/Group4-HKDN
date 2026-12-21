// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import ImportModal from '../src/components/ImportModal.jsx'
import AuditAdmin from '../src/components/AuditAdmin.jsx'
import SyncAdmin from '../src/components/SyncAdmin.jsx'

const respond = data => ({ ok: true, status: 200, headers: { get: () => '' }, json: async () => data })

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
  vi.stubGlobal('fetch', vi.fn())
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('keeps a queued import unless deletion is explicitly confirmed', async () => {
  fetch.mockImplementation(async url => respond(url.includes('import-jobs?')
    ? [{ id: 'batch-1', state: 'queued', completed: 0, files: ['test.csv'] }] : []))
  render(<ImportModal onClose={() => {}} />)
  fireEvent.click(await screen.findByText('Hủy tác vụ'))
  fireEvent.click(screen.getByText('Giữ lại'))
  const deletions = () => fetch.mock.calls.filter(([, init]) => init.method === 'DELETE')
  expect(deletions()).toHaveLength(0)
  fireEvent.click(screen.getByText('Hủy tác vụ'))
  fireEvent.click(screen.getByText('Xác nhận xóa tác vụ'))
  expect(deletions()).toHaveLength(1)
  expect(deletions()[0][0]).toBe('/api/admin/import-jobs/batch-1')
})

it('paginates a large batch, preserves cross-page selections and confirms overwrite before saving', async () => {
  const items = Array.from({ length: 200 }, (_, i) => ({
    valid: true, duplicate: i === 199, revision: 'v1', errors: [], source_file: 'books.csv',
    data: { title: 'Sách ' + (i + 1), source_url: 'https://example.org/' + i, kind: 'books', published: false },
  }))
  fetch.mockImplementation(async url => respond(url.endsWith('/parse') ? { items } : []))
  const mutate = vi.fn()
  render(<ImportModal target="books" onMutate={mutate} onClose={() => {}} />)
  const input = screen.getByLabelText('Chọn tệp tài liệu tải lên')
  fireEvent.change(input, { target: { files: [new File([], 'empty.csv'), new File(['x'], 'data.exe')] } })
  expect(screen.getByText(/empty.csv.*data.exe/)).toBeTruthy()
  fireEvent.change(input, { target: { files: [new File(['x'], 'books.csv')] } })
  fireEvent.click(screen.getByText('Phân tích & Xem trước'))
  await screen.findByText('Trang 1 / 10')
  expect(screen.getAllByRole('article')).toHaveLength(20)
  fireEvent.click(screen.getByText('Sách 1'))
  fireEvent.click(screen.getByText('Trang sau'))
  expect(screen.getByText('Sách 21')).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Tìm trong bản xem trước'), { target: { value: 'Sách 200' } })
  expect(screen.getAllByRole('article')).toHaveLength(1)
  fireEvent.change(screen.getByLabelText('Xử lý biểu ghi trùng URL nguồn'), { target: { value: 'update' } })
  fireEvent.click(screen.getByText('Sách 200'))
  const save = screen.getByText('Xác nhận nhập (199 mục)').closest('button')
  expect(save.disabled).toBe(true)
  fireEvent.click(screen.getByLabelText(/đồng ý cập nhật đè 1/))
  fireEvent.click(save)
  expect(mutate.mock.calls[0][1].body.items.map(row => row.title)).toEqual(items.slice(1).map(item => item.data.title))
})

it('requires current sync previews and invalidates withdrawal consent when the source changes', async () => {
  fetch.mockImplementation(async url => respond(url.includes('dspace')
    ? { applied: false, collection_complete: true, summary: { withdrawn: 1 } }
    : { applied: false, pack: 'opac', new_count: 3 }))
  const source = { exists: true, manifest: { complete: true }, records_count: 10 }
  const opac = { packs: [{ name: 'opac', sha256_prefix: 'aaa' }] }
  const view = render(<SyncAdmin rows={{ dspace: source, opac }} />)
  const apply = screen.getByText('Áp dụng đối soát vào CSDL').closest('button')
  const save = screen.getByText('Nhập bản ghi mới vào CSDL').closest('button')
  expect(apply.disabled && save.disabled).toBe(true)
  fireEvent.click(screen.getByText('Kiểm tra đối soát (Dry-run)'))
  const box = await screen.findByLabelText(/Xác nhận thu hồi 1/)
  expect(apply.disabled).toBe(true)
  fireEvent.click(box)
  expect(apply.disabled).toBe(false)
  fireEvent.click(screen.getByText('Kiểm tra gói (Dry-run)'))
  await screen.findByText(/Kiểm tra thử gói opac/)
  expect(save.disabled).toBe(false)
  view.rerender(<SyncAdmin rows={{ dspace: { ...source, records_count: 12 }, opac: { packs: [{ name: 'opac', sha256_prefix: 'bbb' }] } }} />)
  expect(apply.disabled && save.disabled).toBe(true)
  expect(screen.queryByLabelText(/Xác nhận thu hồi/)).toBeNull()
})

it('prevents exporting a stale audit query and applies the typed search with the chosen category', () => {
  const onQuery = vi.fn()
  render(<AuditAdmin rows={{ total: 1 }} query={{ page: 2, category: 'all' }} onQuery={onQuery} />)
  fireEvent.change(screen.getByLabelText('Tìm trong nhật ký kiểm duyệt'), { target: { value: '  abc ' } })
  expect(screen.getByText('Xuất nhật ký (CSV)').closest('button').disabled).toBe(true)
  fireEvent.change(screen.getByLabelText('Lọc phân hệ nhật ký'), { target: { value: 'user' } })
  expect(onQuery).toHaveBeenCalledWith({ q: 'abc', category: 'user', page: 1 })
})

it('keeps a corrected book in view and blocks stale saves until columns are applied', async () => {
  const data = { title: 'Sách thử', kind: 'books', source_url: 'https://example.org/1', year: '202O', checked_at: '2024-02-31' }
  const files = [{ filename: 'data.csv', format: 'csv', extracted: 1, layouts: [{
    sheet: 'CSV', row: 1, columns: [{ name: 'Người viết', key: 'nguoi viet', position: 'B', editable: true }],
  }] }]
  const parse = vi.fn(body => {
    const remapped = body.get('column_map') === 'Người viết=author'
    return respond({ files, items: [{
      index: 1, source_file: 'data.csv', valid: remapped, duplicate: false, errors: remapped ? [] : ['Sai năm và ngày'],
      data: remapped ? { ...data, author: 'Trần Minh', year: '2024', checked_at: '2024-02-29' } : data,
    }] })
  })
  fetch.mockImplementation(async (url, init) => url.endsWith('/parse') ? parse(init.body) : respond([]))
  render(<ImportModal target="books" onMutate={vi.fn()} onClose={() => {}} />)
  fireEvent.change(screen.getByLabelText('Chọn tệp tài liệu tải lên'), {target: {files: [new File(['x'], 'data.csv')]}})
  fireEvent.click(screen.getByText('Phân tích & Xem trước'))
  fireEvent.click(await screen.findByText('Đến dòng lỗi đầu tiên'))
  fireEvent.change(screen.getByLabelText('Năm xuất bản'), {target: {value: '2024'}})
  expect(screen.getByText('Xác nhận nhập (0 mục)').closest('button').disabled).toBe(true)
  fireEvent.change(screen.getByLabelText('Ngày đối chiếu'), {target: {value: '2024-02-29'}})
  expect(screen.getByLabelText('Năm xuất bản').value).toBe('2024')
  const save = screen.getByText('Xác nhận nhập (1 mục)').closest('button')
  expect(save.disabled).toBe(false)
  fireEvent.change(screen.getByLabelText(/Người viết/), {target: {value: 'author'}})
  expect(save.disabled).toBe(true)
  const apply = screen.getByText('Áp dụng và phân tích lại')
  expect(apply.disabled).toBe(true)
  fireEvent.click(screen.getByLabelText(/Phân tích lại sẽ thay thế/))
  fireEvent.click(apply)
  await screen.findByText(/Trần Minh/)
  expect(parse).toHaveBeenCalledTimes(2)
  expect(save.disabled).toBe(false)
})

it('shows sample data, live duplicate-field warnings, and supports knowledge column remapping', async () => {
  const files = [{
    filename: 'faq.csv', format: 'csv', extracted: 0, layouts: [{
      sheet: 'CSV', row: 1, columns: [
        { name: 'Hỏi đáp', key: 'hoi dap', position: 'A', field: null, editable: true, sample: 'Thư viện mở cửa mấy giờ?' },
        { name: 'Giải đáp', key: 'giai dap', position: 'B', field: 'answer', editable: true, sample: 'Từ 7h30 đến 18h30.' },
      ],
    }],
  }]
  const parse = vi.fn(body => {
    const remapped = body.get('column_map') === 'Hỏi đáp=question'
    return respond({
      files,
      items: remapped ? [{
        index: 1, source_file: 'faq.csv', origin: 'CSV · dòng 2', valid: true, duplicate: false, errors: [],
        data: {
          title: 'Giờ mở cửa', question: 'Thư viện mở cửa mấy giờ?', answer: 'Từ 7h30 đến 18h30.',
          category: 'hours', source_title: 'faq', source_url: 'https://lic.ut.edu.vn/hours',
          checked_at: '2026-12-01', status: 'reviewed_public', published: false,
        },
      }] : [],
    })
  })
  fetch.mockImplementation(async (url, init) => url.endsWith('/parse') ? parse(init.body) : respond([]))
  render(<ImportModal target="knowledge" onMutate={vi.fn()} onClose={() => {}} />)
  fireEvent.change(screen.getByLabelText('Chọn tệp tài liệu tải lên'), { target: { files: [new File(['x'], 'faq.csv')] } })
  fireEvent.click(screen.getByText('Phân tích & Xem trước'))
  expect(await screen.findByText('VD: Thư viện mở cửa mấy giờ?')).toBeTruthy()
  expect(screen.getByText(/Cần ghép cột bắt buộc: Câu hỏi/)).toBeTruthy()
  fireEvent.change(screen.getByLabelText(/Hỏi đáp/), { target: { value: 'answer' } })
  expect(screen.getAllByText(/Trùng trường “Nội dung trả lời”/)).toHaveLength(2)
  fireEvent.change(screen.getByLabelText(/Hỏi đáp/), { target: { value: 'question' } })
  fireEvent.click(screen.getByText('Áp dụng và phân tích lại'))
  await screen.findByText('Xác nhận nhập (1 mục)')
  expect(parse).toHaveBeenCalledTimes(2)
})

it('clears stale in-batch duplicate URL error when fixing the first row and excludes non-DB duplicates from overwrite count', async () => {
  const dupUrl = 'https://example.org/same'
  fetch.mockImplementation(async url => respond(url.endsWith('/parse') ? {
    files: [{ filename: 'books.csv', format: 'csv', extracted: 2 }],
    items: [
      {
        index: 1, source_file: 'books.csv', origin: 'CSV · dòng 2', valid: true, duplicate: false, errors: [],
        data: { title: 'Sách 1', kind: 'books', source_url: dupUrl, checked_at: '2026-12-01', published: false },
      },
      {
        index: 2, source_file: 'books.csv', origin: 'CSV · dòng 3', valid: false, duplicate: false,
        errors: ['source_url: URL biểu ghi bị trùng lặp trong cùng lô nhập.'],
        data: { title: 'Sách 2', kind: 'books', source_url: dupUrl, checked_at: '2026-12-01', published: false },
      },
    ],
  } : []))
  render(<ImportModal target="books" onMutate={vi.fn()} onClose={() => {}} />)
  fireEvent.change(screen.getByLabelText('Chọn tệp tài liệu tải lên'), { target: { files: [new File(['x'], 'books.csv')] } })
  fireEvent.click(screen.getByText('Phân tích & Xem trước'))
  await screen.findByText('Xác nhận nhập (1 mục)')
  // Edit Row #1's URL so Row #2 is no longer duplicated in batch.
  const editButtons = screen.getAllByRole('button', { name: 'Chỉnh sửa' })
  fireEvent.click(editButtons[0])
  fireEvent.change(screen.getByLabelText('URL nguồn (HTTPS)'), { target: { value: 'https://example.org/first-unique' } })
  await screen.findByText('Xác nhận nhập (2 mục)')
  // Switching duplicate mode to update should NOT require overwrite confirmation for brand-new books.
  fireEvent.change(screen.getByLabelText('Xử lý biểu ghi trùng URL nguồn'), { target: { value: 'update' } })
  expect(screen.queryByLabelText(/đồng ý cập nhật đè/)).toBeNull()
  expect(screen.getByText('Xác nhận nhập (2 mục)').closest('button').disabled).toBe(false)
})
