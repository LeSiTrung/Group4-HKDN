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

const copy = {
  login: ['Chào mừng bạn trở lại', 'Đăng nhập để mở tủ sách và tiếp tục cuộc trò chuyện.', 'Đăng nhập'],
  register: ['Tạo tài khoản bạn đọc', 'Lưu sách và theo dõi lịch sử mượn tại Thư viện UTH.', 'Tạo tài khoản'],
  reset: ['Đặt lại mật khẩu', 'Nhập mã gồm 8 chữ số và chọn mật khẩu mới.', 'Đổi mật khẩu'],
}
const validEmail = value => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value.trim())
const EMAIL_HINT = 'Email chưa đúng định dạng. Ví dụ: ban@ut.edu.vn'

/** `emailCodes`: the server can email a reset code; otherwise the library desk hands one out. */
export function AuthModal({ onClose, onSuccess, emailCodes = false }) {
  const [mode, setMode] = useState('login')
  const [email, setEmail] = useState('')
  const [fields, setFields] = useState({})
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const register = mode === 'register'
  const reset = mode === 'reset'
  const [title, subtitle, action] = copy[mode]
  const alertBox = useRef(null)
  const pending = useRef(null)

  useEffect(() => () => pending.current?.abort(), [])
  useEffect(() => { if (error) alertBox.current?.focus() }, [error])

  function clearError(event) {
    setError(null)
    const name = event.target.name
    setFields(previous => ({ ...previous, [name]: '', ...(name === 'password' && { confirm: '' }) }))
  }

  function switchTo(next) {
    setMode(next)
    setFields({})
    setError(null)
    setNotice('')
  }

  async function send(path, body, done) {
    const controller = new AbortController()
    pending.current = controller
    setBusy(true)
    setError(null)
    try {
      const result = await api(path, { method: 'POST', body, signal: controller.signal })
      if (!controller.signal.aborted) done(result)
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

  function requestCode() {
    if (pending.current) return
    if (!validEmail(email)) {
      setFields({ email: email.trim() ? EMAIL_HINT : 'Vui lòng nhập email.' })
      return
    }
    setNotice('')
    void send('/auth/password/forgot', { email: email.trim() }, () => setNotice(
      'Nếu email này thuộc một tài khoản bạn đọc, mã sẽ đến trong vài phút. Chưa thấy thư, bạn xem mục thư rác rồi gửi lại sau 2 phút.',
    ))
  }

  function submit(event) {
    event.preventDefault()
    if (pending.current) return
    const form = event.currentTarget
    const { name, email, code, password, confirm } = Object.fromEntries(new FormData(form))
    const invalid = {}
    if (register && !name.trim()) invalid.name = 'Vui lòng nhập họ và tên.'
    if (!email.trim()) invalid.email = 'Vui lòng nhập email.'
    else if (!validEmail(email)) invalid.email = EMAIL_HINT
    if (reset && !/^\d{8}$/.test(code.replace(/[\s-]/g, ''))) invalid.code = 'Mã gồm 8 chữ số.'
    const choosing = register || reset
    if (!password) invalid.password = 'Vui lòng nhập mật khẩu.'
    else if (choosing && [...password].length < 12) invalid.password = 'Mật khẩu cần ít nhất 12 ký tự.'
    if (choosing && !confirm) invalid.confirm = 'Vui lòng nhập lại mật khẩu.'
    else if (choosing && confirm !== password) invalid.confirm = 'Hai mật khẩu chưa khớp.'
    setFields(invalid)
    setError(null)
    const first = Object.keys(invalid)[0]
    if (first) {
      form.elements.namedItem(first).focus()
      return
    }
    if (reset) {
      void send('/auth/password/reset', { email: email.trim(), code, new_password: password }, () => {
        switchTo('login')
        setNotice('Đã đổi mật khẩu. Hãy đăng nhập bằng mật khẩu mới.')
      })
      return
    }
    void send(register ? '/auth/register' : '/auth/login', {
      email: email.trim(), password, ...(register && { name: name.trim() }),
    }, result => onSuccess(result.user, result.sessionMarker))
  }

  return (
    <Modal title={title} className="auth-modal" onClose={onClose}
      overline={<span className="library-mark" aria-hidden="true"><Icon name="book" size={20} /> Thư viện UTH</span>}>
      <p className="subtle auth-subtitle">{subtitle}</p>
      <form className="stack" onSubmit={submit} onInput={clearError} noValidate aria-busy={busy} key={mode}>
        {register && <AuthField name="name" label="Họ và tên" icon="user" autoComplete="name" placeholder="Nguyễn Văn An"
          maxLength={100} readOnly={busy} error={fields.name} />}
        <AuthField name="email" label="Email" icon="mail" type="email" autoComplete="username" autoCapitalize="none"
          spellCheck={false} placeholder="ban@ut.edu.vn" maxLength={254} value={email} onChange={event => setEmail(event.target.value)}
          readOnly={busy} error={fields.email} />
        {reset && (emailCodes
          ? <button type="button" className="secondary full-width" disabled={busy} onClick={requestCode}>
            <Icon name="mail" size={17} />Gửi mã đến email này
          </button>
          : <div className="notice"><Icon name="info" /><div>
            <strong>Mang thẻ bạn đọc đến quầy thư viện để nhận mã.</strong>
            <span>Cần hỏi trước, bạn gọi (028) 35.126.169.</span>
          </div></div>)}
        {reset && notice && <div className="notice success-notice" role="status"><Icon name="check" /><div>{notice}</div></div>}
        {reset && <AuthField name="code" label="Mã đặt lại" icon="shield" autoComplete="one-time-code" inputMode="numeric"
          placeholder="1234 5678" maxLength={20} hint="Mã dùng một lần, hết hạn sau 30 phút." readOnly={busy} error={fields.code} />}
        <AuthField name="password" label={reset ? 'Mật khẩu mới' : 'Mật khẩu'} icon="lock" secret autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
          placeholder={mode === 'login' ? 'Nhập mật khẩu' : 'Tạo mật khẩu'} minLength={mode === 'login' ? undefined : 12} maxLength={128}
          hint={mode !== 'login' && 'Dùng ít nhất 12 ký tự.'} readOnly={busy} error={fields.password} />
        {mode === 'login' && <button type="button" className="text-button auth-forgot" disabled={busy} onClick={() => switchTo('reset')}>Quên mật khẩu?</button>}
        {mode !== 'login' && <AuthField name="confirm" label="Xác nhận mật khẩu" icon="lock" secret autoComplete="new-password"
          placeholder="Nhập lại mật khẩu" maxLength={128} readOnly={busy} error={fields.confirm} />}
        {mode === 'login' && notice && !error && <div className="notice success-notice" role="status"><Icon name="check" /><div>{notice}</div></div>}
        {error && <div className="notice error" ref={alertBox} role="alert" tabIndex={-1}>
          <Icon name="info" /><div><strong>{error.message}</strong>
            {error.status === 401 && <span>Kiểm tra lại email hoặc dùng biểu tượng mắt để xem mật khẩu.</span>}
            {error.status === 403 && <ExternalLink href="https://junndung.tech/#chat">Mở trang chính của thư viện</ExternalLink>}
          </div>
        </div>}
        <button className="primary full-width auth-submit" disabled={busy}>
          {busy ? 'Đang xử lý…' : action}<Icon name="arrow" size={18} />
        </button>
      </form>
      <div className="auth-switch">
        <span>{register ? 'Đã có tài khoản?' : reset ? 'Đã nhớ mật khẩu?' : 'Bạn chưa có tài khoản?'}</span>
        <button type="button" className="text-button" disabled={busy} onClick={() => switchTo(mode === 'login' ? 'register' : 'login')}>
          {mode === 'login' ? 'Đăng ký' : 'Đăng nhập'}
        </button>
      </div>
    </Modal>
  )
}
