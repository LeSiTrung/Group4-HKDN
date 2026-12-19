import { useEffect, useState } from 'react'
import { Modal } from './UI.jsx'

export default function Shortcuts({ staff }) {
  const [open, setOpen] = useState(false)
  const [wait, setWait] = useState(null)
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
    const rest = (e) => setWait(e.detail)
    window.addEventListener('keydown', key)
    window.addEventListener('uth-rest', rest)
    return () => {
      window.removeEventListener('keydown', key)
      window.removeEventListener('uth-rest', rest)
    }
  }, [staff])
  useEffect(() => {
    if (wait === null) return
    const timer = setTimeout(() => setWait((n) => (n > 1 ? n - 1 : null)), 1000)
    return () => clearTimeout(timer)
  }, [wait])
  return (
    <>
      {wait > 0 && (
        <div className="notice" role="alert">
          Dịch vụ tạm nghỉ. Thử lại sau {wait} giây. Yêu cầu sẽ không tự gửi lại.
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
