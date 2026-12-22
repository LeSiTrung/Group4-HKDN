// @vitest-environment jsdom
import React from 'react'
import { afterEach, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import AdminOverview from '../src/components/AdminOverview.jsx'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

it('routes from live counts, hides disabled loans and focuses the requested section', () => {
  const onNavigateTab = vi.fn()
  const rows = { overview: {
    operations: { circulation_overdue: 5, renewals_pending: 3 },
    chatbot: { daily_trend: [{ date: '2026-12-01', total: 1, resolved: 0, unresolved: 1 }] },
  } }
  render(<AdminOverview rows={rows} circulationEnabled={false} onNavigateTab={onNavigateTab} />)
  expect(screen.queryByRole('button', { name: /Phiếu mượn quá hạn/ })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: /Gia hạn chờ xử lý 3/ }))
  expect(onNavigateTab).toHaveBeenCalledWith('renewals')
  fireEvent.click(screen.getByRole('button', { name: 'Xuất báo cáo' }))
  expect(document.activeElement.id).toBe('overview-exports')
  fireEvent.click(screen.getByText('Xem số liệu từng ngày'))
  expect(screen.getByRole('table', { name: 'Số lượt trả lời theo ngày UTC' })).toBeTruthy()
})

it('separates answers that point to the librarian from questions left unanswered', () => {
  const day = { date: '2026-12-22', total: 5, resolved: 2, unresolved: 3, caveated: 2 }
  const { container } = render(<AdminOverview rows={{ overview: { chatbot: { daily_trend: [day] } } }} />)
  expect(screen.getByTitle('22/12: 5 lượt (2 trọn vẹn, 2 kèm lưu ý, 1 chưa trả lời được)')).toBeTruthy()
  expect(['resolved', 'caveated', 'unresolved'].map(part => container.querySelector(`.trend-bar-${part}`).style.height)).toEqual(['40%', '40%', '20%'])
  const cells = [...container.querySelectorAll('details td')].slice(0, 4)
  expect(cells.map(cell => cell.textContent)).toEqual(['5', '2', '2', '1'])
})

it('pauses hidden runtime polling, resumes once when overdue and cancels on unmount', async () => {
  vi.useFakeTimers()
  const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(true)
  const fetchMock = vi.fn(async () => new Response(JSON.stringify({ requests_total: 157 })))
  vi.stubGlobal('fetch', fetchMock)
  const view = render(<AdminOverview rows={{ runtime: {} }} />)
  await act(async () => vi.advanceTimersByTimeAsync(60000))
  expect(fetchMock).not.toHaveBeenCalled()
  hidden.mockReturnValue(false)
  document.dispatchEvent(new Event('visibilitychange'))
  document.dispatchEvent(new Event('visibilitychange'))
  await act(async () => vi.advanceTimersByTimeAsync(1))
  expect(fetchMock).toHaveBeenCalledTimes(1)
  expect(screen.getByText('157')).toBeTruthy()
  view.unmount()
  await act(async () => vi.advanceTimersByTimeAsync(60000))
  expect(fetchMock).toHaveBeenCalledTimes(1)
})
