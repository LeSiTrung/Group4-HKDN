// @vitest-environment jsdom
import React from 'react'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import ChatWindow from '../src/components/ChatWindow.jsx'
import Shortcuts from '../src/components/Shortcuts.jsx'

const question = 'Thư viện mở cửa lúc mấy giờ?'
const success = { answer: 'Mở cửa lúc 7 giờ 30.', status: 'answered' }
function reply(payload, status = 200, retryAfter) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: {
      'Content-Type': 'application/json',
      ...(retryAfter === undefined ? {} : { 'Retry-After': retryAfter }),
    },
  })
}
const composer = () => screen.getByRole('form', { name: 'Gửi câu hỏi' })
const draft = () => screen.getByLabelText('Câu hỏi của bạn')
const send = () => screen.getByRole('button', { name: 'Gửi câu hỏi' })
const type = text => fireEvent.change(draft(), { target: { value: text } })
const tick = ms => act(async () => { await vi.advanceTimersByTimeAsync(ms) })
function screenForChat(props = {}) {
  return <><Shortcuts staff={false} /><ChatWindow user={null} {...props} /></>
}

beforeEach(() => {
  vi.useFakeTimers()
  vi.stubGlobal('fetch', vi.fn())
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }))
  Element.prototype.scrollIntoView = vi.fn()
})

afterEach(async () => {
  await tick(86500000)
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

it.each([false, true])('waits for an explicit cooldown without losing edits or reposting (SSE=%s)', async streaming => {
  fetch.mockResolvedValueOnce(reply({ detail: 'Máy chủ tạm nghỉ.', code: 'machine_cooldown', retryAfterSeconds: 3 }, 503))
    .mockResolvedValueOnce(reply(success))
  render(screenForChat({ streaming }))
  type(question)
  await act(async () => fireEvent.click(send()))

  expect(send().disabled).toBe(true)
  expect(screen.getByRole('alert').textContent).toContain('3 giây')
  expect(draft().value).toBe(question)
  expect(draft().disabled).toBe(false)

  type(question + ' Hôm nay.')
  await act(async () => {
    fireEvent.click(send())
    fireEvent.keyDown(draft(), { key: 'Enter' })
    fireEvent.submit(composer())
    fireEvent.click(screen.getByRole('button', { name: /Giờ phục vụ/ }))
  })
  expect(fetch).toHaveBeenCalledTimes(1)
  expect(draft().value).toBe(question + ' Hôm nay.')

  await tick(2000)
  expect(screen.getByRole('alert').textContent).toContain('1 giây')
  expect(send().disabled).toBe(true)
  await tick(1000)
  expect(screen.queryByRole('alert')).toBeNull()
  expect(send().disabled).toBe(false)
  expect(fetch).toHaveBeenCalledTimes(1)

  await act(async () => fireEvent.keyDown(draft(), { key: 'Enter' }))
  expect(fetch).toHaveBeenCalledTimes(2)
  const path = streaming ? '/api/chat/stream' : '/api/chat'
  expect(fetch.mock.calls.map(([url]) => url)).toEqual([path, path])
  expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ message: question + ' Hôm nay.' })
  expect(screen.getByText(success.answer)).toBeTruthy()
})

it('takes an explicit header delay for a recognized 503, not an arbitrary 503', async () => {
  fetch.mockResolvedValueOnce(reply({ detail: 'Đường truyền tạm gián đoạn.' }, 503, '2'))
    .mockResolvedValueOnce(reply({ detail: 'Máy chủ tạm ngắt.', code: 'origin_unavailable' }, 503, '2'))
    .mockResolvedValueOnce(reply(success))
  render(screenForChat())
  type(question)
  await act(async () => fireEvent.submit(composer()))
  expect(screen.getByRole('alert').textContent).toContain('Đường truyền tạm gián đoạn.')
  expect(send().disabled).toBe(false)

  await act(async () => fireEvent.submit(composer()))
  expect(screen.getByRole('alert').textContent).toContain('2 giây')
  expect(send().disabled).toBe(true)
  await tick(2000)
  expect(send().disabled).toBe(false)
  expect(fetch).toHaveBeenCalledTimes(2)
})

it('keeps a catalog prompt as a manual draft during and after cooldown, preserving its document ID', async () => {
  fetch.mockResolvedValueOnce(reply({ detail: 'Máy chủ tạm nghỉ.', code: 'machine_cooldown', retryAfterSeconds: 2 }, 503))
    .mockResolvedValueOnce(reply(success))
  const onConsumePrompt = vi.fn()
  const { rerender } = render(screenForChat({ onConsumePrompt }))
  type(question)
  await act(async () => fireEvent.submit(composer()))
  const prompt = { text: 'Tóm tắt cuốn sách Python', autoSend: true, bookId: 51 }
  type('')
  rerender(screenForChat({ pendingPrompt: prompt, onConsumePrompt }))
  expect(draft().value).toBe(prompt.text)
  expect(onConsumePrompt).toHaveBeenCalledTimes(1)
  expect(fetch).toHaveBeenCalledTimes(1)
  await tick(2000)
  expect(fetch).toHaveBeenCalledTimes(1)

  await act(async () => fireEvent.click(send()))
  expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ message: prompt.text, book_id: 51 })
})
