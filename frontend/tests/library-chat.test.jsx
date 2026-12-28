// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import ChatWindow from '../src/components/ChatWindow.jsx'

const response = value => ({ ok: true, status: 200, json: async () => value })
const answer = { answer: 'Bạn có thể tra cứu tài liệu trên mục lục thư viện.', status: 'answered', mode: 'faq', sources: [], books: [], suggestions: [], conversation_id: null }
function send(text) {
  fireEvent.change(screen.getByLabelText('Câu hỏi của bạn'), { target: { value: text } })
  fireEvent.submit(screen.getByRole('form', { name: 'Gửi câu hỏi' }))
}

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response(answer)))
  Element.prototype.scrollIntoView = vi.fn()
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals() })

it('accepts and sends a complete 6,000-character question without a composer character cap', async () => {
  render(<ChatWindow user={null} />)
  const question = `  ${'Tìm sách '.repeat(750)}  `
  const input = screen.getByLabelText('Câu hỏi của bạn')
  expect(input.hasAttribute('maxlength')).toBe(false)
  send(question)
  await screen.findByText(answer.answer)
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ message: question })
  expect(document.querySelector('.user-message .message-content').textContent).toBe(question)
  expect(input.value).toBe('')
})

it('appends the complete voice transcript to an existing long draft', async () => {
  let recognition
  vi.stubGlobal('SpeechRecognition', class {
    constructor() { recognition = this }
    start() {}
    abort() {}
  })
  render(<ChatWindow user={null} />)
  const draft = 'Nội dung đang viết '.repeat(200)
  const transcript = 'phần nhận dạng giọng nói '.repeat(150)
  fireEvent.change(screen.getByLabelText('Câu hỏi của bạn'), { target: { value: draft } })
  fireEvent.click(screen.getByRole('button', { name: 'Nhập bằng giọng nói' }))
  act(() => recognition.onresult({ results: [[{ transcript }]] }))
  expect(screen.getByLabelText('Câu hỏi của bạn').value).toBe(`${draft} ${transcript}`)
  expect(fetch).not.toHaveBeenCalled()
})

it('chooses an installed Vietnamese voice explicitly', async () => {
  const vietnamese = { lang: 'vi-VN', localService: true }
  const speak = vi.fn()
  vi.stubGlobal('speechSynthesis', { getVoices: () => [{ lang: 'en-US', localService: true }, vietnamese], speak, cancel: vi.fn() })
  vi.stubGlobal('SpeechSynthesisUtterance', class { constructor(text) { this.text = text } })
  render(<ChatWindow user={null} />)
  send('Hướng dẫn tra cứu')
  fireEvent.click(await screen.findByRole('button', { name: 'Đọc câu trả lời' }))
  expect(speak).toHaveBeenCalledWith(expect.objectContaining({ text: answer.answer, voice: vietnamese, lang: 'vi-VN' }))
  expect(fetch).toHaveBeenCalledTimes(1)
})

it('offers the stop control only on the answer being read', async () => {
  const speak = vi.fn()
  const cancel = vi.fn()
  vi.stubGlobal('speechSynthesis', { getVoices: () => [{ lang: 'vi-VN', localService: true }], speak, cancel })
  vi.stubGlobal('SpeechSynthesisUtterance', class { constructor(text) { this.text = text } })
  fetch.mockResolvedValueOnce(response(answer)).mockResolvedValueOnce(response({ ...answer, answer: 'Câu thứ hai.' }))
  render(<ChatWindow user={null} />)
  send('Hướng dẫn tra cứu')
  await screen.findByText(answer.answer)
  send('Câu tiếp theo')
  await screen.findByText('Câu thứ hai.')
  fireEvent.click(screen.getAllByRole('button', { name: 'Đọc câu trả lời' })[0])
  expect(screen.getByRole('button', { name: 'Dừng đọc' }).closest('article').textContent).toContain(answer.answer)
  fireEvent.click(screen.getByRole('button', { name: 'Đọc câu trả lời' }))
  const stop = screen.getByRole('button', { name: 'Dừng đọc' })
  expect(stop.closest('article').textContent).toContain('Câu thứ hai.')
  fireEvent.click(stop)
  expect(cancel).toHaveBeenCalledTimes(2)
})

