// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, expect, it, describe, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import ChatWindow from '../src/components/ChatWindow.jsx'
import ChatMessage from '../src/components/ChatMessage.jsx'
import ChatInput from '../src/components/ChatInput.jsx'
import { buildXRaySnapshot, NO_DATA_LABEL } from '../src/components/RagXRayPanel.jsx'

function jsonResponse(value, { status = 200, headers = {} } = {}) {
  const map = new Map(Object.entries(headers).map(([k, v]) => [k.toLowerCase(), v]))
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: key => map.get(String(key).toLowerCase()) ?? null },
    json: async () => value,
  }
}

function sseResponse(frames, { headers = {} } = {}) {
  const encoder = new TextEncoder()
  const chunks = frames.map(frame => encoder.encode(frame))
  let idx = 0
  const map = new Map([
    ['content-type', 'text/event-stream; charset=utf-8'],
    ...Object.entries(headers).map(([k, v]) => [k.toLowerCase(), v]),
  ])
  return {
    ok: true,
    status: 200,
    headers: { get: key => map.get(String(key).toLowerCase()) ?? null },
    body: {
      getReader: () => ({
        read: async () => (idx < chunks.length ? { value: chunks[idx++], done: false } : { value: undefined, done: true }),
        cancel: async () => {},
        releaseLock: () => {},
      }),
    },
  }
}

function submitQuestion(text) {
  fireEvent.change(screen.getByLabelText('Câu hỏi của bạn'), { target: { value: text } })
  fireEvent.submit(screen.getByRole('form', { name: 'Gửi câu hỏi' }))
}

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn())
  vi.stubGlobal('matchMedia', vi.fn(() => ({
    matches: false,
    addEventListener() {},
    removeEventListener() {},
  })))
  Element.prototype.scrollIntoView = vi.fn()
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('buildXRaySnapshot data truthfulness & security', () => {
  it('marks all unreturned backend telemetry fields as "Chưa có dữ liệu" and never invents latency', () => {
    const snap = buildXRaySnapshot({
      role: 'assistant',
      mode: 'rag',
      status: 'answered',
      sources: [
        {
          title: 'Hướng dẫn mượn sách',
          url: 'https://lic.ut.edu.vn/muon-sach',
          checked_at: '2026-11-12',
          review: 'verified',
          excerpt: 'Sinh viên mang thẻ bạn đọc đến quầy thủ thư.',
        },
      ],
      books: [],
      _xray: {
        origin: 'live',
        transport: 'sse',
        requestId: 'req-abc123',
        serverTiming: null,
        apiLatencyMs: null,
        stages: [{ stage: 'retrieving', label: 'Đang tra cứu...' }],
        suggestions: ['Xem giờ mở cửa'],
        conversationId: 7,
      },
    })

    expect(snap.hasData).toBe(true)
    expect(snap.origin).toBe('live')
    expect(snap.modeLabel).toBe('AI có nguồn')
    expect(snap.statusLabel).toBe('Đã có câu trả lời')
    expect(snap.apiLatency).toBeNull()
    expect(snap.requestId).toBe('req-abc123')
    expect(snap.unreturnedFields.map(f => f.id)).toEqual([
      'api_latency',
      'retrieval_score',
      'retrieval_method',
      'top_k',
      'model_name',
      'token_usage',
    ])
    for (const field of snap.unreturnedFields) {
      expect(field.value).toBe(NO_DATA_LABEL)
    }
  })

  it('displays API latency truthfully when backend ever provides latency_ms or Server-Timing', () => {
    const fromJson = buildXRaySnapshot({
      role: 'assistant',
      mode: 'faq',
      status: 'answered',
      latency_ms: 142.4,
      sources: [],
    })
    expect(fromJson.apiLatency).toBe('142.4 ms')
    expect(fromJson.unreturnedFields.some(f => f.id === 'api_latency')).toBe(false)

    const fromHeader = buildXRaySnapshot({
      role: 'assistant',
      mode: 'faq',
      status: 'answered',
      sources: [],
      _xray: { origin: 'live', serverTiming: 'total;dur=88.5' },
    })
    expect(fromHeader.apiLatency).toBe('total;dur=88.5')
  })

  it('sanitizes unsafe URLs and resists prototype-key lookups', () => {
    const snap = buildXRaySnapshot({
      role: 'assistant',
      mode: 'constructor',
      status: '__proto__',
      sources: [
        {
          title: '<img src=x onerror=alert(1)>',
          url: 'javascript:alert(1)',
          checked_at: null,
          review: 'toString',
          excerpt: '<script>alert(1)</script>',
        },
        {
          title: 'Creds URL',
          url: 'https://user:pass@lic.ut.edu.vn/',
          checked_at: null,
        },
      ],
    })

    expect(snap.modeLabel).toBeNull()
    expect(snap.statusLabel).toBeNull()
    expect(snap.sources[0].href).toBeNull()
    expect(snap.sources[0].unsafeUrl).toBe(true)
    expect(snap.sources[0].reviewLabel).toBeNull()
    expect(snap.sources[1].href).toBeNull()
    expect(snap.sources[1].unsafeUrl).toBe(true)
  })
})

