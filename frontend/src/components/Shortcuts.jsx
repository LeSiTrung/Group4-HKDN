import { useEffect, useState } from 'react'
import { Modal } from './UI.jsx'
import { useServerRetryUntil } from '../services/serverCooldown.js'

export default function Shortcuts({ staff }) {
  const [open, setOpen] = useState(false)
  const retryUntil = useServerRetryUntil()
  const [clock, setClock] = useState(Date.now)
  const wait = Math.max(0, Math.ceil((retryUntil - Math.max(clock, Date.now())) / 1000))
  useEffect(() => {
    const key = (e) => {
      if (
        (e.ctrlKey || e.metaKey) &&
        e.key.toLowerCase() === 'k' &&
        !staff &&
        !document.querySelector('dialog[open], [role="dialog"]')
      ) {
        e.preventDefault()
        setOpen(true)
      }
    }
    window.addEventListener('keydown', key)
    return () => {
      window.removeEventListener('keydown', key)
    }
  }, [staff])
  useEffect(() => {
    if (!retryUntil) return
    const timer = setInterval(() => setClock(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [retryUntil])
  return (
    <>
      {wait > 0 && (
        <div className="notice" role="alert">
          Dịch vụ tạm nghỉ. <span aria-hidden="true">Thử lại sau {wait} giây. </span>Yêu cầu sẽ không tự gửi lại.
        </div>
      )}
      {open && !staff && (
        <Modal title="Tìm nhanh" onClose={() => setOpen(false)}>
          <form
            onSubmit={(e) => {
              e.preventDefault()
              const term = e.currentTarget.elements.term.value.trim()
              if (term) {
                location.hash = 'catalog?q=' + encodeURIComponent(term)
                setOpen(false)
              }
            }}
          >
            <label>
              Tên sách, tác giả hoặc từ khóa
              <input autoFocus data-autofocus="" name="term" required maxLength={200} />
            </label>
            <button className="primary">Tra cứu</button>
          </form>
        </Modal>
      )}
    </>
  )
}
