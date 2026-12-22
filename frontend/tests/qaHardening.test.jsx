// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import App from '../src/App.jsx'
import Admin from '../src/components/Admin.jsx'
import { AuthModal } from '../src/components/AuthModal.jsx'
import BookDetails from '../src/components/BookDetails.jsx'
import Catalog from '../src/components/Catalog.jsx'
import ChatMessage from '../src/components/ChatMessage.jsx'
import ChatWindow from '../src/components/ChatWindow.jsx'
import CirculationAdmin from '../src/components/CirculationAdmin.jsx'
import DemoLibrary from '../src/components/DemoLibrary.jsx'
import Editorial from '../src/components/Editorial.jsx'
import Loans from '../src/components/Loans.jsx'
import { Modal, Status } from '../src/components/UI.jsx'
import { resetApiSession, streamChat } from '../src/services/chatApi.js'
import { BOOKMARKS_STORAGE_KEY } from '../src/utils/bookmarks.js'
import { copyText } from '../src/utils/clipboard.js'
import { SafeMarkdown } from '../src/utils/safeMarkdown.jsx'

const jsonResponse = (value, status = 200) => ({ ok: status < 400, status, json: async () => value })

function sseResponse(frames) {
  const encoder = new TextEncoder()
  const body = new ReadableStream({
    start(controller) {
      for (const frame of frames) controller.enqueue(encoder.encode(frame))
      controller.close()
    },
  })
  return {
    ok: true,
    status: 200,
    headers: new Headers({ 'content-type': 'text/event-stream; charset=utf-8' }),
    body,
  }
}

beforeEach(() => {
  resetApiSession()
  localStorage.clear()
  sessionStorage.clear()
  history.replaceState(null, '', '/')
  document.documentElement.removeAttribute('data-theme')
  vi.stubGlobal('fetch', vi.fn())
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }))
  Element.prototype.scrollIntoView = vi.fn()
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
})

afterEach(() => {
  cleanup()
  localStorage.clear()
  sessionStorage.clear()
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('Clipboard fallback and dialog inert handling', () => {
  it('falls back to execCommand inside an open <dialog> when navigator.clipboard.writeText rejects', async () => {
    const origClipboard = navigator.clipboard
    const origExec = document.execCommand
    let copiedParentTag = null
    let copiedValue = null

    const writeText = vi.fn().mockRejectedValue(new DOMException('NotAllowedError'))
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    document.execCommand = vi.fn(cmd => {
      if (cmd !== 'copy') return false
      const ta = document.querySelector('dialog[open] textarea')
      copiedParentTag = ta?.parentElement?.tagName ?? null
      copiedValue = ta?.value ?? null
      return Boolean(ta)
    })

    try {
      const book = {
        id: 7,
        title: 'Cấu trúc dữ liệu và giải thuật',
        author: 'Nguyễn Văn A',
        year: '2024',
        kind: 'books',
        checked_at: '2026-11-29',
        url: 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=7',
      }
      fetch.mockResolvedValueOnce(jsonResponse(book))
      render(<BookDetails id={7} onClose={() => {}} />)
      await screen.findByText('Cấu trúc dữ liệu và giải thuật')

      const copyBtn = screen.getByRole('button', { name: 'Sao chép trích dẫn' })
      copyBtn.focus()
      fireEvent.click(copyBtn)

      await screen.findByRole('button', { name: 'Đã sao chép trích dẫn' })
      expect(writeText).toHaveBeenCalledTimes(1)
      expect(document.execCommand).toHaveBeenCalledWith('copy')
      expect(copiedParentTag).toBe('DIALOG')
      expect(copiedValue).toContain('Cấu trúc dữ liệu và giải thuật')
      expect(document.querySelector('dialog[open] textarea')).toBeNull()
      expect(document.activeElement).toBe(copyBtn)
    } finally {
      Object.defineProperty(navigator, 'clipboard', { value: origClipboard, configurable: true })
      document.execCommand = origExec
    }
  })

  it('scopes citation copy errors inside BookDetails without hiding book content and rejects when both copy paths fail', async () => {
    const origClipboard = navigator.clipboard
    const origExec = document.execCommand
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: vi.fn().mockRejectedValue(new Error('denied')) },
      configurable: true,
    })
    document.execCommand = vi.fn(() => false)

    try {
      await expect(copyText('hello')).rejects.toThrow('Clipboard unavailable')

      fetch.mockResolvedValueOnce(jsonResponse({
        id: 9,
        title: 'Mạng máy tính',
        author: 'Trần B',
        year: '2023',
        kind: 'books',
        checked_at: '2026-11-29',
        url: 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=9',
      }))
      render(<BookDetails id={9} onClose={() => {}} />)
      await screen.findByText('Mạng máy tính')
      fireEvent.click(screen.getByRole('button', { name: 'Sao chép trích dẫn' }))
      const citationBox = document.querySelector('.citation-box')
      expect(await within(citationBox).findByRole('alert')).toBeTruthy()
      expect(screen.getByText('Mạng máy tính')).toBeTruthy()
    } finally {
      Object.defineProperty(navigator, 'clipboard', { value: origClipboard, configurable: true })
      document.execCommand = origExec
    }
  })
})

