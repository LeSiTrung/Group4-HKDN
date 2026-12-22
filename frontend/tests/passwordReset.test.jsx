// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { AuthModal } from '../src/components/AuthModal.jsx'
import UsersAdmin from '../src/components/UsersAdmin.jsx'

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn())
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals() })

const json = (value, status = 200) => ({ ok: status < 400, status, json: async () => value })
const type = (label, value) => fireEvent.change(screen.getByLabelText(label, { exact: true }), { target: { value } })
const sent = () => fetch.mock.calls.map(([url, options]) => [url, JSON.parse(options.body)])

function openReset(props) {
  render(<AuthModal onClose={() => {}} onSuccess={() => {}} {...props} />)
  type('Email', 'ban@ut.edu.vn')
  fireEvent.click(screen.getByRole('button', { name: 'Quên mật khẩu?' }))
  expect(screen.getByRole('dialog', { name: 'Đặt lại mật khẩu' })).toBeTruthy()
  // The address typed for sign-in is kept.
  expect(screen.getByLabelText('Email').value).toBe('ban@ut.edu.vn')
}

it('sends the reader to the desk when the site cannot email codes, then returns to sign-in', async () => {
  openReset()
  expect(screen.getByText('Mang thẻ bạn đọc đến quầy thư viện để nhận mã.')).toBeTruthy()
  expect(screen.queryByRole('button', { name: /Gửi mã/ })).toBeNull()

  type('Mã đặt lại', '1234')
  type('Mật khẩu mới', 'ngắn')
  type('Xác nhận mật khẩu', 'khác')
  fireEvent.click(screen.getByRole('button', { name: 'Đổi mật khẩu' }))
  expect(screen.getByText('Mã gồm 8 chữ số.')).toBeTruthy()
  expect(screen.getByText('Mật khẩu cần ít nhất 12 ký tự.')).toBeTruthy()
  expect(screen.getByText('Hai mật khẩu chưa khớp.')).toBeTruthy()
  expect(fetch).not.toHaveBeenCalled()

  type('Mã đặt lại', '1234 5678')
  type('Mật khẩu mới', 'mat-khau-moi-123')
  type('Xác nhận mật khẩu', 'mat-khau-moi-123')
  fetch.mockResolvedValueOnce(json({ detail: 'Mã không đúng hoặc đã hết hạn.' }, 400)).mockResolvedValueOnce(json({ ok: true }))
  fireEvent.click(screen.getByRole('button', { name: 'Đổi mật khẩu' }))
  expect((await screen.findByRole('alert')).textContent).toContain('Mã không đúng hoặc đã hết hạn.')
  fireEvent.click(screen.getByRole('button', { name: 'Đổi mật khẩu' }))
  expect((await screen.findByRole('status')).textContent).toContain('Đã đổi mật khẩu')
  expect(screen.getByRole('dialog', { name: 'Chào mừng bạn trở lại' })).toBeTruthy()
  expect(screen.getByLabelText('Mật khẩu', { exact: true }).value).toBe('')
  expect(sent()[1]).toEqual(['/api/auth/password/reset',
    { email: 'ban@ut.edu.vn', code: '1234 5678', new_password: 'mat-khau-moi-123' }])
})

it('emails a code without confirming that the account exists', async () => {
  openReset({ emailCodes: true })
  expect(screen.queryByText(/Mang thẻ bạn đọc/)).toBeNull()
  type('Email', 'sai')
  fireEvent.click(screen.getByRole('button', { name: 'Gửi mã đến email này' }))
  expect(screen.getByText(/Email chưa đúng định dạng/)).toBeTruthy()
  type('Email', 'ban@ut.edu.vn')
  fetch.mockResolvedValueOnce(json({ ok: true }, 202))
  fireEvent.click(screen.getByRole('button', { name: 'Gửi mã đến email này' }))
  expect((await screen.findByRole('status')).textContent).toMatch(/^Nếu email này thuộc một tài khoản/)
  expect(sent()).toEqual([['/api/auth/password/forgot', { email: 'ban@ut.edu.vn' }]])
})

it('lets an administrator show a one-time code for another active account only', async () => {
  const mutate = vi.fn().mockResolvedValue({ code: '01234567', expires_in_minutes: 30 })
  const rows = [
    { id: 1, name: 'Quản trị', email: 'a@example.test', role: 'admin', active: true },
    { id: 2, name: 'Bạn đọc', email: 'b@example.test', role: 'reader', active: true },
    { id: 3, name: 'Đã khóa', email: 'c@example.test', role: 'reader', active: false },
  ]
  render(<UsersAdmin rows={rows} currentUser={rows[0]} onMutate={mutate} />)
  const buttons = screen.getAllByRole('button', { name: 'Cấp mã đặt lại' })
  expect(buttons).toHaveLength(1)
  fireEvent.click(buttons[0])
  const dialog = screen.getByRole('dialog', { name: 'Cấp mã đặt lại mật khẩu' })
  expect(within(dialog).getByText(/kiểm tra thẻ hoặc giấy tờ/)).toBeTruthy()
  expect(mutate).not.toHaveBeenCalled()
  fireEvent.click(within(dialog).getByRole('button', { name: 'Tạo mã' }))
  expect(await within(dialog).findByText('0123 4567')).toBeTruthy()
  expect(mutate).toHaveBeenCalledWith('users/2/reset-code', expect.objectContaining({ inModal: true }))
  fireEvent.click(within(dialog).getByRole('button', { name: 'Đóng' }))
  await waitFor(() => expect(screen.queryByText('0123 4567')).toBeNull())
})
