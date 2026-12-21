// @vitest-environment jsdom
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import React from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { getBookmarks, toggleBookmark, removeBookmark } from '../src/utils/bookmarks.js'
import SidebarHistory from '../src/components/SidebarHistory.jsx'
import * as lazyViews from '../src/components/lazyViews.js'

afterEach(() => {
  cleanup()
  localStorage.clear()
  vi.restoreAllMocks()
})

describe('Package 3 performance and bundle isolation', () => {
  it('does not import admin.css eagerly in main.jsx and exports AdminFinder lazily', () => {
    const mainSource = readFileSync(resolve('src/main.jsx'), 'utf8')
    expect(mainSource).not.toContain('admin.css')
    expect(typeof lazyViews.AdminFinder).toBe('function')
    expect(typeof lazyViews.AdminFinder.preload).toBe('function')
  })

  it('memoizes parsed bookmarks array reference until localStorage changes', () => {
    const first = getBookmarks()
    const second = getBookmarks()
    expect(second).toBe(first)

    toggleBookmark({ id: 101, title: 'Giáo trình logistics', author: 'UTH' })
    const afterSave1 = getBookmarks()
    const afterSave2 = getBookmarks()
    expect(afterSave1).not.toBe(first)
    expect(afterSave2).toBe(afterSave1)
    expect(afterSave1).toHaveLength(1)

    removeBookmark(101)
    const afterRemove = getBookmarks()
    expect(afterRemove).toHaveLength(0)
  })

  it('filters sidebar history locally inside SidebarHistory without mutating parent', () => {
    const onOpenChat = vi.fn()
    const onRefresh = vi.fn()
    const onRequestDelete = vi.fn()
    const now = new Date().toISOString()

    render(
      <SidebarHistory
        user={{ id: 7, name: 'SV' }}
        sessionLoading={false}
        history={[
          { id: 1, title: 'Giờ mở cửa thư viện', updated_at: now },
          { id: 2, title: 'Sách logistics hàng hải', updated_at: now },
        ]}
        historyLoading={false}
        historyError=""
        historyVersion={0}
        activeId={1}
        onRefresh={onRefresh}
        onOpenChat={onOpenChat}
        onRequestDelete={onRequestDelete}
      />,
    )

    const input = screen.getByRole('searchbox', { name: /Tìm cuộc trò chuyện/i })
    fireEvent.change(input, { target: { value: 'logistics' } })

    expect(screen.getByText('Sách logistics hàng hải')).toBeTruthy()
    expect(screen.queryByText('Giờ mở cửa thư viện')).toBeNull()

    fireEvent.click(screen.getByText('Sách logistics hàng hải'))
    expect(onOpenChat).toHaveBeenCalledWith(2)
  })
})
