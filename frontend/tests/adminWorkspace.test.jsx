// @vitest-environment jsdom
import React from 'react'
import { render, screen, fireEvent, cleanup } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import AdminFinder from '../src/components/AdminFinder.jsx'
import Admin from '../src/components/Admin.jsx'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

it('finds only permitted destinations with keyboard and unaccented Vietnamese', () => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
  const navigate = vi.fn()
  const groups = [{ items: [{ id: 'books', title: 'Tài liệu' }, { id: 'circulation', title: 'Mượn trả' }] }]
  render(<AdminFinder groups={groups} navigate={navigate} preload={vi.fn()} />)
  fireEvent.keyDown(window, { key: 'k', ctrlKey: true })
  const input = screen.getByRole('combobox')
  fireEvent.change(input, { target: { value: 'phân quyền' } })
  expect(screen.queryAllByRole('option')).toHaveLength(0)
  fireEvent.change(input, { target: { value: 'qua han' } })
  expect(screen.getByRole('option').textContent).toContain('Mượn trả')
  fireEvent.keyDown(input, { key: 'Enter' })
  expect(navigate).toHaveBeenCalledWith('circulation')
})

it('selects one FAQ page, preserves selection across pages and clears on filtering', async () => {
  const data = Array.from({ length: 21 }, (_, i) => ({
    id: i + 1, title: 'Đăng ký ' + (i + 1), answer: 'Quy định', category: 'FAQ', published: false,
  }))
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, status: 200, json: async () => data })))
  render(<Admin user={{ role: 'admin' }} activeTab="knowledge" onTabChange={vi.fn()} />)
  await screen.findByText('Trang 1 / 2')
  fireEvent.click(screen.getByText('Chọn nhiều'))
  fireEvent.click(screen.getByLabelText('Chọn tất cả trên trang (20 mục)'))
  fireEvent.click(screen.getByText('Sau'))
  expect(screen.getByText('Đã chọn 20 mục')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Trang trước' }))
  expect(screen.getByText('Trang 1 / 2')).toBeTruthy()
  expect(document.activeElement.classList.contains('admin-results')).toBe(true)
  fireEvent.click(screen.getByRole('button', { name: 'Trang sau' }))
  expect(screen.getByText('Trang 2 / 2')).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Tìm trong kho tri thức'), { target: { value: 'dang ky 21' } })
  expect(screen.getByText('Chọn tất cả trên trang (1 mục)')).toBeTruthy()
  expect(screen.queryByText('Đã chọn 20 mục')).toBeNull()
})
