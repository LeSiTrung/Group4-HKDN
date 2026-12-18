// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import Admin from '../src/components/Admin.jsx'
import ChatMessage from '../src/components/ChatMessage.jsx'

const response = (value, ok = true) => ({ ok, status: ok ? 200 : 503, json: async () => value })
const item = { message_id: 7, question: '<script>question</script>', answer: '<img src=x onerror=alert(1)>', comment: 'Please correct', rating: -1, status: 'answered', mode: 'faq', sources: [{ title: 'Unsafe source', url: 'javascript:alert(1)' }, { title: 'Library source', url: 'https://lic.uth.edu.vn/' }] }
const data = { items: [item], total: 21, page: 1, page_size: 20, summary: { positive: 3, negative: 18 } }
beforeEach(() => vi.stubGlobal('fetch', vi.fn().mockImplementation(async url => response(url.includes('/feedback') ? data : url.includes('/admin/books') ? { items: [], total: 0, page: 1, page_size: 20 } : []))))
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals() })

it('retries FAQ comparison without linking and keeps reader feedback out of FAQ fields', async () => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
  render(<Admin user={{ id: 1, role: 'admin' }} />)
  fireEvent.click(screen.getByRole('tab', { name: 'Phản hồi chatbot' }))
  const compare = await screen.findByRole('button', { name: 'Đối chiếu kho tri thức' })
  fetch.mockResolvedValueOnce(response({ detail: 'Không thể tra cứu' }, false))
  fireEvent.click(compare)
  expect(await screen.findByText('Không thể tra cứu')).toBeTruthy()
  fetch.mockResolvedValueOnce(response({ matches: [], degraded: true }))
  fireEvent.click(screen.getByRole('button', { name: 'Đối chiếu lại' }))
  expect(await screen.findByText(/Chưa tìm thấy FAQ/)).toBeTruthy()
  expect(screen.getByText(/Chỉ đối chiếu theo từ khóa/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Tạo tri thức từ phản hồi' }))
  const field = await screen.findByLabelText('Nội dung trả lời')
  expect(field.value).toBe('')
  expect(screen.getByText(/Nhận xét của bạn đọc — Please correct/)).toBeTruthy()
  const draft = JSON.stringify(Object.fromEntries(new FormData(field.form)))
  expect(draft).not.toContain(item.comment)
  expect(draft).not.toContain(item.answer)
})

it('shows topic signals and a suggested check independently of the rating filter', async () => {
  const insights = [{ topic: 'Gia hạn', total: 3, pending: 2, negative: 2, no_source: 1, clarify: 0, unconfirmed: 1, fallback: 0 }]
  fetch.mockImplementation(async url => response(url.includes('insights=true') ? { ...data, insights } : []))
  render(<Admin user={{ id: 1, role: 'admin' }} />)
  fireEvent.click(screen.getByRole('tab', { name: 'Phản hồi chatbot' }))
  fireEvent.click(await screen.findByText('Gia hạn · 3 lượt'))
  expect(screen.getByText(/2 chưa hữu ích · 1 thiếu nguồn/)).toBeTruthy()
  expect(screen.getByText('Xác minh quy định và ngày hiệu lực.')).toBeTruthy()
})

it('loads feedback once, renders untrusted strings as text and blocks unsafe source URLs', async () => {
  const { container } = render(<Admin user={{ id: 1, role: 'admin' }} />)
  await waitFor(() => expect(fetch).toHaveBeenCalledTimes(1))
  fireEvent.click(screen.getByRole('tab', { name: 'Phản hồi chatbot' }))
  expect(await screen.findByText(item.question)).toBeTruthy()
  expect(screen.getByText(item.answer)).toBeTruthy()
  expect(screen.getByText(item.comment)).toBeTruthy()
  expect(container.querySelector('script, img')).toBeNull()
  expect(screen.queryByRole('link', { name: 'Unsafe source' })).toBeNull()
  expect(screen.getByRole('link', { name: 'Library source' }).getAttribute('href')).toBe('https://lic.uth.edu.vn/')
  expect(fetch.mock.calls.filter(([url]) => url.includes('/admin/feedback'))).toHaveLength(1)
  expect(screen.getByText(/Hữu ích: 3/)).toBeTruthy()
})

it('paginates and resets the page on rating changes without affecting other admin endpoints', async () => {
  render(<Admin user={{ id: 1, role: 'admin' }} />)
  fireEvent.click(screen.getByRole('tab', { name: 'Phản hồi chatbot' }))
  await screen.findByText(item.question)
  fireEvent.click(screen.getByRole('button', { name: 'Trang sau' }))
  await waitFor(() => expect(fetch.mock.calls.at(-1)[0]).toContain('page=2'))
  await screen.findByText(item.question)
  fireEvent.change(screen.getByLabelText('Lọc đánh giá'), { target: { value: '-1' } })
  await waitFor(() => {
    expect(fetch.mock.calls.at(-1)[0]).toContain('rating=-1')
    expect(fetch.mock.calls.at(-1)[0]).toContain('page=1')
  })
  fireEvent.click(screen.getByRole('tab', { name: 'Danh mục' }))
  await waitFor(() => expect(fetch.mock.calls.at(-1)[0]).toBe('/api/admin/books?page=1&page_size=20'))
})

it('shows loading, empty feedback and recoverable API errors', async () => {
  let resolve
  fetch.mockImplementation(url => url.includes('/feedback') ? new Promise(done => { resolve = done }) : Promise.resolve(response([])))
  render(<Admin user={{ id: 1, role: 'admin' }} />)
  fireEvent.click(screen.getByRole('tab', { name: 'Phản hồi chatbot' }))
  expect(screen.getByRole('status').textContent).toContain('Đang tải')
  resolve(response({ ...data, items: [], total: 0 }))
  expect(await screen.findByText('Chưa có phản hồi phù hợp')).toBeTruthy()
  fetch.mockResolvedValueOnce(response({ detail: 'Feedback service unavailable' }, false))
  fireEvent.click(screen.getByRole('button', { name: 'Làm mới' }))
  expect(await screen.findByRole('alert')).toHaveProperty('textContent', 'Feedback service unavailable')
})

it('sends feedback only after the reader selects a rating', async () => {
  render(<ChatMessage item={{ id: 7, role: 'assistant', content: 'An answer' }} user={{ name: 'Reader' }} onSpeak={() => {}} />)
  const positive = screen.getByRole('button', { name: 'Câu trả lời hữu ích' })
  expect(screen.queryByText(/Đánh giá là tùy chọn/)).toBeNull()
  expect(fetch).not.toHaveBeenCalled()
  fireEvent.click(positive)
  await screen.findByText('Đã gửi đánh giá')
  expect(fetch).toHaveBeenCalledTimes(1)
  expect(fetch.mock.calls[0][0]).toBe('/api/feedback')
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ message_id: 7, rating: 1 })
})