it.each([false, true])('plays server audio when the Vietnamese voice is unavailable (native error: %s)', async nativeError => {
  const speak = vi.fn()
  const voice = { lang: nativeError ? 'vi-VN' : 'en-US', localService: true }
  vi.stubGlobal('speechSynthesis', { getVoices: () => [voice], speak, cancel: vi.fn() })
  vi.stubGlobal('SpeechSynthesisUtterance', class {})
  const createObjectURL = vi.fn(() => 'blob:tts')
  const revokeObjectURL = vi.fn()
  vi.stubGlobal('URL', Object.assign(class extends URL {}, { createObjectURL, revokeObjectURL }))
  fetch.mockResolvedValueOnce(response(answer)).mockResolvedValueOnce({ ok: true, status: 200, blob: async () => new Blob(['RIFF'], { type: 'audio/wav' }) })
  render(<ChatWindow user={null} />)
  send('Hướng dẫn tra cứu')
  fireEvent.click(await screen.findByRole('button', { name: 'Đọc câu trả lời' }))
  if (nativeError) await act(() => speak.mock.calls[0][0].onerror({ error: 'synthesis-failed' }))
  expect((await screen.findByLabelText('Phát giọng đọc tiếng Việt')).getAttribute('src')).toBe('blob:tts')
  expect(speak).toHaveBeenCalledTimes(nativeError ? 1 : 0)
  expect(fetch.mock.calls[1][0]).toBe('/api/speech')
  expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ text: answer.answer })
  fireEvent.click(screen.getByRole('button', { name: 'Dừng đọc' }))
  expect(revokeObjectURL).toHaveBeenCalledWith('blob:tts')
  expect(screen.queryByLabelText('Phát giọng đọc tiếng Việt')).toBeNull()
})

it('introduces library assistance and invites library questions in the composer', () => {
  render(<ChatWindow user={null} />)
  expect(screen.getByRole('heading', { level: 1 }).textContent).toContain('thư viện UTH')
  expect(screen.getByText(/Tìm tài liệu, xem giờ mở cửa và hỏi về cách mượn sách/)).toBeTruthy()
  expect(screen.getByLabelText('Câu hỏi của bạn').placeholder).toMatch(/tài liệu, dịch vụ thư viện/)
  expect(screen.queryByRole('button', { name: /Cùng tìm hiểu/ })).toBeNull()
  expect(fetch).not.toHaveBeenCalled()
})

it.each([
  [null, 'Sách logistics tiếng Việt sau 2020', 'Lịch nhận sách'],
  [null, 'Có được mang laptop vào phòng đọc không?', 'Việc hôm nay'],
  [{ id: 1, role: 'reader' }, 'Mai em ghé lấy sách được không?', 'Lọc sách Logistics'],
  [{ id: 1, role: 'reader' }, 'Hôm nay em cần làm gì?', 'Nội quy phòng đọc'],
])('offers six starters for %o and submits %s', async (user, message, excluded) => {
  const { container } = render(<ChatWindow user={user} />)
  expect(container.querySelectorAll('.starter-card')).toHaveLength(6)
  expect(screen.queryByText(excluded)).toBeNull()
  fireEvent.click(screen.getByText(message))
  await screen.findByText(answer.answer)
  expect(JSON.parse(fetch.mock.calls[0][1].body).message).toBe(message)
})

it('offers a digital-library starter that submits a library question', async () => {
  render(<ChatWindow user={null} />)
  fireEvent.click(screen.getByRole('button', { name: /Thư viện số/ }))
  await screen.findByText(answer.answer)
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ message: 'Làm thế nào để truy cập tài liệu điện tử?' })
  expect(screen.queryByText('Kiến thức chung (AI)')).toBeNull()
  expect(screen.queryByText('NGUỒN THAM KHẢO')).toBeNull()
})

it('sends six guest context excerpts with bounded book references while preserving full visible messages', async () => {
  const longQuestion = 'Tìm sách về Python '.repeat(350)
  const longAnswer = 'Nội dung chi tiết '.repeat(400)
  fetch.mockResolvedValueOnce(response({ ...answer, answer: 'Lượt cũ.' }))
    .mockResolvedValueOnce(response({ ...answer, answer: longAnswer, mode: 'faq', sources: [{ title: 'Nguồn đã đối chiếu', url: 'https://lic.uth.edu.vn/', checked_at: '2026-10-29' }], books: [{ id: 8, title: 'Biểu ghi thật', url: 'https://lic.uth.edu.vn/book/8' }] }))
    .mockResolvedValueOnce(response({ ...answer, answer: 'Lượt ba.' }))
    .mockResolvedValueOnce(response({ ...answer, answer: 'Lượt bốn.' }))
  render(<ChatWindow user={null} />)
  for (const [question, reply] of [['Câu hỏi cũ', 'Lượt cũ.'], [longQuestion, longAnswer], ['Câu hỏi ba', 'Lượt ba.'], ['Câu hỏi bốn', 'Lượt bốn.']]) {
    send(question)
    await screen.findByText(reply.trim())
  }
  send('Câu hỏi tiếp nối')
  await screen.findByText(answer.answer)
  const payload = JSON.parse(fetch.mock.calls[4][1].body)
  expect(payload.message).toBe('Câu hỏi tiếp nối')
  expect(payload.history).toHaveLength(6)
  for (const [index, item] of payload.history.entries()) expect(Object.keys(item).sort()).toEqual(index === 1 ? ['book_ids', 'content', 'role'] : ['content', 'role'])
  expect(payload.history[1].book_ids).toEqual([8])
  expect(payload.history[0].role).toBe('user')
  expect(payload.history[1].role).toBe('assistant')
  for (const item of payload.history.slice(0, 2)) {
    expect(item.content.length).toBeLessThanOrEqual(2000)
    expect(item.content).toMatch(/\[Trích đoạn ngữ cảnh; phần còn lại không được gửi\.\]$/)
  }
  expect(payload.history.slice(2)).toEqual([{ role: 'user', content: 'Câu hỏi ba' }, { role: 'assistant', content: 'Lượt ba.' }, { role: 'user', content: 'Câu hỏi bốn' }, { role: 'assistant', content: 'Lượt bốn.' }])
  expect([...document.querySelectorAll('.message-content')].map(node => node.textContent)).toContain(longQuestion)
  expect([...document.querySelectorAll('.message-content')].map(node => node.textContent)).toContain(longAnswer)
  expect(screen.queryByText('NGUỒN THAM KHẢO')).toBeNull()
  expect(screen.getByRole('link', { name: 'Biểu ghi thật' })).toBeTruthy()
  expect(payload.conversation_id).toBeUndefined()
})

