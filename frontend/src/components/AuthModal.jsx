import { useEffect, useId, useRef, useState } from 'react'
import { api } from '../services/chatApi.js'
import { ExternalLink, Icon, Modal } from './UI.jsx'

function AuthField({ label, name, icon, error, hint, secret, ...props }) {
  const id = useId()
  const [visible, setVisible] = useState(false)
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <div className="auth-input">
        <Icon name={icon} size={18} />
        <input {...props} id={id} name={name} required
          type={secret ? (visible ? 'text' : 'password') : props.type || 'text'}
          aria-invalid={error ? true : undefined}
          aria-describedby={error || hint ? id + '-note' : undefined} />
        {secret && <button type="button" className="icon-button password-toggle"
          aria-label={(visible ? 'Ẩn ' : 'Hiện ') + (name === 'password' ? 'mật khẩu' : 'mật khẩu xác nhận')}
          aria-pressed={visible} onClick={() => setVisible(value => !value)}>
          <Icon name={visible ? 'eyeOff' : 'eye'} size={19} />
        </button>}
      </div>
      {(error || hint) && <small id={id + '-note'} role={error ? 'alert' : undefined}>{error || hint}</small>}
    </div>
  )
}

const messages = {
  401: 'Email hoặc mật khẩu không đúng.',
  403: 'Không thể xác thực yêu cầu từ địa chỉ này.',
  422: 'Vui lòng kiểm tra lại thông tin đã nhập.',
  429: 'Bạn đã thử quá nhiều lần. Vui lòng đợi 1 phút rồi thử lại.',
}

export function AuthModal({ onClose, onSuccess }) {
  const [register, setRegister] = useState(false)
  const [email, setEmail] = useState('')
  const [fields, setFields] = useState({})
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const notice = useRef(null)
  const pending = useRef(null)

  useEffect(() => () => pending.current?.abort(), [])
  useEffect(() => { if (error) notice.current?.focus() }, [error])

  function clearError(event) {
    setError(null)
    const name = event.target.name
    setFields(previous => ({ ...previous, [name]: '', ...(name === 'password' && { confirm: '' }) }))
  }

  async function submit(event) {
    event.preventDefault()
    if (pending.current) return
    const form = event.currentTarget
    const { name, email, password, confirm } = Object.fromEntries(new FormData(form))
    const invalid = {}
    if (register && !name.trim()) invalid.name = 'Vui lòng nhập họ và tên.'
    if (!email.trim()) invalid.email = 'Vui lòng nhập email.'
    else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) invalid.email = 'Email chưa đúng định dạng. Ví dụ: ban@ut.edu.vn'
    if (!password) invalid.password = 'Vui lòng nhập mật khẩu.'
    else if (register && [...password].length < 12) invalid.password = 'Mật khẩu cần ít nhất 12 ký tự.'
    if (register && !confirm) invalid.confirm = 'Vui lòng nhập lại mật khẩu.'
    else if (register && confirm !== password) invalid.confirm = 'Hai mật khẩu chưa khớp.'
    setFields(invalid)
    setError(null)
    const first = Object.keys(invalid)[0]
    if (first) {
      form.elements.namedItem(first).focus()
      return
    }
    const controller = new AbortController()
    pending.current = controller
    setBusy(true)
    try {
      const body = { email: email.trim(), password, ...(register && { name: name.trim() }) }
      const result = await api(register ? '/auth/register' : '/auth/login', {
        method: 'POST', body, signal: controller.signal,
      })
      if (!controller.signal.aborted) onSuccess(result.user, result.sessionMarker)
    } catch (err) {
      if (!controller.signal.aborted) {
        const message = err.status >= 500 && !err.code
          ? 'Dịch vụ đang gián đoạn. Vui lòng thử lại sau ít phút.'
          : messages[err.status] || err.message
        setError({ status: err.status, message })
      }
    } finally {
      pending.current = null
      if (!controller.signal.aborted) setBusy(false)
    }
  }

  return (
    <Modal title={register ? 'Tạo tài khoản bạn đọc' : 'Chào mừng bạn trở lại'} className="auth-modal" onClose={onClose}
      overline={<span className="library-mark" aria-hidden="true"><Icon name="book" size={20} /> Thư viện UTH</span>}>
      <p className="subtle auth-subtitle">{register ? 'Lưu sách và theo dõi lịch sử mượn tại Thư viện UTH.' : 'Đăng nhập để mở tủ sách và tiếp tục cuộc trò chuyện.'}</p>
      <form className="stack" onSubmit={submit} onInput={clearError} noValidate aria-busy={busy} key={String(register)}>
        {register && <AuthField name="name" label="Họ và tên" icon="user" autoComplete="name" placeholder="Nguyễn Văn An"
          maxLength={100} readOnly={busy} error={fields.name} />}
        <AuthField name="email" label="Email" icon="mail" type="email" autoComplete="username" autoCapitalize="none"
          spellCheck={false} placeholder="ban@ut.edu.vn" maxLength={254} value={email} onChange={event => setEmail(event.target.value)}
          readOnly={busy} error={fields.email} />
        <AuthField name="password" label="Mật khẩu" icon="lock" secret autoComplete={register ? 'new-password' : 'current-password'}
          placeholder={register ? 'Tạo mật khẩu' : 'Nhập mật khẩu'} minLength={register ? 12 : undefined} maxLength={128}
          hint={register && 'Dùng ít nhất 12 ký tự.'} readOnly={busy} error={fields.password} />
        {register && <AuthField name="confirm" label="Xác nhận mật khẩu" icon="lock" secret autoComplete="new-password"
          placeholder="Nhập lại mật khẩu" maxLength={128} readOnly={busy} error={fields.confirm} />}
        {error && <div className="notice error" ref={notice} role="alert" tabIndex={-1}>
          <Icon name="info" /><div><strong>{error.message}</strong>
            {error.status === 401 && <span>Kiểm tra lại email hoặc dùng biểu tượng mắt để xem mật khẩu.</span>}
            {error.status === 403 && <ExternalLink href="https://junndung.tech/#chat">Mở trang chính của thư viện</ExternalLink>}
          </div>
        </div>}
        <button className="primary full-width auth-submit" disabled={busy}>
          {busy ? 'Đang xử lý…' : register ? 'Tạo tài khoản' : 'Đăng nhập'}<Icon name="arrow" size={18} />
        </button>
      </form>
      <div className="auth-switch">
        <span>{register ? 'Đã có tài khoản?' : 'Bạn chưa có tài khoản?'}</span>
        <button type="button" className="text-button" disabled={busy}
          onClick={() => { setRegister(!register); setFields({}); setError(null) }}>
          {register ? 'Đăng nhập' : 'Đăng ký'}
        </button>
      </div>
    </Modal>
  )
}
