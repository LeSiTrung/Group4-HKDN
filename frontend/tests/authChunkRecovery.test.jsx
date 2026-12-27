// @vitest-environment jsdom
import React from 'react'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import App from '../src/App.jsx'
import { AuthModal } from '../src/components/AuthModal.jsx'
import { lazyWithPreload } from '../src/components/lazyViews.js'
import { resetApiSession } from '../src/services/chatApi.js'

const gate = vi.hoisted(() => ({ view: null }))
vi.mock('@views', async importOriginal => {
  const views = await importOriginal()
  const { createElement } = await import('react')
  function DeferredAuth(props) {
    return createElement(gate.view, props)
  }
  DeferredAuth.preload = () => gate.view.preload()
  DeferredAuth.reset = () => gate.view.reset()
  return { ...views, AuthModal: DeferredAuth }
})

const body = (data, status = 200) => ({ ok: status === 200, status, json: async () => data })
let bootRequests, load, fail

beforeEach(() => {
  resetApiSession()
  localStorage.clear()
  sessionStorage.clear()
  history.replaceState(null, '', '#chat')
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }))
  vi.stubGlobal('fetch', vi.fn((url) => {
    if (url === '/health') return Promise.resolve(body({ status: 'ok', capabilities: {} }))
    if (url === '/api/auth/me') return Promise.resolve(body({ detail: 'Vui lòng đăng nhập.' }, 401))
    throw new Error('Unexpected request in auth UI fixture: ' + url)
  }))
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
  Element.prototype.scrollIntoView = vi.fn()
  const first = new Promise((_, reject) => { fail = reject })
  load = vi.fn().mockImplementationOnce(() => first).mockResolvedValue({ default: AuthModal })
  gate.view = lazyWithPreload(load)
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('warms guest login at idle without starting another session request', async () => {
  const idle = vi.fn()
  vi.stubGlobal('requestIdleCallback', idle)
  render(<App />)
  await screen.findByLabelText('Câu hỏi của bạn')
  // The composer shows before the session answer, and only then is the idle work scheduled.
  await waitFor(() => expect(idle).toHaveBeenCalled())
  expect(load).not.toHaveBeenCalled()
  const calls = fetch.mock.calls.length
  await act(async () => { idle.mock.calls[0][0]() })
  expect(load).toHaveBeenCalledTimes(1)
  expect(fetch).toHaveBeenCalledTimes(calls)
  expect(screen.queryByRole('dialog')).toBeNull()
})

async function openAndFail() {
  render(<App />)
  const opener = await screen.findByRole('button', { name: 'Đăng nhập / Đăng ký', exact: true })
  await waitFor(() => expect(opener.disabled).toBe(false))
  const composer = screen.getByLabelText('Câu hỏi của bạn')
  fireEvent.change(composer, { target: { value: 'Nháp chưa gửi về thư viện' } })
  bootRequests = fetch.mock.calls.length
  opener.focus()
  fireEvent.click(opener)
  await act(async () => { fail(new Error('auth module unavailable')) })
  const errorDialog = await screen.findByRole('dialog', { name: 'Không tải được hộp đăng nhập' })
  expect(screen.getByLabelText('Câu hỏi của bạn')).toBe(composer)
  expect(composer.value).toBe('Nháp chưa gửi về thư viện')
  expect(fetch).toHaveBeenCalledTimes(bootRequests)
  return { opener, composer, errorDialog }
}

it('isolates a failed auth chunk and lets the reader dismiss it without losing the draft', async () => {
  const { opener, composer, errorDialog } = await openAndFail()
  expect(within(errorDialog).getByRole('alert').textContent).toContain('tiếp tục soạn câu hỏi')
  expect(document.activeElement).toBe(within(errorDialog).getByRole('button', { name: 'Thử lại' }))
  fireEvent(errorDialog, new Event('cancel', { cancelable: true }))
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(document.activeElement).toBe(opener)
  expect(composer.value).toBe('Nháp chưa gửi về thư viện')
  expect(fetch).toHaveBeenCalledTimes(bootRequests)

  fireEvent.click(opener)
  expect(await screen.findByRole('dialog', { name: 'Chào mừng bạn trở lại' })).toBeTruthy()
  expect(load).toHaveBeenCalledTimes(2)
})

it('retries the failed module in place without signing in or navigating', async () => {
  const { opener, composer, errorDialog } = await openAndFail()
  fireEvent.click(within(errorDialog).getByRole('button', { name: 'Thử lại' }))
  const login = await screen.findByRole('dialog', { name: 'Chào mừng bạn trở lại' })
  expect(within(login).getByLabelText('Email')).toBeTruthy()
  expect(load).toHaveBeenCalledTimes(2)
  expect(location.hash).toBe('#chat')
  expect(fetch).toHaveBeenCalledTimes(bootRequests)
  fireEvent.click(within(login).getByRole('button', { name: 'Đóng hộp thoại' }))
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(document.activeElement).toBe(opener)
  expect(composer.value).toBe('Nháp chưa gửi về thư viện')
})

it('offers a manual page refresh instead of repeating a failed second module load', async () => {
  load.mockRejectedValueOnce(new Error('second module unavailable'))
  const { opener, composer, errorDialog } = await openAndFail()
  fireEvent.click(within(errorDialog).getByRole('button', { name: 'Thử lại' }))
  const next = await screen.findByRole('dialog', { name: 'Không tải được hộp đăng nhập' })
  expect(within(next).queryByRole('button', { name: 'Thử lại' })).toBeNull()
  expect(document.activeElement).toBe(within(next).getByRole('button', { name: 'Tải lại trang' }))
  expect(load).toHaveBeenCalledTimes(2)
  expect(fetch).toHaveBeenCalledTimes(bootRequests)
  fireEvent.click(within(next).getByRole('button', { name: 'Đóng hộp thoại' }))
  expect(document.activeElement).toBe(opener)
  expect(composer.value).toBe('Nháp chưa gửi về thư viện')
})
