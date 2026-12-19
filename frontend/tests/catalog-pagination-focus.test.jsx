// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import Catalog from '../src/components/Catalog.jsx'

const response = (value, status = 200) => ({ ok: status < 400, status, json: async () => value })
const pageResult = (page, title) => response({
  source: 'local', page, page_size: 20, total: 42,
  items: [{ id: page, title, url: 'https://example.test/record/' + page }],
})

let scroll
beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn())
  history.replaceState(null, '', '#catalog?q=Python&source=local')
  scroll = vi.fn()
  Object.defineProperty(Element.prototype, 'scrollIntoView', { configurable: true, value: scroll })
})
afterEach(() => {
  cleanup()
  delete Element.prototype.scrollIntoView
  vi.unstubAllGlobals()
  history.replaceState(null, '', '#catalog')
})

function pendingPage() {
  let resolve
  const promise = new Promise(done => { resolve = done })
  fetch.mockReturnValueOnce(promise)
  return answer => act(async () => resolve(answer))
}
function clickPager(name) {
  const button = screen.getByRole('button', { name })
  button.focus()
  fireEvent.click(button)
  return button
}
function activeHeading() {
  return screen.getByRole('heading', { name: '42 tài liệu · Danh mục đã đối chiếu' })
}

it('keeps page one usable while loading and scrolls to the landed results, in either direction', async () => {
  fetch.mockResolvedValueOnce(pageResult(1, 'Tài liệu trang một'))
  const next = pendingPage()
  const previous = pendingPage()
  render(<Catalog persistHash />)
  await screen.findByRole('link', { name: 'Tài liệu trang một' })
  expect(scroll).not.toHaveBeenCalled()

  const button = clickPager('Trang sau')
  expect(document.activeElement).toBe(button)
  expect(button.getAttribute('aria-disabled')).toBe('true')
  expect(screen.getByText('Trang 1 / 3')).toBeTruthy()
  expect(location.hash).not.toContain('page=2')
  expect(scroll).not.toHaveBeenCalled()
  fireEvent.click(button)
  expect(fetch).toHaveBeenCalledTimes(2)

  await next(pageResult(2, 'Tài liệu trang hai'))
  expect(screen.getByRole('link', { name: 'Tài liệu trang hai' })).toBeTruthy()
  expect(document.activeElement).toBe(activeHeading())
  expect(scroll).toHaveBeenCalledExactlyOnceWith({ behavior: 'instant', block: 'start' })
  expect(location.hash).toContain('page=2')
  clickPager('Trang trước')
  await previous(pageResult(1, 'Tài liệu trang một'))
  expect(document.activeElement).toBe(activeHeading())
  expect(scroll).toHaveBeenCalledTimes(2)
  expect(location.hash).not.toContain('page=')
})

it('retains the displayed page, URL and pager focus after a failure, then permits the same request', async () => {
  fetch.mockResolvedValueOnce(pageResult(1, 'Tài liệu trang một'))
  const failed = pendingPage()
  const retry = pendingPage()
  render(<Catalog persistHash />)
  await screen.findByText('Tài liệu trang một')
  const button = clickPager('Trang sau')
  await failed(response({ detail: 'Mục lục tạm bận.' }, 503))

  expect(screen.getByRole('alert').textContent).toContain('Không tải được trang 2. Mục lục tạm bận.')
  expect(screen.getByText('Trang 1 / 3')).toBeTruthy()
  expect(screen.getByText('Tài liệu trang một')).toBeTruthy()
  expect(location.hash).not.toContain('page=')
  expect(document.activeElement).toBe(button)
  expect(scroll).not.toHaveBeenCalled()
  fireEvent.click(button)
  await retry(pageResult(2, 'Tài liệu trang hai'))
  expect(fetch.mock.calls[1][0]).toBe(fetch.mock.calls[2][0])
  expect(screen.queryByRole('alert')).toBeNull()
  expect(document.activeElement).toBe(activeHeading())
})

it('does not steal focus when the reader goes back to the search box while a page loads', async () => {
  fetch.mockResolvedValueOnce(pageResult(1, 'Tài liệu trang một'))
  const next = pendingPage()
  render(<Catalog persistHash />)
  await screen.findByText('Tài liệu trang một')
  clickPager('Trang sau')
  const input = screen.getByRole('textbox', { name: 'Từ khóa tìm kiếm' })
  input.focus()
  await next(pageResult(2, 'Tài liệu trang hai'))
  expect(screen.getByText('Trang 2 / 3')).toBeTruthy()
  expect(document.activeElement).toBe(input)
  expect(scroll).not.toHaveBeenCalled()
})

it('ignores a late page completion when the reader cleared the route while loading', async () => {
  fetch.mockResolvedValueOnce(pageResult(1, 'Tài liệu trang một'))
  const next = pendingPage()
  render(<Catalog persistHash />)
  await screen.findByText('Tài liệu trang một')
  clickPager('Trang sau')
  act(() => {
    history.replaceState(null, '', '#catalog')
    window.dispatchEvent(new HashChangeEvent('hashchange'))
  })
  await next(pageResult(2, 'Kết quả cũ không được trở lại'))
  expect(location.hash).toBe('#catalog')
  expect(screen.queryByText('Kết quả cũ không được trở lại')).toBeNull()
  expect(scroll).not.toHaveBeenCalled()
})
