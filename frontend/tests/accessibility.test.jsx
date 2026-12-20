// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import App from '../src/App.jsx'
import { api } from '../src/services/chatApi.js'
import ChatWindow from '../src/components/ChatWindow.jsx'
import ChatMessage from '../src/components/ChatMessage.jsx'
import ChatInput from '../src/components/ChatInput.jsx'
import Shortcuts from '../src/components/Shortcuts.jsx'
import { Modal } from '../src/components/UI.jsx'
import Loans from '../src/components/Loans.jsx'
import Catalog from '../src/components/Catalog.jsx'
import BookDetails from '../src/components/BookDetails.jsx'
import KnowledgeGapAdmin from '../src/components/KnowledgeGapAdmin.jsx'
import CirculationAdmin from '../src/components/CirculationAdmin.jsx'
import AuditAdmin from '../src/components/AuditAdmin.jsx'
import Study from '../src/components/Study.jsx'

const jsonResp = (value, ok = true, status = 200) => ({ ok, status, json: async () => value })

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn(async () => jsonResp({})))
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }))
  Element.prototype.scrollIntoView = vi.fn()
  // Simulate native browser showModal() focusing the first focusable element inside the dialog.
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true
    const first = this.querySelector('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])')
    first?.focus()
  }
  HTMLDialogElement.prototype.close = function () {
    this.open = false
  }
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  localStorage.clear()
  location.hash = ''
})

