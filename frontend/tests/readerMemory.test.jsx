// @vitest-environment jsdom
import React from 'react'
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import ReaderMemory from '../src/components/ReaderMemory.jsx'

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals() })

it('keeps profile opt-in, allows editing and confirms erasure', async () => {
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
  vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
  fireEvent.click(screen.getByText('Tắt và xóa trí nhớ'))
  expect(request).toHaveBeenCalledTimes(3)
  fireEvent.click(screen.getByText('Tắt và xóa trí nhớ'))
  await screen.findByText('Đã tắt và xóa trí nhớ cá nhân.')
  expect(screen.getByLabelText('Ngành học').value).toBe('')
  expect(JSON.parse(request.mock.calls[3][1].body)).toEqual({ enabled: false })
})
