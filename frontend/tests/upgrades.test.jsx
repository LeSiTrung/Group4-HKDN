// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import App from '../src/App.jsx'
import Account from '../src/components/Account.jsx'
import Admin from '../src/components/Admin.jsx'
import BookDetails from '../src/components/BookDetails.jsx'
import Catalog from '../src/components/Catalog.jsx'
import ChatWindow, { clearGuestSession, GUEST_CHAT_STORAGE_KEY } from '../src/components/ChatWindow.jsx'
import IndexingReview from '../src/components/IndexingReview.jsx'
import { displayDate } from '../src/components/UI.jsx'
import { quoteBookTitle, resetApiSession, streamChat } from '../src/services/chatApi.js'
import ChatMessage from '../src/components/ChatMessage.jsx'
import { SafeMarkdown } from '../src/utils/safeMarkdown.jsx'
import { formatCitation } from '../src/utils/citations.js'
import { clearBookmarks, getBookmarks, toggleBookmark } from '../src/utils/bookmarks.js'

const jsonResponse = (value, status = 200) => ({ ok: status < 400, status, json: async () => value })

function sseResponse(frames) {
  const encoder = new TextEncoder()
  const body = new ReadableStream({
    start(controller) {
      for (const frame of frames) {
        controller.enqueue(encoder.encode(frame))
      }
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
  location.hash = ''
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

describe('SafeMarkdown XSS safety and formatting', () => {
  it('renders headings, bold, italic, lists, inline code, and safe https links', () => {
    const md = [
      '### Hướng dẫn nhanh',
      'Mở **OPAC** tại [Thư viện UTH](https://opacthuvien.ut.edu.vn/opac/) và dùng `Python` *cơ bản*.',
      '- Bước một',
      '- Bước hai',
      '1. Đăng nhập',
      '2. Gia hạn',
    ].join('\n')
    const { container } = render(<SafeMarkdown text={md} />)
    expect(container.querySelector('h4').textContent).toBe('Hướng dẫn nhanh')
    expect(container.querySelector('strong').textContent).toBe('OPAC')
    expect(container.querySelector('em').textContent).toBe('cơ bản')
    expect(container.querySelector('code').textContent).toBe('Python')
    expect(container.querySelectorAll('ul li')).toHaveLength(2)
    expect(container.querySelectorAll('ol li')).toHaveLength(2)
    const link = screen.getByRole('link', { name: 'Thư viện UTH' })
    expect(link.href).toBe('https://opacthuvien.ut.edu.vn/opac/')
    expect(link.rel).toContain('noopener')
  })

  it('neutralizes HTML injection and javascript/data URLs as literal text', () => {
    const payload = '<script>alert(1)</script><img src=x onerror=alert(2)> [click](javascript:alert(3)) [bad](data:text/html,hi)'
    const { container } = render(<SafeMarkdown text={payload} />)
    expect(container.querySelector('script, img, a')).toBeNull()
    expect(container.textContent).toContain('<script>alert(1)</script>')
    expect(container.textContent).toContain('[click](javascript:alert(3))')
  })

  it('renders fenced code blocks safely as plain text without executing HTML', () => {
    const md = 'Ví dụ:\n```python\nprint("<script>x</script>")\n```'
    const { container } = render(<SafeMarkdown text={md} />)
    const pre = container.querySelector('pre.md-pre code')
    expect(pre).toBeTruthy()
    expect(pre.textContent).toBe('print("<script>x</script>")')
    expect(container.querySelector('script')).toBeNull()
  })
})

describe('Academic citation generator (APA 7, IEEE, BibTeX)', () => {
  const sampleBook = {
    id: 42,
    title: 'Giáo trình lập trình Python',
    author: 'Nguyễn Văn An; Trần Thị Bình',
    year: '2024',
    kind: 'books',
    url: 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=42',
  }

  it('formats APA 7, IEEE, and BibTeX accurately with zero missing fields', () => {
    const apa = formatCitation(sampleBook, 'apa')
    expect(apa.missingFields).toEqual([])
    expect(apa.text).toContain('Nguyễn Văn An & Trần Thị Bình. (2024). Giáo trình lập trình Python.')
    expect(apa.text).toContain(sampleBook.url)

    const ieee = formatCitation(sampleBook, 'ieee')
    expect(ieee.text).toContain('Nguyễn Văn An, Trần Thị Bình, "Giáo trình lập trình Python,"')
    expect(ieee.text).toContain('2024.')

    const bib = formatCitation(sampleBook, 'bibtex')
    expect(bib.text).toContain('@book{an2024_42,')
    expect(bib.text).toContain('author = {Nguyễn Văn An and Trần Thị Bình}')
    expect(bib.text).toContain('year = {2024}')
  })

  it.each([
    ['TS. Nguyễn Văn Hinh (Chủ biên); ThS. Đặng Thị Bích Hoài, ThS. Nguyễn Thị Hồng Thu', 'Nguyễn Văn Hinh, Đặng Thị Bích Hoài & Nguyễn Thị Hồng Thu'],
    ['Lê Tùng; GVHD. ThS. Nguyễn Hữu Vĩnh San', 'Lê Tùng'],
    ['Al Ries; Hoài Thanh, Mai Nga (dịch)', 'Al Ries'],
    ['Hà Vũ Hiển (dịch)', 'Hà Vũ Hiển'],
    ['Jurafsky, Martin', 'Jurafsky, Martin'],
    ['PGS. TS. Điện trưởng Nguyễn Hữu Khương', 'Nguyễn Hữu Khương'],
  ])('cites the writers of "%s"', (author, cited) => {
    expect(formatCitation({ ...sampleBook, title: 'Sách A : Tập 1', author }, 'apa').text).toContain(`${cited}. (2024). Sách A: Tập 1. Thư viện`)
  })

  it('reports missing author and year honestly without inventing metadata', () => {
    const minimal = { id: 9, title: 'Tài liệu không rõ năm', kind: 'digital' }
    const apa = formatCitation(minimal, 'apa')
    expect(apa.missingFields).toEqual(['tác giả', 'năm xuất bản'])
    expect(apa.text).toContain('(n.d.)')
    const bib = formatCitation(minimal, 'bibtex')
    expect(bib.text).toContain('@misc{')
    expect(bib.text).not.toContain('author =')
  })
})

describe('Bookmarks and BookDetails enhancements', () => {
  it('stores, toggles, and clears bookmarks cleanly', () => {
    expect(getBookmarks()).toEqual([])
    const first = toggleBookmark({ id: 5, title: 'Sách A', author: 'Tác giả A', year: '2023' })
    expect(first.saved).toBe(true)
    expect(getBookmarks()).toHaveLength(1)
    const second = toggleBookmark({ id: 5, title: 'Sách A' })
    expect(second.saved).toBe(false)
    expect(getBookmarks()).toEqual([])
    toggleBookmark({ id: 6, title: 'Sách B' })
    expect(clearBookmarks()).toEqual([])
  })

  it('renders citation switcher, bookmark button, and in-app related book details navigation', async () => {
    const book = {
      id: 7,
      title: 'Kỹ thuật phần mềm hiện đại',
      author: 'Lê Minh',
      year: '2025',
      kind: 'books',
      checked_at: '2026-11-10',
      url: 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=7',
      related: [{ id: 8, title: 'Kiểm thử phần mềm', author: 'Lê Minh', year: '2024', url: 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=8' }],
    }
    fetch.mockResolvedValueOnce(jsonResponse(book))
    const onSelectBook = vi.fn()
    const onAskAssistant = vi.fn()
    render(<BookDetails id={7} onClose={() => {}} onSelectBook={onSelectBook} onAskAssistant={onAskAssistant} />)
    await screen.findByText('Kỹ thuật phần mềm hiện đại')
    expect(screen.getByText(/Lê Minh\. \(2025\)/)).toBeTruthy()
    fireEvent.click(screen.getByRole('tab', { name: 'BibTeX' }))
    expect(screen.getByText(/@book\{minh2025_7/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Lưu vào tủ sách' }))
    expect(screen.getByRole('button', { name: 'Đã lưu vào tủ sách' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Xem chi tiết' }))
    expect(onSelectBook).toHaveBeenCalledWith(8)
    fireEvent.click(screen.getByRole('button', { name: /Hỏi trợ lý về tài liệu này/ }))
    expect(onAskAssistant).toHaveBeenCalledWith(book)
  })
})

describe('SSE streaming, fallback, user abort, and guest persistence', () => {
  it('consumes SSE status/delta/done events in ChatWindow when streaming is enabled', async () => {
    fetch.mockResolvedValueOnce(sseResponse([
      'event: status\ndata: {"stage":"retrieving","label":"Đang tra cứu danh mục..."}\n\n',
      'event: delta\ndata: {"text":"Đang tổng hợp "}\n\n',
      'event: done\ndata: {"answer":"Kết quả **Python** đã sẵn sàng.","status":"answered","mode":"rag","sources":[],"books":[],"suggestions":["Xem thêm sách"],"conversation_id":null}\n\n',
    ]))
    render(<ChatWindow user={null} streaming={true} />)
    fireEvent.change(screen.getByLabelText('Câu hỏi của bạn'), { target: { value: 'Tìm sách Python' } })
    fireEvent.submit(screen.getByRole('form', { name: 'Gửi câu hỏi' }))
    expect(await screen.findByText('Python')).toBeTruthy()
    expect(fetch.mock.calls[0][0]).toBe('/api/chat/stream')
    expect(screen.getByRole('button', { name: /Xem thêm sách/ })).toBeTruthy()
  })

  it('transparently falls back from /api/chat/stream 404 to POST /api/chat', async () => {
    fetch
      .mockResolvedValueOnce(jsonResponse({ detail: 'Not Found' }, 404))
      .mockResolvedValueOnce(jsonResponse({ answer: 'Phản hồi dự phòng.', status: 'answered', mode: 'faq', sources: [], books: [], suggestions: [] }))
    const result = await streamChat('Giờ mở cửa?', null, [])
    expect(result.answer).toBe('Phản hồi dự phòng.')
    expect(fetch.mock.calls[0][0]).toBe('/api/chat/stream')
    expect(fetch.mock.calls[1][0]).toBe('/api/chat')
  })

  it('aborts an in-flight chat request cleanly when clicking Dừng trả lời', async () => {
    fetch.mockImplementationOnce((url, options) => new Promise((resolve, reject) => {
      options.signal.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')))
    }))
    render(<ChatWindow user={null} />)
    fireEvent.change(screen.getByLabelText('Câu hỏi của bạn'), { target: { value: 'Câu hỏi bị dừng' } })
    fireEvent.submit(screen.getByRole('form', { name: 'Gửi câu hỏi' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Dừng trả lời' }))
    await waitFor(() => expect(screen.getByLabelText('Câu hỏi của bạn').value).toBe('Câu hỏi bị dừng'))
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('restores bounded guest quotations with their review', () => {
    sessionStorage.setItem(GUEST_CHAT_STORAGE_KEY, JSON.stringify({ messages: [{
      role: 'assistant', content: 'Trả lời', mode: 'faq', status: 'answered',
      sources: [{ title: 'Trang gốc', excerpt: 'a'.repeat(1100), review: 'reviewed_public' }],
    }] }))
    const { container } = render(<ChatWindow user={null} persistGuest />)
    expect(container.querySelector('blockquote').textContent).toBe('a'.repeat(1000))
    expect(screen.getByText('Nhóm đã đối chiếu với trang công khai.')).toBeTruthy()
    clearGuestSession()
  })

  it('persists guest chat messages in sessionStorage across reload when persistGuest is enabled', async () => {
    fetch.mockResolvedValueOnce(jsonResponse({ answer: 'Đã lưu tạm phiên khách.', status: 'answered', mode: 'faq', sources: [], books: [], suggestions: [] }))
    const { unmount } = render(<ChatWindow user={null} persistGuest />)
    fireEvent.change(screen.getByLabelText('Câu hỏi của bạn'), { target: { value: 'Xin chào thư viện' } })
    fireEvent.submit(screen.getByRole('form', { name: 'Gửi câu hỏi' }))
    await screen.findByText('Đã lưu tạm phiên khách.')
    await waitFor(() => expect(sessionStorage.getItem(GUEST_CHAT_STORAGE_KEY)).toContain('Đã lưu tạm phiên khách.'))
    unmount()
    render(<ChatWindow user={null} persistGuest />)
    expect(screen.getByText('Đã lưu tạm phiên khách.')).toBeTruthy()
    clearGuestSession()
    expect(sessionStorage.getItem(GUEST_CHAT_STORAGE_KEY)).toBeNull()
  })
})

describe('Audited bug fixes, Dark Theme, and Admin Dashboard', () => {
  it('guards displayDate against malformed date strings', () => {
    expect(displayDate('not-a-valid-date')).toBe('Chưa cập nhật')
    expect(displayDate('')).toBe('Chưa cập nhật')
  })

  it('isolates Account page errors from the Delete Account modal', async () => {
    fetch.mockResolvedValueOnce(jsonResponse({ detail: 'Mật khẩu hiện tại không đúng.' }, 400))
    render(<Account user={{ id: 1, name: 'Sinh viên', email: 'sv@ut.edu.vn', role: 'reader' }} onLogout={() => {}} onDeleted={() => {}} />)
    fireEvent.change(screen.getByLabelText('Mật khẩu hiện tại'), { target: { value: 'wrong-password-123' } })
    fireEvent.change(screen.getByLabelText('Mật khẩu mới'), { target: { value: 'new-strong-password' } })
    fireEvent.click(screen.getByRole('button', { name: 'Cập nhật mật khẩu' }))
    await screen.findByText('Mật khẩu hiện tại không đúng.')
    fireEvent.click(screen.getByRole('button', { name: 'Xóa tài khoản của tôi' }))
    const dialog = screen.getByRole('dialog', { name: 'Xóa vĩnh viễn tài khoản?' })
    expect(within(dialog).queryByText('Mật khẩu hiện tại không đúng.')).toBeNull()
  })

  it('does not show empty-match semantic text when Catalog has results, and supports sort/year filters', async () => {
    fetch.mockResolvedValueOnce(jsonResponse({
      source: 'local',
      total: 1,
      items: [{ id: 1, title: 'Giáo trình Python', year: '2024', url: 'https://lic.ut.edu.vn/1' }],
      semantic_status: 'preparing',
    })).mockResolvedValueOnce(jsonResponse({
      source: 'local',
      total: 1,
      items: [{ id: 1, title: 'Giáo trình Python', year: '2024', url: 'https://lic.ut.edu.vn/1' }],
    })).mockResolvedValueOnce(jsonResponse({
      source: 'local',
      total: 1,
      page: 1,
      items: [{ id: 2, title: 'Giáo trình Python cũ hơn', year: '2019', url: 'https://lic.ut.edu.vn/2' }],
    }))
    render(<Catalog />)
    fireEvent.change(screen.getByLabelText('Từ khóa tìm kiếm'), { target: { value: 'Python' } })
    fireEvent.change(screen.getByLabelText('Từ năm'), { target: { value: '2020' } })
    fireEvent.click(screen.getByRole('button', { name: 'Tra cứu', exact: true }))
    await screen.findByText('Giáo trình Python')
    expect(screen.queryByText(/Danh mục chưa có kết quả khớp từ khóa/)).toBeNull()
    expect(fetch.mock.calls[0][0]).toContain('year_from=2020')
    fireEvent.change(screen.getByLabelText('Sắp xếp nhanh kết quả'), { target: { value: 'year_desc' } })
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2))
    expect(fetch.mock.calls[1][0]).toContain('sort=year_desc')
    expect(fetch.mock.calls[1][0]).toContain('year_from=2020')
    await waitFor(() => expect(screen.getByRole('button', { name: 'Xóa bộ lọc' }).disabled).toBe(false))
    fireEvent.click(screen.getByRole('button', { name: 'Xóa bộ lọc' }))
    await screen.findByText('Giáo trình Python cũ hơn')
    expect(screen.getByLabelText('Từ khóa tìm kiếm').value).toBe('Python')
    const resetParams = new URL(fetch.mock.calls[2][0], location.href).searchParams
    expect(Object.fromEntries(resetParams)).toMatchObject({ q: 'Python', page: '1' })
    expect(resetParams.has('sort')).toBe(false)
    expect(resetParams.has('year_from')).toBe(false)
    expect(screen.queryByRole('button', { name: 'Xóa bộ lọc' })).toBeNull()
  })

  it('aborts SpeechRecognition when switching conversations', async () => {
    const abort = vi.fn()
    vi.stubGlobal('SpeechRecognition', class {
      start() {}
      abort() { abort() }
      stop() {}
    })
    fetch.mockResolvedValue(jsonResponse({ messages: [] }))
    const { rerender } = render(<ChatWindow user={{ id: 1, name: 'SV' }} conversationId={1} />)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Nhập bằng giọng nói' }).disabled).toBe(false))
    fireEvent.click(screen.getByRole('button', { name: 'Nhập bằng giọng nói' }))
    rerender(<ChatWindow user={{ id: 1, name: 'SV' }} conversationId={2} />)
    expect(abort).toHaveBeenCalledTimes(1)
  })

  it('does not call the loan service offline before the first health reply', async () => {
    let answer
    fetch.mockImplementation(url => {
      if (url === '/health') return new Promise(resolve => { answer = resolve })
      return Promise.resolve(jsonResponse({ detail: 'Guest' }, 401))
    })
    window.location.hash = '#loans'
    render(<App />)
    expect(await screen.findByText('Đang tải sách đang mượn…')).toBeTruthy()
    expect(screen.getByText('Đang kết nối')).toBeTruthy()
    expect(screen.queryByText(/chưa được kết nối/)).toBeNull()
    await act(async () => answer(jsonResponse({ capabilities: { circulation: true } })))
    expect(await screen.findByText('Đã kết nối')).toBeTruthy()
    expect(screen.queryByText(/chưa được kết nối/)).toBeNull()
    window.location.hash = ''
  })

  it('toggles Light/Dark theme, updates document.title, and recovers health on online event', async () => {
    let healthCalls = 0
    fetch.mockImplementation(async url => {
      if (url === '/api/auth/me') return jsonResponse({ detail: 'Guest' }, 401)
      if (url === '/health') {
        healthCalls++
        if (healthCalls === 1) throw new TypeError('offline')
        return jsonResponse({ capabilities: {} })
      }
      throw new Error(`Unexpected ${url}`)
    })
    render(<App />)
    await screen.findByText('Chưa kết nối')
    expect(document.title).toBe('Thư viện UTH · Trợ lý thư viện')

    const themeBtn = screen.getByRole('button', { name: /Chuyển giao diện/ })
    fireEvent.click(themeBtn)
    expect(document.documentElement.dataset.theme).toBe('light')
    fireEvent.click(themeBtn)
    expect(document.documentElement.dataset.theme).toBe('dark')

    await act(async () => { window.dispatchEvent(new Event('online')) })
    await screen.findByText('Đã kết nối')
  })

  it('renders KPI cards, health indicators, runtime metrics, and audit log in Admin Status tab', async () => {
    const statusPayload = {
      counts: { users: 120, conversations: 450, messages: 1800, knowledge: 34, feedback: 15, books: 27969 },
      drafts: 2,
      vectors: { ready: true, configured: true },
      llm: { provider: 'ollama', model: 'qwen3:1.7b', configured: true },
      library: { configured: false },
      channels: { messenger: true, zalo: false },
      runtime: { uptime_seconds: 3720, requests_total: 920, errors_5xx: 0 },
      audit: [{ id: 1, created_at: '2026-11-26T05:00:00Z', actor_id: 1, action: 'knowledge.update', target: '12' }],
    }
    fetch.mockImplementation(async url => jsonResponse(url.includes('/admin/status') ? statusPayload : []))
    render(<Admin user={{ id: 1, role: 'admin' }} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Hệ thống' }))
    expect(await screen.findByText('27.969')).toBeTruthy()
    expect(screen.getByText('Bản nháp chờ duyệt')).toBeTruthy()
    expect(screen.getByText('Tổng tài khoản').closest('.kpi-card').textContent).toContain('120')
    expect(screen.getByText(/1g 2p/)).toBeTruthy()
    expect(screen.getByText('knowledge.update')).toBeTruthy()
    expect(screen.getByText('Xem dữ liệu kỹ thuật (JSON)')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Làm mới' }))
    await waitFor(() => expect(fetch.mock.calls.some(([url]) => url === '/api/admin/status?refresh=true')).toBe(true))
  })

  it('displays Embedding INT8 ONNX, compact chunks, vector points, indexed books, schema version, and inline AI check result', async () => {
    const statusPayload = {
      counts: { users: 50, conversations: 200, messages: 900, knowledge: 34, feedback: 10, books: 27969 },
      drafts: 0,
      vectors: {
        configured: true,
        ready: true,
        model: 'local/uth-minilm-2026-11-26',
        quantization: 'int8',
        compact_book_chunks: true,
        model_file: 'model_quantized.onnx',
        local_export: true,
        error: null,
        namespaces: {
          knowledge: { sources: 34, chunks: 68, ready: true },
          books: { sources: 27969, chunks: 31200, ready: true },
        },
      },
      llm: { provider: 'ollama', model: 'qwen3:1.7b', configured: true },
      library: { configured: false },
      channels: { messenger: false, zalo: false },
      runtime: {
        uptime_seconds: 7320,
        resources: { cpus: 4, load_1m: 1.7, disk_free: 1073741824, disk_total: 21474836480 },
        requests_total: 1540,
        avg_latency_ms: 42.6,
        errors_5xx: 0,
      },
      database: { engine: 'postgresql', indexed_books: 27969, schema_version: '0010_fee_payments' },
      audit: [],
    }
    const aiCheckResult = {
      provider: 'ollama',
      model: 'qwen3:1.7b',
      configured: true,
      ready: true,
      reachable: true,
      model_available: true,
      error: null,
      check: 'model_catalog',
    }
    fetch.mockImplementation(async url => {
      if (url.includes('/admin/status')) return jsonResponse(statusPayload)
      if (url.includes('/admin/ai/check')) return jsonResponse(aiCheckResult)
      return jsonResponse([])
    })
    render(<Admin user={{ id: 1, role: 'admin' }} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Hệ thống' }))

    // Embedding & Vector Search showcase card
    expect(await screen.findByText('Embedding & Tìm kiếm ngữ nghĩa')).toBeTruthy()
    expect(screen.getByText('4 vCPU')).toBeTruthy()
    expect(screen.getByText('1 / 20 GiB')).toBeTruthy()
    expect(screen.getByText(/Ổ dữ liệu còn dưới 20%/)).toBeTruthy()
    const modelLabel = screen.getByText('UTH MiniLM (2026-11-26)')
    expect(modelLabel.getAttribute('title')).toBe('local/uth-minilm-2026-11-26')
    expect(screen.getByText('INT8 ONNX')).toBeTruthy()
    expect(screen.getByText('Phân đoạn gọn: Bật')).toBeTruthy()
    expect(screen.getByText('model_quantized.onnx')).toBeTruthy()
    expect(screen.getByText('31.268')).toBeTruthy()
    expect(screen.getByText(/31\.200 điểm vector/)).toBeTruthy()

    // Search & database card
    expect(screen.getByText('Tìm kiếm & cơ sở dữ liệu')).toBeTruthy()
    expect(screen.getByText('0010_fee_payments')).toBeTruthy()
    expect(screen.getByText('42.6 ms')).toBeTruthy()
    expect(screen.getAllByText('27.969').length).toBeGreaterThanOrEqual(2)

    // Interactive inline AI model check card (raw JSON hidden until expanded)
    fireEvent.click(screen.getByRole('button', { name: 'Kiểm tra mô hình' }))
    const checkCard = await screen.findByRole('status')
    expect(within(checkCard).getByText('ollama · qwen3:1.7b')).toBeTruthy()
    expect(within(checkCard).getByText('Mô hình đã có trên máy chủ')).toBeTruthy()
    expect(within(checkCard).queryByText(/"model_catalog"/)).toBeNull()

    const details = checkCard.querySelector('details')
    details.open = true
    fireEvent(details, new Event('toggle'))
    expect(await within(checkCard).findByText(/"model_catalog"/)).toBeTruthy()
  })

  it('renders FP32 ONNX pill and inline AI error badge cleanly', async () => {
    const statusPayload = {
      counts: { users: 5, conversations: 10, messages: 20, knowledge: 12, feedback: 1, books: 100 },
      drafts: 1,
      vectors: {
        configured: true,
        ready: false,
        model: 'local/uth-minilm-fp32',
        quantization: 'fp32',
        compact_book_chunks: false,
        model_file: 'model.onnx',
        error: 'IndexBusy',
        namespaces: {},
      },
      llm: { provider: 'ollama', model: 'qwen3:1.7b', configured: true },
      library: { configured: false },
      channels: { messenger: false, zalo: false },
      runtime: {
        uptime_seconds: 45,
        requests_total: 12,
        avg_latency_ms: 8.5,
        errors_5xx: 2,
      },
      audit: [],
    }
    const aiCheckError = {
      provider: 'ollama',
      model: 'qwen3:1.7b',
      configured: true,
      ready: false,
      reachable: false,
      model_available: false,
      error: 'model_unreachable',
      check: 'model_catalog',
    }
    fetch.mockImplementation(async url => {
      if (url.includes('/admin/status')) return jsonResponse(statusPayload)
      if (url.includes('/admin/ai/check')) return jsonResponse(aiCheckError)
      return jsonResponse([])
    })
    render(<Admin user={{ id: 1, role: 'admin' }} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Hệ thống' }))

    expect(await screen.findByText('FP32 ONNX')).toBeTruthy()
    expect(screen.getByText('Phân đoạn gọn: Tắt')).toBeTruthy()
    expect(screen.getByText(/Lỗi chỉ mục: IndexBusy/)).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Kiểm tra mô hình' }))
    const checkCard = await screen.findByRole('status')
    expect(within(checkCard).getByText('Chưa sẵn sàng')).toBeTruthy()
    expect(within(checkCard).getByText('Chưa kết nối được máy chủ mô hình.')).toBeTruthy()
    expect(within(checkCard).getByText('model_unreachable')).toBeTruthy()
  })

  it('shows side-by-side comparison and Select All toggle in IndexingReview', async () => {
    fetch.mockResolvedValueOnce(jsonResponse({
      revision: 'a'.repeat(64),
      source_url: 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=5',
      checked_at: '2026-11-10',
      suggestions: [
        { field: 'subjects', value: 'Logistics; Chuỗi cung ứng', source_field: 'MARC 650', checked_at: '2026-11-10' },
        { field: 'summary', value: 'Giáo trình tổng quan logistics.', source_field: 'MARC 520', checked_at: '2026-11-10' },
      ],
    }))
    render(
      <IndexingReview
        book={{ id: 5, title: 'Quản trị chuỗi cung ứng', subjects: 'Vận tải', description: '' }}
        busy={false}
        onMutate={vi.fn().mockResolvedValue(true)}
        onClose={() => {}}
      />,
    )
    await screen.findByText('Logistics; Chuỗi cung ứng')
    expect(screen.getByText('Vận tải')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Chọn tất cả' }))
    expect(screen.getByRole('button', { name: 'Duyệt và ghép vào biểu ghi' }).disabled).toBe(false)
    expect(screen.getByRole('button', { name: 'Bỏ chọn tất cả' })).toBeTruthy()
  })

  it('quotes book titles safely with guillemets when titles contain double quotes', () => {
    expect(quoteBookTitle('Sách Python')).toBe('"Sách Python"')
    expect(quoteBookTitle('Dự án "Xây dựng mới"')).toBe('«Dự án "Xây dựng mới"»')
    expect(quoteBookTitle('«Trích dẫn» "kép"')).toBe('«Trích dẫn "kép"»')
  })

  it('dispatches session expiry on SSE 401 and preserves error code on SSE 409 conflict', async () => {
    const expired = vi.fn()
    window.addEventListener('library-session-expired', expired)
    try {
      fetch.mockResolvedValueOnce(sseResponse([
        'event: error\ndata: {"status":401,"detail":"Phiên đăng nhập đã hết hạn."}\n\n',
      ]))
      await expect(streamChat('Xin chào', 1, undefined)).rejects.toMatchObject({ status: 401 })
      expect(expired).toHaveBeenCalledTimes(1)

      fetch.mockResolvedValueOnce(sseResponse([
        'event: error\ndata: {"status":409,"code":"chat_history_changed","detail":"Cuộc trò chuyện vừa thay đổi ở tab khác."}\n\n',
      ]))
      await expect(streamChat('Tiếp tục', 1, undefined)).rejects.toMatchObject({ status: 409, code: 'chat_history_changed' })
    } finally {
      window.removeEventListener('library-session-expired', expired)
    }
  })

  it('shows an error instead of falsely reporting copied when clipboard APIs are unavailable', async () => {
    const origClipboard = navigator.clipboard
    const origExec = document.execCommand
    Object.defineProperty(navigator, 'clipboard', { value: undefined, configurable: true })
    document.execCommand = undefined
    try {
      render(
        <ChatMessage
          item={{ id: 1, role: 'assistant', content: 'Nội dung thử nghiệm', sources: [], books: [] }}
          user={null}
          onSpeak={() => {}}
          isSpeaking={false}
        />,
      )
      fireEvent.click(screen.getByRole('button', { name: 'Sao chép' }))
      expect(await screen.findByText(/Không sao chép được câu trả lời/)).toBeTruthy()
      expect(screen.queryByText('Đã sao chép')).toBeNull()
    } finally {
      Object.defineProperty(navigator, 'clipboard', { value: origClipboard, configurable: true })
      document.execCommand = origExec
    }
  })

  it('sends server-side published/kind filters in BookAdmin and renders job imported counts', async () => {
    fetch.mockImplementation(async url => {
      if (url.includes('/admin/books')) {
        return jsonResponse({ items: [], total: 0, page: 1, page_size: 20 })
      }
      if (url.includes('/admin/jobs')) {
        return jsonResponse([{ id: 7, url: 'https://lic.ut.edu.vn/', status: 'done', imported: 4, created_at: '2026-11-29T00:00:00Z' }])
      }
      return jsonResponse([])
    })
    render(<Admin user={{ id: 1, role: 'admin' }} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Danh mục' }))
    await screen.findByText('Trang 1 / 1')
    expect(fetch.mock.calls.at(-1)[0]).toBe('/api/admin/books?page=1&page_size=20')

    fireEvent.click(screen.getByRole('button', { name: 'Đang công bố' }))
    await waitFor(() => expect(fetch.mock.calls.at(-1)[0]).toBe('/api/admin/books?page=1&page_size=20&published=published'))

    fireEvent.click(screen.getByRole('button', { name: 'Chỉ tài liệu số' }))
    await waitFor(() => expect(fetch.mock.calls.at(-1)[0]).toBe('/api/admin/books?page=1&page_size=20&kind=digital&published=published'))

    fireEvent.click(screen.getByRole('tab', { name: 'Thu thập dữ liệu' }))
    expect(await screen.findByText(/4 bản nháp/)).toBeTruthy()
  })

  it('forwards exact book_id from book card follow-up chips to /api/chat/stream', async () => {
    const onFollowUp = vi.fn()
    const { unmount } = render(
      <ChatMessage
        item={{
          id: 2,
          role: 'assistant',
          content: 'Mình tìm thấy nhiều biểu ghi.',
          books: [
            { id: 186, title: 'Sách trùng tên', author: 'Văn Duy; ThS. Hạnh', year: '2024', kind: 'books', url: 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=186' },
            { id: 2256, title: 'Sách trùng tên', author: 'Văn Duy', year: '2024', kind: 'digital', url: 'https://thuvienso.ut.edu.vn/items/2256' },
          ],
          sources: [],
        }}
        user={null}
        onSpeak={() => {}}
        onFollowUp={onFollowUp}
        isSpeaking={false}
      />,
    )
    fireEvent.click(screen.getAllByRole('button', { name: 'Tóm tắt nội dung' })[1])
    expect(onFollowUp).toHaveBeenLastCalledWith('Tóm tắt nội dung tài liệu "Sách trùng tên"', 2256)
    // Digital book (2256) hides "Kiểm tra tình trạng mượn", print book (186) keeps it
    const availButtons = screen.getAllByRole('button', { name: 'Kiểm tra tình trạng mượn' })
    expect(availButtons).toHaveLength(1)
    fireEvent.click(availButtons[0])
    expect(onFollowUp).toHaveBeenLastCalledWith('Kiểm tra tình trạng mượn của "Sách trùng tên"', 186)
    unmount()

    // Hide "Tóm tắt nội dung" chip when book.has_summary is false and hide availability chip on digital docs
    const { unmount: unmountSummary } = render(
      <ChatMessage
        item={{
          id: 3,
          role: 'assistant',
          content: 'Mở OPAC để tra cứu.\n\nTruy cập trực tiếp: [OPAC Thư viện UTH](https://opacthuvien.ut.edu.vn/opac/)',
          books: [
            { id: 10, title: 'Sách có tóm tắt', kind: 'books', has_summary: true, url: 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=10' },
            { id: 11, title: 'Sách không có tóm tắt', kind: 'digital', has_summary: false, url: 'https://thuvienso.ut.edu.vn/items/11' },
          ],
          sources: [],
        }}
        user={null}
        onSpeak={() => {}}
        onFollowUp={onFollowUp}
        isSpeaking={false}
      />,
    )
    expect(screen.getAllByRole('button', { name: 'Tóm tắt nội dung' })).toHaveLength(1)
    expect(screen.getAllByRole('button', { name: 'Kiểm tra tình trạng mượn' })).toHaveLength(1)
    const opacLink = screen.getByRole('link', { name: 'OPAC Thư viện UTH' })
    expect(opacLink.getAttribute('href')).toBe('https://opacthuvien.ut.edu.vn/opac/')
    unmountSummary()

    fetch.mockResolvedValueOnce(sseResponse([
      'event: done\ndata: {"answer":"OK","status":"answered","mode":"catalog","sources":[],"books":[],"suggestions":[],"conversation_id":null}\n\n',
    ]))
    await streamChat('Tóm tắt nội dung tài liệu "Sách trùng tên"', null, [], { bookId: 2256 })
    const sentBody = JSON.parse(fetch.mock.calls.at(-1)[1].body)
    expect(sentBody.book_id).toBe(2256)
  })

  it('isolates the admin portal from reader features and lands on the project monitoring dashboard', async () => {
    window.location.hash = '#chat'
    fetch.mockImplementation(async url => {
      if (url === '/api/auth/me') {
        return jsonResponse({ user: { id: 1, name: 'Quản trị viên', email: 'admin@ut.edu.vn', role: 'admin' } })
      }
      if (url === '/health') {
        return jsonResponse({ status: 'ok', version: '1.0.0', knowledge_count: 34, capabilities: { vectors: { ready: true }, llm_provider: 'ollama' } })
      }
      if (url === '/api/admin/status') {
        return jsonResponse({
          counts: { books: 27969, knowledge: 34, users: 4, conversations: 12, messages: 24, feedback: 5 },
          drafts: 0,
          vectors: { configured: true, ready: true, model: 'local/uth-minilm-abc', quantization: 'int8', namespaces: { knowledge: { sources: 34, chunks: 160, ready: true }, books: { sources: 27969, chunks: 74378, ready: true } } },
          llm: { provider: 'ollama', model: 'qwen3:1.7b', configured: true },
          library: { configured: false },
          channels: { messenger: false, zalo: false },
          audit: [],
          runtime: { uptime_seconds: 120, requests_total: 40, errors_5xx: 0, avg_latency_ms: 12.5 },
          overview: {
            catalog: { total: 27969, published: 27969, drafts: 0, print_books: 14912, digital_books: 13057, marc_enriched: 7872, latest_checked_at: '2026-11-29' },
            knowledge: { total: 34, published: 34, drafts: 0, verified: 4, reviewed_public: 26, needs_confirmation: 4 },
            chatbot: { assistant_messages: 12, messages_24h: 8, messages_7d: 12, by_mode: { catalog: 7, faq: 5 }, by_status: { answered: 11, clarify: 1 }, feedback_positive: 4, feedback_negative: 1 },
            operations: { users_total: 4, users_active: 4, admins_count: 1, active_sessions: 2, jobs_total: 1, jobs_running: 0, jobs_failed: 0, schedules_count: 3, renewals_total: 0, renewals_pending: 0 },
          },
        })
      }
      if (url === '/api/admin/users') {
        return jsonResponse([
          { id: 1, name: 'Quản trị viên', email: 'admin@ut.edu.vn', role: 'admin', active: 1, created_at: '2026-11-29T00:00:00Z' },
          { id: 2, name: 'Nguyễn Việt Dũng', email: 'dung@ut.edu.vn', role: 'reader', active: 1, created_at: '2026-11-29T04:00:00Z' },
        ])
      }
      return jsonResponse([])
    })

    render(<App />)

    // Automatically lands on Admin monitoring dashboard with project analytics
    expect(await screen.findByText('Hoạt động & Chất lượng Chatbot')).toBeTruthy()
    expect(screen.getByText('Chất lượng dữ liệu & Vận hành')).toBeTruthy()
    expect(screen.getByText('Hài lòng 80%')).toBeTruthy()

    // ZERO reader features in admin shell
    expect(screen.queryByRole('button', { name: /Cuộc trò chuyện mới/ })).toBeNull()
    expect(screen.queryByRole('link', { name: 'Trợ lý thư viện' })).toBeNull()
    expect(screen.queryByRole('link', { name: 'Tra cứu tài liệu' })).toBeNull()
    expect(screen.queryByRole('link', { name: 'Sách đang mượn' })).toBeNull()
    expect(screen.queryByText('TRÒ CHUYỆN GẦN ĐÂY')).toBeNull()
    expect(fetch.mock.calls.some(call => call[0] === '/api/conversations')).toBe(false)

    // Sidebar switches cleanly to user management with search/filter
    fireEvent.click(screen.getByRole('link', { name: 'Tài khoản người dùng' }))
    expect(await screen.findByText('Nguyễn Việt Dũng')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Tìm tài khoản người dùng'), { target: { value: 'dung@ut.edu.vn' } })
    expect(screen.queryByText('admin@ut.edu.vn')).toBeNull()
    expect(screen.getByText('dung@ut.edu.vn')).toBeTruthy()

    // Admin account page hides reader export and self-delete danger zone, while showing real health metadata
    fireEvent.click(screen.getByRole('button', { name: /Quản trị viên/ }))
    expect(await screen.findByRole('heading', { name: 'Tài khoản quản trị viên' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Xuất dữ liệu JSON' })).toBeNull()
    expect(screen.queryByRole('heading', { name: 'Xóa tài khoản' })).toBeNull()
    expect(screen.getByRole('heading', { name: 'Trạng thái dịch vụ' })).toBeTruthy()
    expect(screen.getByText(/Phiên bản 1\.0\.0 · 34 mục tri thức/)).toBeTruthy()
  })
})
