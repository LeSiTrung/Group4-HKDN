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

it('shows OPAC-synced copy counts and timestamps in ChatMessage and BookDetails', async () => {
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
      stock_source: 'opac',
      opac_available: 2,
      opac_total: 5,
      opac_checked_at: '2026-12-07T11:05:00+00:00',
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
  expect(screen.getByText('OPAC: Còn 2/5 bản')).toBeTruthy()
  expect(screen.getByText(/Đồng bộ OPAC lúc/)).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Đăng ký mượn' }).disabled).toBe(false)

  rerender(
    <ChatMessage
      item={{
        role: 'assistant',
        mode: 'catalog',
        status: 'answered',
        content: 'Kết quả:',
        books: [{ ...syncedBook, circulation: { ...syncedBook.circulation, available: 0, opac_available: 0 } }],
      }}
      circulationEnabled
      onOpenBook={() => {}}
      onFollowUp={() => {}}
      onSpeak={() => {}}
    />,
  )
  expect(screen.getByText('OPAC: Hết bản (0/5)')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Đăng ký mượn' }).disabled).toBe(true)

  cleanup()
  fetch.mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({ ...syncedBook, related: [] }) })
  const onCirculationChanged = vi.fn()
  render(<BookDetails id={42} circulationEnabled onClose={() => {}} onCirculationChanged={onCirculationChanged} />)
  expect(await screen.findByText('OPAC: Còn 2/5 bản')).toBeTruthy()
  expect(screen.getByText(/OPAC thư viện UTH hiện còn 2\/5 bản giấy sẵn sàng phục vụ/)).toBeTruthy()
  expect(onCirculationChanged).toHaveBeenCalledWith(42, { circulation: syncedBook.circulation })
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
