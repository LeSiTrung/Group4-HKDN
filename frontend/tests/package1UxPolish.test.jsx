// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import App from '../src/App.jsx'
import Catalog from '../src/components/Catalog.jsx'
import ChatMessage from '../src/components/ChatMessage.jsx'
import ChatWindow from '../src/components/ChatWindow.jsx'
import CirculationActionCard from '../src/components/CirculationActionCard.jsx'
import Study from '../src/components/Study.jsx'
import { pickFlashcardKeyword } from '../src/components/PrivateStudy.jsx'
import { Modal } from '../src/components/UI.jsx'
import { BOOKMARKS_STORAGE_KEY } from '../src/utils/bookmarks.js'

function jsonResponse(body, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: new Headers({ 'content-type': 'application/json' }),
    json: async () => body,
    text: async () => JSON.stringify(body),
  }
}

beforeEach(() => {
  localStorage.clear()
  sessionStorage.clear()
  window.location.hash = ''
  vi.stubGlobal('fetch', vi.fn())
  if (!HTMLDialogElement.prototype.showModal) {
    HTMLDialogElement.prototype.showModal = function () { this.open = true }
    HTMLDialogElement.prototype.close = function () { this.open = false }
  }
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('Package 1 UX & reliability fixes', () => {
  it('shows "Đang tạo câu trả lời…" while streaming deltas and preserves attached book context across edits', async () => {
    let pushChunk
    let finishStream
    const encoder = new TextEncoder()
    fetch.mockImplementationOnce((url, options) => {
      if (url === '/api/chat/stream') {
        const body = new ReadableStream({
          start(controller) {
            pushChunk = text => controller.enqueue(encoder.encode(text))
            finishStream = () => controller.close()
            options.signal?.addEventListener('abort', () => controller.error(new DOMException('aborted', 'AbortError')))
          },
        })
        return Promise.resolve({
          ok: true,
          status: 200,
          headers: new Headers({ 'content-type': 'text/event-stream' }),
          body,
        })
      }
      return Promise.resolve(jsonResponse({}))
    })

    const { rerender } = render(
      <ChatWindow
        user={null}
        streaming
        pendingPrompt={{ text: 'Hỏi về sách Python', bookId: 77, bookTitle: 'Giáo trình Python', autoSend: false, id: 1 }}
        onConsumePrompt={() => {}}
      />,
    )

    expect(screen.getByText(/Đang hỏi về:/)).toBeTruthy()
    expect(screen.getByText('Giáo trình Python')).toBeTruthy()
    // Editing the prompt keeps the book context chip attached
    fireEvent.change(screen.getByLabelText('Câu hỏi của bạn'), { target: { value: 'Tóm tắt chương 1 của sách này' } })
    expect(screen.getByText('Giáo trình Python')).toBeTruthy()

    fireEvent.submit(screen.getByRole('form', { name: 'Gửi câu hỏi' }))
    await act(async () => {
      pushChunk('event: delta\ndata: {"text":"Chương 1 giới thiệu cú pháp."}\n\n')
    })
    await waitFor(() => expect(screen.getByText('Đang tạo câu trả lời…')).toBeTruthy())
    expect(screen.queryByText('Đang lưu hội thoại…')).toBeNull()

    const sentBody = JSON.parse(fetch.mock.calls[0][1].body)
    expect(sentBody.book_id).toBe(77)

    await act(async () => {
      pushChunk('event: done\ndata: {"answer":"Chương 1 giới thiệu cú pháp.","status":"answered","mode":"catalog","sources":[]}\n\n')
      finishStream()
    })
    await waitFor(() => expect(screen.queryByText('Đang tạo câu trả lời…')).toBeNull())
    rerender(<ChatWindow user={null} streaming />)
  })

  it('adds clarifying reference note when fallback response needs confirmation', () => {
    render(
      <ChatMessage
        item={{
          id: 5,
          role: 'assistant',
          content: 'Trích đoạn quy định giờ mở cửa.',
          status: 'needs_confirmation',
          mode: 'fallback',
          sources: [],
        }}
        user={null}
        onSpeak={() => {}}
        isSpeaking={false}
      />,
    )
    expect(screen.getByText('Cần xác nhận')).toBeTruthy()
    expect(screen.getByText(/Trích đoạn đối chiếu trực tiếp từ nguồn thư viện/)).toBeTruthy()
  })

  it('supports instant quick-sort on results, shows dismissible filter chips, and confirms clearing saved books in Catalog', async () => {
    localStorage.setItem(BOOKMARKS_STORAGE_KEY, JSON.stringify([{ id: 1, title: 'Sách A', author: 'Tác giả' }]))
    fetch.mockImplementation(async () => jsonResponse({
      source: 'local',
      total: 1,
      page: 1,
      page_size: 20,
      items: [{ id: 10, title: 'Giáo trình Python', author: 'Nguyễn A', year: '2024', kind: 'books', url: 'https://lic.ut.edu.vn/10' }],
    }))

    render(<Catalog user={{ id: 2, name: 'SV' }} />)

    // Confirm before clearing saved bookmarks
    fireEvent.click(screen.getByRole('button', { name: /Tủ sách đã lưu \(1\)/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Xóa tất cả' }))
    expect(screen.getByText(/Xóa toàn bộ 1 tài liệu đã lưu/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Xác nhận xóa' }))
    expect(screen.getByRole('button', { name: /Tủ sách đã lưu \(0\)/ })).toBeTruthy()

    // Submit search then change quick sort -> immediately re-queries without clicking Tra cứu again
    fireEvent.change(screen.getByLabelText('Từ khóa tìm kiếm'), { target: { value: 'Python' } })
    fireEvent.click(screen.getByRole('button', { name: 'Tra cứu', exact: true }))
    expect(await screen.findByText('Giáo trình Python')).toBeTruthy()
    expect(fetch).toHaveBeenCalledTimes(1)

    // Logged-in card only has one unified save button ("Lưu sách"), not duplicate "Lưu vào tủ sách" link
    expect(screen.queryByRole('link', { name: 'Lưu vào tủ sách' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Lưu sách' })).toBeTruthy()

    fireEvent.change(screen.getByLabelText('Sắp xếp nhanh kết quả'), { target: { value: 'year_desc' } })
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2))
    expect(fetch.mock.calls[1][0]).toContain('sort=year_desc')
    expect(screen.getByText('Sắp xếp: Năm mới nhất')).toBeTruthy()

    // Dismissing the filter chip clears sort and re-queries
    fireEvent.click(screen.getByRole('button', { name: 'Bỏ lọc Sắp xếp: Năm mới nhất' }))
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(3))
    expect(fetch.mock.calls[2][0]).not.toContain('sort=year_desc')
  })

  it('requires inline confirmation before returning or cancelling a loan in CirculationActionCard', async () => {
    fetch.mockResolvedValueOnce(jsonResponse({
      loan: { id: 12, status: 'returned', book: { title: 'Sách Mạng' } },
      circulation: { available: 2, total_copies: 2 },
    }))

    render(
      <CirculationActionCard
        user={{ id: 1, name: 'SV' }}
        action={{
          type: 'manage_loan',
          book_id: 50,
          title: 'Sách Mạng',
          loan: { id: 12, status: 'checked_out', due_date: '2026-12-30', can_renew: true, can_cancel: false, can_return: true },
        }}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: 'Trả sách' }))
    expect(fetch).not.toHaveBeenCalled()
    expect(screen.getByText('Xác nhận trả tài liệu này?')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Xác nhận trả sách' }))
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(1))
    expect(fetch.mock.calls[0][0]).toBe('/api/circulation/loans/12/return')
  })

  it('picks meaningful Vietnamese domain keywords for flashcards instead of leading stopwords', () => {
    const key1 = pickFlashcardKeyword('Trong những quy định chung, giao thức TCP đảm bảo truyền dữ liệu tin cậy.')
    expect(['TCP', 'truyền', 'giao']).toContain(key1)
    expect(key1.toLowerCase()).not.toBe('trong')
    expect(key1.toLowerCase()).not.toBe('những')

    const key2 = pickFlashcardKeyword('Những sinh viên cần sử dụng Kubernetes để triển khai container.')
    expect(key2).toBe('Kubernetes')

    expect(pickFlashcardKeyword('Người mượn phải nộp tiền phạt trễ hạn là 5.000đ/cuốn/ngày.')).toBe('5.000đ')
    expect(pickFlashcardKeyword('Bạn đọc có thể gia hạn tài liệu (07 ngày) qua email.')).toBe('07')
    expect(pickFlashcardKeyword('HỒ CHÍ MINH TRUNG TÂM THÔNG TIN giới thiệu dịch vụ chuyển phát.')).not.toBe('TRUNG')
  })

  it('guards Modal dismissal when unsavedChanges is true', () => {
    const onClose = vi.fn()
    render(
      <Modal title="Sửa biểu ghi" unsavedChanges onClose={onClose}>
        <p>Nội dung đang sửa</p>
      </Modal>,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Đóng hộp thoại' }))
    expect(onClose).not.toHaveBeenCalled()
    expect(screen.getByText(/Bạn có thay đổi chưa lưu/)).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Tiếp tục sửa' }))
    expect(screen.queryByText(/Bạn có thay đổi chưa lưu/)).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: 'Đóng hộp thoại' }))
    fireEvent.click(screen.getByRole('button', { name: 'Đóng và bỏ thay đổi' }))
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('confirms before removing a book from Study shelf and formats ISO dates', async () => {
    fetch.mockImplementation(async url => {
      if (url === '/api/study-updates') {
        return jsonResponse({
          topics: [],
          news: [],
          schedules: [{ branch: 'Cơ sở 1', weekday: 0, valid_from: '2026-12-25', valid_until: '2026-12-26', note: 'Nghỉ lễ' }],
        })
      }
      if (url === '/api/shelf') {
        return jsonResponse([{ id: 4, title: 'Python 101', collection: 'Đồ án', note: 'ghi chú' }])
      }
      if (url === '/api/shelf/4') return jsonResponse([])
      return jsonResponse({})
    })

    render(<Study user={{ id: 1, name: 'Mai' }} />)
    expect(await screen.findByText(/25\/12\/2026/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Tủ sách' }))
    expect(await screen.findByText('Python 101')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Bỏ khỏi tủ' }))
    expect(screen.getByText('Bỏ tài liệu này khỏi tủ?')).toBeTruthy()
    expect(fetch.mock.calls.some(([u, o]) => u === '/api/shelf/4' && o?.method === 'DELETE')).toBe(false)
    fireEvent.click(screen.getByRole('button', { name: 'Xác nhận bỏ' }))
    await waitFor(() => expect(fetch.mock.calls.some(([u, o]) => u === '/api/shelf/4' && o?.method === 'DELETE')).toBe(true))
  })

  it('loads pending sidebar badge counts for Librarians via /api/admin/badges without calling /api/admin/status', async () => {
    fetch.mockImplementation(async url => {
      if (url === '/api/auth/me') return jsonResponse({ user: { id: 2, name: 'Thủ thư', email: 'tt@ut.edu.vn', role: 'librarian' } })
      if (url === '/health') return jsonResponse({ status: 'ok', capabilities: { circulation: true } })
      if (url === '/api/admin/badges') return jsonResponse({ knowledge: 4, gaps: 7, renewals: 2, circulation: 1, tasks: 3 })
      if (url === '/api/admin/knowledge') return jsonResponse([])
      return jsonResponse([])
    })

    render(<App />)
    expect(await screen.findByRole('heading', { name: 'Quản trị kho tri thức' })).toBeTruthy()
    await waitFor(() => expect(fetch.mock.calls.some(([u]) => u === '/api/admin/badges')).toBe(true))
    expect(fetch.mock.calls.some(([u]) => u === '/api/admin/status')).toBe(false)
    const gapsLink = screen.getByRole('link', { name: /Khoảng trống tri thức/ })
    expect(within(gapsLink).getByText('7')).toBeTruthy()
  })
})
