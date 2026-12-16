// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import Loans from '../src/components/Loans.jsx'
import App from '../src/App.jsx'
import Admin from '../src/components/Admin.jsx'
import AdminOverview from '../src/components/AdminOverview.jsx'
import ImportModal from '../src/components/ImportModal.jsx'
import SyncAdmin from '../src/components/SyncAdmin.jsx'

const jsonResponse = (value, ok = true, status = ok ? 200 : 400) => ({
  ok,
  status,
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
  window.location.hash = ''
})

describe('PDF OCR Import UI, OPAC/DSpace SyncAdmin & Librarian Expiring Banner', () => {
  it('displays server OCR readiness, sends enable_ocr, and renders OCR page badges in ImportModal', async () => {
    let capturedFormData = null
    fetch.mockImplementation(async (url, init = {}) => {
      if (url === '/api/admin/ocr/status') {
        return jsonResponse({
          configured: true,
          engine: 'tesseract',
          active_lang: 'vie+eng',
          vietnamese_ready: true,
          renderer: 'pypdfium2',
          max_pages: 20,
          detail: 'Tesseract sẵn sàng (vie+eng)',
        })
      }
      if (url === '/api/admin/knowledge/import/parse') {
        capturedFormData = init.body
        return jsonResponse({
          target: 'knowledge',
          total: 1,
          valid: 1,
          invalid: 0,
          duplicates: 0,
          warnings: [],
          files: [{ filename: 'scan-quy-dinh.pdf', format: 'pdf', extracted: 1, ocr_pages: 2, ocr_engine: 'tesseract', needs_ocr_pages: 1 }],
          items: [{
            index: 1,
            source_file: 'scan-quy-dinh.pdf',
            origin: 'Trang 1 (OCR)',
            valid: true,
            errors: [],
            duplicate: false,
            data: {
              title: 'Quy định scan OCR',
              question: 'Quy định mượn sách phòng đọc?',
              answer: 'Sinh viên được mượn tối đa 5 cuốn.',
              category: 'policy',
              source_url: 'https://lic.ut.edu.vn/noi-quy/',
              source_title: 'Nội quy thư viện',
              checked_at: '2026-12-13',
              status: 'reviewed_public',
              published: false,
            },
          }],
        })
      }
      return jsonResponse({})
    })

    render(
      <ImportModal
        target="knowledge"
        onMutate={vi.fn().mockResolvedValue({ ok: true })}
        onClose={vi.fn()}
      />,
    )

    expect(await screen.findByText('Tesseract (vie+eng)')).toBeTruthy()
    const ocrCheckbox = screen.getByLabelText(/Tự động chạy OCR cho trang PDF ảnh quét/i)
    expect(ocrCheckbox.checked).toBe(true)

    const fileInput = document.querySelector('input[type="file"]')
    const pdfFile = new File([new Uint8Array([37, 80, 68, 70])], 'scan-quy-dinh.pdf', { type: 'application/pdf' })
    fireEvent.change(fileInput, { target: { files: [pdfFile] } })
    fireEvent.change(screen.getByPlaceholderText('https://lic.ut.edu.vn/…'), { target: { value: 'https://lic.ut.edu.vn/noi-quy/' } })
    fireEvent.click(screen.getByRole('button', { name: /Phân tích & Xem trước/i }))

    expect(await screen.findByText('OCR: 2 trang')).toBeTruthy()
    expect(screen.getByText('Cần OCR: 1 trang')).toBeTruthy()
    expect(screen.getByText(/Trang 1 \(OCR\)/)).toBeTruthy()
    expect(capturedFormData instanceof FormData).toBe(true)
    expect(capturedFormData.get('enable_ocr')).toBe('true')
    const revoke = vi.fn()
    const OriginalUrl = URL
    vi.stubGlobal('URL', class extends OriginalUrl {
      static createObjectURL() { return 'blob:test' }
      static revokeObjectURL(value) { revoke(value) }
    })
    fireEvent.click(screen.getByText('Chỉnh sửa'))
    expect((await screen.findByTitle('Đối chiếu PDF gốc')).getAttribute('src')).toBe('blob:test#page=1')
    fireEvent.click(screen.getByText('Thu gọn'))
    expect(revoke).toHaveBeenCalledWith('blob:test')
  })

  it('shows OCR health tile and quick-jump to OPAC/DSpace sync in AdminOverview', () => {
    const onNavigate = vi.fn()
    render(
      <AdminOverview
        rows={{
          knowledge: 12,
          drafts: 1,
          books: 50,
          ocr: {
            configured: true,
            engine: 'tesseract',
            active_lang: 'vie+eng',
            vietnamese_ready: true,
            detail: 'Tesseract sẵn sàng (vie+eng)',
          },
          overview: {
            catalog: { total: 50, published: 48, marc_enriched: 20 },
            knowledge: { total: 12, verified: 10, reviewed_public: 1, needs_confirmation: 1 },
            operations: { jobs_total: 2, schedules_count: 5, renewals_pending: 0 },
            chatbot: { weekly_quality: { current: { rate: 80, resolved: 8, total: 10 },
              previous: { rate: null, resolved: 0, total: 0 } }, assistant_messages: 10, messages_24h: 2, messages_7d: 10, open_gaps: 0 },
          },
        }}
        onNavigateTab={onNavigate}
        onReindex={vi.fn()}
      />,
    )

    expect(screen.getByText(/8\/10 lượt/)).toBeTruthy()
    expect(screen.getByText(/7 ngày trước đó · Chưa có dữ liệu/)).toBeTruthy()
    expect(screen.getByText('OCR tài liệu scan (PDF)')).toBeTruthy()
    expect(screen.getByText('Tesseract sẵn sàng (vie+eng)')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Đồng bộ OPAC / DSpace' }))
    expect(onNavigate).toHaveBeenCalledWith('sync')
  })

  it('runs DSpace dry-run/apply, OPAC pack dry-run, and OPAC cache clear in SyncAdmin', async () => {
    const onRefresh = vi.fn()
    fetch.mockImplementation(async (url, init = {}) => {
      if (url === '/api/admin/sync/dspace/reconcile') {
        const body = JSON.parse(init.body)
        if (!body.apply) {
          return jsonResponse({
            applied: false,
            collection_complete: true,
            warnings: [],
            summary: { new: 2, changed: 1, withdrawn: 1, changed_operator_edited: 0, unchanged: 10, staged_rejected: 0 },
            new: [{ title: 'Luận văn mới #1', source_url: 'https://thuvienso.ut.edu.vn/items/1' }],
            changed: [],
            withdrawn: [{ title: 'Tài liệu rút xuống', reason: 'not_found_404', source_url: 'https://thuvienso.ut.edu.vn/items/2' }],
          })
        }
        return jsonResponse({
          applied: true,
          collection_complete: true,
          warnings: [],
          summary: {
            new: 2, changed: 1, withdrawn: 1, changed_operator_edited: 0, unchanged: 10,
            applied_imported: 2, applied_updated: 1, applied_withdrawn: 1, applied_preserved_operator_edits: 0,
          },
          new: [],
          changed: [],
          withdrawn: [],
        })
      }
      if (url === '/api/admin/sync/opac/import') {
        return jsonResponse({
          applied: false,
          pack: 'opac-2026',
          discovered: 3,
          accepted: 3,
          rejected_count: 0,
          existing_count: 1,
          new_count: 2,
          pack_sha256: 'abc123',
          sample_new: [{ title: 'Kỹ thuật tàu thủy', author: 'Trần Văn B', year: '2024', kind: 'books', source_url: 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=1' }],
        })
      }
      if (url === '/api/admin/sync/opac/cache-clear') {
        return jsonResponse({ ok: true, cleared: 4 })
      }
      return jsonResponse({})
    })

    render(
      <SyncAdmin
        rows={{
          catalog: {
            total: 120,
            opac_total: 80,
            opac_published: 78,
            opac_marc_enriched: 35,
            dspace_total: 35,
            dspace_published: 30,
            dspace_synced: 35,
            dspace_active: 34,
            dspace_unavailable: 1,
            dspace_last_reconciled_at: '2026-12-12T10:00:00Z',
            other_total: 5,
            local_stock_managed: 40,
          },
          opac: {
            live_sync_enabled: true,
            live_sync_ttl_seconds: 180,
            cache: { entries: 4, inflight: 0 },
            packs: [{ name: 'opac-2026', records: 3, bytes: 4096, sha256_prefix: 'abc123456789', modified_at: '2026-12-12T00:00:00Z' }],
          },
          dspace: {
            exists: true,
            records_count: 37,
            inventory_checked_at: '2026-12-12T09:00:00Z',
            manifest: { complete: true },
            last_report: null,
          },
          active_task: { running: false, status: 'idle' },
          history: [
            { id: 9, actor_id: 1, actor_name: 'Admin Chính', action: 'sync.dspace.apply', target: 'new=2,updated=1,withdrawn=0', created_at: '2026-12-12T10:00:00Z' },
          ],
        }}
        onRefresh={onRefresh}
      />,
    )

    // 1. DSpace Dry-run -> shows report and withdrawal confirmation checkbox
    fireEvent.click(screen.getByRole('button', { name: /Kiểm tra đối soát \(Dry-run\)/i }))
    expect(await screen.findByText('Báo cáo kiểm tra thử DSpace (Dry-run)')).toBeTruthy()
    const confirmBox = screen.getByLabelText(/Xác nhận thu hồi 1 biểu ghi DSpace/i)
    fireEvent.click(confirmBox)

    // 2. DSpace Apply
    fireEvent.click(screen.getByRole('button', { name: /Áp dụng đối soát vào CSDL/i }))
    expect(await screen.findByText(/Đã áp dụng đối soát DSpace: thêm 2, cập nhật 1, thu hồi 1/i)).toBeTruthy()
    expect(onRefresh).toHaveBeenCalled()

    // 3. OPAC Pack Dry-run
    fireEvent.click(screen.getByRole('button', { name: /Kiểm tra gói \(Dry-run\)/i }))
    expect(await screen.findByText('Kiểm tra thử gói opac-2026')).toBeTruthy()
    expect(screen.getByText('Sẽ thêm mới: 2')).toBeTruthy()

    // 4. OPAC Cache clear
    fireEvent.click(screen.getByRole('button', { name: /Xóa bộ đệm tồn kho OPAC/i }))
    expect(await screen.findByText(/Đã xóa bộ đệm tồn kho OPAC trực tiếp \(4 mục/i)).toBeTruthy()
  })

  it('hides SyncAdmin from Librarian and shows expiring knowledge banner in Knowledge tab', async () => {
    window.location.hash = '#admin/sync'
    fetch.mockImplementation(async url => {
      if (url === '/api/auth/me') {
        return jsonResponse({ user: { id: 2, name: 'Thủ thư A', email: 'thuthu@ut.edu.vn', role: 'librarian' } })
      }
      if (url === '/health') {
        return jsonResponse({ status: 'ok', version: '1.0.0', knowledge_count: 2, capabilities: { circulation: true } })
      }
      if (url === '/api/admin/knowledge') {
        return jsonResponse([
          {
            id: 1,
            title: 'Lịch nghỉ Tết cũ',
            question: 'Thư viện nghỉ Tết khi nào?',
            answer: 'Nghỉ từ 2025-01-25.',
            category: 'hours',
            source_url: 'https://lic.ut.edu.vn/lich-tet/',
            source_title: 'LIC UTH',
            checked_at: '2025-01-01',
            valid_until: '2025-02-01',
            status: 'verified',
            published: 1,
          },
          {
            id: 2,
            title: 'Hướng dẫn mượn sách',
            question: 'Làm sao mượn sách?',
            answer: 'Mang thẻ sinh viên đến quầy.',
            category: 'general',
            source_url: 'https://lic.ut.edu.vn/muon-sach/',
            source_title: 'LIC UTH',
            checked_at: '2026-12-01',
            valid_until: null,
            status: 'reviewed_public',
            published: 1,
          },
        ])
      }
      return jsonResponse([])
    })

    render(<App />)

    // Librarian attempting #admin/sync is redirected to Kho tri thức, and Sync link is hidden
    expect(await screen.findByRole('heading', { name: 'Quản trị kho tri thức' })).toBeTruthy()
    expect(screen.queryByRole('link', { name: 'Đồng bộ OPAC / DSpace' })).toBeNull()
    expect(fetch.mock.calls.some(([url]) => url === '/api/admin/sync')).toBe(false)

    // Expiring knowledge banner is visible directly in Knowledge tab and filters on click
    expect(await screen.findByText(/Có 1 mục tri thức sắp hoặc đã hết hiệu lực/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Lọc mục sắp/đã hết hạn' }))
    await waitFor(() => {
      expect(screen.getByText('Lịch nghỉ Tết cũ')).toBeTruthy()
      expect(screen.queryByText('Hướng dẫn mượn sách')).toBeNull()
    })

    // Direct Admin guard blocks sync tab for librarian
    cleanup()
    fetch.mockClear()
    render(<Admin user={{ id: 2, role: 'librarian' }} activeTab="sync" onTabChange={vi.fn()} />)
    expect(screen.getByText('Chỉ dành cho quản trị viên')).toBeTruthy()
    expect(fetch).not.toHaveBeenCalled()
  })
})

it('shows due reminders independently of the visible loan page', async () => {
  fetch.mockResolvedValue(jsonResponse({ items: [], total: 0, summary: { due_soon: [
    { title: 'Giáo trình Toán', today: true, due_date: '2026-12-14' },
  ] } }))
  render(<Loans user={{ id: 3 }} circulationEnabled />)
  expect(await screen.findByText(/Giáo trình Toán · Trả hôm nay/)).toBeTruthy()
})

it('stops the remaining file queue when the user cancels', async () => {
  let started = 0
  fetch.mockImplementation((url, options) => {
    if (!url.endsWith('/import/parse')) return Promise.resolve(jsonResponse({}))
    started++
    return new Promise((resolve, reject) => options.signal.addEventListener('abort', () => reject(new Error('cancelled'))))
  })
  render(<ImportModal target="knowledge" onClose={vi.fn()} />)
  fireEvent.change(screen.getByLabelText('Chọn tệp tài liệu tải lên'), {
    target: { files: [new File(['a'], 'a.pdf'), new File(['b'], 'b.pdf')] },
  })
  fireEvent.click(screen.getByText('Phân tích & Xem trước'))
  expect(await screen.findByText(/Đã xử lý 0\/2 tệp/)).toBeTruthy()
  fireEvent.click(screen.getByText('Dừng hàng đợi'))
  await waitFor(() => expect(screen.queryByText('Dừng hàng đợi')).toBeNull())
  expect(started).toBe(1)
  expect(screen.getByText('Phân tích & Xem trước').disabled).toBe(false)
})

it('reconnects to the queue after a server interruption without resubmitting files', async () => {
  vi.useFakeTimers()
  try {
    let reads = 0
    fetch.mockImplementation(async url => {
      if (!url.includes('import-jobs?')) return jsonResponse({})
      if (++reads === 1) return jsonResponse({}, false, 503)
      return jsonResponse([{ id: 'job', files: ['restored.pdf'], completed: 1, state: 'ready' }])
    })
    await act(async () => { render(<ImportModal onMutate={vi.fn()} onClose={vi.fn()} />) })
    expect(screen.getByText(/Tạm mất kết nối/)).toBeTruthy()
    await act(async () => { await vi.advanceTimersByTimeAsync(2500) })
    expect(screen.queryByText(/Tạm mất kết nối/)).toBeNull()
    expect(screen.getByText(/restored.pdf/)).toBeTruthy()
    expect(fetch.mock.calls.some(([url]) => url.endsWith('/import/parse'))).toBe(false)
  } finally {
    vi.useRealTimers()
  }
})

it('submits a server job and resumes the preview after closing without auto-committing', async () => {
  let submitted = false
  const job = { id: 'job1', files: ['faq.json'], state: 'ready', completed: 1, deadline: Date.now() / 1000 + 3600 }
  const commit = vi.fn().mockResolvedValue({ imported: 1 })
  fetch.mockImplementation(async (url, init) => {
    if (url.includes('import-jobs?')) return jsonResponse(submitted ? [job] : [])
    if (url.endsWith('/import/parse')) {
      submitted = init.body.get('background') === 'true'
      return jsonResponse({ id: job.id })
    }
    if (url.endsWith('/import-jobs/job1')) {
      if (init.method === 'DELETE') return jsonResponse({ ok: true })
      return jsonResponse({ files: [], items: [{ index: 1, filePosition: 0, source_file: 'faq.json',
        data: { title: 'Bản xem trước', question: 'Hỏi', answer: 'Đáp' }, valid: true }] })
    }
    return jsonResponse({})
  })
  const first = render(<ImportModal onMutate={commit} onClose={vi.fn()} />)
  fireEvent.change(screen.getByLabelText('Chọn tệp tài liệu tải lên'), {
    target: { files: [new File(['[]'], 'faq.json')] },
  })
  fireEvent.click(screen.getByText('Phân tích nền'))
  await screen.findByText('Mở kết quả')
  expect(screen.getByText(/^Hết hạn /)).toBeTruthy()
  first.unmount()
  render(<ImportModal onMutate={commit} onClose={vi.fn()} />)
  fireEvent.click(await screen.findByText('Mở kết quả'))
  await screen.findByText('Bản xem trước')
  expect(commit).not.toHaveBeenCalled()
  fireEvent.click(screen.getByText('Xác nhận nhập (1 mục)'))
  await waitFor(() => expect(fetch.mock.calls.some(([url, init]) =>
    url.endsWith('/import-jobs/job1') && init.method === 'DELETE')).toBe(true))
  expect(commit).toHaveBeenCalledTimes(1)
})