describe('RAG X-Ray Inspector in ChatWindow', () => {
  it('starts collapsed by default, toggles cleanly with ARIA attributes, and closes on Escape restoring focus', () => {
    render(<ChatWindow user={null} />)
    const toggle = screen.getByRole('button', { name: /RAG X-Ray/ })
    expect(toggle.getAttribute('aria-expanded')).toBe('false')
    expect(toggle.getAttribute('aria-controls')).toBe('rag-xray-panel')
    expect(document.getElementById('rag-xray-panel')).toBeNull()

    fireEvent.click(toggle)
    expect(toggle.getAttribute('aria-expanded')).toBe('true')
    const panel = document.getElementById('rag-xray-panel')
    expect(panel).toBeTruthy()
    expect(panel.tagName).toBe('ASIDE')
    expect(panel.getAttribute('aria-labelledby')).toBe('rag-xray-title')
    expect(within(panel).getByText('Chưa có lượt trả lời nào để soi')).toBeTruthy()
    expect(document.activeElement?.id).toBe('rag-xray-title')

    fireEvent.keyDown(window, { key: 'Escape' })
    expect(document.getElementById('rag-xray-panel')).toBeNull()
    expect(toggle.getAttribute('aria-expanded')).toBe('false')
    expect(document.activeElement).toBe(toggle)
  })

  it('captures live SSE status stages, X-Request-Id header, safe citations, XSS-safe excerpts, and honest "Chưa có dữ liệu" latency', async () => {
    fetch.mockResolvedValueOnce(sseResponse(
      [
        'event: status\ndata: {"stage":"retrieving","label":"Đang tra cứu danh mục và tài liệu thư viện..."}\n\n',
        'event: status\ndata: {"stage":"generating","label":"Đang tổng hợp câu trả lời có dẫn nguồn..."}\n\n',
        'event: done\ndata: ' + JSON.stringify({
          answer: 'Thư viện mở cửa từ 07:30 đến 18:30.',
          status: 'answered',
          mode: 'rag',
          sources: [
            {
              title: 'LIC UTH — Giờ phục vụ',
              url: 'https://lic.ut.edu.vn/gio-phuc-vu',
              checked_at: '2026-11-12',
              review: 'verified',
              excerpt: '<img src=x onerror=alert(1)> Mở cửa 07:30–18:30 từ Thứ Hai đến Thứ Sáu.',
            },
            {
              title: 'Nguồn độc hại',
              url: 'javascript:alert(1)',
              checked_at: null,
            },
          ],
          books: [],
          suggestions: ['Thứ Bảy mở cửa mấy giờ?'],
          conversation_id: null,
          message_id: null,
        }) + '\n\n',
      ],
      { headers: { 'X-Request-Id': '9f8e7d6c5b4a3210' } },
    ))

    render(<ChatWindow user={null} streaming={true} />)
    submitQuestion('Thư viện mở cửa lúc mấy giờ?')
    await screen.findByText('Thư viện mở cửa từ 07:30 đến 18:30.')

    // X-Ray remains collapsed by default
    expect(document.getElementById('rag-xray-panel')).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: /^RAG X-Ray/ }))
    const panel = document.getElementById('rag-xray-panel')
    expect(panel).toBeTruthy()
    const scoped = within(panel)

    expect(scoped.getByText('Phản hồi trực tiếp')).toBeTruthy()
    expect(scoped.getByText('AI có nguồn')).toBeTruthy()
    expect(scoped.getByText('rag')).toBeTruthy()
    expect(scoped.getByText('Đã có câu trả lời')).toBeTruthy()
    expect(scoped.getByText('SSE (/api/chat/stream)')).toBeTruthy()
    expect(scoped.getByText('retrieving')).toBeTruthy()
    expect(scoped.getByText('generating')).toBeTruthy()
    expect(scoped.getByText('9f8e7d6c5b4a3210')).toBeTruthy()
    expect(scoped.getByText('Thứ Bảy mở cửa mấy giờ?')).toBeTruthy()

    // Safe link + blocked unsafe link + XSS-safe excerpt
    const safeLink = scoped.getByRole('link', { name: /LIC UTH — Giờ phục vụ/ })
    expect(safeLink.getAttribute('href')).toBe('https://lic.ut.edu.vn/gio-phuc-vu')
    expect(safeLink.getAttribute('rel')).toBe('noopener noreferrer')
    expect(scoped.queryByRole('link', { name: /Nguồn độc hại/ })).toBeNull()
    expect(scoped.getByText('Liên kết không hợp lệ đã bị chặn')).toBeTruthy()
    expect(scoped.getByText(/<img src=x onerror=alert\(1\)> Mở cửa 07:30–18:30/)).toBeTruthy()
    expect(panel.querySelector('img, script')).toBeNull()

    // Honest missing API fields
    expect(scoped.getAllByText(NO_DATA_LABEL).length).toBeGreaterThanOrEqual(6)
    expect(scoped.getByText('Điểm truy xuất / Độ tương đồng')).toBeTruthy()
    expect(scoped.getByText('Số token (Prompt / Output)')).toBeTruthy()

    // Ensure guest follow-up history payload does NOT leak client-only _xray metadata
    fetch.mockResolvedValueOnce(sseResponse([
      'event: done\ndata: ' + JSON.stringify({
        answer: 'Thứ Bảy mở cửa 08:30–16:30.',
        status: 'answered',
        mode: 'faq',
        sources: [],
        books: [],
        suggestions: [],
        conversation_id: null,
        message_id: null,
      }) + '\n\n',
    ]))
    submitQuestion('Thứ Bảy thì sao?')
    await screen.findByText('Thứ Bảy mở cửa 08:30–16:30.')
    const secondPayload = JSON.parse(fetch.mock.calls[1][1].body)
    expect(secondPayload.history).toHaveLength(2)
    expect(Object.keys(secondPayload.history[1])).not.toContain('_xray')
    expect(Object.keys(secondPayload.history[1])).not.toContain('conversation_id')
  })

  it('distinguishes reloaded conversation history from live turns and displays context_query honestly', async () => {
    fetch.mockResolvedValueOnce(jsonResponse({
      id: 42,
      title: 'Tìm sách Python',
      messages: [
        { id: 100, conversation_id: 42, role: 'user', content: 'Tìm sách Python', sources: [], books: [], list_book_ids: [], context_query: '' },
        {
          id: 101,
          conversation_id: 42,
          role: 'assistant',
          content: 'Mình tìm được 1 tài liệu phù hợp.',
          mode: 'catalog',
          status: 'answered',
          sources: [{ title: 'Giáo trình Python', url: 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=5', checked_at: '2026-11-01' }],
          books: [{ id: 5, title: 'Giáo trình Python', kind: 'books', url: 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=5', checked_at: '2026-11-01' }],
          list_book_ids: [5],
          context_query: 'Tìm sách Python',
          created_at: '2026-12-19T02:00:00Z',
        },
      ],
    }))

    render(<ChatWindow user={{ id: 3, name: 'Sinh viên' }} conversationId={42} />)
    await screen.findByText('Mình tìm được 1 tài liệu phù hợp.')

    const perMessageBtn = screen.getByRole('button', { name: 'Mở RAG X-Ray cho câu trả lời này' })
    fireEvent.click(perMessageBtn)

    const panel = document.getElementById('rag-xray-panel')
    const scoped = within(panel)
    expect(scoped.getByText('Lịch sử đã lưu')).toBeTruthy()
    expect(scoped.getByText('Tra cứu danh mục')).toBeTruthy()
    expect(scoped.getByText('catalog')).toBeTruthy()
    expect(scoped.getByText('msg: 101')).toBeTruthy()
    expect(scoped.getByText('conv: 42')).toBeTruthy()
    expect(scoped.getByText('Tìm sách Python')).toBeTruthy()
    expect(scoped.getByText('#5')).toBeTruthy()

    // Pressing Escape restores focus to the per-message X-Ray trigger button
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(document.getElementById('rag-xray-panel')).toBeNull()
    expect(document.activeElement).toBe(perMessageBtn)
  })

  it('supports switching between multiple assistant turns via turn selector and per-message buttons', async () => {
    fetch
      .mockResolvedValueOnce(jsonResponse(
        { answer: 'Trả lời lượt 1', mode: 'faq', status: 'answered', sources: [], books: [], suggestions: [] },
        { headers: { 'X-Request-Id': 'req-turn-1' } },
      ))
      .mockResolvedValueOnce(jsonResponse(
        { answer: 'Trả lời lượt 2', mode: 'catalog', status: 'not_found', sources: [], books: [], suggestions: [] },
        { headers: { 'X-Request-Id': 'req-turn-2' } },
      ))

    render(<ChatWindow user={null} streaming={false} />)
    submitQuestion('Câu hỏi 1')
    await screen.findByText('Trả lời lượt 1')
    submitQuestion('Câu hỏi 2')
    await screen.findByText('Trả lời lượt 2')

    fireEvent.click(screen.getByRole('button', { name: /^RAG X-Ray/ }))
    const panel = document.getElementById('rag-xray-panel')
    const scoped = within(panel)

    // Defaults to newest turn (#2)
    expect(scoped.getByText('req-turn-2')).toBeTruthy()
    expect(scoped.getByText('catalog')).toBeTruthy()

    // Switch back to turn #1 via accessible <select>
    const selector = scoped.getByLabelText('Chọn lượt trả lời cần soi')
    const firstOptionValue = selector.options[0].value
    fireEvent.change(selector, { target: { value: firstOptionValue } })
    expect(scoped.getByText('req-turn-1')).toBeTruthy()
    expect(scoped.getByText('faq')).toBeTruthy()

    // Switch back to turn #2 via its per-message X-Ray button
    const turn2Btn = screen.getAllByRole('button', { name: /Mở RAG X-Ray cho câu trả lời này/ }).at(-1)
    fireEvent.click(turn2Btn)
    expect(scoped.getByText('req-turn-2')).toBeTruthy()
    expect(turn2Btn.getAttribute('aria-pressed')).toBe('true')
  })

  it('captures Server-Timing header via /api/chat when present, and shows "Chưa có dữ liệu" when absent', async () => {
    fetch
      .mockResolvedValueOnce(jsonResponse(
        { answer: 'Có header Server-Timing.', mode: 'faq', status: 'answered', sources: [], books: [], suggestions: [] },
        { headers: { 'X-Request-Id': 'req-with-st', 'Server-Timing': 'app;dur=64.2' } },
      ))
      .mockResolvedValueOnce(jsonResponse(
        { answer: 'Không có header độ trễ.', mode: 'faq', status: 'answered', sources: [], books: [], suggestions: [] },
        { headers: { 'X-Request-Id': 'req-no-st' } },
      ))

    render(<ChatWindow user={null} streaming={false} />)
    submitQuestion('Lượt có Server-Timing')
    await screen.findByText('Có header Server-Timing.')

    fireEvent.click(screen.getByRole('button', { name: /^RAG X-Ray/ }))
    const panel = document.getElementById('rag-xray-panel')
    const scoped = within(panel)
    expect(scoped.getByText('app;dur=64.2')).toBeTruthy()
    expect(scoped.getByText('JSON (/api/chat)')).toBeTruthy()

    submitQuestion('Lượt không có Server-Timing')
    await screen.findByText('Không có header độ trễ.')
    expect(scoped.queryByText('app;dur=64.2')).toBeNull()
    expect(scoped.getByText('req-no-st')).toBeTruthy()
    expect(scoped.getAllByText('Độ trễ (API)').length).toBeGreaterThanOrEqual(2)
  })

  it('sets inert on .chat-main-column, traps Tab/Shift+Tab inside mobile overlay (<1024px), and restores focus after Escape', async () => {
    vi.stubGlobal('matchMedia', vi.fn(query => ({
      matches: query === '(max-width: 1023px)',
      addEventListener() {},
      removeEventListener() {},
    })))
    fetch.mockResolvedValueOnce(jsonResponse({
      answer: 'Trả lời trên màn hình hẹp.',
      mode: 'faq',
      status: 'answered',
      sources: [{ title: 'Nguồn LIC UTH', url: 'https://lic.ut.edu.vn/hd', checked_at: '2026-11-12', excerpt: 'Đoạn trích.' }],
      books: [],
      suggestions: [],
    }))

    const { container } = render(<ChatWindow user={null} streaming={false} />)
    submitQuestion('Kiểm tra mobile overlay')
    await screen.findByText('Trả lời trên màn hình hẹp.')

    const mainCol = container.querySelector('.chat-main-column')
    expect(mainCol.hasAttribute('inert')).toBe(false)

    const perMsgBtn = screen.getByRole('button', { name: 'Mở RAG X-Ray cho câu trả lời này' })
    fireEvent.click(perMsgBtn)

    const panel = document.getElementById('rag-xray-panel')
    expect(panel.getAttribute('role')).toBe('dialog')
    expect(panel.getAttribute('aria-modal')).toBe('true')
    expect(mainCol.hasAttribute('inert')).toBe(true)

    const closeBtn = within(panel).getByRole('button', { name: 'Đóng RAG X-Ray Inspector' })
    const summaryEl = panel.querySelector('details summary')
    expect(closeBtn).toBeTruthy()
    expect(summaryEl).toBeTruthy()

    // Shift+Tab from heading or first control wraps to last control inside panel
    fireEvent.keyDown(window, { key: 'Tab', shiftKey: true })
    expect(document.activeElement).toBe(summaryEl)

    // Tab from last control wraps back to first control (closeBtn) inside panel
    fireEvent.keyDown(window, { key: 'Tab' })
    expect(document.activeElement).toBe(closeBtn)

    // Escape closes overlay, removes inert on .chat-main-column, and restores focus to trigger
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(document.getElementById('rag-xray-panel')).toBeNull()
    expect(mainCol.hasAttribute('inert')).toBe(false)
    expect(document.activeElement).toBe(perMsgBtn)
  })
})

describe('#chat accessibility fixes', () => {
  it('renders sr-only h1 and role="log" on active messages, and respects prefers-reduced-motion in scrollToBottom', async () => {
    const reducedMedia = vi.fn(query => ({
      matches: query === '(prefers-reduced-motion: reduce)',
      addEventListener() {},
      removeEventListener() {},
    }))
    vi.stubGlobal('matchMedia', reducedMedia)
    fetch.mockResolvedValueOnce(jsonResponse({
      answer: 'Câu trả lời cho bài kiểm tra a11y.',
      mode: 'faq',
      status: 'answered',
      sources: [],
      books: [],
      suggestions: [],
    }))

    const { container } = render(<ChatWindow user={null} streaming={false} />)
    submitQuestion('Kiểm tra h1 và reduced motion')
    await screen.findByText('Câu trả lời cho bài kiểm tra a11y.')

    const headings = screen.getAllByRole('heading', { level: 1 })
    expect(headings).toHaveLength(1)
    expect(headings[0].textContent).toBe('Trợ lý thư viện')
    expect(headings[0].className).toContain('sr-only')

    const log = screen.getByRole('log', { name: 'Lịch sử hội thoại' })
    expect(log).toBeTruthy()

    // Simulate scrolled-up container to reveal scroll-to-bottom button
    const scrollNode = container.querySelector('.chat-scroll')
    Object.defineProperty(scrollNode, 'scrollHeight', { value: 1200, configurable: true })
    Object.defineProperty(scrollNode, 'clientHeight', { value: 400, configurable: true })
    Object.defineProperty(scrollNode, 'scrollTop', { value: 100, configurable: true })
    fireEvent.scroll(scrollNode)

    Element.prototype.scrollIntoView.mockClear()
    fireEvent.click(screen.getByRole('button', { name: 'Cuộn xuống cuối' }))
    expect(Element.prototype.scrollIntoView).toHaveBeenCalledWith({ behavior: 'auto', block: 'end' })
  })

  it('wires aria-controls on negative feedback toggle and announces copy politely without role="status"', async () => {
    vi.stubGlobal('navigator', {
      clipboard: { writeText: vi.fn().mockResolvedValue(undefined) },
    })

    const { container } = render(
      <ChatMessage
        item={{ id: 55, role: 'assistant', content: 'Nội dung để sao chép.', mode: 'faq', status: 'answered', sources: [], books: [] }}
        user={{ id: 1, name: 'SV' }}
        onSpeak={() => {}}
      />,
    )

    const thumbsDown = screen.getByRole('button', { name: 'Câu trả lời chưa hữu ích' })
    const formId = thumbsDown.getAttribute('aria-controls')
    expect(formId).toBeTruthy()
    expect(thumbsDown.getAttribute('aria-expanded')).toBe('false')

    fireEvent.click(thumbsDown)
    expect(thumbsDown.getAttribute('aria-expanded')).toBe('true')
    const form = document.getElementById(formId)
    expect(form?.tagName).toBe('FORM')

    fireEvent.click(screen.getByRole('button', { name: 'Sao chép' }))
    await waitFor(() => {
      const liveRegion = container.querySelector('.message-actions [aria-live="polite"]')
      expect(liveRegion?.textContent).toContain('Đã sao chép câu trả lời')
    })
    expect(screen.queryByRole('status')).toBeNull()
  })

  it('reactively updates ChatInput placeholder and enterKeyHint when viewport media queries change', () => {
    const listeners = {}
    const states = { '(max-width: 700px)': false, '(pointer: coarse)': false }
    vi.stubGlobal('matchMedia', vi.fn(query => ({
      get matches() { return Boolean(states[query]) },
      addEventListener: (_evt, cb) => { listeners[query] = cb },
      removeEventListener: () => { delete listeners[query] },
    })))

    render(<ChatInput onSend={() => {}} busy={false} />)
    const textarea = screen.getByLabelText('Câu hỏi của bạn')
    expect(textarea.getAttribute('placeholder')).toContain('nhấn / để nhập nhanh')
    expect(textarea.getAttribute('enterkeyhint')).toBe('send')

    act(() => {
      states['(max-width: 700px)'] = true
      states['(pointer: coarse)'] = true
      listeners['(max-width: 700px)']?.({ matches: true })
      listeners['(pointer: coarse)']?.({ matches: true })
    })

    expect(textarea.getAttribute('placeholder')).toBe('Hỏi trợ lý thư viện…')
    expect(textarea.getAttribute('enterkeyhint')).toBe('enter')
  })
})