describe('SSE stream reliability, auth expiry, and chat UX flows', () => {
  it('does not fall back to duplicate POST /api/chat when an SSE stream ends without a done event', async () => {
    fetch.mockResolvedValueOnce(sseResponse([
      'event: status\ndata: {"stage":"retrieving","label":"Đang tra cứu..."}\n\n',
      'event: delta\ndata: {"text":"Đang trả lời dở..."}\n\n',
    ]))
    await expect(streamChat('Tìm sách Python', null, [])).rejects.toThrow(/dữ liệu không hợp lệ/)
    expect(fetch).toHaveBeenCalledTimes(1)
    expect(fetch.mock.calls[0][0]).toBe('/api/chat/stream')
  })

  it('cancels the SSE reader on mid-stream error event and restores the draft in ChatWindow', async () => {
    const cancel = vi.fn().mockResolvedValue(undefined)
    const releaseLock = vi.fn()
    const encoder = new TextEncoder()
    let step = 0
    const reader = {
      read: vi.fn(async () => {
        if (step++ === 0) {
          return {
            done: false,
            value: encoder.encode('event: error\ndata: {"status":503,"detail":"Dịch vụ AI tạm gián đoạn."}\n\n'),
          }
        }
        return { done: false, value: encoder.encode('event: delta\ndata: {"text":"ignored"}\n\n') }
      }),
      cancel,
      releaseLock,
    }
    fetch.mockResolvedValueOnce({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-type': 'text/event-stream' }),
      body: { getReader: () => reader },
    })

    render(<ChatWindow user={null} streaming={true} />)
    fireEvent.change(screen.getByLabelText('Câu hỏi của bạn'), { target: { value: 'Câu hỏi kiểm tra SSE lỗi' } })
    fireEvent.submit(screen.getByRole('form', { name: 'Gửi câu hỏi' }))

    expect(await screen.findByText('Dịch vụ AI tạm gián đoạn.')).toBeTruthy()
    expect(screen.getByLabelText('Câu hỏi của bạn').value).toBe('Câu hỏi kiểm tra SSE lỗi')
    expect(cancel).toHaveBeenCalledTimes(1)
    expect(releaseLock).toHaveBeenCalledTimes(1)
  })

  it('renders formatted markdown during SSE streaming preview and supports suggestion chip follow-ups', async () => {
    let pushChunk
    let closeStream
    const encoder = new TextEncoder()
    const body = new ReadableStream({
      start(controller) {
        pushChunk = text => controller.enqueue(encoder.encode(text))
        closeStream = () => controller.close()
      },
    })
    fetch
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        headers: new Headers({ 'content-type': 'text/event-stream' }),
        body,
      })
      .mockResolvedValueOnce(sseResponse([
        'event: done\ndata: {"answer":"Đã mở hướng dẫn chi tiết.","status":"answered","mode":"faq","sources":[],"books":[],"suggestions":[],"conversation_id":null}\n\n',
      ]))

    render(<ChatWindow user={null} streaming={true} />)
    fireEvent.change(screen.getByLabelText('Câu hỏi của bạn'), { target: { value: 'Hỏi giờ mở cửa' } })
    fireEvent.submit(screen.getByRole('form', { name: 'Gửi câu hỏi' }))

    await act(async () => {
      pushChunk('event: delta\ndata: {"text":"Mở **OPAC** tại *thư viện*"}\n\n')
    })
    const preview = await waitFor(() => {
      const node = document.querySelector('.streaming-preview .message-content')
      expect(node).toBeTruthy()
      return node
    })
    expect(preview.querySelector('strong')?.textContent).toBe('OPAC')
    expect(preview.querySelector('em')?.textContent).toBe('thư viện')

    await act(async () => {
      pushChunk('event: done\ndata: {"answer":"Giờ phục vụ theo lịch thư viện.","status":"answered","mode":"faq","sources":[],"books":[],"suggestions":["Xem quy định mượn sách"],"conversation_id":null}\n\n')
      closeStream()
    })
    expect(await screen.findByText('Giờ phục vụ theo lịch thư viện.')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: /Xem quy định mượn sách/ }))
    expect(await screen.findByText('Đã mở hướng dẫn chi tiết.')).toBeTruthy()
    expect(JSON.parse(fetch.mock.calls[1][1].body).message).toBe('Xem quy định mượn sách')
  })

  it('queues pendingPrompt while a chat turn is busy instead of dropping it and hides dead retry without a user turn', async () => {
    let resolveFirst
    fetch
      .mockReturnValueOnce(new Promise(done => { resolveFirst = done }))
      .mockResolvedValueOnce(jsonResponse({
        answer: 'Tóm tắt sách 55.',
        status: 'answered',
        mode: 'catalog',
        sources: [],
        books: [],
        suggestions: [],
        conversation_id: null,
      }))

    const onConsumePrompt = vi.fn()
    const { rerender } = render(<ChatWindow user={null} pendingPrompt={null} onConsumePrompt={onConsumePrompt} />)

    fireEvent.change(screen.getByLabelText('Câu hỏi của bạn'), { target: { value: 'Lượt đầu đang chạy' } })
    fireEvent.submit(screen.getByRole('form', { name: 'Gửi câu hỏi' }))

    const queuedPrompt = { text: 'Cho tôi biết thông tin tài liệu "Python"', bookId: 55, autoSend: true, id: 1 }
    rerender(<ChatWindow user={null} pendingPrompt={queuedPrompt} onConsumePrompt={onConsumePrompt} />)
    expect(onConsumePrompt).not.toHaveBeenCalled()

    await act(async () => {
      resolveFirst(jsonResponse({
        answer: 'Xong lượt đầu.',
        status: 'answered',
        mode: 'faq',
        sources: [],
        books: [],
        suggestions: [],
        conversation_id: null,
      }))
    })
    expect(await screen.findByText('Tóm tắt sách 55.')).toBeTruthy()
    expect(onConsumePrompt).toHaveBeenCalledTimes(1)
    expect(JSON.parse(fetch.mock.calls[1][1].body)).toMatchObject({ book_id: 55 })
  })

  it('hides the retry button when loaded history has an assistant turn without a preceding user turn', async () => {
    fetch.mockResolvedValueOnce(jsonResponse({
      messages: [{ id: 1, role: 'assistant', content: 'Tin nhắn chào mừng.', status: 'answered', sources: [], books: [] }],
    }))
    render(<ChatWindow user={{ id: 2, name: 'Bạn đọc' }} conversationId={9} />)
    await screen.findByText('Tin nhắn chào mừng.')
    expect(screen.queryByRole('button', { name: 'Thử lại' })).toBeNull()
  })

  it('expires authenticated session in App when an SSE stream emits status 401', async () => {
    fetch.mockImplementation(async url => {
      if (url === '/api/auth/me') return jsonResponse({ user: { id: 2, name: 'Sinh viên A', role: 'reader' } })
      if (url === '/health') return jsonResponse({ capabilities: {} })
      if (url === '/api/conversations') return jsonResponse([{ id: 5, title: 'Lịch sử riêng' }])
      return jsonResponse({})
    })
    render(<App />)
    await screen.findByText('Lịch sử riêng')

    fetch.mockResolvedValueOnce(sseResponse([
      'event: error\ndata: {"status":401,"detail":"Phiên đăng nhập đã hết hạn."}\n\n',
    ]))
    await act(async () => {
      await streamChat('Hỏi khi hết phiên', 5, undefined).catch(() => {})
    })
    expect(await screen.findByText(/Phiên đăng nhập đã hết hạn/)).toBeTruthy()
    expect(screen.queryByText('Lịch sử riêng')).toBeNull()
    expect(screen.getByRole('button', { name: /Đăng nhập \/ Đăng ký/ })).toBeTruthy()
  })
})