it('uses saved authenticated history without uploading it as guest context', async () => {
  const saved = 'Nội dung đã lưu '.repeat(400)
  fetch.mockResolvedValueOnce(response({ messages: [{ role: 'user', content: saved }, { id: 17, role: 'assistant', content: 'Câu trả lời đã lưu.', mode: 'faq', status: 'answered', sources: [], books: [] }] }))
    .mockResolvedValueOnce(response({ ...answer, conversation_id: 12, message_id: 18 }))
  render(<ChatWindow user={{ id: 3, name: 'Bạn đọc' }} conversationId={12} />)
  await screen.findByText('Câu trả lời đã lưu.')
  send('Hỏi tiếp tự nhiên')
  await screen.findByText(answer.answer)
  expect(fetch.mock.calls[0][0]).toBe('/api/conversations/12')
  expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ message: 'Hỏi tiếp tự nhiên', conversation_id: 12 })
  expect(document.querySelector('.user-message .message-content').textContent).toBe(saved)
  expect(fetch.mock.calls[1][1]).toMatchObject({ credentials: 'include', headers: { 'X-Requested-With': 'LibraryAssistant', 'Content-Type': 'application/json' } })
})

it('shows progressive waiting messages while waiting for a slow reply', async () => {
  vi.useFakeTimers()
  try {
    let resolveReply
    fetch.mockImplementationOnce(() => new Promise(resolve => { resolveReply = resolve }))
    render(<ChatWindow user={null} />)
    send('Tìm sách Python')
    expect(screen.getByRole('status').textContent).toContain('Trợ lý đang trả lời…')
    await act(async () => { vi.advanceTimersByTime(2600) })
    expect(screen.getByRole('status').textContent).toContain('Đang đối chiếu danh mục và nguồn tài liệu…')
    await act(async () => { vi.advanceTimersByTime(5500) })
    expect(screen.getByRole('status').textContent).toContain('Đang tổng hợp câu trả lời từ nguồn thư viện')
    await act(async () => { resolveReply(response(answer)) })
    expect(screen.getByText(answer.answer)).toBeTruthy()
  } finally {
    vi.useRealTimers()
  }
})

it('carries only the latest guest summary into a question', async () => {
  const summary = { code: 'QK4827', shelves: [] }
  fetch.mockResolvedValueOnce(response({ ...answer, answer: 'Đã ghi nhận', summary }))
  render(<ChatWindow user={null} />)
  send('Hãy nhớ mã đề tài của tôi là QK4827')
  await screen.findByText('Đã ghi nhận')
  send('Mã đề tài của tôi là gì?')
  await screen.findByText(answer.answer)
  expect(JSON.parse(fetch.mock.calls[1][1].body).history.at(-1).summary).toEqual(summary)
})

it('keeps the guest summary after the page reloads', async () => {
  const summary = { code: 'QK4827', shelves: [] }
  fetch.mockResolvedValueOnce(response({ ...answer, answer: 'Đã ghi nhận', summary }))
  const page = render(<ChatWindow user={null} persistGuest />)
  send('Hãy nhớ mã đề tài của tôi là QK4827')
  await screen.findByText('Đã ghi nhận')
  page.unmount()
  render(<ChatWindow user={null} persistGuest />)
  await screen.findByText('Đã ghi nhận')
  send('Mã đề tài của tôi là gì?')
  await screen.findByText(answer.answer)
  expect(JSON.parse(fetch.mock.calls[1][1].body).history.at(-1).summary).toEqual(summary)
})
