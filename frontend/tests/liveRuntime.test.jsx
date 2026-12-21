
// @vitest-environment jsdom
import React from 'react'
import { act, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import AdminOverview from '../src/components/AdminOverview.jsx'

it('refreshes live metrics only while visible and stops after unmount', async () => {
  vi.useFakeTimers()
  const fetch = vi.fn(async () => ({
    ok: true, status: 200, json: async () => ({ resources: { cpus: 4, cpu_percent: 37 } }),
  }))
  vi.stubGlobal('fetch', fetch)
  const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(true)
  const view = render(<AdminOverview rows={{runtime:{resources:{cpus:4}}}} />)
  try {
    await act(async () => vi.advanceTimersByTimeAsync(15000))
    expect(fetch).not.toHaveBeenCalled()
    hidden.mockReturnValue(false)
    document.dispatchEvent(new Event('visibilitychange'))
    await act(async () => vi.advanceTimersByTimeAsync(0))
    expect(screen.getByText('37%')).toBeTruthy()
    expect(fetch).toHaveBeenCalledTimes(1)
    await act(async () => vi.advanceTimersByTimeAsync(14999))
    expect(fetch).toHaveBeenCalledTimes(1)
    await act(async () => vi.advanceTimersByTimeAsync(1))
    expect(fetch).toHaveBeenCalledTimes(2)
    view.unmount()
    await vi.advanceTimersByTimeAsync(30000)
    expect(fetch).toHaveBeenCalledTimes(2)
  } finally {
    view.unmount()
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
    vi.useRealTimers()
  }
})