describe('Accessibility regressions (Phase 2A)', () => {
  it('focuses quick search on Ctrl+K and announces a server-confirmed pause', async () => {
    render(
      <div>
        <button type="button">Trigger</button>
        <Shortcuts staff={false} />
      </div>,
    )
    const trigger = screen.getByRole('button', { name: 'Trigger' })
    trigger.focus()

    fireEvent.keyDown(window, { key: 'k', ctrlKey: true })
    const dialog = screen.getByRole('dialog', { name: 'Tìm nhanh' })
    const input = within(dialog).getByLabelText('Tên sách, tác giả hoặc từ khóa')
    expect(document.activeElement).toBe(input)

    fireEvent(dialog, new Event('cancel', { cancelable: true }))
    expect(screen.queryByRole('dialog', { name: 'Tìm nhanh' })).toBeNull()
    expect(document.activeElement).toBe(trigger)

    vi.useFakeTimers()
    try {
      fetch.mockResolvedValueOnce(jsonResp({ code: 'machine_cooldown', retryAfterSeconds: 15 }, false, 503))
      await act(async () => { await expect(api('/health')).rejects.toMatchObject({ status: 503 }) })
      const alert = screen.getByRole('alert')
      expect(alert.textContent).toContain('15 giây')
      expect(alert.tagName).not.toBe('ASIDE')
    } finally {
      await act(async () => { await vi.advanceTimersByTimeAsync(15000) })
      vi.useRealTimers()
    }
  })

  it('wires Modal aria-labelledby to its heading and focuses heading on title change', () => {
    const onClose = vi.fn()
    const { rerender } = render(<Modal title="Hộp thoại đầu" onClose={onClose}><p>Nội dung</p></Modal>)
    const dialog = screen.getByRole('dialog', { name: 'Hộp thoại đầu' })
    const heading = within(dialog).getByRole('heading', { name: 'Hộp thoại đầu' })
    expect(dialog.getAttribute('aria-labelledby')).toBe(heading.id)
    expect(heading.tabIndex).toBe(-1)

    rerender(<Modal title="Hộp thoại mới" onClose={onClose}><p>Nội dung mới</p></Modal>)
    expect(document.activeElement).toBe(within(dialog).getByRole('heading', { name: 'Hộp thoại mới' }))
  })

  it('implements full WAI-ARIA tablist keyboard navigation and clean reminder landmark in Loans', async () => {
    fetch.mockResolvedValue(jsonResp({
      items: [],
      total: 0,
      page: 1,
      page_size: 20,
      summary: {
        reserved: 0,
        checked_out: 1,
        active: 1,
        overdue: 0,
        returned: 0,
        max_active_loans: 5,
        loan_days: 14,
        renew_days: 7,
        due_soon: [{ title: 'Giáo trình Python', due_date: '2026-12-21', today: false }],
      },
    }))

    const { container } = render(<Loans user={{ id: 1, name: 'An' }} circulationEnabled />)
    const tablist = await screen.findByRole('tablist', { name: 'Lọc danh sách khoản mượn' })
    const tabs = within(tablist).getAllByRole('tab')
    expect(tabs).toHaveLength(5)
    expect(tabs[0].getAttribute('aria-selected')).toBe('true')
    expect(tabs[0].tabIndex).toBe(0)
    expect(tabs[1].tabIndex).toBe(-1)
    expect(tabs[0].getAttribute('aria-controls')).toBe('loans-tabpanel')

    const panel = screen.getByRole('tabpanel')
    expect(panel.id).toBe('loans-tabpanel')
    expect(panel.getAttribute('aria-labelledby')).toBe(tabs[0].id)

    tabs[0].focus()
    fireEvent.keyDown(tablist, { key: 'ArrowRight' })
    expect(document.activeElement).toBe(tabs[1])
    expect(tabs[1].getAttribute('aria-selected')).toBe('true')
    expect(tabs[1].tabIndex).toBe(0)
    expect(tabs[0].tabIndex).toBe(-1)
    expect(panel.getAttribute('aria-labelledby')).toBe(tabs[1].id)

    fireEvent.keyDown(tablist, { key: 'End' })
    expect(document.activeElement).toBe(tabs[4])
    expect(tabs[4].getAttribute('aria-selected')).toBe('true')

    fireEvent.keyDown(tablist, { key: 'Home' })
    expect(document.activeElement).toBe(tabs[0])
    expect(tabs[0].getAttribute('aria-selected')).toBe('true')

    // Due-soon reminder should not be an unlabeled <aside>.
    expect(container.querySelector('aside.due-reminder')).toBeNull()
    expect(screen.getByText(/Có 1 sách đến hạn/)).toBeTruthy()
  })

  it('exposes aria-pressed on KnowledgeGapAdmin summary cards and CirculationAdmin filters, plus keyboard-scrollable AuditAdmin table', async () => {
    const gapRows = {
      items: [],
      total: 0,
      page: 1,
      page_size: 20,
      summary: { total: 4, open: 3, resolved: 1, dismissed: 0, not_found: 2, needs_confirmation: 1, clarify: 0, fallback: 0 },
      top_questions: [],
    }
    render(
      <KnowledgeGapAdmin
        rows={gapRows}
        loading={false}
        query={{ kind: 'not_found', state: 'open', q: '', page: 1 }}
        onQuery={vi.fn()}
      />,
    )
    const activeCard = screen.getByRole('button', { name: /Chưa đủ thông tin/ })
    const inactiveCard = screen.getByRole('button', { name: /Cần xác nhận/ })
    expect(activeCard.getAttribute('aria-pressed')).toBe('true')
    expect(inactiveCard.getAttribute('aria-pressed')).toBe('false')
    cleanup()

    fetch.mockResolvedValueOnce(jsonResp({
      items: [],
      total: 0,
      page: 1,
      page_size: 20,
      summary: { reserved: 1, checked_out: 2, overdue: 0, returned: 3, active: 3 },
    }))
    render(<CirculationAdmin />)
    const allFilter = await screen.findByRole('button', { name: 'Tất cả' })
    const overdueFilter = screen.getByRole('button', { name: 'Quá hạn', exact: true })
    expect(allFilter.getAttribute('aria-pressed')).toBe('true')
    expect(overdueFilter.getAttribute('aria-pressed')).toBe('false')
    cleanup()

    render(
      <AuditAdmin
        rows={{ items: [{ id: 1, action: 'gap.resolved', target: 'gap#1', actor_name: 'Admin', actor_role: 'admin', created_at: '2026-12-19T00:00:00Z' }], actors: [], total: 1, page: 1, page_size: 25 }}
        query={{ q: '', category: 'all', actor_id: '', date_from: '', date_to: '', page: 1 }}
        onQuery={vi.fn()}
      />,
    )
    const tableRegion = screen.getByRole('region', { name: 'Bảng nhật ký kiểm duyệt hệ thống' })
    expect(tableRegion.tabIndex).toBe(0)
  })

  it('links Catalog saved-bookshelf toggle via aria-controls and announces search results politely', async () => {
    fetch.mockResolvedValueOnce(jsonResp({
      source: 'local',
      total: 1,
      page: 1,
      page_size: 20,
      items: [{ id: 101, title: 'Giáo trình Python', author: 'Nguyễn A', year: '2024', kind: 'books', url: 'https://opacthuvien.ut.edu.vn/101' }],
    }))
    render(<Catalog />)
    const savedToggle = screen.getByRole('button', { name: /Tủ sách đã lưu/ })
    expect(savedToggle.getAttribute('aria-controls')).toBe('catalog-saved-panel')
    fireEvent.click(savedToggle)
    expect(document.getElementById('catalog-saved-panel')).toBeTruthy()

    fireEvent.change(screen.getByLabelText('Từ khóa tìm kiếm'), { target: { value: 'Python' } })
    fireEvent.click(screen.getByRole('button', { name: 'Tra cứu', exact: true }))
    await screen.findByText('Giáo trình Python')
    expect(screen.getByText(/Tìm thấy 1 tài liệu cho "Python"/)).toBeTruthy()
  })

  it('completes initial #catalog?q= search even under React.StrictMode double-mount', async () => {
    location.hash = '#catalog?q=Python'
    fetch.mockResolvedValue(jsonResp({
      source: 'local',
      total: 1,
      page: 1,
      page_size: 20,
      items: [{ id: 101, title: 'Python StrictMode Book', author: 'Tác giả', year: '2024', kind: 'books', url: 'https://opacthuvien.ut.edu.vn/101' }],
    }))
    render(
      <React.StrictMode>
        <Catalog persistHash />
      </React.StrictMode>,
    )
    expect(await screen.findByText('Python StrictMode Book')).toBeTruthy()
  })

  it('announces citation copy politely inside BookDetails', async () => {
    fetch.mockResolvedValueOnce(jsonResp({
      id: 101,
      title: 'Giáo trình Python',
      author: 'Nguyễn A',
      year: '2024',
      kind: 'books',
      url: 'https://opacthuvien.ut.edu.vn/101',
      checked_at: '2026-12-01',
    }))
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText: vi.fn().mockResolvedValue(undefined) },
    })
    render(<BookDetails id={101} onClose={vi.fn()} />)
    const copyBtn = await screen.findByRole('button', { name: 'Sao chép trích dẫn' })
    fireEvent.click(copyBtn)
    await waitFor(() => expect(screen.getByText('Đã sao chép trích dẫn.')).toBeTruthy())
  })

  it('maintains unbroken heading hierarchy and semantic control groups in Study', async () => {
    fetch.mockImplementation(async url => jsonResp(
      url.endsWith('/study-updates')
        ? { topics: [], news: [], schedules: [] }
        : [{ id: 4, title: 'Python 101', author: 'A', year: '2024', collection: 'Đang đọc', note: '' }],
    ))
    render(<Study user={{ id: 1, name: 'An' }} />)
    expect(screen.getByRole('group', { name: 'Mục trong Góc học tập' })).toBeTruthy()
    expect(screen.getByRole('group', { name: 'Tùy chỉnh hiển thị' })).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Tủ sách' }))
    await screen.findByText('Python 101')
    const levels = [...document.querySelectorAll('h1, h2, h3, h4, h5, h6')]
      .filter(h => !h.closest('[hidden]'))
      .map(h => Number(h.tagName[1]))
    expect(levels[0]).toBe(1)
    for (let i = 1; i < levels.length; i++) {
      expect(levels[i]).toBeLessThanOrEqual(levels[i - 1] + 1)
    }
  })

  it('keeps Study display toggle names stable and exposes the active preference', () => {
    const { container } = render(<Study />)
    const controls = within(screen.getByRole('group', { name: 'Tùy chỉnh hiển thị' }))
    const display = container.querySelector('.study')
    const largeText = controls.getByRole('button', { name: 'Chữ lớn', pressed: false })
    expect(display.style.fontSize).toBe('16px')

    fireEvent.click(largeText)
    expect(controls.getByRole('button', { name: 'Chữ lớn', pressed: true })).toBe(largeText)
    expect(display.style.fontSize).toBe('19px')
    fireEvent.click(largeText)
    expect(controls.getByRole('button', { name: 'Chữ lớn', pressed: false })).toBe(largeText)
    expect(display.style.fontSize).toBe('16px')

    const contrast = controls.getByRole('button', { name: 'Tương phản cao', pressed: false })
    fireEvent.click(contrast)
    expect(controls.getByRole('button', { name: 'Tương phản cao', pressed: true })).toBe(contrast)
    expect(display.classList.contains('study-contrast')).toBe(true)
    fireEvent.click(contrast)
    expect(controls.getByRole('button', { name: 'Tương phản cao', pressed: false })).toBe(contrast)
    expect(display.classList.contains('study-contrast')).toBe(false)
  })


  it('announces route changes politely in App without adding extra role="status" elements', async () => {
    location.hash = '#chat'
    fetch.mockImplementation(async url => jsonResp(url.endsWith('/auth/me') ? { user: null } : { status: 'ok', capabilities: {} }))
    render(<App />)
    await waitFor(() => expect(screen.getByRole('link', { name: 'Tra cứu tài liệu' })).toBeTruthy())

    fireEvent.click(screen.getByRole('link', { name: 'Tra cứu tài liệu' }))
    await waitFor(() => expect(screen.getByText('Đã chuyển đến trang Tra cứu tài liệu')).toBeTruthy())
    const announcer = screen.getByText('Đã chuyển đến trang Tra cứu tài liệu')
    expect(announcer.getAttribute('aria-live')).toBe('polite')
    expect(announcer.getAttribute('role')).toBeNull()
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
    fetch.mockResolvedValueOnce(jsonResp({
      answer: 'Câu trả lời cho bài kiểm tra a11y.',
      mode: 'faq',
      status: 'answered',
      sources: [],
      books: [],
      suggestions: [],
    }))

    const { container } = render(<ChatWindow user={null} streaming={false} />)
    fireEvent.change(screen.getByLabelText('Câu hỏi của bạn'), { target: { value: 'Kiểm tra h1 và reduced motion' } })
    fireEvent.submit(screen.getByRole('form', { name: 'Gửi câu hỏi' }))
    await screen.findByText('Câu trả lời cho bài kiểm tra a11y.')

    const headings = screen.getAllByRole('heading', { level: 1 })
    expect(headings).toHaveLength(1)
    expect(headings[0].textContent).toBe('Trợ lý thư viện')
    expect(headings[0].className).toContain('sr-only')

    const log = screen.getByRole('log', { name: 'Lịch sử hội thoại' })
    expect(log).toBeTruthy()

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
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText: vi.fn().mockResolvedValue(undefined) },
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
      states['(pointer: coarse)'] = true
      listeners['(pointer: coarse)']?.({ matches: true })
    })
    expect(textarea.getAttribute('placeholder')).toBe('Hỏi trợ lý thư viện…')
    expect(textarea.getAttribute('enterkeyhint')).toBe('enter')
    expect(screen.queryByText('Shift + Enter')).toBeNull()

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
