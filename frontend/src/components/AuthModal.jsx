import { useEffect, useRef, useState } from 'react'
import { api } from '../services/chatApi.js'
import { ErrorNotice, Field, Icon, Modal } from './UI.jsx'

export function AuthModal({ onClose, onSuccess }) {
  const [register, setRegister] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const dialogVersion = useRef(0)
  const submitting = useRef(false)

  useEffect(() => {
    dialogVersion.current++
    submitting.current = false
    return () => { dialogVersion.current++ }
  }, [])

  async function submit(event) {
    event.preventDefault()
    if (submitting.current) return
    submitting.current = true
    const version = dialogVersion.current
    setBusy(true); setError('')
    const form = event.currentTarget
    const data = Object.fromEntries(new FormData(form))
    try {
      const result = await api(`/auth/${register ? 'register' : 'login'}`, { method: 'POST', body: data })
      if (version !== dialogVersion.current) return
      form.reset()
      onSuccess(result.user, result.sessionMarker)
    } catch (err) {
      if (version === dialogVersion.current) setError(err.message)
    } finally {
      if (version === dialogVersion.current) {
        submitting.current = false
        setBusy(false)
      }
    }
  }

  return (
    <Modal title={register ? 'Tạo tài khoản bạn đọc' : 'Chào mừng bạn trở lại'} onClose={onClose}>
      <p className="subtle">Lưu cuộc trò chuyện và tiếp tục khám phá cùng trợ lý thư viện.</p>
      <form className="stack" onSubmit={submit} key={register ? 'register' : 'login'}>
        {register && <Field label="Họ và tên"><input name="name" autoComplete="name" required maxLength={100} /></Field>}
        <Field label="Email"><input name="email" type="email" autoComplete="username" required maxLength={254} /></Field>
        <Field label="Mật khẩu" hint={register ? 'Ít nhất 12 ký tự. Không dùng mật khẩu của hệ thống thư viện.' : undefined}>
          <input name="password" type="password" autoComplete={register ? 'new-password' : 'current-password'} minLength={register ? 12 : undefined} maxLength={128} required />
        </Field>
        <ErrorNotice>{error}</ErrorNotice>
        <button className="primary full-width" disabled={busy}>
          {busy ? 'Đang xử lý…' : register ? 'Tạo tài khoản' : 'Đăng nhập'}<Icon name="arrow" size={18} />
        </button>
      </form>
      <div className="auth-switch">
        {register ? 'Đã có tài khoản?' : 'Bạn chưa có tài khoản?'}{' '}
        <button className="text-button" disabled={busy} onClick={() => { setRegister(!register); setError('') }}>
          {register ? 'Đăng nhập' : 'Đăng ký'}
        </button>
      </div>
      <p className="fine-print">Phiên được bảo vệ bằng cookie. Ứng dụng không lưu mật khẩu trong bộ nhớ trình duyệt.</p>
    </Modal>
  )
}
