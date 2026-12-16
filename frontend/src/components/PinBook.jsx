import { useState } from 'react'
import { api } from '../services/chatApi.js'

export default function PinBook({ id }) {
  const [state, setState] = useState('')
  const disabled = state === 'pending' || state === 'saved'

  async function pin() {
    setState('pending')
    try {
      await api('/memory/books/' + id, { method: 'POST' })
      setState('saved')
    } catch (err) {
      setState(err.message)
    }
  }
  const label = state === 'saved' ? 'Đã ghim vào trí nhớ' : state === 'pending' ? 'Đang ghim…' : 'Ghim vào trí nhớ'

  return (
    <>
      <button type="button" className="text-button chat-book-link" disabled={disabled} onClick={pin}>
        {label}
      </button>
      {state && !disabled && <small role="alert">{state}</small>}
    </>
  )
}
