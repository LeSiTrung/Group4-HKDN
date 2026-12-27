// @vitest-environment jsdom
import React from 'react'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import App from '../src/App.jsx'
import ChatMessage from '../src/components/ChatMessage.jsx'
import ChatInput from '../src/components/ChatInput.jsx'
import BookDetails from '../src/components/BookDetails.jsx'
import { AuthModal } from '../src/components/AuthModal.jsx'

const stylesheet = readFileSync(resolve(process.cwd(), 'src/style.css'), 'utf8')

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn(async url => ({
    ok: true,
    status: 200,
    json: async () => (url.endsWith('/auth/me') ? { user: null } : { capabilities: { circulation: true } }),
  })))
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }))
  Element.prototype.scrollIntoView = vi.fn()
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
  location.hash = '#chat'
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

it('renders the guest sidebar login/register CTA on a single non-wrapping line', async () => {
  render(<App />)
  const authBtn = await waitFor(() => {
    const btn = screen.getByRole('button', { name: /Đăng nhập \/ Đăng ký/ })
    expect(btn.disabled).toBe(false)
    return btn
  })
  expect(authBtn.classList.contains('sidebar-account--guest')).toBe(true)
  expect(authBtn.querySelector('.sidebar-account-text strong')?.textContent).toBe('Đăng nhập / Đăng ký')
  expect(stylesheet).toMatch(/--sidebar-width:\s*276px/)
  expect(stylesheet).toMatch(/\.sidebar-account strong\s*\{[^}]*white-space:\s*nowrap/)
})

it('numbers a list of books and keeps short labels with full accessible names', () => {
  const books = [1, 2].map(id => ({ id, title: `Sách số ${id}`, author: 'Tác giả', year: '2024', kind: 'books', has_summary: true,
    description: 'Thông tin xuất bản: Hà Nội, 2024.', circulation: { available: 3, total_copies: 3, stock_default: true } }))
  const { container } = render(<ChatMessage item={{ role: 'assistant', mode: 'catalog', status: 'answered', content: 'Có 2 cuốn.', books }}
    circulationEnabled onFollowUp={vi.fn()} onOpenBook={vi.fn()} onSpeak={vi.fn()} />)
  expect([...container.querySelectorAll('.chat-book-icon')].map(node => node.textContent)).toEqual(['1', '2'])
  expect(screen.queryByText(/Thông tin xuất bản/)).toBeNull()
  expect(screen.getAllByText('Có thể mượn')).toHaveLength(2)
  for (const [name, visible] of [['Xem chi tiết', 'Chi tiết'], ['Tóm tắt nội dung', 'Tóm tắt'], ['Kiểm tra tình trạng mượn', 'Tình trạng mượn'], ['Lưu sách', '']]) {
    expect(screen.getAllByRole('button', { name }).map(button => button.textContent.trim())).toEqual([visible, visible])
  }
})

it('keeps the latest question in view while the answer grows, until the reader scrolls away', async () => {
  let grow
  vi.stubGlobal('ResizeObserver', class { constructor(callback) { grow = callback } observe() {} disconnect() {} })
  sessionStorage.setItem('uth_guest_chat', '')
  let height = 600
  vi.spyOn(Element.prototype, 'scrollHeight', 'get').mockImplementation(() => height)
  vi.spyOn(Element.prototype, 'clientHeight', 'get').mockReturnValue(500)
  let top = 0
  vi.spyOn(Element.prototype, 'scrollTop', 'get').mockImplementation(() => top)
  vi.spyOn(Element.prototype, 'scrollTop', 'set').mockImplementation(value => { top = Math.min(value, height - 500) })
  // The question starts 900 px down the conversation and is 40 px tall.
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function () {
    return this.classList.contains('user-message') ? { top: 900 - top, bottom: 940 - top, height: 40 } : { top: 0, bottom: 500, height: 500 }
  })
  fetch.mockImplementation(async url => ({ ok: true, status: 200, body: null, headers: new Headers(), json: async () => (
    url.endsWith('/auth/me') ? { user: { id: 1, name: 'Bạn đọc', role: 'reader' } }
      : url.includes('/conversations/7') ? { messages: [{ id: 1, role: 'user', content: 'Hỏi' }, { id: 2, role: 'assistant', content: 'Đáp', status: 'answered', mode: 'faq', sources: [{ title: 'Nguồn', excerpt: 'Nguyên văn' }] }] }
        : url.includes('/conversations') ? [{ id: 7, title: 'Hỏi', updated_at: '2026-12-01T00:00:00Z' }] : { capabilities: { circulation: true } }
  ) }))
  render(<App />)
  fireEvent.click(await screen.findByRole('button', { name: /^Hỏi/ }))
  await screen.findByText('Đáp')
  await vi.waitFor(() => expect(grow).toBeTypeOf('function')) // The observer starts just after the answer is painted.
  height = 1200; grow()
  expect(top).toBe(700)
  height = 3000; grow()
  expect(top).toBe(886) // The question sits 14 px below the edge; the rest of the answer waits below.
  fireEvent.click(screen.getByText('Câu trả lời này được tạo thế nào?'))
  top = 1300; height = 3200; grow()
  expect(top).toBe(1300)
  fireEvent.click(screen.getByText('Câu trả lời này được tạo thế nào?'))
  top = 1500; fireEvent.scroll(document.querySelector('.chat-scroll'))
  height = 3400; grow()
  expect(top).toBe(1500)
})

