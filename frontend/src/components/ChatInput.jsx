import { forwardRef, memo, useEffect, useId, useImperativeHandle, useRef, useState } from 'react'
import { Icon } from './UI.jsx'

const ChatInput = memo(forwardRef(function ChatInput({
  draftKey,
  onSend,
  onStop,
  busy,
  sendPaused = false,
  canStop = false,
  onVoice,
  listening,
  attachedBook = null,
  onClearBook,
}, ref) {
  const [value, setValue] = useState('')
  const [isMobileViewport, setIsMobileViewport] = useState(() => Boolean(window.matchMedia?.('(max-width: 700px)')?.matches))
  const [isCoarsePointer, setIsCoarsePointer] = useState(() => Boolean(window.matchMedia?.('(pointer: coarse)')?.matches))
  const textareaRef = useRef(null)
  const hintId = useId()
  const speechSupported = typeof window !== 'undefined' && Boolean(window.SpeechRecognition || window.webkitSpeechRecognition)
  useEffect(() => {
    const mobileMedia = window.matchMedia?.('(max-width: 700px)')
    const coarseMedia = window.matchMedia?.('(pointer: coarse)')
    const syncMobile = event => setIsMobileViewport(Boolean(event.matches))
    const syncCoarse = event => setIsCoarsePointer(Boolean(event.matches))
    if (mobileMedia) setIsMobileViewport(Boolean(mobileMedia.matches))
    if (coarseMedia) setIsCoarsePointer(Boolean(coarseMedia.matches))
    mobileMedia?.addEventListener?.('change', syncMobile)
    coarseMedia?.addEventListener?.('change', syncCoarse)
    return () => {
      mobileMedia?.removeEventListener?.('change', syncMobile)
      coarseMedia?.removeEventListener?.('change', syncCoarse)
    }
  }, [])
  useEffect(() => {
    if (!draftKey) return
    try {
      if (value) sessionStorage.setItem(draftKey, value)
      else sessionStorage.removeItem(draftKey)
    } catch { /* Optional session storage. */ }
  }, [value,draftKey])

  useImperativeHandle(ref, () => ({
    setText(next) {
      setValue(String(next ?? ''))
    },
    clear() {
      setValue('')
    },
    restoreIfEmpty(fallbackText) {
      setValue(current => current || fallbackText)
    },
    appendText(transcript) {
      setValue(current => `${current}${current ? ' ' : ''}${transcript}`)
    },
    focus() {
      textareaRef.current?.focus()
    },
  }), [])

  useEffect(() => {
    const node = textareaRef.current
    if (!node) return
    node.style.height = 'auto'
    node.style.height = `${Math.min(node.scrollHeight || 0, 180)}px`
  }, [value])

  useEffect(() => {
    const onShortcut = event => {
      if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey) return
      const tag = document.activeElement?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || document.activeElement?.isContentEditable) return
      if (document.querySelector('dialog[open]')) return
      const node = textareaRef.current
      if (!node || !node.offsetParent || node.closest('[inert]')) return
      event.preventDefault()
      node.focus()
    }
    window.addEventListener('keydown', onShortcut)
    return () => window.removeEventListener('keydown', onShortcut)
  }, [])

  function submitText() {
    if (busy || sendPaused || !value.trim()) return
    const text = value
    onSend(text)
  }

  return (
    <form className="composer" aria-label="Gửi câu hỏi" onSubmit={event => { event.preventDefault(); submitText() }}>
      {attachedBook && (
        <div className="composer-context-chip" role="status">
          <Icon name="book" size={14} />
          <span>Đang hỏi về: <strong>{attachedBook.title || `Tài liệu #${attachedBook.id}`}</strong></span>
          {onClearBook && (
            <button type="button" className="icon-button" aria-label="Bỏ ngữ cảnh tài liệu" onClick={onClearBook}>
              <Icon name="close" size={13} />
            </button>
          )}
        </div>
      )}
      <label className="sr-only" htmlFor="chat-question">Câu hỏi của bạn</label>
      <textarea
        ref={textareaRef}
        id="chat-question"
        rows={1}
        value={value}
        onChange={event => setValue(event.target.value)}
        placeholder={isMobileViewport || isCoarsePointer ? 'Hỏi trợ lý thư viện…' : 'Hỏi trợ lý về tài liệu, dịch vụ thư viện… (nhấn / để nhập nhanh)'}
        enterKeyHint={isCoarsePointer || sendPaused ? 'enter' : 'send'}
        aria-describedby={hintId}
        onKeyDown={event => {
          if (isCoarsePointer || sendPaused) return
          if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing && event.keyCode !== 229) {
            event.preventDefault()
            submitText()
          }
        }}
      />
      <div className="composer-bottom">
        <span id={hintId} className="composer-hint">
          {sendPaused
            ? 'Bạn vẫn có thể soạn câu hỏi. Gửi khi hết thời gian chờ.'
            : isCoarsePointer ? 'Enter để xuống dòng' : <><kbd>Enter</kbd> để gửi · <kbd>Shift + Enter</kbd> để xuống dòng</>}
          {value.length >= 1000 && (
            <span className="composer-counter">
              {' · '}{value.length.toLocaleString('vi-VN')} ký tự
            </span>
          )}
        </span>
        <div className="inline-actions">
          {busy && canStop && onStop && (
            <button type="button" className="secondary stop-button" aria-label="Dừng trả lời" onClick={onStop}>
              <Icon name="stop" size={15} />
              <span>Dừng trả lời</span>
            </button>
          )}
          <button
            type="button"
            className={`icon-button ${listening ? 'listening' : ''}`}
            onClick={onVoice}
            aria-label={listening ? 'Dừng ghi âm' : 'Nhập bằng giọng nói'}
            aria-pressed={listening}
            title={listening ? 'Dừng ghi âm' : speechSupported ? 'Nhập bằng giọng nói tiếng Việt' : 'Trình duyệt hiện tại chưa hỗ trợ nhập giọng nói'}
            disabled={busy}
          >
            <Icon name={listening ? 'stop' : 'mic'} />
          </button>
          <button type="submit" className="primary send-button" disabled={busy || sendPaused || !value.trim()} aria-label="Gửi câu hỏi">
            <Icon name="send" size={18} />
            <span>{busy && canStop ? 'Đang gửi' : 'Gửi'}</span>
          </button>
        </div>
      </div>
    </form>
  )
}))

export default ChatInput