it('does not solicit or log guest ratings', () => {
  render(<ChatMessage item={{ role: 'assistant', content: 'Guest answer' }} user={null} onSpeak={() => {}} />)
  expect(screen.queryByRole('button', { name: 'Câu trả lời hữu ích' })).toBeNull()
  expect(fetch).not.toHaveBeenCalled()
})

it('lets a reader cancel an initial negative rating and submit optional criticism', async () => {
  render(<ChatMessage item={{ id: 7, role: 'assistant', content: 'An answer' }} user={{ name: 'Reader' }} onSpeak={() => {}} />)
  const negative = screen.getByRole('button', { name: 'Câu trả lời chưa hữu ích' })
  fireEvent.click(negative)
  fireEvent.click(screen.getByRole('button', { name: 'Hủy' }))
  expect(fetch).not.toHaveBeenCalled()
  fireEvent.click(negative)
  fireEvent.change(screen.getByLabelText('Góp ý (tùy chọn)'), { target: { value: '  Thiếu nguồn.  ' } })
  expect(fetch).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: 'Gửi đánh giá' }))
  await waitFor(() => expect(negative.getAttribute('aria-pressed')).toBe('true'))
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ message_id: 7, rating: -1, comment: 'Thiếu nguồn.' })
})

it('switches a saved rating in either direction with a single click', async () => {
  render(<ChatMessage item={{ id: 7, role: 'assistant', content: 'An answer', feedback_rating: 1 }} user={{ name: 'Reader' }} onSpeak={() => {}} />)
  const positive = screen.getByRole('button', { name: 'Câu trả lời hữu ích' })
  const negative = screen.getByRole('button', { name: 'Câu trả lời chưa hữu ích' })
  expect(positive.getAttribute('aria-pressed')).toBe('true')
  fireEvent.click(negative)
  await waitFor(() => expect(negative.getAttribute('aria-pressed')).toBe('true'))
  expect(positive.getAttribute('aria-pressed')).toBe('false')
  fireEvent.click(screen.getByRole('button', { name: 'Đóng' }))
  expect(negative.getAttribute('aria-pressed')).toBe('true')
  fireEvent.click(positive)
  await waitFor(() => expect(positive.getAttribute('aria-pressed')).toBe('true'))
  expect(negative.getAttribute('aria-pressed')).toBe('false')
  expect(fetch.mock.calls.map(([, options]) => JSON.parse(options.body))).toEqual([
    { message_id: 7, rating: -1 }, { message_id: 7, rating: 1 },
  ])
})
