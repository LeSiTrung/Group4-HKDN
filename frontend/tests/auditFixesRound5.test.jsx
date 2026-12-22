// @vitest-environment jsdom
import React, { Suspense } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { SafeMarkdown } from '../src/utils/safeMarkdown.jsx'
import { formatCitation } from '../src/utils/citations.js'
import { api } from '../src/services/chatApi.js'
import { ErrorBoundary } from '../src/components/UI.jsx'
import { lazyWithPreload } from '../src/components/lazyViews.js'
import BookDetails from '../src/components/BookDetails.jsx'
import Editorial from '../src/components/Editorial.jsx'
import Catalog from '../src/components/Catalog.jsx'
import ImportModal from '../src/components/ImportModal.jsx'
import CirculationAdmin from '../src/components/CirculationAdmin.jsx'
import Admin from '../src/components/Admin.jsx'
import AdminOverview from '../src/components/AdminOverview.jsx'
import BookAdmin from '../src/components/BookAdmin.jsx'
import Loans from '../src/components/Loans.jsx'
import Tasks from '../src/components/Tasks.jsx'

const jsonResp = (value, ok = true, status = ok ? 200 : 400) => ({
  ok,
  status,
  headers: { get: () => '' },
  json: async () => value,
})

function deferred() {
  let resolve
  let reject
  const promise = new Promise((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
  vi.stubGlobal('fetch', vi.fn())
  window.location.hash = ''
  window.localStorage.clear()
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  window.location.hash = ''
})

describe('Audit fixes round 5 regressions', () => {
  it('renders bare headings, standalone CR, and balanced-parenthesis autolinks in SafeMarkdown without hanging', () => {
    for (const input of ['# ', '## ', '## \r', '##   \n- mục 1']) {
      const { container, unmount } = render(<SafeMarkdown text={input} />)
      expect(container.querySelector('h4')).toBeNull()
      expect(container.textContent.trim().length).toBeGreaterThan(0)
      unmount()
    }

    const cr = render(<SafeMarkdown text={'## Tiêu đề\rĐoạn văn'} />)
    expect(cr.container.querySelector('h4')?.textContent).toBe('Tiêu đề')
    expect(cr.container.querySelector('p')?.textContent).toBe('Đoạn văn')
    cr.unmount()

    const wiki = 'https://en.wikipedia.org/wiki/Python_(programming_language)'
    const { container } = render(<SafeMarkdown text={`Xem (${wiki}).`} />)
    const link = container.querySelector('a')
    expect(link).toBeTruthy()
    expect(link.getAttribute('href')).toBe(wiki)
    expect(link.textContent).toBe(wiki)
    expect(container.textContent).toBe(`Xem (${wiki}).`)
  })

  it('preserves fast authenticated circulation over slow /catalog, clears on logout, and guards mid-request switches in BookDetails', async () => {
    const catalog10 = deferred()
    const circ10 = deferred()
    const reserve10 = deferred()
    fetch.mockImplementation(async (url, opts) => {
      if (url === '/api/catalog/10') return catalog10.promise
      if (url === '/api/circulation/books/10') return circ10.promise
      if (url === '/api/catalog/11') {
        return jsonResp({
          id: 11,
          title: 'Sách 11',
          kind: 'books',
          checked_at: '2026-12-01',
          circulation: { available: 4, total_copies: 4, user_loan: null },
        })
      }
      if (url === '/api/circulation/books/11') {
        return jsonResp({ available: 4, total_copies: 4, user_loan: null })
      }
      if (url === '/api/circulation/books/10/reserve' && opts?.method === 'POST') return reserve10.promise
      return jsonResp({})
    })

    const onClose = vi.fn()
    const { rerender } = render(
      <BookDetails id={10} user={{ id: 5, name: 'SV' }} circulationEnabled onClose={onClose} />,
    )

    // Authenticated circulation resolves before public /catalog/10
    await act(async () => {
      circ10.resolve(jsonResp({
        available: 2,
        total_copies: 3,
        user_loan: { id: 99, status: 'reserved', can_checkout: true },
      }))
    })
    await act(async () => {
      catalog10.resolve(jsonResp({
        id: 10,
        title: 'Sách 10',
        kind: 'books',
        checked_at: '2026-12-01',
        circulation: { available: 2, total_copies: 3, user_loan: null },
      }))
    })
    expect(await screen.findByRole('button', { name: 'Nhận sách' })).toBeTruthy()

    // Logging out clears user_loan, circError, and circNotice
    rerender(<BookDetails id={10} user={null} circulationEnabled onClose={onClose} />)
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Nhận sách' })).toBeNull())
    expect(screen.getByRole('button', { name: /Đăng nhập để mượn/ })).toBeTruthy()

    // Switching book mid-reserve ignores late response and blocks duplicate clicks
    fetch.mockImplementation(async (url, opts) => {
      if (url === '/api/catalog/10') {
        return jsonResp({
          id: 10,
          title: 'Sách 10',
          kind: 'books',
          checked_at: '2026-12-01',
          circulation: { available: 2, total_copies: 3, user_loan: null },
        })
      }
      if (url === '/api/circulation/books/10') return jsonResp({ available: 2, total_copies: 3, user_loan: null })
      if (url === '/api/circulation/books/10/reserve' && opts?.method === 'POST') return reserve10.promise
      if (url === '/api/catalog/11') {
        return jsonResp({
          id: 11,
          title: 'Sách 11',
          kind: 'books',
          checked_at: '2026-12-01',
          circulation: { available: 4, total_copies: 4, user_loan: null },
        })
      }
      if (url === '/api/circulation/books/11') return jsonResp({ available: 4, total_copies: 4, user_loan: null })
      return jsonResp({})
    })
    cleanup()
    const view = render(<BookDetails id={10} user={{ id: 5, name: 'SV' }} circulationEnabled onClose={onClose} />)
    const reserveBtn = await screen.findByRole('button', { name: /Đăng ký mượn/ })
    act(() => { fireEvent.click(reserveBtn); fireEvent.click(reserveBtn) })
    expect(fetch.mock.calls.filter(([u]) => u === '/api/circulation/books/10/reserve')).toHaveLength(1)

    view.rerender(<BookDetails id={11} user={{ id: 5, name: 'SV' }} circulationEnabled onClose={onClose} />)
    await screen.findByRole('heading', { name: 'Sách 11' })
    await act(async () => {
      reserve10.resolve(jsonResp({
        circulation: { available: 1, total_copies: 3, user_loan: { id: 77, status: 'reserved' } },
      }))
    })
    expect(screen.queryByText(/Đã đăng ký mượn tài liệu thành công/)).toBeNull()
    expect(screen.queryByRole('button', { name: 'Nhận sách' })).toBeNull()
  })

  it('renders Editorial without crashing or fetching when row is missing', () => {
    const { rerender } = render(
      <Editorial panel={{ kind: 'versions', row: undefined }} onClose={vi.fn()} mutate={vi.fn()} />,
    )
    expect(screen.getByRole('dialog', { name: 'Lịch sử phiên bản' })).toBeTruthy()
    expect(fetch).not.toHaveBeenCalled()

    rerender(<Editorial panel={{ kind: 'review', row: null }} onClose={vi.fn()} mutate={vi.fn()} />)
    expect(screen.getByRole('dialog', { name: 'Kiểm duyệt tri thức' })).toBeTruthy()
    expect(fetch).not.toHaveBeenCalled()
  })

  it('retries lazyWithPreload after a rejection via ErrorBoundary without looping', async () => {
    const errSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    try {
      let calls = 0
      let shouldFail = true
      const LazyView = lazyWithPreload(() => {
        calls++
        if (shouldFail) return Promise.reject(new Error('Chunk failed'))
        return Promise.resolve({ default: () => <p>Đã tải thành công</p> })
      })

      // Failed preload clears pending so mount still attempts load
      await LazyView.preload()
      expect(calls).toBe(1)

      render(
        <ErrorBoundary>
          <Suspense fallback={<p>Đang tải</p>}>
            <LazyView />
          </Suspense>
        </ErrorBoundary>,
      )

      expect(await screen.findByRole('alert')).toBeTruthy()
      expect(calls).toBe(2)

      // Retry while still offline stays in ErrorBoundary without looping
      fireEvent.click(screen.getByRole('button', { name: 'Thử lại' }))
      await waitFor(() => expect(calls).toBe(3))
      expect(await screen.findByRole('alert')).toBeTruthy()
      expect(calls).toBe(3)

      // Retry after recovery loads the component
      shouldFail = false
      fireEvent.click(screen.getByRole('button', { name: 'Thử lại' }))
      expect(await screen.findByText('Đã tải thành công')).toBeTruthy()
      expect(calls).toBe(4)
    } finally {
      errSpy.mockRestore()
    }
  })

  it('drops stale rerank when sort leaves relevance and sanitizes invalid Catalog hash params', async () => {
    fetch.mockImplementation(async () => jsonResp({ items: [], total: 0, source: 'local', page: 1 }))
    window.location.hash = '#catalog?q=python&sort=year_desc&rerank=true&page=Infinity&campus=9&language=fr&material=comic'

    render(<Catalog persistHash />)
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(1))
    const initialParams = new URL(fetch.mock.calls[0][0], location.href).searchParams
    expect(initialParams.get('page')).toBe('1')
    expect(initialParams.get('sort')).toBe('year_desc')
    expect(initialParams.has('rerank')).toBe(false)
    expect(initialParams.has('campus')).toBe(false)
    expect(initialParams.has('language')).toBe(false)
    expect(initialParams.has('material')).toBe(false)
    expect(window.location.hash).not.toContain('rerank=')

    // Enable rerank on relevance, then switch sort away and confirm rerank clears.
    // The sort control sits next to the results and applies at once.
    fireEvent.change(screen.getByLabelText('Sắp xếp nhanh kết quả'), { target: { value: 'relevance' } })
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2))
    await waitFor(() => expect(screen.getByLabelText('Sắp xếp nhanh kết quả').disabled).toBe(false))
    const rerank = screen.getByLabelText(/Xếp hạng lại 40 kết quả đầu/)
    fireEvent.click(rerank)
    expect(rerank.checked).toBe(true)
    expect(screen.getByText('Bộ lọc nâng cao (1)')).toBeTruthy()

    fireEvent.change(screen.getByLabelText('Sắp xếp nhanh kết quả'), { target: { value: 'title_asc' } })
    expect(screen.getByText('Bộ lọc nâng cao (0)')).toBeTruthy()
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(3))
    const nextParams = new URL(fetch.mock.calls[2][0], location.href).searchParams
    expect(nextParams.get('sort')).toBe('title_asc')
    expect(nextParams.has('rerank')).toBe(false)
    expect(window.location.hash).not.toContain('rerank=')

    // Fractional page in hashchange is floored
    window.location.hash = '#catalog?q=python&page=2.9&campus=2'
    fireEvent(window, new HashChangeEvent('hashchange'))
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(4))
    const hashParams = new URL(fetch.mock.calls[3][0], location.href).searchParams
    expect(hashParams.get('page')).toBe('2')
    expect(hashParams.get('campus')).toBe('2')
  })

  it('exposes verified_by, valid_from, and valid_until in ImportModal knowledge inline editor', async () => {
    const commit = vi.fn().mockResolvedValue({ imported: 1, skipped: 0 })
    fetch.mockImplementation(async url => {
      if (url.includes('/import/parse')) {
        return jsonResp({
          files: [{ filename: 'policy.docx', format: 'docx', extracted: 1 }],
          warnings: [],
          items: [{
            index: 1,
            source_file: 'policy.docx',
            origin: 'Mục 1',
            valid: false,
            errors: ['verified_by: missing', 'valid_from/valid_until: missing'],
            duplicate: false,
            data: {
              title: 'Nội quy',
              question: 'Giờ mở cửa?',
              answer: 'Từ 7h30.',
              category: 'hours',
              source_url: 'https://lic.ut.edu.vn/gio',
              source_title: 'LIC',
              checked_at: '2026-12-01',
              status: 'verified',
              published: false,
              verified_by: null,
              valid_from: null,
              valid_until: null,
            },
          }],
        })
      }
      return jsonResp([])
    })

    render(<ImportModal target="knowledge" onMutate={commit} onClose={vi.fn()} />)
    fireEvent.change(screen.getByLabelText('Chọn tệp tài liệu tải lên'), {
      target: { files: [new File(['x'], 'policy.docx')] },
    })
    fireEvent.click(screen.getByRole('button', { name: /Phân tích & Xem trước/ }))

    const fromInput = await screen.findByLabelText('Hiệu lực từ (nếu có)')
    const untilInput = screen.getByLabelText('Hiệu lực đến (nếu có)')
    const verifiedByInput = screen.getByLabelText('Người / đơn vị xác minh')

    fireEvent.change(fromInput, { target: { value: '2026-01-01' } })
    fireEvent.change(untilInput, { target: { value: '2026-12-31' } })
    fireEvent.change(verifiedByInput, { target: { value: 'Phòng Lưu thông' } })

    const saveBtn = screen.getByRole('button', { name: /Xác nhận nhập \(1 mục\)/ })
    expect(saveBtn.disabled).toBe(false)
    fireEvent.click(saveBtn)
    await waitFor(() => expect(commit).toHaveBeenCalledTimes(1))
    expect(commit.mock.calls[0][1].body.items[0]).toMatchObject({
      valid_from: '2026-01-01',
      valid_until: '2026-12-31',
      verified_by: 'Phòng Lưu thông',
    })
  })

  it('renders stockError inside CirculationAdmin stock modal and reloads on refreshVersion', async () => {
    const loansPayload = {
      items: [{
        id: 1,
        book_id: 42,
        user_id: 2,
        status: 'checked_out',
        book: { id: 42, title: 'Cấu trúc dữ liệu' },
        reader: { id: 2, name: 'An', email: 'an@example.test' },
        stock: { total_copies: 3, available: 2 },
      }],
      total: 1,
      page: 1,
      page_size: 20,
      summary: { reserved: 0, checked_out: 1, overdue: 0, returned: 0, active: 1 },
    }
    fetch
      .mockResolvedValueOnce(jsonResp(loansPayload))
      .mockResolvedValueOnce(jsonResp({ detail: 'Không thể thấp hơn số bản đang mượn.' }, false, 409))
      .mockResolvedValueOnce(jsonResp(loansPayload))

    const { rerender } = render(<CirculationAdmin refreshVersion={0} />)
    await screen.findByText('Cấu trúc dữ liệu')
    expect(screen.getByLabelText('Tìm theo mã phiếu, tên sách hoặc bạn đọc').maxLength).toBe(200)

    fireEvent.click(screen.getByRole('button', { name: 'Chỉnh số bản' }))
    const dialog = screen.getByRole('dialog', { name: 'Cập nhật số bản tài liệu giấy' })
    fireEvent.change(within(dialog).getByLabelText('Tổng số bản giấy trong kho'), { target: { value: '0' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Lưu số bản' }))

    expect(await within(dialog).findByRole('alert')).toHaveProperty('textContent', 'Không thể thấp hơn số bản đang mượn.')

    // Close and reopen clears stockError
    fireEvent.click(within(dialog).getByRole('button', { name: 'Hủy' }))
    fireEvent.click(screen.getByRole('button', { name: 'Chỉnh số bản' }))
    expect(within(screen.getByRole('dialog', { name: 'Cập nhật số bản tài liệu giấy' })).queryByRole('alert')).toBeNull()

    // Incrementing refreshVersion triggers a reload
    rerender(<CirculationAdmin refreshVersion={1} />)
    await waitFor(() => expect(fetch.mock.calls.filter(([u]) => u.startsWith('/api/admin/circulation/loans'))).toHaveLength(2))
  })

  it('handles formatCitation(null, "ris") and sends credentials on /speech', async () => {
    const ris = formatCitation(null, 'ris')
    expect(ris.text).toContain('TY  - BOOK')
    expect(ris.text).toContain('ER  - ')

    fetch.mockResolvedValueOnce({ ok: true, status: 200, blob: async () => new Blob(['ok'], { type: 'audio/wav' }) })
    await api('/speech', { method: 'POST', body: { text: 'Xin chào' }, responseType: 'audio' })
    expect(fetch.mock.calls[0][1].credentials).toBe('include')
  })

  it('enforces explicit admin role and hides circulation controls when circulationEnabled is false', async () => {
    fetch.mockResolvedValue(jsonResp([]))
    const { unmount } = render(<Admin user={{ id: 1 }} circulationEnabled={false} />)
    expect(screen.queryByRole('tab', { name: 'Hệ thống' })).toBeNull()
    expect(screen.queryByRole('tab', { name: 'Mượn trả' })).toBeNull()
    unmount()

    render(
      <AdminOverview
        rows={{ overview: { chatbot: {}, catalog: {}, knowledge: {}, operations: {} } }}
        busy={false}
        circulationEnabled={false}
        onNavigateTab={vi.fn()}
        onReindex={vi.fn()}
      />,
    )
    expect(screen.queryByRole('button', { name: 'Mở Mượn trả' })).toBeNull()
    cleanup()

    render(
      <BookAdmin
        circulationEnabled={false}
        rows={{
          items: [{ id: 1, title: 'Sách in', kind: 'books', published: true, source_url: 'https://opac.ut.edu.vn/1', checked_at: '2026-12-01', stock_total_copies: 3 }],
          total: 1,
          page: 1,
          page_size: 20,
        }}
        onMutate={vi.fn()}
      />,
    )
    expect(screen.queryByRole('button', { name: 'Tồn kho' })).toBeNull()
  })

  it('uses formatCirculationBadge and last submitted query in Loans quick search, and guards missing user in Tasks', async () => {
    fetch.mockImplementation(async url => {
      if (url.startsWith('/api/circulation/loans')) return jsonResp({ items: [], total: 0, page: 1, page_size: 20, summary: {} })
      if (url.startsWith('/api/catalog?')) {
        return jsonResp({
          items: [{
            id: 7,
            title: 'Python cơ bản',
            kind: 'books',
            circulation: { available: 3, total_copies: 3, stock_default: true },
          }],
        })
      }
      if (url === '/api/circulation/books/7/reserve') return jsonResp({ loan: { id: 1 } }, true, 201)
      return jsonResp({})
    })

    render(<Loans user={{ id: 1, name: 'SV' }} circulationEnabled />)
    const input = await screen.findByLabelText('Tìm sách trong danh mục để mượn')
    fireEvent.change(input, { target: { value: 'Python' } })
    fireEvent.click(screen.getByRole('button', { name: 'Tìm sách' }))
    expect(await screen.findByText('Có thể mượn')).toBeTruthy()

    // Edit query without submitting, then confirm reserve -> refreshes with "Python", not "Java"
    fireEvent.change(input, { target: { value: 'Java' } })
    fireEvent.click(screen.getByRole('button', { name: 'Đăng ký mượn' }))
    fireEvent.click(screen.getByRole('button', { name: 'Xác nhận đăng ký mượn' }))
    await waitFor(() => expect(fetch.mock.calls.filter(([u]) => u.startsWith('/api/catalog?'))).toHaveLength(2))
    expect(fetch.mock.calls.filter(([u]) => u.startsWith('/api/catalog?'))[1][0]).toContain('q=Python')

    cleanup()
    render(
      <Tasks
        user={null}
        busy={false}
        mutate={vi.fn()}
        data={{
          items: [{ id: 1, title: 'Việc chưa gán', deadline: '2026-12-31', done: false }],
          staff: [{ id: 1, name: 'Mai' }],
          expiry: { summary: { expiring_total: 0, expired_total: 0 }, knowledge_expired: [], knowledge_expiring: [] },
          conflicts: [],
          pending: 0,
        }}
      />,
    )
    expect(screen.getByText('Việc chưa gán')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Hoàn tất' })).toBeNull()
  })
})
