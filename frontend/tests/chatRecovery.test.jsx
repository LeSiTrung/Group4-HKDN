// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import ChatWindow from '../src/components/ChatWindow.jsx'
import { resetApiSession, streamChat } from '../src/services/chatApi.js'

const question = 'Thư viện mở cửa lúc mấy giờ?'
const done = {
  answer: 'Thư viện mở cửa lúc 7 giờ 30.',
  status: 'answered',
  mode: 'faq',
  conversation_id: null,
  sources: [],
  books: [],
  suggestions: [],
}
const reply = (json, status = 200, type = 'application/json') => ({
  ok: status >= 200 && status < 300,
  status,
  headers: new Headers({ 'content-type': type }),
  json,
})
const postPaths = () => fetch.mock.calls.map(([url]) => url)
const sendDraft = () => fireEvent.submit(screen.getByRole('form', { name: 'Gửi câu hỏi' }))
function typeQuestion() {
  fireEvent.change(screen.getByLabelText('Câu hỏi của bạn'), { target: { value: question } })
}

beforeEach(() => {
  resetApiSession()
  vi.stubGlobal('fetch', vi.fn())
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }))
  vi.stubGlobal('scrollTo', vi.fn())
  Element.prototype.scrollIntoView = vi.fn()
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

it('offers manual retry for an unexpected successful stream response without replaying the POST', async () => {
  fetch.mockResolvedValueOnce(reply(async () => { throw new SyntaxError('HTML, not JSON') }, 200, 'text/html'))
    .mockResolvedValueOnce(reply(async () => done))
  render(<ChatWindow user={null} streaming />)
  typeQuestion()
  await act(async () => sendDraft())

  expect(postPaths()).toEqual(['/api/chat/stream'])
  expect(screen.getByRole('alert').textContent).toMatch(/dữ liệu không hợp lệ/)
  expect(screen.getByLabelText('Câu hỏi của bạn').value).toBe(question)
  expect(screen.queryByRole('log', { name: 'Lịch sử hội thoại' })).toBeNull()
  expect(screen.getByRole('button', { name: 'Gửi câu hỏi' }).disabled).toBe(false)

  await act(async () => sendDraft())
  expect(postPaths()).toEqual(['/api/chat/stream', '/api/chat/stream'])
  expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ message: question })
  expect(within(screen.getByRole('log', { name: 'Lịch sử hội thoại' })).getAllByText(question)).toHaveLength(1)
  expect(screen.getByText(done.answer)).toBeTruthy()
})

it('does not replay a successful stream POST when reading its JSON body times out', async () => {
  vi.useFakeTimers()
  fetch.mockImplementationOnce(async (_url, { signal }) => reply(() => new Promise((_, reject) => {
    signal.addEventListener('abort', () => reject(new DOMException('Body timed out', 'AbortError')))
  }))).mockResolvedValueOnce(reply(async () => done))
  render(<ChatWindow user={null} streaming />)
  typeQuestion()
  await act(async () => sendDraft())
  await act(async () => { await vi.advanceTimersByTimeAsync(90000) })

  expect(postPaths()).toEqual(['/api/chat/stream'])
  expect(screen.getByRole('alert').textContent).toMatch(/chưa phản hồi kịp/)
  expect(screen.getByLabelText('Câu hỏi của bạn').value).toBe(question)
})

it('does not silently replay when a network failure occurs before the stream response', async () => {
  fetch.mockRejectedValueOnce(new DOMException('Connection lost after send', 'NetworkError'))
    .mockResolvedValueOnce(reply(async () => done))
  await expect(streamChat(question, 8, undefined)).rejects.toThrow(/không thể kết nối/i)
  expect(postPaths()).toEqual(['/api/chat/stream'])
})

it.each([404, 405])('falls back only when the server does not implement SSE (%s)', async status => {
  fetch.mockResolvedValueOnce(reply(async () => ({ detail: status === 404 ? 'Not Found' : 'Method Not Allowed' }), status))
    .mockResolvedValueOnce(reply(async () => done))
  await expect(streamChat(question, null, [])).resolves.toEqual(done)
  expect(postPaths()).toEqual(['/api/chat/stream', '/api/chat'])
})

it('does not replay an application 404 for a deleted conversation', async () => {
  fetch.mockResolvedValueOnce(reply(async () => ({ detail: 'Không tìm thấy hội thoại.' }), 404))
    .mockResolvedValueOnce(reply(async () => done))
  await expect(streamChat(question, 8, undefined)).rejects.toMatchObject({
    status: 404,
    message: 'Không tìm thấy hội thoại.',
  })
  expect(postPaths()).toEqual(['/api/chat/stream'])
})

it('does not accept a success payload without the chat answer/status shape', async () => {
  fetch.mockResolvedValueOnce(reply(async () => ({ answer: 'Văn bản không phải phản hồi chat', status: 200 })))
  await expect(streamChat(question, null, [])).rejects.toThrow(/dữ liệu không hợp lệ/)
  expect(postPaths()).toEqual(['/api/chat/stream'])
})

it('keeps the question without retrying when the reader stops while JSON is loading', async () => {
  fetch.mockImplementationOnce(async (_url, { signal }) => reply(() => new Promise((_, reject) => {
    signal.addEventListener('abort', () => reject(new DOMException('Reader stopped', 'AbortError')))
  }))).mockResolvedValueOnce(reply(async () => done))
  render(<ChatWindow user={null} streaming />)
  typeQuestion()
  await act(async () => sendDraft())
  await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Dừng trả lời' })))

  expect(postPaths()).toEqual(['/api/chat/stream'])
  expect(screen.queryByRole('alert')).toBeNull()
  expect(screen.getByLabelText('Câu hỏi của bạn').value).toBe(question)
  expect(screen.getByText('Đã dừng câu trả lời.')).toBeTruthy()
})
