// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import ReaderMemory from '../src/components/ReaderMemory.jsx'

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true
    const first = this.querySelector('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])')
    first?.focus()
  }
  HTMLDialogElement.prototype.close = function () {
    this.open = false
  }
})

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals() })

it('keeps profile opt-in, allows editing and confirms erasure via accessible Modal without window.confirm', async () => {
  const confirmSpy = vi.spyOn(window, 'confirm')
  const request = vi.fn(async (url, options) => ({
    ok: true, status: 200, json: async () => options.body ? JSON.parse(options.body) : { enabled: false },
  }))
  vi.stubGlobal('fetch', request)
  render(<ReaderMemory />)
  expect(request).not.toHaveBeenCalled()
  fireEvent.click(screen.getByText('Quản lý trí nhớ'))
  fireEvent.change(await screen.findByLabelText('Ngành học'), { target: { value: 'Logistics' } })
  fireEvent.click(screen.getByText('Bật và lưu trí nhớ'))
  await screen.findByText('Đã lưu trí nhớ cá nhân.')
  expect(JSON.parse(request.mock.calls[1][1].body)).toMatchObject({ enabled: true, major: 'Logistics' })
  fireEvent.change(screen.getByLabelText('Ngành học'), { target: { value: 'Python' } })
  fireEvent.click(screen.getByText('Lưu thay đổi'))
  await screen.findByText('Đã lưu trí nhớ cá nhân.')
  expect(JSON.parse(request.mock.calls[2][1].body).major).toBe('Python')

  const eraseButton = screen.getByRole('button', { name: 'Tắt và xóa trí nhớ' })
  eraseButton.focus()

  // Cancel button closes modal without sending a request and restores focus
  fireEvent.click(eraseButton)
  let dialog = screen.getByRole('dialog', { name: 'Tắt và xóa trí nhớ cá nhân?' })
  fireEvent.click(within(dialog).getByRole('button', { name: 'Hủy' }))
  expect(screen.queryByRole('dialog', { name: 'Tắt và xóa trí nhớ cá nhân?' })).toBeNull()
  expect(request).toHaveBeenCalledTimes(3)
  expect(document.activeElement).toBe(eraseButton)

  // Escape (cancel event on <dialog>) closes modal without deleting and restores focus
  fireEvent.click(eraseButton)
  dialog = screen.getByRole('dialog', { name: 'Tắt và xóa trí nhớ cá nhân?' })
  fireEvent(dialog, new Event('cancel', { cancelable: true }))
  expect(screen.queryByRole('dialog', { name: 'Tắt và xóa trí nhớ cá nhân?' })).toBeNull()
  expect(request).toHaveBeenCalledTimes(3)
  expect(document.activeElement).toBe(eraseButton)

  // Confirm deletes profile cleanly
  fireEvent.click(eraseButton)
  dialog = screen.getByRole('dialog', { name: 'Tắt và xóa trí nhớ cá nhân?' })
  fireEvent.click(within(dialog).getByRole('button', { name: 'Xác nhận tắt và xóa' }))
  await screen.findByText('Đã tắt và xóa trí nhớ cá nhân.')
  expect(screen.queryByRole('dialog', { name: 'Tắt và xóa trí nhớ cá nhân?' })).toBeNull()
  expect(screen.getByLabelText('Ngành học').value).toBe('')
  expect(JSON.parse(request.mock.calls[3][1].body)).toEqual({ enabled: false })
  expect(confirmSpy).not.toHaveBeenCalled()
})
