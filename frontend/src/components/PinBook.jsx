import { useState } from 'react'
import { api } from '../services/chatApi.js'

const PINNED_STORAGE_KEY = 'uth_pinned_books_v1'

function readPinnedSet() {
  try {
    const raw = window.sessionStorage.getItem(PINNED_STORAGE_KEY)
    const parsed = raw ? JSON.parse(raw) : []
    return new Set(Array.isArray(parsed) ? parsed.map(String) : [])
  } catch {
    return new Set()
  }
}

function rememberPinned(id) {
  try {
    const set = readPinnedSet()
    set.add(String(id))
    window.sessionStorage.setItem(PINNED_STORAGE_KEY, JSON.stringify([...set].slice(-100)))
  } catch { /* ignore storage errors */ }
}

export default function PinBook({ id }) {
  const [state, setState] = useState(() => (readPinnedSet().has(String(id)) ? 'saved' : ''))
  const disabled = state === 'pending' || state === 'saved'

  async function pin() {
    setState('pending')
    try {
      await api('/memory/books/' + id, { method: 'POST' })
      rememberPinned(id)
      setState('saved')
    } catch (err) {
      setState(err.message)
    }
  }
  const label = state === 'saved' ? 'Đã ghim vào trí nhớ' : state === 'pending' ? 'Đang ghim…' : 'Ghim vào trí nhớ'
  const needsEnable = Boolean(state && !disabled && /bật|trí nhớ|tắt|chưa/i.test(state))

  return (
    <>
      <button
        type="button"
        className="text-button chat-book-link"
        disabled={disabled}
        title="Ghim tài liệu vào Trí nhớ bạn đọc để trợ lý ghi nhớ ưu tiên của bạn (bật trong mục Tài khoản)."
        onClick={pin}
      >
        {label}
      </button>
      {state && !disabled && (
        <small role="alert">
          {state}
          {needsEnable && <> <a href="#account">Mở Tài khoản</a></>}
        </small>
      )}
    </>
  )
}
