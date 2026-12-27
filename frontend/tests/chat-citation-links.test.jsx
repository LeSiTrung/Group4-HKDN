// @vitest-environment jsdom
import React from 'react'
import { afterEach, expect, it } from 'vitest'
import { cleanup, render, screen, within } from '@testing-library/react'
import ChatMessage from '../src/components/ChatMessage.jsx'

const sectionLabel = 'Nguồn đối chiếu bổ sung'
const lic = 'https://lic.example.invalid/huong-dan-the'
const opac = 'https://opac.example.invalid/bieu-ghi/42'
const base = { role: 'assistant', status: 'needs_confirmation', content: 'Thư viện chưa công bố việc dùng loại thẻ này.' }

afterEach(cleanup)

it('exposes safe, distinct evidence omitted from the answer and preserves the uncertainty label', () => {
  render(<ChatMessage item={{
    ...base,
    sources: [
      { title: 'Hướng dẫn thẻ sinh viên điện tử', url: lic },
      { title: 'Thông tin trùng', url: ' HTTPS://LIC.EXAMPLE.INVALID/huong-dan-the ' },
      { title: '', url: opac },
      { title: 'Liên kết chưa bảo mật', url: 'http://example.invalid/guide' },
      { title: 'URL có thông tin đăng nhập', url: 'https://reader:placeholder@example.invalid/' },
      { title: 'Không có URL' },
    ],
  }} />)
  expect(screen.getByText('Cần xác nhận')).toBeTruthy()
  const group = screen.getByRole('group', { name: sectionLabel })
  const links = within(group).getAllByRole('link')
  expect(links.map(link => link.getAttribute('href'))).toEqual([lic, opac])
  expect(links[0].textContent).toContain('Hướng dẫn thẻ sinh viên điện tử')
  expect(links[0].textContent).toContain('lic.example.invalid/huong-dan-the')
  expect(links[1].textContent).toContain('opac.example.invalid/bieu-ghi/42')
  for (const link of links) {
    expect(link.getAttribute('target')).toBe('_blank')
    expect(link.getAttribute('rel')).toBe('noopener noreferrer')
  }
  expect(within(group).queryByText('Thông tin trùng')).toBeNull()
})

it('makes no extra links when evidence is already present in rendered Markdown or book cards', () => {
  render(<ChatMessage item={{
    ...base,
    status: 'reviewed_public',
    content: 'Xem **[Hướng dẫn](https://lic.example.invalid/huong-dan-the)**.',
    sources: [{ title: 'Nguồn', url: lic }, { title: 'Biểu ghi', url: opac }],
    books: [{ id: 42, title: 'Sách thử', kind: 'books', url: opac }],
  }} />)
  expect(screen.getByRole('link', { name: 'Hướng dẫn' }).getAttribute('href')).toBe(lic)
  expect(screen.getByRole('link', { name: 'Sách thử' }).getAttribute('href')).toBe(opac)
  expect(screen.queryByRole('group', { name: sectionLabel })).toBeNull()
})

it('treats a URL in code text as not linked and keeps other Markdown source links unchanged', () => {
  render(<ChatMessage item={{
    ...base,
    status: 'answered',
    content: 'Ký hiệu trong mã: `https://lic.example.invalid/huong-dan-the`.\n\nXem https://opac.example.invalid/bieu-ghi/42.',
    sources: [{ title: 'Hướng dẫn', url: lic }, { title: 'Biểu ghi', url: opac }],
  }} />)
  const group = screen.getByRole('group', { name: sectionLabel })
  const links = within(group).getAllByRole('link')
  expect(links.map(link => link.getAttribute('href'))).toEqual([lic])
  expect(screen.getByRole('link', { name: opac }).getAttribute('href')).toBe(opac)
})

it.each(['not_found', 'clarify', 'fallback'])('does not present a %s lookup hint as evidence for an answer', status => {
  render(<ChatMessage item={{ ...base, status, sources: [{ title: 'Tìm OPAC', url: opac }] }} />)
  expect(screen.queryByRole('group', { name: sectionLabel })).toBeNull()
})

it('does not attribute evidence to an incomplete message', () => {
  render(<ChatMessage item={{ ...base, incomplete: true, sources: [{ title: 'Guide', url: lic }] }} />)
  expect(screen.queryByRole('group', { name: sectionLabel })).toBeNull()
})

it('keeps quoted links in the origin panel and other links in the supplemental group', () => {
  const { container } = render(<ChatMessage item={{ ...base, mode: 'faq', sources: [
    { title: 'Trùng', url: lic }, { title: 'Gốc', url: lic, excerpt: 'Câu gốc.' }, { title: 'Khác', url: opac },
  ] }} />)
  expect(container.querySelectorAll(`a[href="${lic}"]`)).toHaveLength(1)
  expect(container.querySelector('blockquote').textContent).toBe('Câu gốc.')
  expect(within(screen.getByRole('group', { name: sectionLabel })).getByRole('link').href).toBe(opac)
})
