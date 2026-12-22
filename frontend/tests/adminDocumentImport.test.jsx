// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import Admin from '../src/components/Admin.jsx'
import BookAdmin from '../src/components/BookAdmin.jsx'
import RenewalAdmin from '../src/components/RenewalAdmin.jsx'

const jsonResponse = (value, ok = true) => ({
  ok,
  status: ok ? 200 : 422,
  headers: { get: () => '' },
  json: async () => value,
})

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
  vi.stubGlobal('fetch', vi.fn())
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('Admin Multi-File Document Import & Usability Enhancements', () => {
  it('uploads multiple files (DOCX + XLSX) in Knowledge ImportModal, inline-fixes an invalid item, and commits batch', async () => {
    const parsePayload = {
      target: 'knowledge',
      files: [
        { filename: 'noi-quy.docx', format: 'docx', extracted: 1, warnings: [] },
        { filename: 'faq.xlsx', format: 'xlsx', extracted: 1, warnings: [] },
      ],
      warnings: [],
      truncated: false,
      summary: { total: 2, valid: 1, invalid: 1, duplicates: 0 },
      items: [
        {
          index: 1,
          source_file: 'noi-quy.docx',
          origin: 'Mục 1',
          valid: true,
          errors: [],
          duplicate: false,
          data: {
            title: 'Quy định phòng đọc',
            question: 'Nội quy phòng đọc như thế nào?',
            aliases: [],
            keywords: [],
            answer: 'Giữ trật tự và mang thẻ sinh viên.',
            category: 'policy',
            source_url: 'https://lic.ut.edu.vn/noi-quy/',
            source_title: 'Nội quy LIC',
            checked_at: '2026-12-12',
            status: 'reviewed_public',
            published: false,
            valid_from: null,
            valid_until: null,
            verified_by: null,
          },
        },
        {
          index: 2,
          source_file: 'faq.xlsx',
          origin: 'Sheet1 · dòng 2',
          valid: false,
          errors: ['source_url: Nguồn phải là URL HTTPS'],
          duplicate: false,
          data: {
            title: 'Đăng ký wifi',
            question: 'Kết nối wifi thư viện thế nào?',
            aliases: [],
            keywords: [],
            answer: 'Đăng nhập bằng mã sinh viên.',
            category: 'resources',
            source_url: '',
            source_title: 'Hướng dẫn LIC',
            checked_at: '2026-12-12',
            status: 'needs_confirmation',
            published: false,
            valid_from: null,
            valid_until: null,
            verified_by: null,
          },
        },
      ],
    }

    fetch.mockImplementation(async (url, options) => {
      if (url === '/api/admin/knowledge' && (!options?.method || options.method === 'GET')) {
        return jsonResponse([])
      }
      if (url === '/api/admin/knowledge/import/parse' && options?.method === 'POST') {
        const name = options.body.get('files').name
        return jsonResponse({ ...parsePayload, files: parsePayload.files.filter(f => f.filename === name),
          items: parsePayload.items.filter(item => item.source_file === name) })
      }
      if (url === '/api/admin/knowledge/import' && options?.method === 'POST') {
        return jsonResponse({ imported: 2, skipped: 0, ids: [101, 102] })
      }
      return jsonResponse([])
    })

    render(<Admin user={{ id: 1, role: 'admin' }} />)
    await screen.findByText('Không có mục phù hợp')

    fireEvent.click(screen.getByRole('button', { name: 'Nhập từ tệp' }))
    const dialog = screen.getByRole('dialog', { name: /Nhập tri thức từ tệp/ })
    const fileInput = within(dialog).getByLabelText('Chọn tệp tài liệu tải lên')
    const f1 = new File(['docx'], 'noi-quy.docx', { type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' })
    const f2 = new File(['xlsx'], 'faq.xlsx', { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' })
    fireEvent.change(fileInput, { target: { files: [f1, f2] } })

    expect(within(dialog).getByText('noi-quy.docx')).toBeTruthy()
    expect(within(dialog).getByText('faq.xlsx')).toBeTruthy()

    fireEvent.click(within(dialog).getByRole('button', { name: 'Phân tích & Xem trước' }))

    // First invalid item auto-expands so admin can fix missing HTTPS URL directly
    expect(await within(dialog).findByText('Cần sửa (1)')).toBeTruthy()
    const parseCall = fetch.mock.calls.find(([url]) => url === '/api/admin/knowledge/import/parse')
    expect(fetch.mock.calls.filter(([url]) => url === '/api/admin/knowledge/import/parse')).toHaveLength(2)
    expect(parseCall[1].body).toBeInstanceOf(FormData)
    expect(parseCall[1].headers['Content-Type']).toBeUndefined()

    const urlField = within(dialog).getByLabelText('URL nguồn (HTTPS)')
    fireEvent.change(urlField, { target: { value: 'https://lic.ut.edu.vn/wifi/' } })

    expect(await within(dialog).findByText('Hợp lệ (2)')).toBeTruthy()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Xác nhận nhập (2 mục)' }))

    await waitFor(() => {
      const commitCall = fetch.mock.calls.find(([url, opts]) => url === '/api/admin/knowledge/import' && opts?.method === 'POST')
      expect(commitCall).toBeTruthy()
      const body = JSON.parse(commitCall[1].body)
      expect(body.items).toHaveLength(2)
      expect(body.items[1].source_url).toBe('https://lic.ut.edu.vn/wifi/')
    })
  })

  it('supports bulk selection and quick publish in Knowledge and Books', async () => {
    const knowledgeRows = [
      { id: 10, title: 'Mục 1', question: 'Hỏi 1?', answer: 'Đáp 1', category: 'opac', status: 'reviewed_public', published: false, source_url: 'https://lic.ut.edu.vn/1', source_title: 'LIC', checked_at: '2026-12-12', aliases: [], keywords: [] },
      { id: 11, title: 'Mục 2', question: 'Hỏi 2?', answer: 'Đáp 2', category: 'support', status: 'reviewed_public', published: false, source_url: 'https://lic.ut.edu.vn/2', source_title: 'LIC', checked_at: '2026-12-12', aliases: [], keywords: [] },
    ]
    fetch.mockImplementation(async (url, options) => {
      if (url === '/api/admin/knowledge') return jsonResponse(knowledgeRows)
      if (url === '/api/admin/knowledge/bulk' && options?.method === 'POST') return jsonResponse({ ok: true, affected: 2 })
      return jsonResponse([])
    })

    render(<Admin user={{ id: 1, role: 'admin' }} />)
    expect(await screen.findByText('Mục 1')).toBeTruthy()

    // Staff read the Vietnamese name, the stored code stays the filter value
    expect(screen.getAllByText('Tra cứu OPAC').length).toBe(2)
    expect(screen.queryByText('opac')).toBeNull()

    // Filter by category
    fireEvent.change(screen.getByLabelText('Lọc danh mục tri thức'), { target: { value: 'opac' } })
    expect(screen.queryByText('Mục 2')).toBeNull()
    fireEvent.change(screen.getByLabelText('Lọc danh mục tri thức'), { target: { value: 'all' } })
    expect(screen.getByText('Mục 2')).toBeTruthy()

    // Enable bulk mode -> select all -> publish
    fireEvent.click(screen.getByRole('button', { name: 'Chọn nhiều' }))
    fireEvent.click(screen.getByRole('checkbox', { name: /Chọn tất cả/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Xuất bản (2)' }))

    await waitFor(() => {
      const bulkCall = fetch.mock.calls.find(([url]) => url === '/api/admin/knowledge/bulk')
      expect(bulkCall).toBeTruthy()
      expect(JSON.parse(bulkCall[1].body)).toEqual({ ids: [10, 11], action: 'publish' })
    })
  })

  it('supports editing schedules and bulk Mon-Fri schedule creation', async () => {
    const existingSchedule = {
      id: 5,
      branch: '1',
      weekday: 0,
      opens: '07:30',
      closes: '17:00',
      valid_from: '2026-12-01',
      valid_until: '2026-12-31',
      note: 'Lịch chuẩn',
      verified_by: 'LIC',
      source_url: 'https://lic.ut.edu.vn/lich/',
      source_title: 'Lịch LIC',
      checked_at: '2026-12-01',
      closed: 0,
    }
    fetch.mockImplementation(async (url, options) => {
      if (url === '/api/admin/schedules' && (!options?.method || options.method === 'GET')) return jsonResponse([existingSchedule])
      if (url === '/api/admin/schedules/5' && options?.method === 'PUT') return jsonResponse({ ...existingSchedule, closes: '19:00' })
      if (url === '/api/admin/schedules/bulk' && options?.method === 'POST') return jsonResponse({ created: 5, items: [] })
      return jsonResponse([])
    })

    render(<Admin user={{ id: 1, role: 'admin' }} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Lịch phục vụ' }))
    expect(await screen.findByText('Cơ sở 1 · Thứ Hai')).toBeTruthy()

    // Edit existing schedule
    fireEvent.click(screen.getByRole('button', { name: 'Sửa lịch Cơ sở 1 Thứ Hai' }))
    const editDialog = screen.getByRole('dialog', { name: 'Sửa lịch phục vụ' })
    fireEvent.change(within(editDialog).getByLabelText('Giờ đóng cửa'), { target: { value: '19:00' } })
    fireEvent.click(within(editDialog).getByRole('button', { name: 'Cập nhật lịch' }))

    await waitFor(() => {
      const putCall = fetch.mock.calls.find(([url, opts]) => url === '/api/admin/schedules/5' && opts?.method === 'PUT')
      expect(putCall).toBeTruthy()
      expect(JSON.parse(putCall[1].body).closes).toBe('19:00')
    })

    // Bulk Mon-Fri schedule creation
    fireEvent.click(screen.getByRole('button', { name: 'Thứ 2 – Thứ 6' }))
    for (const [label, value] of [
      ['Giờ mở cửa', '07:30'],
      ['Giờ đóng cửa', '17:00'],
      ['Hiệu lực từ', '2026-12-01'],
      ['Hiệu lực đến', '2026-12-31'],
      ['Người / đơn vị xác minh', 'LIC UTH'],
      ['Ghi chú', 'Lịch học kỳ'],
      ['URL nguồn xác minh', 'https://lic.ut.edu.vn/lich/'],
    ]) {
      fireEvent.change(screen.getByLabelText(label, { exact: true }), { target: { value } })
    }
    fireEvent.click(screen.getByRole('button', { name: 'Lưu lịch phục vụ' }))
    await waitFor(() => {
      const bulkCall = fetch.mock.calls.find(([url]) => url === '/api/admin/schedules/bulk')
      expect(bulkCall).toBeTruthy()
      expect(JSON.parse(bulkCall[1].body).weekdays).toEqual([0, 1, 2, 3, 4])
    })
  })

  it('allows BookAdmin stock editing on print books and RenewalAdmin status filtering', async () => {
    fetch.mockResolvedValue(jsonResponse({ ok: true }))
    const mutate = vi.fn().mockResolvedValue({ ok: true })
    render(
      <BookAdmin
        rows={{
          items: [
            { id: 42, title: 'Sách giấy Python', author: 'A', kind: 'books', published: true, source_url: 'https://opac.ut.edu.vn/42', checked_at: '2026-12-01', stock_total_copies: 5 },
          ],
          total: 1,
          page: 1,
          page_size: 20,
        }}
        onMutate={mutate}
      />,
    )
    expect(screen.getByText('Kho: 5 bản')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Tồn kho' }))
    const stockModal = screen.getByRole('dialog', { name: 'Cập nhật số bản tài liệu giấy' })
    fireEvent.change(within(stockModal).getByLabelText('Tổng số bản giấy trong kho'), { target: { value: '8' } })
    fireEvent.click(within(stockModal).getByRole('button', { name: 'Lưu số bản' }))
    await waitFor(() => {
      expect(fetch).toHaveBeenCalledWith('/api/admin/circulation/books/42/stock', expect.objectContaining({ method: 'PUT' }))
    })

    cleanup()
    render(
      <RenewalAdmin
        rows={[
          { idempotency_key: 'req-1', user_id: 2, loan_id: 'L1', state: 'pending', result: null },
          { idempotency_key: 'req-2', user_id: 3, loan_id: 'L2', state: 'succeeded', result: { due_date: '2026-12-30' } },
        ]}
        onMutate={vi.fn()}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Chờ đối soát (1)' }))
    expect(screen.getByText('req-1')).toBeTruthy()
    expect(screen.queryByText('req-2')).toBeNull()
  })
})

describe('Quy trình biên tập', () => {
  const draft = { id: 42, title: 'Nội quy mới', question: 'Mượn sách thế nào?', answer: 'Dùng thẻ sinh viên.',
    category: 'general', checked_at: '2026-12-01', source_url: 'https://lic.ut.edu.vn/', published: false }

  it('lets a librarian submit a draft without direct publishing', async () => {
    fetch.mockImplementation(async url => jsonResponse(url === '/api/admin/knowledge' ? [draft] : { ok: true }))
    render(<Admin user={{ id: 8, role: 'librarian' }} />)
    fireEvent.click(await screen.findByText('Gửi duyệt'))
    expect(screen.queryByText('Xuất bản')).toBeNull()
    fireEvent.click(screen.getByText('Xác nhận gửi duyệt'))
    await screen.findByText('Đã gửi duyệt.')
    expect(fetch.mock.calls.some(([url, init]) => url.endsWith('/42/review') && JSON.parse(init.body).action === 'submit')).toBe(true)
  })

  it('requires a reason to return a pending draft and locks direct edits', async () => {
    fetch.mockImplementation(async url => jsonResponse(url === '/api/admin/knowledge'
      ? [{ ...draft, review_state: 'pending', submitter: 8 }] : { ok: true }))
    render(<Admin user={{ id: 1, role: 'admin' }} />)
    fireEvent.click(await screen.findByText('Kiểm duyệt'))
    expect(screen.queryByLabelText('Sửa Nội quy mới')).toBeNull()
    expect(screen.getByText('Trả lại để sửa').disabled).toBe(true)
    fireEvent.change(screen.getByLabelText('Lý do trả lại'), { target: { value: 'Cần bổ sung nguồn' } })
    fireEvent.click(screen.getByText('Trả lại để sửa'))
    await screen.findByText('Đã trả lại bản nháp.')
    const call = fetch.mock.calls.find(([url]) => url.endsWith('/42/review'))
    expect(JSON.parse(call[1].body)).toEqual({ action: 'return', note: 'Cần bổ sung nguồn' })
  })

  it('confirms undo and restores a historical draft only after explicit selection', async () => {
    fetch.mockImplementation(async url => {
      if (url === '/api/admin/knowledge') return jsonResponse([draft])
      if (url.includes('/imports?')) return jsonResponse([{ id: 12, actor: 'An', target: 'knowledge', count: 2 }])
      if (url.includes('/versions?')) return jsonResponse([{ id: 14, snapshot: draft }])
      return jsonResponse({ ok: true })
    })
    render(<Admin user={{ id: 1, role: 'admin' }} />)
    fireEvent.click(await screen.findByText('Lịch sử nhập liệu'))
    fireEvent.click(await screen.findByText('Hoàn tác lô'))
    expect(fetch.mock.calls.some(([url]) => url.endsWith('/undo'))).toBe(false)
    fireEvent.click(screen.getByText('Xác nhận'))
    await screen.findByText('Đã hoàn tác lô nhập.')
    fireEvent.click(await screen.findByText('Phiên bản'))
    fireEvent.click(await screen.findByText('Khôi phục bản nháp'))
    fireEvent.click(screen.getByText('Xác nhận'))
    await screen.findByText('Đã khôi phục bản nháp.')
    expect(fetch.mock.calls.some(([url]) => url.endsWith('/42/versions/14/restore'))).toBe(true)
  })
})

it('keeps unsaved edits when a concurrent change is returned', async () => {
  const row = { id: 52, title: 'Mượn sách', question: 'Làm thế nào?', answer: 'Bản cũ',
    category: 'general', status: 'reviewed_public', source_title: 'LIC', checked_at: '2026-12-01',
    source_url: 'https://lic.ut.edu.vn/', revision: 'v1', published: false }
  let stale = false
  fetch.mockImplementation(async (url, init) => {
    if (init.method === 'PUT') {
      stale = true
      return { ...jsonResponse({ detail: 'Đã thay đổi ở nơi khác.' }, false), status: 409 }
    }
    return jsonResponse([stale ? { ...row, answer: 'Nội dung mới từ đồng nghiệp', revision: 'v2' } : row])
  })
  render(<Admin user={{ id: 2, role: 'librarian' }} />)
  fireEvent.click(await screen.findByLabelText('Sửa Mượn sách'))
  const answer = screen.getByLabelText('Nội dung trả lời')
  fireEvent.change(answer, { target: { value: 'Nội dung tôi vừa viết' } })
  fireEvent.submit(answer.closest('form'))
  await screen.findByText(/Bản hiện có trong kho/)
  expect(answer.value).toBe('Nội dung tôi vừa viết')
  expect(screen.getByText('Lưu mục tri thức').disabled).toBe(true)
  expect(JSON.parse(fetch.mock.calls.find(([, init]) => init.method === 'PUT')[1].body).revision).toBe('v1')
})

it('warns about conflicting answers across files despite case and spacing', async () => {
  fetch.mockImplementation(async (url, opts) => {
    if (url !== '/api/admin/knowledge/import/parse') return jsonResponse([])
    const name = opts.body.get('files').name
    const question = name === 'one.csv' ? 'Tìm ở đâu?' : 'TÌM  ở đâu?'
    return jsonResponse({ target: 'knowledge', files: [], items: [{
      source_file: name, origin: '1', valid: true, errors: [], duplicate: false,
      data: { title: 'Tìm', question, answer: name, source_url: 'https://example.org/faq',
        aliases: [], keywords: [], category: 'opac', checked_at: '2026-12-12', status: 'reviewed_public' },
    }] })
  })
  render(<Admin user={{ id: 1, role: 'admin' }} />)
  await screen.findByText('Không có mục phù hợp')
  fireEvent.click(screen.getByRole('button', { name: 'Nhập từ tệp' }))
  fireEvent.change(screen.getByLabelText('Chọn tệp tài liệu tải lên'), {
    target: { files: ['one.csv', 'two.csv'].map(name => new File(['data'], name, { type: 'text/csv' })) },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Phân tích & Xem trước' }))
  expect(await screen.findByText(/Khác câu trả lời ở dòng 1/)).toBeTruthy()
})