describe('Catalog filters, OPAC params, hash navigation, and BookDetails keyboard tabs', () => {
  it('keeps filters local and validates inverted year ranges', async () => {
    fetch.mockImplementation(async () => jsonResponse({ source: 'local', total: 1, items: [{ title: 'Kết quả OPAC', url: 'https://opacthuvien.ut.edu.vn/opac/' }] }))
    render(<Catalog persistHash />)

    fireEvent.change(screen.getByLabelText('Từ khóa tìm kiếm'), { target: { value: 'Python' } })
    fireEvent.change(screen.getByLabelText('Từ năm'), { target: { value: '2025' } })
    fireEvent.change(screen.getByLabelText('Đến năm'), { target: { value: '2020' } })
    fireEvent.click(screen.getByRole('button', { name: 'Tra cứu', exact: true }))
    expect(await screen.findByText('Năm bắt đầu không thể lớn hơn năm kết thúc.')).toBeTruthy()
    expect(fetch).not.toHaveBeenCalled()

    fireEvent.change(screen.getByLabelText('Đến năm'), { target: { value: '2026' } })
    fireEvent.click(screen.getByRole('button', { name: 'Tra cứu', exact: true }))
    await screen.findByText('Kết quả OPAC')

    fireEvent.change(screen.getByLabelText('Sắp xếp nhanh kết quả'), { target: { value: 'year_desc' } })
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2))

    const calledUrl = fetch.mock.calls[1][0]
    expect(calledUrl).toContain('source=local')
    expect(calledUrl).toContain('sort=year_desc')
    expect(calledUrl).toContain('year_from=2025')
    expect(calledUrl).toContain('year_to=2026')
    await waitFor(() => expect(location.hash).toContain('sort=year_desc'))
  })

  it('syncs catalog results on browser hashchange and supports arrow keys on BookDetails citation tabs', async () => {
    fetch
      .mockResolvedValueOnce(jsonResponse({ source: 'local', total: 1, items: [{ id: 12, title: 'Sách Logistics', url: 'https://lic.ut.edu.vn/12' }] }))
      .mockResolvedValueOnce(jsonResponse({ id: 12, title: 'Sách Logistics', author: 'Lê C', year: '2024', kind: 'books', checked_at: '2026-11-29', url: 'https://lic.ut.edu.vn/12' }))

    history.replaceState(null, '', '#catalog')
    render(<Catalog persistHash />)
    history.replaceState(null, '', '#catalog?q=Logistics&source=local')
    await act(async () => { window.dispatchEvent(new Event('hashchange')) })
    await screen.findByText('Sách Logistics')

    fireEvent.click(screen.getByRole('button', { name: 'Xem chi tiết' }))
    await screen.findByRole('heading', { name: 'Sách Logistics' })

    const apaTab = screen.getByRole('tab', { name: 'APA 7' })
    apaTab.focus()
    fireEvent.keyDown(apaTab, { key: 'ArrowRight' })
    const ieeeTab = screen.getByRole('tab', { name: 'IEEE' })
    expect(ieeeTab.getAttribute('aria-selected')).toBe('true')
    expect(document.activeElement).toBe(ieeeTab)

    fireEvent.keyDown(ieeeTab, { key: 'End' })
    const bibTab = screen.getByRole('tab', { name: 'BibTeX' })
    expect(bibTab.getAttribute('aria-selected')).toBe('true')
    expect(document.activeElement).toBe(bibTab)
  })
})