it('uses single-card layout and separates primary book actions from follow-up chips', () => {
  const onFollowUp = vi.fn()
  const book = {
    id: 42,
    title: 'Giáo trình lập trình python',
    author: 'Trần Đăng Hưng',
    year: '2024',
    kind: 'books',
    has_summary: true,
    checked_at: '2026-11-02',
    url: 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=42',
    circulation: { available: 2, total_copies: 3 },
  }
  const { container, rerender } = render(
    <ChatMessage
      item={{ role: 'assistant', mode: 'catalog', status: 'answered', content: 'Tóm tắt nội dung:', books: [book] }}
      circulationEnabled
      onOpenBook={() => {}}
      onFollowUp={onFollowUp}
      onSpeak={() => {}}
    />,
  )
  expect(container.querySelector('.chat-books.chat-books--single')).toBeTruthy()
  expect(container.querySelector('.chat-book-badges')).toBeTruthy()
  expect(container.querySelector('.chat-book-actions')).toBeTruthy()
  expect(container.querySelector('.chat-book-followups')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Đăng ký mượn' })).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Kiểm tra tình trạng mượn' })).toBeTruthy()

  rerender(
    <ChatMessage
      item={{
        role: 'assistant',
        mode: 'catalog',
        status: 'answered',
        content: 'Kết quả tìm thấy:',
        books: [book, { ...book, id: 43, title: 'Python nâng cao' }],
      }}
      circulationEnabled
      onOpenBook={() => {}}
      onFollowUp={onFollowUp}
      onSpeak={() => {}}
    />,
  )
  expect(container.querySelector('.chat-books--single')).toBeNull()
})

it('supports password visibility toggle in AuthModal without breaking accessible labels', () => {
  render(<AuthModal onClose={() => {}} onSuccess={() => {}} />)
  const passwordInput = screen.getByLabelText('Mật khẩu', { exact: true })
  expect(passwordInput.getAttribute('type')).toBe('password')

  const toggle = screen.getByRole('button', { name: 'Hiện mật khẩu' })
  fireEvent.click(toggle)
  expect(passwordInput.getAttribute('type')).toBe('text')
  expect(screen.getByRole('button', { name: 'Ẩn mật khẩu' }).getAttribute('aria-pressed')).toBe('true')

  fireEvent.click(screen.getByRole('button', { name: 'Đăng ký', exact: true }))
  expect(screen.getByLabelText('Mật khẩu', { exact: true }).getAttribute('type')).toBe('password')
})

it('renders a compact single-row composer with keyboard shortcut hints', () => {
  const { container } = render(
    <ChatInput onSend={() => {}} onStop={() => {}} busy={false} canStop={false} onVoice={() => {}} listening={false} />,
  )
  const textarea = screen.getByLabelText('Câu hỏi của bạn')
  expect(textarea.getAttribute('rows')).toBe('1')
  const kbds = [...container.querySelectorAll('.composer-hint kbd')].map(node => node.textContent)
  expect(kbds).toEqual(['Enter', 'Shift + Enter'])
})

it('shows website copy counts without OPAC timestamps in ChatMessage and BookDetails', async () => {
  const syncedBook = {
    id: 42,
    title: 'Giáo trình lập trình python',
    author: 'Trần Đăng Hưng',
    year: '2024',
    kind: 'books',
    checked_at: '2026-11-02',
    url: 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=1967',
    circulation: {
      borrowable: true,
      kind: 'books',
      available: 2,
      total_copies: 5,
    },
  }
  const { rerender } = render(
    <ChatMessage
      item={{ role: 'assistant', mode: 'catalog', status: 'answered', content: 'Kết quả:', books: [syncedBook] }}
      circulationEnabled
      onOpenBook={() => {}}
      onFollowUp={() => {}}
      onSpeak={() => {}}
    />,
  )
  expect(screen.getByText('Còn 2/5 bản')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Đăng ký mượn' }).disabled).toBe(false)

  rerender(
    <ChatMessage
      item={{
        role: 'assistant',
        mode: 'catalog',
        status: 'answered',
        content: 'Kết quả:',
        books: [{ ...syncedBook, circulation: { ...syncedBook.circulation, available: 0 } }],
      }}
      circulationEnabled
      onOpenBook={() => {}}
      onFollowUp={() => {}}
      onSpeak={() => {}}
    />,
  )
  expect(screen.getByText('Hết bản (0/5)')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Đăng ký mượn' }).disabled).toBe(true)

  cleanup()
  fetch.mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({ ...syncedBook, related: [] }) })
  const onCirculationChanged = vi.fn()
  render(<BookDetails id={42} circulationEnabled onClose={() => {}} onCirculationChanged={onCirculationChanged} />)
  expect(await screen.findByText('Còn 2/5 bản')).toBeTruthy()
  expect(screen.getByText(/Hiện còn 2\/5 bản giấy sẵn sàng phục vụ/)).toBeTruthy()
  expect(onCirculationChanged).not.toHaveBeenCalled()
})

it('keeps mobile Enter for line breaks and sends only on the send button', () => {
  vi.stubGlobal('matchMedia', () => ({ matches: true }))
  const send = vi.fn()
  render(<ChatInput onSend={send} busy={false} />)
  const input = screen.getByLabelText('Câu hỏi của bạn')
  fireEvent.change(input, { target: { value: 'Sách Python' } })
  expect(fireEvent.keyDown(input, { key: 'Enter' })).toBe(true)
  expect(send).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: 'Gửi câu hỏi' }))
  expect(send).toHaveBeenCalledWith('Sách Python')
})
