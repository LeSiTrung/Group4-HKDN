// @vitest-environment jsdom
import React from 'react'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import AnswerOrigin from '../src/components/AnswerOrigin.jsx'

afterEach(cleanup)

const source = { title: 'Hướng dẫn', url: 'https://lic.ut.edu.vn/', checked_at: '2026-11-02' }

it('says what AI did and when the source was checked', () => {
  render(<AnswerOrigin item={{ mode: 'rag', status: 'answered', sources: [source] }} />)
  expect(screen.getByText(/AI chỉ trả về số thứ tự/)).toBeTruthy()
  expect(screen.getByText(/đối chiếu gần nhất ngày 2\/11\/2026/)).toBeTruthy()
})

it('says no AI wrote an answer read from the records', () => {
  render(<AnswerOrigin item={{ mode: 'catalog', status: 'answered', sources: [source] }} />)
  expect(screen.getByText(/Không dùng AI để viết/)).toBeTruthy()
})

it.each([
  { mode: 'faq', status: 'answered', sources: [] },
  { mode: 'rag', status: 'clarify', sources: [source] },
  { mode: 'other', status: 'answered', sources: [source] },
  { mode: 'rag', status: 'answered', sources: [source], incomplete: true },
])('stays silent when there is nothing to explain: %o', item => {
  expect(render(<AnswerOrigin item={item} />).container.innerHTML).toBe('')
})

it.each([
  ['verified', 'Thư viện đã xác nhận.'],
  ['reviewed_public', 'Nhóm đã đối chiếu với trang công khai.'],
])('quotes exact text and attributes only the supplied review (%s)', (review, label) => {
  const excerpt = 'Câu 1.\nCâu **2**.'
  const { container } = render(<AnswerOrigin item={{ mode: 'rag', status: 'answered', sources: [{ ...source, excerpt, review }] }} />)
  expect(container.querySelector('details').open).toBe(false)
  expect(container.querySelector('blockquote').textContent).toBe(excerpt)
  expect(screen.getByText(label)).toBeTruthy()
  expect(screen.getByText(source.title).getAttribute('href')).toBe(source.url)
  expect(container.querySelector('time').textContent).toBe('2/11/2026')
})

it('does not infer a review, date or safe URL from the answer status', () => {
  const { container } = render(<AnswerOrigin item={{ mode: 'faq', status: 'reviewed_public',
    sources: [{ excerpt: 'Câu gốc.', review: 'other', checked_at: '2026-02-30', url: 'javascript:void(0)' }] }} />)
  expect(container.querySelector('blockquote').textContent).toBe('Câu gốc.')
  expect(container.querySelector('a, time')).toBeNull()
  expect(container.textContent).not.toMatch(/đã xác nhận|đối chiếu/i)
})

it('leaves out an entry the answer already repeats and never calls it the page\'s own words', () => {
  const item = { mode: 'faq', status: 'answered', content: 'Mang laptop được.', sources: [{ ...source, excerpt: 'Mang laptop được.', review: 'reviewed_public' }] }
  const { container } = render(<AnswerOrigin item={item} />)
  expect(container.querySelector('blockquote')).toBeNull()
  expect(screen.getByText('Biên soạn từ:')).toBeTruthy()
  expect(screen.getByText(source.title).getAttribute('href')).toBe(source.url)
})