describe('Theme persistence, Admin 409 conflict, Mobile drawer, Modal drag guard, and utilities', () => {
  it('persists dark/light theme preference across mounts and updates theme-color meta tag', async () => {
    let meta = document.querySelector('meta[name="theme-color"]')
    if (!meta) {
      meta = document.createElement('meta')
      meta.setAttribute('name', 'theme-color')
      meta.setAttribute('content', '#f3f7f8')
      document.head.appendChild(meta)
    }
    fetch.mockImplementation(async url => {
      if (url === '/api/auth/me') return jsonResponse({ detail: 'Guest' }, 401)
      if (url === '/health') return jsonResponse({ capabilities: {} })
      return jsonResponse({})
    })

    const { unmount } = render(<App />)
    await screen.findByText('Đã kết nối')
    const themeBtn = screen.getByRole('button', { name: /Chuyển giao diện/ })
    fireEvent.click(themeBtn) // light
    expect(localStorage.getItem('uth_library_theme_v1')).toBe('light')
    fireEvent.click(themeBtn) // dark
    expect(localStorage.getItem('uth_library_theme_v1')).toBe('dark')
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(meta.getAttribute('content')).toBe('#0e191c')
    unmount()

    render(<App />)
    await screen.findByText('Đã kết nối')
    expect(document.documentElement.dataset.theme).toBe('dark')
    fireEvent.click(screen.getByRole('button', { name: /Chuyển giao diện/ })) // system
    expect(localStorage.getItem('uth_library_theme_v1')).toBeNull()
  })

  it('keeps BookAdmin edit modal open on HTTP 409 optimistic-lock conflict and formats schedule branches', async () => {
    const book = {
      id: 7,
      title: 'Tài liệu cần đối chiếu',
      author: 'Tác giả A',
      year: '2024',
      kind: 'books',
      subjects: 'Python',
      description: 'Mô tả',
      source_url: 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=7',
      checked_at: '2026-11-29',
      published: true,
      revision: 'a'.repeat(64),
    }
    fetch.mockImplementation(async (url, options) => {
      if (url.startsWith('/api/admin/books?')) return jsonResponse({ items: [book], total: 1, page: 1, page_size: 20 })
      if (url === '/api/admin/books/7' && options?.method === 'PUT') {
        return jsonResponse({ detail: 'Biểu ghi đã thay đổi. Hãy đóng biểu mẫu, làm mới danh mục và mở lại để đối chiếu.' }, 409)
      }
      if (url === '/api/admin/schedules') {
        return jsonResponse([{
          id: 1,
          branch: '1',
          weekday: 0,
          opens: '07:30',
          closes: '17:00',
          valid_from: '2026-11-01',
          valid_until: '2026-12-31',
          note: 'Lịch chuẩn',
          verified_by: 'Thư viện UTH',
          source_url: 'https://lic.ut.edu.vn/',
          source_title: 'Thông báo lịch',
          closed: false,
        }])
      }
      return jsonResponse([])
    })

    render(<Admin user={{ id: 1, role: 'admin' }} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Danh mục' }))
    await screen.findByText('Tài liệu cần đối chiếu')

    fireEvent.click(screen.getByRole('button', { name: 'Sửa tài liệu Tài liệu cần đối chiếu' }))
    fireEvent.change(screen.getByLabelText('Nhan đề'), { target: { value: 'Nhan đề đang sửa' } })
    fireEvent.click(screen.getByRole('button', { name: 'Lưu tài liệu' }))

    const dialog = screen.getByRole('dialog', { name: 'Sửa biểu ghi tài liệu' })
    expect(await within(dialog).findByText(/Biểu ghi đã thay đổi/)).toBeTruthy()
    expect(within(dialog).getByLabelText('Nhan đề').value).toBe('Nhan đề đang sửa')

    fireEvent.click(within(dialog).getByRole('button', { name: 'Hủy' }))
    fireEvent.click(screen.getByRole('tab', { name: 'Lịch phục vụ' }))
    expect(await screen.findByRole('heading', { name: 'Cơ sở 1 · Thứ Hai' })).toBeTruthy()
  })

  it('supports mobile admin drawer navigation and focus trapping at 390px', async () => {
    vi.stubGlobal('matchMedia', query => ({
      // Simulate a 390px phone for both the reader and staff breakpoints.
      matches: Number(query.match(/max-width:\s*(\d+)px/)?.[1]) >= 390,
      addEventListener() {},
      removeEventListener() {},
    }))
    fetch.mockImplementation(async url => {
      if (url === '/api/auth/me') return jsonResponse({ user: { id: 1, name: 'Quản trị', email: 'admin@ut.edu.vn', role: 'admin' } })
      if (url === '/health') return jsonResponse({ capabilities: {} })
      if (url === '/api/admin/status') return jsonResponse({ counts: { books: 10 }, drafts: 0, audit: [] })
      if (url === '/api/admin/users') return jsonResponse([{ id: 1, name: 'Quản trị', email: 'admin@ut.edu.vn', role: 'admin', active: 1 }])
      return jsonResponse([])
    })

    render(<App />)
    await screen.findByText('Tổng quan & Giám sát dự án')

    const trigger = screen.getByRole('button', { name: 'Mở điều hướng' })
    trigger.focus()
    fireEvent.click(trigger)
    const drawer = screen.getByRole('dialog', { name: 'Điều hướng quản trị dự án' })
    fireEvent.click(within(drawer).getByRole('link', { name: 'Tài khoản người dùng' }))

    expect(await screen.findByText('admin@ut.edu.vn')).toBeTruthy()
    expect(trigger.getAttribute('aria-expanded')).toBe('false')
  })

  it('does not close Modal when dragging selection from inside modal onto backdrop, but closes on direct backdrop click', () => {
    const onClose = vi.fn()
    render(<Modal title="Hộp thoại thử" onClose={onClose}><p>Nội dung có thể bôi đen</p></Modal>)
    const dialog = screen.getByRole('dialog', { name: 'Hộp thoại thử' })
    const content = screen.getByText('Nội dung có thể bôi đen')

    fireEvent.mouseDown(content)
    fireEvent.click(dialog)
    expect(onClose).not.toHaveBeenCalled()

    fireEvent.mouseDown(dialog)
    fireEvent.click(dialog)
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('clears stale DemoLibrary error after retry succeeds and generates fallback loan keys without crypto.randomUUID', async () => {
    fetch
      .mockResolvedValueOnce(jsonResponse({ detail: 'Tạm thời lỗi tải danh mục mẫu.' }, 503))
      .mockResolvedValueOnce(jsonResponse({ books: [{ id: 1, title: 'Sách mẫu A', available: 2, reserved: false }] }))

    const { unmount } = render(<DemoLibrary enabled={true} user={{ id: 2, name: 'SV' }} sessionLoading={false} onLogin={() => {}} />)
    expect(await screen.findByRole('alert')).toHaveProperty('textContent', 'Tạm thời lỗi tải danh mục mẫu.')
    fireEvent.click(screen.getByRole('button', { name: 'Tải lại danh mục mẫu' }))
    await screen.findByText('Sách mẫu A')
    expect(screen.queryByRole('alert')).toBeNull()
    unmount()

    const origCrypto = globalThis.crypto
    vi.stubGlobal('crypto', { getRandomValues: arr => arr.fill(0xab) })
    try {
      fetch
        .mockResolvedValueOnce(jsonResponse({ loans: [{ id: 'L-1', title: 'Sách mượn LAN' }] }))
        .mockResolvedValueOnce(jsonResponse({ status: 'renewed', message: 'OK' }))
      render(<Loans user={{ id: 2 }} />)
      fireEvent.change(screen.getByLabelText('Mã truy cập thư viện'), { target: { value: 'lan-token' } })
      fireEvent.click(screen.getByRole('button', { name: 'Xem sách đang mượn' }))
      await screen.findByText('Sách mượn LAN')
      fireEvent.click(screen.getByRole('button', { name: 'Gia hạn' }))
      fireEvent.click(screen.getByRole('button', { name: 'Xác nhận gia hạn' }))
      await waitFor(() => expect(fetch).toHaveBeenCalledTimes(4))
      const renewBody = JSON.parse(fetch.mock.calls[3][1].body)
      expect(renewBody.idempotency_key).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/)
    } finally {
      vi.stubGlobal('crypto', origCrypto)
    }
  })

  it('renders italic-only text cleanly in SafeMarkdown', () => {
    const { container } = render(<SafeMarkdown text="Lưu ý: *Kiểm tra OPAC trước khi đến.*" />)
    expect(container.querySelector('em')?.textContent).toBe('Kiểm tra OPAC trước khi đến.')
  })

  it('renders inline links inside italics, bold with inner asterisks, and demo_reservation status labels', () => {
    const { container } = render(
      <>
        <SafeMarkdown text="Xem *hướng dẫn tại [OPAC](https://opacthuvien.ut.edu.vn/opac/)* và **2 * 3 = 6**" />
        <Status value="demo_reservation" />
      </>,
    )
    const italicLink = container.querySelector('em a')
    expect(italicLink?.textContent).toBe('OPAC')
    expect(italicLink?.getAttribute('href')).toBe('https://opacthuvien.ut.edu.vn/opac/')
    expect(container.querySelector('strong')?.textContent).toBe('2 * 3 = 6')
    expect(screen.getByText('Thư viện mẫu')).toBeTruthy()
  })
})

describe('Concurrency, race-condition, shelf persistence, and accessibility regressions', () => {
  it('preserves DemoLibrary HTTP 409 conflict error after background stock refresh and clears it on manual retry', async () => {
    const initialBook = { id: 2, title: 'Cơ sở dữ liệu thực hành', available: 1, reserved: false }
    const depletedBook = { id: 2, title: 'Cơ sở dữ liệu thực hành', available: 0, reserved: false }
    let getCount = 0
    fetch.mockImplementation(async (url, options) => {
      if (url === '/api/demo/reservations' && (!options?.method || options.method === 'GET')) {
        getCount++
        return jsonResponse({ books: [getCount === 1 ? initialBook : depletedBook] })
      }
      if (url === '/api/demo/reservations/2' && options?.method === 'PUT') {
        return jsonResponse({ detail: 'Sách mẫu hiện đã hết bản.' }, 409)
      }
      throw new Error(`Unexpected ${url}`)
    })

    render(<DemoLibrary enabled={true} user={{ id: 2, name: 'SV' }} sessionLoading={false} onLogin={() => {}} />)
    fireEvent.click(await screen.findByRole('button', { name: /Đăng ký mượn Cơ sở dữ liệu thực hành/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Xác nhận đăng ký' }))

    expect(await screen.findByText('Sách mẫu hiện đã hết bản.')).toBeTruthy()
    await waitFor(() => expect(getCount).toBe(2))
    expect(screen.getAllByText('Hết bản mẫu').length).toBeGreaterThanOrEqual(1)
    expect(screen.getByRole('alert').textContent).toContain('Sách mẫu hiện đã hết bản.')

    fireEvent.click(screen.getByRole('button', { name: 'Tải lại danh mục mẫu' }))
    await waitFor(() => expect(getCount).toBe(3))
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('does not fall back to duplicate POST /api/chat when an opened SSE reader fails mid-stream with NetworkError', async () => {
    const cancel = vi.fn().mockResolvedValue(undefined)
    const releaseLock = vi.fn()
    const encoder = new TextEncoder()
    let step = 0
    const reader = {
      read: vi.fn(async () => {
        if (step++ === 0) {
          return { done: false, value: encoder.encode('event: delta\ndata: {"text":"Một phần câu trả lời"}\n\n') }
        }
        throw new DOMException('Stream reset', 'NetworkError')
      }),
      cancel,
      releaseLock,
    }
    fetch.mockResolvedValueOnce({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-type': 'text/event-stream' }),
      body: { getReader: () => reader },
    })

    await expect(streamChat('Hỏi giữa chừng mất mạng', 7, undefined)).rejects.toThrow(/gián đoạn/)
    expect(fetch).toHaveBeenCalledTimes(1)
    expect(fetch.mock.calls[0][0]).toBe('/api/chat/stream')
    expect(cancel).toHaveBeenCalledTimes(1)
    expect(releaseLock).toHaveBeenCalledTimes(1)
  })

  it('aborts an active SSE delta stream via Dừng trả lời without showing an error alert and hides Dừng trả lời while loading history', async () => {
    let resolveHistory
    fetch.mockReturnValueOnce(new Promise(done => { resolveHistory = done }))
    const { unmount } = render(<ChatWindow user={{ id: 3, name: 'SV' }} conversationId={11} streaming={true} />)
    expect(screen.queryByRole('button', { name: 'Dừng trả lời' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Gửi câu hỏi' }).textContent).toContain('Gửi')
    expect(screen.getByRole('button', { name: 'Gửi câu hỏi' }).textContent).not.toContain('Đang gửi')
    await act(async () => { resolveHistory(jsonResponse({ messages: [] })) })
    unmount()

    let pushChunk
    const encoder = new TextEncoder()
    fetch.mockImplementationOnce((url, options) => {
      const body = new ReadableStream({
        start(controller) {
          pushChunk = text => controller.enqueue(encoder.encode(text))
          options.signal.addEventListener('abort', () => {
            controller.error(new DOMException('aborted', 'AbortError'))
          })
        },
      })
      return Promise.resolve({
        ok: true,
        status: 200,
        headers: new Headers({ 'content-type': 'text/event-stream' }),
        body,
      })
    })

    render(<ChatWindow user={null} streaming={true} />)
    fireEvent.change(screen.getByLabelText('Câu hỏi của bạn'), { target: { value: 'Tìm sách cấu trúc dữ liệu' } })
    fireEvent.submit(screen.getByRole('form', { name: 'Gửi câu hỏi' }))
    await act(async () => { pushChunk('event: delta\ndata: {"text":"Đang streaming..."}\n\n') })
    await waitFor(() => expect(document.querySelector('.streaming-preview')).toBeTruthy())

    fireEvent.click(screen.getByRole('button', { name: 'Dừng trả lời' }))
    await waitFor(() => expect(document.querySelector('.streaming-preview')).toBeNull())
    expect(screen.getByLabelText('Câu hỏi của bạn').value).toBe('Tìm sách cấu trúc dữ liệu')
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('keeps Catalog busy until the replacement hashchange search settles when an earlier search aborts late', async () => {
    let rejectFirst
    let resolveSecond
    fetch
      .mockImplementationOnce(() => new Promise((_, reject) => { rejectFirst = reject }))
      .mockImplementationOnce(() => new Promise(resolve => { resolveSecond = resolve }))

    history.replaceState(null, '', '#catalog')
    render(<Catalog persistHash />)
    fireEvent.change(screen.getByLabelText('Từ khóa tìm kiếm'), { target: { value: 'Python' } })
    fireEvent.click(screen.getByRole('button', { name: 'Tra cứu', exact: true }))
    expect(screen.getByRole('button', { name: /Đang tìm/ }).disabled).toBe(true)

    history.replaceState(null, '', '#catalog?q=Logistics&year_from=bad&year_to=2025')
    await act(async () => { window.dispatchEvent(new Event('hashchange')) })
    expect(fetch).toHaveBeenCalledTimes(2)
    expect(fetch.mock.calls[1][0]).not.toContain('year_from=bad')
    expect(fetch.mock.calls[1][0]).toContain('year_to=2025')

    await act(async () => { rejectFirst(new DOMException('aborted', 'AbortError')) })
    expect(screen.getByRole('button', { name: /Đang tìm/ }).disabled).toBe(true)

    await act(async () => {
      resolveSecond(jsonResponse({
        source: 'local',
        total: 1,
        items: [{ id: 21, title: 'Quản trị Logistics', url: 'https://lic.ut.edu.vn/21' }],
      }))
    })
    expect(await screen.findByText('Quản trị Logistics')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Tra cứu', exact: true }).disabled).toBe(false)
  })

  it('persists bookmarked books across remounts and syncs across tabs via storage events', async () => {
    const book = {
      id: 42,
      title: 'Nhập môn Khoa học Dữ liệu',
      author: 'Phạm D',
      year: '2025',
      kind: 'books',
      url: 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=42',
    }
    const { unmount } = render(
      <ChatMessage
        item={{ id: 10, role: 'assistant', content: 'Gợi ý sách:', books: [book], sources: [] }}
        user={null}
        onSpeak={() => {}}
        isSpeaking={false}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Lưu sách' }))
    expect(screen.getByRole('button', { name: 'Đã lưu' }).getAttribute('aria-pressed')).toBe('true')
    unmount()

    render(<Catalog />)
    const toggle = screen.getByRole('button', { name: /Tủ sách đã lưu \(1\)/ })
    fireEvent.click(toggle)
    expect(screen.getByText('Nhập môn Khoa học Dữ liệu')).toBeTruthy()

    const externalBook = { id: 99, title: 'Sách lưu từ tab khác', author: 'Trần E', year: '2026', kind: 'digital' }
    localStorage.setItem(BOOKMARKS_STORAGE_KEY, JSON.stringify([externalBook]))
    await act(async () => {
      window.dispatchEvent(new StorageEvent('storage', { key: BOOKMARKS_STORAGE_KEY }))
    })
    expect(screen.getByRole('button', { name: /Tủ sách đã lưu \(1\)/ })).toBeTruthy()
    expect(screen.getByText('Sách lưu từ tab khác')).toBeTruthy()
  })

  it('clears stale 409 modal error in IndexingReview when reloading source suggestions', async () => {
    const book = { id: 7, title: 'Sách biên mục', author: 'Tác giả A', kind: 'books', source_url: 'https://lic.ut.edu.vn/7', checked_at: '2026-11-29', published: false }
    let indexingLoads = 0
    fetch.mockImplementation(async (url, options) => {
      if (url.startsWith('/api/admin/books?')) return jsonResponse({ items: [book], total: 1, page: 1, page_size: 20 })
      if (url === '/api/admin/books/7/indexing' && (!options?.method || options.method === 'GET')) {
        indexingLoads++
        return jsonResponse({
          revision: indexingLoads === 1 ? 'a'.repeat(64) : 'b'.repeat(64),
          source_url: book.source_url,
          checked_at: '2026-11-29',
          suggestions: [{ field: 'subjects', value: 'Khoa học máy tính', source_field: 'MARC 650', checked_at: '2026-11-29' }],
        })
      }
      if (url === '/api/admin/books/7/indexing' && options?.method === 'POST') {
        return jsonResponse({ detail: 'Biểu ghi đã thay đổi ở phiên khác.' }, 409)
      }
      return jsonResponse([])
    })

    render(<Admin user={{ id: 1, role: 'admin' }} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Danh mục' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Gợi ý biên mục Sách biên mục' }))
    await screen.findByText('Khoa học máy tính')

    fireEvent.click(screen.getByRole('checkbox', { name: /Từ khóa/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Duyệt và ghép vào biểu ghi' }))
    const dialog = screen.getByRole('dialog', { name: 'Duyệt gợi ý biên mục' })
    expect(await within(dialog).findByText('Biểu ghi đã thay đổi ở phiên khác.')).toBeTruthy()

    fireEvent.click(within(dialog).getByRole('button', { name: 'Đọc lại nguồn' }))
    await waitFor(() => expect(indexingLoads).toBe(2))
    await within(dialog).findByText('Khoa học máy tính')
    expect(within(dialog).queryByRole('alert')).toBeNull()
  })

  it('prevents duplicate AuthModal and ChatMessage feedback submissions on batched clicks and exposes ARIA tabpanel in BookDetails', async () => {
    let resolveAuth
    fetch.mockReturnValueOnce(new Promise(done => { resolveAuth = done }))
    const { unmount: unmountAuth } = render(<AuthModal onClose={() => {}} onSuccess={() => {}} />)
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'reader@ut.edu.vn' } })
    fireEvent.change(screen.getByLabelText('Mật khẩu'), { target: { value: 'strong-password-123' } })
    const authForm = screen.getByLabelText('Email').closest('form')
    act(() => { fireEvent.submit(authForm); fireEvent.submit(authForm) })
    expect(fetch).toHaveBeenCalledTimes(1)
    await act(async () => { resolveAuth(jsonResponse({ user: { id: 1, name: 'SV', role: 'reader' } })) })
    unmountAuth()

    let resolveFeedback
    fetch.mockReturnValueOnce(new Promise(done => { resolveFeedback = done }))
    const { unmount: unmountMsg } = render(
      <ChatMessage
        item={{ id: 33, role: 'assistant', content: 'Trả lời mẫu', sources: [], books: [] }}
        user={{ id: 1, name: 'SV' }}
        onSpeak={() => {}}
        isSpeaking={false}
      />,
    )
    const thumbUp = screen.getByRole('button', { name: 'Câu trả lời hữu ích' })
    act(() => { fireEvent.click(thumbUp); fireEvent.click(thumbUp) })
    expect(fetch).toHaveBeenCalledTimes(2)
    await act(async () => { resolveFeedback(jsonResponse({ ok: true })) })
    unmountMsg()

    fetch.mockResolvedValueOnce(jsonResponse({
      id: 14,
      title: 'Kỹ thuật lập trình',
      author: 'Ngô F',
      year: '2025',
      kind: 'books',
      checked_at: '2026-11-29',
      url: 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=14',
    }))
    render(<BookDetails id={14} onClose={() => {}} />)
    await screen.findByText('Kỹ thuật lập trình')
    const panel = screen.getByRole('tabpanel')
    expect(panel.getAttribute('aria-labelledby')).toBe('cite-tab-apa')
    fireEvent.click(screen.getByRole('tab', { name: 'IEEE' }))
    expect(panel.getAttribute('aria-labelledby')).toBe('cite-tab-ieee')
  })

  it('clears queued pendingPrompt on session expiry so it does not auto-send to a subsequent session', async () => {
    const book = { id: 19, title: 'Sách Kỹ thuật Ô tô', author: 'Trần G', year: '2024', kind: 'books', checked_at: '2026-11-29', url: 'https://lic.ut.edu.vn/19' }
    let resolveChat
    fetch.mockImplementation(async (url, options) => {
      if (url === '/api/auth/me') return jsonResponse({ user: { id: 2, name: 'SV A', role: 'reader' } })
      if (url === '/health') return jsonResponse({ capabilities: {} })
      if (url === '/api/conversations') return jsonResponse([])
      if (url.startsWith('/api/catalog?')) return jsonResponse({ source: 'local', total: 1, items: [book] })
      if (url === '/api/catalog/19') return jsonResponse(book)
      if (url === '/api/chat' && options?.method === 'POST') return new Promise(done => { resolveChat = done })
      return jsonResponse({})
    })

    render(<App />)
    await screen.findByText('SV A')

    // Start a busy chat turn so a subsequent pendingPrompt stays queued
    fireEvent.change(screen.getByLabelText('Câu hỏi của bạn'), { target: { value: 'Đang hỏi lượt 1' } })
    fireEvent.submit(screen.getByRole('form', { name: 'Gửi câu hỏi' }))

    // Switch to Catalog, open BookDetails, and click "Hỏi trợ lý về tài liệu này" (queues pendingPrompt while busy)
    fireEvent.click(screen.getByRole('link', { name: 'Tra cứu tài liệu' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Python' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Xem chi tiết' }))
    fireEvent.click(await screen.findByRole('button', { name: /Hỏi trợ lý về tài liệu này/ }))

    // Expire session before first turn resolves -> pendingPrompt MUST be cleared
    await act(async () => { window.dispatchEvent(new Event('library-session-expired')) })
    expect(await screen.findByText(/Phiên đăng nhập đã hết hạn/)).toBeTruthy()
    await act(async () => { resolveChat?.(jsonResponse({ answer: 'ignored', status: 'answered', mode: 'faq', sources: [], books: [] })) })

    const chatPosts = fetch.mock.calls.filter(([url]) => url === '/api/chat' || url === '/api/chat/stream')
    expect(chatPosts).toHaveLength(1)
  })
})

describe('Round 2 frontend security hardening', () => {
  it('renders SafeMarkdown linearly on pathological repeated brackets without ReDoS', () => {
    const evil = '['.repeat(20000) + 'text'
    const t0 = performance.now()
    const { container } = render(<SafeMarkdown text={evil} />)
    const elapsed = performance.now() - t0
    expect(elapsed).toBeLessThan(250)
    expect(container.textContent).toContain('text')
  })

  it('escapes formula injection payloads in CirculationAdmin CSV export', async () => {
    let exportedBlob = null
    const origCreate = URL.createObjectURL
    const origRevoke = URL.revokeObjectURL
    URL.createObjectURL = vi.fn(blob => { exportedBlob = blob; return 'blob:csv-test' })
    URL.revokeObjectURL = vi.fn()
    const origClick = HTMLAnchorElement.prototype.click
    HTMLAnchorElement.prototype.click = vi.fn()
    try {
      fetch.mockResolvedValueOnce(jsonResponse({
        summary: { reserved: 1, checked_out: 0, overdue: 0, returned: 0, active: 1 },
        total: 1,
        page: 1,
        page_size: 20,
        items: [{
          id: 9,
          book_id: 3,
          user_id: 2,
          status: 'reserved',
          overdue: false,
          days_overdue: 0,
          due_date: '2026-12-30',
          returned_at: '',
          book: { title: '=HYPERLINK("https://evil.example","Click")' },
          reader: { name: ' +1+1', email: '\t@SUM(A1)' },
        }],
      }))
      render(<CirculationAdmin />)
      const exportBtn = await screen.findByRole('button', { name: /Xuất CSV/i })
      fireEvent.click(exportBtn)
      expect(exportedBlob).toBeTruthy()
      const csvText = await new Promise((resolve, reject) => {
        const reader = new FileReader()
        reader.onload = () => resolve(String(reader.result || ''))
        reader.onerror = reject
        reader.readAsText(exportedBlob)
      })
      expect(csvText).toContain('"\'=HYPERLINK(""https://evil.example"",""Click"")"')
      expect(csvText).toContain('"\' +1+1"')
      expect(csvText).toContain('"\'\t@SUM(A1)"')
    } finally {
      URL.createObjectURL = origCreate
      URL.revokeObjectURL = origRevoke
      HTMLAnchorElement.prototype.click = origClick
    }
  })

  it('renders Editorial source_url via ExternalLink and blocks unsafe javascript: schemes', async () => {
    fetch.mockResolvedValueOnce(jsonResponse({ items: [], total: 0 }))
    const { container } = render(
      <Editorial
        panel={{
          kind: 'review',
          row: {
            id: 5,
            source_title: 'Nguồn kiểm thử',
            question: 'Câu hỏi kiểm thử XSS?',
            answer: 'Nội dung trả lời.',
            source_url: 'javascript:alert(1)',
            category: 'support',
            status: 'draft',
            checked_at: '2026-04-01',
            published: false,
          },
        }}
        onClose={() => {}}
        mutate={() => {}}
        busy={false}
        error=""
        isAdmin={true}
        userId={1}
        inspect={() => {}}
      />,
    )
    await screen.findByText('Câu hỏi kiểm thử XSS?')
    const links = Array.from(container.querySelectorAll('a'))
    expect(links.some(a => (a.getAttribute('href') || '').toLowerCase().startsWith('javascript:'))).toBe(false)
  })
})
