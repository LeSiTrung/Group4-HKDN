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
