// @vitest-environment jsdom
import React from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import AdminOverview from '../src/components/AdminOverview.jsx'
import { downloadApiFile } from '../src/services/chatApi.js'

vi.mock('../src/services/chatApi.js', async importOriginal => {
  const actual = await importOriginal()
  return { ...actual, downloadApiFile: vi.fn() }
})

afterEach(() => {
  cleanup()
  vi.resetAllMocks()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

const overview = (rows, busy = false) =>
  <AdminOverview rows={rows} busy={busy} onReindex={vi.fn()} />

const backupButton = () => screen.queryByRole('button', { name: /Tải bản sao lưu/ })

describe('AdminOverview database backup capability', () => {
  it.each([
    ['missing database', undefined],
    ['missing engine', {}],
    ['unrecognized engine', { engine: 'other' }],
  ])('hides SQLite actions for %s', (_case, database) => {
    render(overview({ database }))
    expect(backupButton()).toBeNull()
    expect(screen.getByText(/Chưa xác định loại cơ sở dữ liệu/)).toBeTruthy()
    expect(downloadApiFile).not.toHaveBeenCalled()
  })

  it('keeps PostgreSQL guidance without exposing or calling SQLite backup', () => {
    render(overview({ database: { engine: 'postgresql' } }))
    expect(screen.getByRole('heading', { name: 'Sao lưu cơ sở dữ liệu (PostgreSQL)' })).toBeTruthy()
    expect(screen.getByText('pg_dump -Fc -n uth_library')).toBeTruthy()
    expect(backupButton()).toBeNull()
    expect(downloadApiFile).not.toHaveBeenCalled()
  })

  it('permits one explicit SQLite request and reports the result', async () => {
    let resolve
    vi.mocked(downloadApiFile).mockReturnValueOnce(new Promise(done => { resolve = done }))
    render(overview({ database: { engine: 'sqlite' } }))
    const button = screen.getByRole('button', { name: 'Tải bản sao lưu (.sqlite3)' })
    act(() => {
      fireEvent.click(button)
      fireEvent.click(button)
    })
    expect(downloadApiFile).toHaveBeenCalledTimes(1)
    expect(downloadApiFile).toHaveBeenCalledWith('/admin/backup', expect.stringMatching(/\.sqlite3$/), { method: 'POST' })
    expect(screen.getByRole('button', { name: 'Đang tạo bản sao lưu…' }).disabled).toBe(true)
    await act(async () => { resolve('fixture.sqlite3') })
    expect(screen.getByRole('status').textContent).toContain('fixture.sqlite3')
    expect(screen.getByRole('button', { name: 'Tải bản sao lưu (.sqlite3)' }).disabled).toBe(false)
  })

  it('does not unlock backup after a telemetry error; uses only an explicit recovered engine', async () => {
    vi.useFakeTimers()
    vi.spyOn(document, 'hidden', 'get').mockReturnValue(false)
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: false, status: 503, json: async () => ({ detail: 'Fixture unavailable' }) })
      .mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({ database: { engine: 'postgresql' } }) })
    vi.stubGlobal('fetch', fetchMock)
    render(overview({ runtime: {} }))

    await act(async () => { await vi.advanceTimersByTimeAsync(15000) })
    expect(backupButton()).toBeNull()
    expect(screen.getByText(/Chưa xác định loại cơ sở dữ liệu/)).toBeTruthy()

    await act(async () => { await vi.advanceTimersByTimeAsync(15000) })
    expect(screen.getByText('pg_dump -Fc -n uth_library')).toBeTruthy()
    expect(backupButton()).toBeNull()
    expect(downloadApiFile).not.toHaveBeenCalled()
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual(['/api/admin/runtime', '/api/admin/runtime'])
  })
})
