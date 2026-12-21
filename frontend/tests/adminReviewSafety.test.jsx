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
