import { memo, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, pickSafeUrl, quoteBookTitle, safeUrl, sendMessage, streamChat } from '../services/chatApi.js'
import { getServerRetryUntil, useServerRetryUntil } from '../services/serverCooldown.js'
import ChatInput from './ChatInput.jsx'
import ChatMessage from './ChatMessage.jsx'
import { ErrorBoundary, ErrorNotice, Icon, Notice } from './UI.jsx'
import { BookDetails } from '@views'
import { SafeMarkdown } from '../utils/safeMarkdown.jsx'
import { safeTruncate } from '../utils/text.js'
import readingRoom from '../assets/reading-room.webp'

export const GUEST_CHAT_STORAGE_KEY = 'uth_guest_chat_v1'

const guestStarters = [
  { icon: 'parcel', title: 'Lọc sách Logistics', text: 'Sách logistics tiếng Việt sau 2020' },
  { icon: 'book', title: 'Nội quy phòng đọc', text: 'Có được mang laptop vào phòng đọc không?' },
]

const readerStarters = [
  { icon: 'book', title: 'Lịch nhận sách', text: 'Mai em ghé lấy sách được không?' },
  { icon: 'clock', title: 'Việc hôm nay', text: 'Hôm nay em cần làm gì?' },
]

const commonStarters = [
  { icon: 'search', title: 'Cách tra cứu tài liệu', text: 'Làm thế nào để tra cứu sách tại thư viện?' },
  { icon: 'book', title: 'Mượn & trả sách', text: 'Mượn sách trên website thế nào?' },
  { icon: 'clock', title: 'Giờ phục vụ', text: 'Tôi có thể kiểm tra giờ mở cửa ở đâu?' },
  { icon: 'globe', title: 'Thư viện số', text: 'Làm thế nào để truy cập tài liệu điện tử?' },
]

const contextExcerptMarker = '\n[Trích đoạn ngữ cảnh; phần còn lại không được gửi.]'
const waitingLabels = [
  'Trợ lý đang trả lời…',
  'Đang đối chiếu danh mục và nguồn tài liệu…',
  'Đang tổng hợp câu trả lời từ nguồn thư viện, vui lòng đợi thêm giây lát…',
]

function sanitizeGuestBook(book) {
  if (!book || typeof book !== 'object' || typeof book.title !== 'string' || !book.title.trim()) return null
  const safeBookUrl = pickSafeUrl(book.url, book.source_url) || ''
  return {
    ...(Number.isSafeInteger(book.id) && book.id > 0 ? { id: book.id } : {}),
    title: book.title,
    ...(typeof book.author === 'string' ? { author: book.author } : {}),
    ...(typeof book.year === 'string' || typeof book.year === 'number' ? { year: book.year } : {}),
    ...(typeof book.kind === 'string' ? { kind: book.kind } : {}),
    ...(typeof book.description === 'string' ? { description: book.description } : {}),
    ...(typeof book.recommendation_reason === 'string' ? { recommendation_reason: book.recommendation_reason } : {}),
    ...(typeof book.checked_at === 'string' ? { checked_at: book.checked_at } : {}),
    ...(typeof book.has_summary === 'boolean' ? { has_summary: book.has_summary } : {}),
    ...(book.circulation && typeof book.circulation === 'object' ? { circulation: book.circulation } : {}),
    ...(safeBookUrl ? { url: safeBookUrl } : {}),
  }
}

function sanitizeGuestMessage(item) {
  if (!item || typeof item !== 'object' || !['user', 'assistant'].includes(item.role) || typeof item.content !== 'string') {
    return null
  }
  const clean = { role: item.role, content: item.content }
  if (typeof item.id === 'number' || typeof item.id === 'string') clean.id = item.id
  if (typeof item.status === 'string') clean.status = item.status
  if (typeof item.mode === 'string') clean.mode = item.mode
  if (item.summary && typeof item.summary === 'object') clean.summary = item.summary
  if (typeof item.created_at === 'string') clean.created_at = item.created_at
  if (item.incomplete === true) clean.incomplete = true
  if (Number.isSafeInteger(item.book_id) && item.book_id > 0) clean.book_id = item.book_id
  if (Array.isArray(item.list_book_ids)) {
    const ids = item.list_book_ids.filter(id => Number.isSafeInteger(id) && id > 0)
    if (ids.length) clean.list_book_ids = ids
  }
  if (Array.isArray(item.sources)) {
    clean.sources = item.sources
      .filter(src => src && typeof src === 'object')
      .map(src => ({
        ...(typeof src.title === 'string' ? { title: src.title } : {}),
        ...(safeUrl(src.url) ? { url: safeUrl(src.url) } : {}),
        ...(typeof src.excerpt === 'string' ? { excerpt: Array.from(src.excerpt.slice(0, 2000)).slice(0, 1000).join('') } : {}),
        ...(['verified', 'reviewed_public'].includes(src.review) ? { review: src.review } : {}),
        ...(typeof src.checked_at === 'string' ? { checked_at: src.checked_at } : {}),
      }))
      .filter(src => src.title || src.url || src.excerpt)
  }
  if (Array.isArray(item.books)) {
    const books = item.books.map(sanitizeGuestBook).filter(Boolean)
    if (books.length) clean.books = books
  }
  return clean
}

function loadGuestSession() {
  try {
    const raw = window.sessionStorage.getItem(GUEST_CHAT_STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object' || !Array.isArray(parsed.messages)) {
      try { window.sessionStorage.removeItem(GUEST_CHAT_STORAGE_KEY) } catch { /* ignore */ }
      return null
    }
    return {
      messages: parsed.messages.map(sanitizeGuestMessage).filter(Boolean),
      suggestions: Array.isArray(parsed.suggestions) ? parsed.suggestions.filter(item => typeof item === 'string') : [],
    }
  } catch {
    try { window.sessionStorage.removeItem(GUEST_CHAT_STORAGE_KEY) } catch { /* ignore */ }
    return null
  }
}

function createStreamStore() {
  let state = { text: '', status: '' }
  let pendingText = ''
  let flushedFirst = false
  let rafId = null
  const listeners = new Set()

  const emit = () => {
    for (const listener of listeners) listener(state)
  }

  return {
    getState: () => state,
    subscribe(listener) {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    setStatus(label) {
      if (state.status === label) return
      state = { ...state, status: label }
      emit()
    },
    appendDelta(chunk) {
      pendingText += chunk
      if (!flushedFirst || typeof window.requestAnimationFrame !== 'function') {
        flushedFirst = true
        state = { ...state, text: pendingText }
        emit()
        return
      }
      if (rafId === null) {
        rafId = window.requestAnimationFrame(() => {
          rafId = null
          if (state.text !== pendingText) {
            state = { ...state, text: pendingText }
            emit()
          }
        })
      }
    },
    reset() {
      if (rafId !== null && typeof window.cancelAnimationFrame === 'function') {
        window.cancelAnimationFrame(rafId)
      }
      rafId = null
      pendingText = ''
      flushedFirst = false
      if (state.text || state.status) {
        state = { text: '', status: '' }
        emit()
      }
    },
  }
}

function stripMarkdownForSpeech(raw) {
  return String(raw || '')
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/\[([^\]\n]+)\]\(https?:\/\/[^)\s]+\)/g, '$1')
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/^>\s?/gm, '')
    .replace(/^\s*[-*•+]\s+/gm, '')
    .replace(/[*_`~]+/g, '')
    .replace(/\|/g, ', ')
    .replace(/\s*\n+\s*/g, '. ')
    .replace(/\s{2,}/g, ' ')
    .trim()
}

/** Follow new text, but never past the latest question, so a long answer is read from its start. */
function followLatest(node) {
  const questions = node.querySelectorAll('.user-message')
  const question = questions[questions.length - 1]
  if (!question) { node.scrollTop = node.scrollHeight; return }
  const box = question.getBoundingClientRect()
  const visible = Math.min(box.height, node.clientHeight * .4)
  const questionTop = node.scrollTop + box.bottom - visible - node.getBoundingClientRect().top - 14
  node.scrollTop = Math.min(node.scrollHeight, Math.max(0, questionTop))
}

const StreamPreview = memo(function StreamPreview({ store, busy, waitStage }) {
  const [stream, setStream] = useState(() => store.getState())
  useEffect(() => {
    setStream(store.getState())
    return store.subscribe(setStream)
  }, [store])

  if (!busy) return null
  return (
    <>
      {stream.text && (
        <article className="message assistant streaming-preview">
          <div className="avatar" aria-hidden="true"><Icon name="book" size={19} /></div>
          <div className="message-main">
            <div className="message-meta"><strong>Trợ lý Thư viện</strong></div>
            <div className="message-content"><SafeMarkdown text={stream.text} /></div>
          </div>
        </article>
      )}
      <div className="typing" role="status">
        <svg className="reading-book" aria-hidden="true" width="24" height="20" viewBox="0 0 24 20">
          <path d="M12 5Q8 2 2 3V16Q8 15 12 18Q16 15 22 16V3Q16 2 12 5V18" />
          <path className="turning-page" d="M12 5Q16 2 22 3V16Q16 15 12 18Z" />
        </svg>
        <span className="typing-label">{stream.text ? 'Đang tạo câu trả lời…' : stream.status || waitingLabels[waitStage]}</span>
      </div>
    </>
  )
})

export function clearGuestSession() {
  try {
    window.sessionStorage.removeItem(GUEST_CHAT_STORAGE_KEY)
    window.sessionStorage.removeItem('uth-draft:guest:new')
  } catch {
    // Ignore storage failures.
  }
}

export default function ChatWindow({
  user,
  conversationId,
  onCreated,
  persistGuest = false,
  circulationEnabled = false,
  onLogin,
  streaming = import.meta.env.MODE !== 'test',
  pendingPrompt = null,
  onConsumePrompt,
}) {
  const starters = [...(user?.role === 'reader' ? readerStarters : guestStarters), ...commonStarters]
  const draftKey = user || persistGuest ? 'uth-draft:' + (user?.id || 'guest') + ':' + (conversationId || 'new') : null
  const savedDraft = useMemo(() => {
    try { return draftKey ? sessionStorage.getItem(draftKey) : null } catch { return null }
  },[draftKey])
  const initialGuest = !user && !conversationId && persistGuest ? loadGuestSession() : null
  const [messages, setMessages] = useState(() => initialGuest?.messages || [])
  const [busy, setBusy] = useState(false)
  const sendPaused = Boolean(useServerRetryUntil())
  const [waitStage, setWaitStage] = useState(0)
  const [historyLoading, setHistoryLoading] = useState(Boolean(user && conversationId))
  const [error, setError] = useState('')
  const [suggestions, setSuggestions] = useState(() => initialGuest?.suggestions || [])
  const [listening, setListening] = useState(false)
  const [interimTranscript, setInterimTranscript] = useState('')
  const [attachedBook, setAttachedBook] = useState(null)
  const [speechView, setSpeechView] = useState(null)
  const [detailBookId, setDetailBookId] = useState(null)
  const [showScrollBottom, setShowScrollBottom] = useState(false)
  const [announcement, setAnnouncement] = useState('')
  const streamStore = useMemo(() => createStreamStore(), [])

  const activeId = useRef(conversationId)
  const inputRef = useRef(null)
  const scrollRef = useRef(null)
  const nearBottom = useRef(true) // Still following the latest answer; false once the reader scrolls away.
  const followedTo = useRef(0)
  const recognition = useRef(null)
  const speech = useRef(null)
  const viVoiceRef = useRef(null)
  const requestAbort = useRef(null)
  const end = useRef(null)
  const mounted = useRef(true)
  const sending = useRef(false)
  const conversationVersion = useRef(0)
  const lastConsumedPrompt = useRef(null)
  const manualPrompt = useRef(null)
  const attachedBookRef = useRef(null)
  attachedBookRef.current = attachedBook
  const messagesRef = useRef(messages)
  messagesRef.current = messages

  const stopVoice = useCallback(() => {
    const active = recognition.current
    recognition.current = null
    if (active) {
      try { active.abort() } catch { /* ignore */ }
    }
    setListening(false)
    setInterimTranscript('')
  }, [])

  function clearSpeech() {
    const current = speech.current
    speech.current = null
    current?.abort?.abort()
    if (current?.utterance) window.speechSynthesis?.cancel?.()
    if (current?.url) URL.revokeObjectURL(current.url)
  }

  function stopSpeech() {
    clearSpeech()
    setSpeechView(null)
  }

  function speechFailed(item, errMessage) {
    clearSpeech()
    setSpeechView({ item, error: errMessage })
  }

  useEffect(() => {
    mounted.current = true
    const synthesis = window.speechSynthesis
    const syncVoices = () => {
      const voices = synthesis?.getVoices?.().filter(v => v.localService && /^vi(?:-|$)/i.test(v.lang)) || []
      viVoiceRef.current = voices.find(v => v.lang.toLowerCase() === 'vi-vn') || voices[0] || null
    }
    syncVoices()
    synthesis?.addEventListener?.('voiceschanged', syncVoices)
    return () => {
      mounted.current = false
      synthesis?.removeEventListener?.('voiceschanged', syncVoices)
      requestAbort.current?.abort()
      streamStore.reset()
      stopVoice()
      clearSpeech()
    }
  }, [stopVoice, streamStore])

  useEffect(() => {
    const version = ++conversationVersion.current
    activeId.current = conversationId
    setAttachedBook(null)
    sending.current = false
    requestAbort.current?.abort()
    requestAbort.current = null
    streamStore.reset()
    stopVoice()
    stopSpeech()
    const restored = !user && !conversationId && persistGuest ? loadGuestSession() : null
    setMessages(restored?.messages || [])
    inputRef.current?.setText(savedDraft || '')
    setSuggestions(restored?.suggestions || [])
    setError('')
    setBusy(false)
    setHistoryLoading(Boolean(user && conversationId))
    nearBottom.current = true
    setShowScrollBottom(false)
    if (!user || !conversationId) return
    const loadController = new AbortController()
    api(`/conversations/${conversationId}`, { signal: loadController.signal })
      .then(data => { if (version === conversationVersion.current) setMessages(data.messages || []) })
      .catch(err => { if (version === conversationVersion.current && !err.aborted) setError(err.message) })
      .finally(() => { if (version === conversationVersion.current) setHistoryLoading(false) })
    return () => {
      conversationVersion.current++
      loadController.abort()
    }
  }, [user?.id, conversationId, persistGuest, stopVoice])

  useEffect(() => {
    if (!persistGuest || user || conversationId) return
    try {
      if (messages.length === 0) window.sessionStorage.removeItem(GUEST_CHAT_STORAGE_KEY)
      else window.sessionStorage.setItem(GUEST_CHAT_STORAGE_KEY, JSON.stringify({ messages: messages.slice(-40).map(sanitizeGuestMessage), suggestions }))
    } catch {
      // Ignore storage quota/privacy failures.
    }
  }, [messages, suggestions, persistGuest, user, conversationId])

  const follow = useCallback(() => {
    const node = scrollRef.current
    if (!node || !nearBottom.current) return
    // Expanding a citation grows the last reply. Keep the reader at the quotation.
    if (node.querySelector('.message:last-of-type .answer-origin[open]')) return
    followLatest(node)
    followedTo.current = node.scrollTop
  }, [])

  useEffect(follow, [follow, messages, busy])

  // Streamed text, book cards and pictures all grow the answer after it first appears.
  const hasMessages = messages.length > 0
  useEffect(() => {
    const content = end.current?.parentElement
    if (!content || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(follow)
    observer.observe(content)
    return () => observer.disconnect()
  }, [follow, hasMessages, historyLoading])

  useEffect(() => {
    if (!busy) { setWaitStage(0); return }
    const first = setTimeout(() => setWaitStage(1), 2500)
    const second = setTimeout(() => setWaitStage(2), 8000)
    return () => { clearTimeout(first); clearTimeout(second) }
  }, [busy])

  const keepDraft = useCallback((text, bookId, bookTitle = '') => {
    setAttachedBook(bookId ? { id: bookId, title: bookTitle || '' } : null)
    inputRef.current?.restoreIfEmpty(text)
  }, [])

  const send = useCallback(async (text, bookIdOrOptions) => {
    const question = text
    if (!question.trim() || sending.current || historyLoading || getServerRetryUntil()) return
    const explicitBookId = Number.isSafeInteger(bookIdOrOptions) ? bookIdOrOptions : bookIdOrOptions?.bookId
    const retryIncomplete = Boolean(bookIdOrOptions && typeof bookIdOrOptions === 'object' && bookIdOrOptions.retryIncomplete)
    const candidateBookId = explicitBookId ?? attachedBookRef.current?.id ?? null
    const targetBookId = Number.isSafeInteger(candidateBookId) && candidateBookId > 0 ? candidateBookId : null
    const targetBookTitle = (bookIdOrOptions && typeof bookIdOrOptions === 'object' && bookIdOrOptions.bookTitle)
      || (attachedBookRef.current?.id === targetBookId ? attachedBookRef.current.title : '')
    setAttachedBook(null)
    stopVoice()
    const version = conversationVersion.current
    const turn = {
      role: 'user',
      content: question,
      ...(targetBookId ? { book_id: targetBookId } : {}),
      created_at: new Date().toISOString(),
    }
    const baseMessages = retryIncomplete && messagesRef.current.at(-1)?.role === 'assistant' && messagesRef.current.at(-1)?.incomplete
      ? messagesRef.current.slice(0, messagesRef.current.at(-2)?.role === 'user' ? -2 : -1)
      : messagesRef.current
    const previousMessages = baseMessages
    sending.current = true
    nearBottom.current = true
    setShowScrollBottom(false)
    streamStore.reset()
    setBusy(true); setError(''); setSuggestions([])
    setMessages([...baseMessages, turn])
    inputRef.current?.clear()
    const controller = new AbortController()
    requestAbort.current = controller
    let streamedContent = ''
    try {
      const history = user ? undefined : previousMessages
        .filter(item => ['user', 'assistant'].includes(item.role))
        .slice(-6)
        .map(item => ({
          role: item.role,
          ...(item === previousMessages.at(-1) && item.summary ? { summary: item.summary } : {}),
          content: item.content.length > 2000
            ? `${safeTruncate(item.content, 2000 - contextExcerptMarker.length, { wordBoundary: true })}${contextExcerptMarker}`
            : item.content,
          ...(item.role === 'assistant' && item.books?.length
            ? { book_ids: item.books.filter(book => Number.isSafeInteger(book.id) && book.id > 0).slice(0, 5).map(book => book.id) }
            : {}),
          ...(item.role === 'assistant' && item.list_book_ids?.length
            ? { list_book_ids: item.list_book_ids.filter(id => Number.isSafeInteger(id) && id > 0).slice(0, 5) }
            : {}),
        }))

      const result = streaming
        ? await streamChat(question, activeId.current, history, {
            signal: controller.signal,
            bookId: targetBookId,
            onStatus: payload => {
              if (mounted.current && version === conversationVersion.current && payload?.label) {
                streamStore.setStatus(payload.label)
              }
            },
            onDelta: chunk => {
              if (mounted.current && version === conversationVersion.current && chunk) {
                streamedContent += chunk
                streamStore.appendDelta(chunk)
              }
            },
          })
        : await sendMessage(question, activeId.current, history, { signal: controller.signal, bookId: targetBookId })

      if (!mounted.current || version !== conversationVersion.current) return
      streamStore.reset()
      activeId.current = result.conversation_id
      const reply = {
        role: 'assistant',
        content: result.answer,
        id: result.message_id,
        sources: result.sources,
        status: result.status,
        mode: result.mode,
        books: result.books,
        list_book_ids: result.list_book_ids,
        summary: result.summary,
        circulation_action: result.circulation_action || null,
        created_at: new Date().toISOString(),
      }
      setMessages(current => [...current, reply])
      setSuggestions(result.suggestions || [])
      setAnnouncement(`Trợ lý Thư viện đã trả lời: ${safeTruncate(String(result.answer || ''), 140, { wordBoundary: true })}`)
      onCreated?.(result.conversation_id)
    } catch (err) {
      if (mounted.current && version === conversationVersion.current) {
        streamStore.reset()
        const hasPartial = streamedContent.trim().length > 0
        if (hasPartial) {
          const partialReply = {
            role: 'assistant',
            content: streamedContent,
            status: err.aborted ? 'stopped' : 'interrupted',
            incomplete: true,
            created_at: new Date().toISOString(),
          }
          setMessages(current => [...current, partialReply])
        } else {
          setMessages(current => current.filter(item => item !== turn))
        }
        if (err.aborted) {
          keepDraft(question, targetBookId, targetBookTitle)
          setAnnouncement(hasPartial ? 'Đã dừng câu trả lời. Phần nội dung đã nhận vẫn được giữ lại.' : 'Đã dừng câu trả lời.')
        } else {
          if (!err.retryUntil) setError(err.message)
          keepDraft(question, targetBookId, targetBookTitle)
          if (err.code === 'chat_history_changed' && activeId.current) {
            try {
              const updated = await api(`/conversations/${activeId.current}`)
              if (mounted.current && version === conversationVersion.current) {
                setMessages(updated.messages)
              }
            } catch {
              if (mounted.current && version === conversationVersion.current) {
                setError('Chưa tải được tin nhắn mới. Bạn có thể sao chép câu hỏi rồi mở lại hội thoại.')
              }
            }
          }
        }
      }
    } finally {
      if (requestAbort.current === controller) requestAbort.current = null
      if (mounted.current && version === conversationVersion.current) {
        sending.current = false
        streamStore.reset()
        setBusy(false)
      }
    }
  }, [historyLoading, keepDraft, onCreated, stopVoice, streamStore, streaming, user])

  useEffect(() => {
    if (!pendingPrompt?.text || lastConsumedPrompt.current === pendingPrompt) return
    if (getServerRetryUntil()) manualPrompt.current = pendingPrompt
    if (historyLoading || busy) return
    lastConsumedPrompt.current = pendingPrompt
    const text = pendingPrompt.text
    const bookId = pendingPrompt.bookId
    const bookTitle = pendingPrompt.bookTitle || ''
    onConsumePrompt?.()
    if (manualPrompt.current === pendingPrompt) {
      manualPrompt.current = null
      keepDraft(text, bookId, bookTitle)
      inputRef.current?.focus()
    } else if (pendingPrompt.autoSend) void send(text, { bookId, bookTitle })
    else {
      setAttachedBook(bookId ? { id: bookId, title: bookTitle } : null)
      inputRef.current?.setText(text)
      inputRef.current?.focus()
    }
  }, [pendingPrompt, historyLoading, busy, keepDraft, onConsumePrompt, send, sendPaused])

  const stopGeneration = useCallback(() => {
    requestAbort.current?.abort()
  }, [])

  const voice = useCallback(() => {
    setError('')
    if (listening) {
      recognition.current?.stop()
      return
    }
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition
    if (!SpeechRecognition) {
      setError('Trình duyệt chưa hỗ trợ nhận dạng giọng nói. Bạn có thể nhập câu hỏi bằng bàn phím hoặc thử Chrome/Edge.')
      return
    }
    const instance = new SpeechRecognition()
    recognition.current = instance
    instance.lang = 'vi-VN'; instance.interimResults = true; instance.maxAlternatives = 1
    instance.onresult = event => {
      if (!mounted.current || recognition.current !== instance) return
      let finalChunk = ''
      let interimChunk = ''
      const results = event?.results || []
      const startIndex = Number.isInteger(event?.resultIndex) ? event.resultIndex : 0
      for (let i = startIndex; i < results.length; i++) {
        const res = results[i]
        const text = res?.[0]?.transcript || ''
        if (!text) continue
        if (res.isFinal === false) interimChunk += text
        else finalChunk += text
      }
      setInterimTranscript(interimChunk.trim())
      if (finalChunk) inputRef.current?.appendText(finalChunk)
    }
    instance.onerror = event => {
      if (mounted.current && recognition.current === instance) {
        setListening(false)
        setInterimTranscript('')
        recognition.current = null
        setError(event?.error === 'not-allowed'
          ? 'Chưa được cấp quyền micro. Hãy cho phép micro trong cài đặt trình duyệt.'
          : 'Không nhận được giọng nói. Hãy thử lại hoặc nhập câu hỏi bằng bàn phím.')
      }
    }
    instance.onend = () => {
      if (mounted.current && recognition.current === instance) {
        setListening(false)
        setInterimTranscript('')
        recognition.current = null
      }
    }
    try {
      instance.start()
      setListening(true)
    } catch {
      recognition.current = null
      setError('Không thể mở micro. Hãy kiểm tra quyền truy cập và thử lại.')
    }
  }, [listening])

  const speak = useCallback((item) => {
    const alreadySpeaking = speech.current?.item === item
    stopSpeech()
    if (alreadySpeaking) return
    const text = stripMarkdownForSpeech(item.content)
    const current = { item }
    speech.current = current
    async function playServerSpeech() {
      if (speech.current !== current) return
      delete current.utterance
      const controller = new AbortController()
      current.abort = controller
      setSpeechView({ item, loading: true })
      try {
        if ([...text].length > 4000) throw new Error('Giọng đọc của máy chủ hỗ trợ câu trả lời dài tối đa 4.000 ký tự.')
        const audio = await api('/speech', { method: 'POST', body: { text }, responseType: 'audio', signal: controller.signal })
        if (speech.current !== current) return
        current.url = URL.createObjectURL(audio)
        setSpeechView({ item, url: current.url })
      } catch (err) {
        if (speech.current !== current || err.aborted) return
        speechFailed(item, err.message)
      }
    }
    const synthesis = window.speechSynthesis
    const voices = synthesis?.getVoices?.().filter(v => v.localService && /^vi(?:-|$)/i.test(v.lang)) || []
    const chosenVoice = viVoiceRef.current || voices.find(v => v.lang.toLowerCase() === 'vi-vn') || voices[0]
    if (!chosenVoice || !window.SpeechSynthesisUtterance) { void playServerSpeech(); return }
    const utterance = new window.SpeechSynthesisUtterance(text)
    current.utterance = utterance
    setSpeechView({ item })
    utterance.voice = chosenVoice
    utterance.lang = chosenVoice.lang
    utterance.onend = () => { if (speech.current === current && current.utterance) stopSpeech() }
    utterance.onerror = event => {
      if (speech.current !== current || event?.error === 'canceled') return
      return playServerSpeech()
    }
    try { synthesis.speak(utterance) } catch { void playServerSpeech() }
  }, [])

  function handleScroll() {
    const node = scrollRef.current
    if (!node) return
    const distanceFromBottom = node.scrollHeight - node.scrollTop - node.clientHeight
    const atBottom = distanceFromBottom < 96
    if (atBottom || Math.abs(node.scrollTop - followedTo.current) > 2) nearBottom.current = atBottom
    setShowScrollBottom(!atBottom)
  }

  function scrollToBottom() {
    nearBottom.current = true
    setShowScrollBottom(false)
    const prefersReducedMotion = Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches)
    end.current?.scrollIntoView({ behavior: prefersReducedMotion ? 'auto' : 'smooth', block: 'end' })
  }

  const { lastAssistantIndex, lastRetryPrompt } = useMemo(() => {
    let assistantIdx = -1
    for (let idx = messages.length - 1; idx >= 0; idx--) {
      if (messages[idx].role === 'assistant') {
        assistantIdx = idx
        break
      }
    }
    let retryPrompt = null
    for (let idx = assistantIdx - 1; idx >= 0; idx--) {
      if (messages[idx].role === 'user') {
        retryPrompt = messages[idx]
        break
      }
    }
    return { lastAssistantIndex: assistantIdx, lastRetryPrompt: retryPrompt }
  }, [messages])

  const retryLastPrompt = useCallback(() => {
    if (busy || !lastRetryPrompt) return
    const lastAssistant = lastAssistantIndex >= 0 ? messagesRef.current[lastAssistantIndex] : null
    void send(lastRetryPrompt.content, {
      bookId: lastRetryPrompt.book_id,
      retryIncomplete: Boolean(lastAssistant?.incomplete),
    })
  }, [busy, lastAssistantIndex, lastRetryPrompt, send])

  return (
    <section className="chat-workspace" aria-label="Trợ lý thư viện">
      {(historyLoading || messages.length > 0) && <h1 className="sr-only">Trợ lý thư viện</h1>}
      <div className="sr-only" aria-live="polite" aria-atomic="true">{announcement}</div>
      <div className="chat-scroll-wrap">
        <div className="chat-scroll" ref={scrollRef} onScroll={handleScroll}>
        {historyLoading ? (
          <div className="loading-state" role="status">Đang mở cuộc trò chuyện…</div>
        ) : messages.length === 0 ? (
          <div className="welcome">
            <div className="welcome-banner">
              <div className="welcome-copy">
                <h1>Hỏi đáp<br /><span>thư viện UTH</span></h1>
                <p>Tìm tài liệu, xem giờ mở cửa và hỏi về cách mượn sách.</p>
                <a href="#catalog" className="welcome-search">Mở mục tra cứu <Icon name="arrow" size={17} /></a>
              </div>
              <div className="welcome-media">
                <img className="welcome-photo" src={readingRoom} width="560" height="700" decoding="async" fetchPriority="high" alt="" />
              </div>
            </div>
            <h2 className="starter-heading">Bạn muốn hỏi gì?</h2>
            <div className="starter-grid">
              {starters.map(item => (
                <button key={item.title} className="starter-card" onClick={() => send(item.text)} disabled={busy || sendPaused}>
                  <span className="starter-icon"><Icon name={item.icon} size={19} /></span>
                  <span className="starter-copy"><strong>{item.title}</strong><span>{item.text}</span></span>
                  <Icon className="card-arrow" name="arrow" size={16} />
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="messages" role="log" aria-label="Lịch sử hội thoại">
            {messages.map((item, index) => {
              const playback = speechView?.item === item ? speechView : null
              const isLastAssistant = index === lastAssistantIndex
              const needsBusyProp = isLastAssistant || Boolean(item.books?.length)
              return (
                <ChatMessage
                  item={item}
                  user={user}
                  onSpeak={speak}
                  onOpenBook={setDetailBookId}
                  onFollowUp={send}
                  onRetry={isLastAssistant && lastRetryPrompt ? retryLastPrompt : undefined}
                  circulationEnabled={circulationEnabled}
                  onLogin={onLogin}
                  busy={needsBusyProp ? (busy || sendPaused) : false}
                  key={item.id || `${item.role}-${index}`}
                  isSpeaking={Boolean(playback && !playback.error)}
                  speechControl={playback && (
                    <>
                      {playback.loading && <p className="feedback-note" role="status">Đang tạo giọng đọc tiếng Việt…</p>}
                      {playback.url && (
                        <audio
                          key={playback.url}
                          className="speech-player"
                          controls
                          autoPlay
                          src={playback.url}
                          aria-label="Phát giọng đọc tiếng Việt"
                          onEnded={() => { if (speech.current?.url === playback.url) stopSpeech() }}
                          onError={() => { if (speech.current?.url === playback.url) speechFailed(item, 'Trình duyệt không phát được âm thanh tiếng Việt.') }}
                        />
                      )}
                      <ErrorNotice>{playback.error}</ErrorNotice>
                    </>
                  )}
                />
              )
            })}
            <StreamPreview
              store={streamStore}
              busy={busy}
              waitStage={waitStage}
            />
            <div ref={end} />
          </div>
        )}
      </div>
      {showScrollBottom && messages.length > 0 && (
        <button type="button" className="scroll-bottom-btn" onClick={scrollToBottom} aria-label="Cuộn xuống cuối" title="Cuộn xuống cuối">
          <Icon name="chevronDown" size={18} />
        </button>
      )}
      </div>
      <div className="chat-bottom">
        <ErrorNotice>{error}</ErrorNotice>
        {listening && (
          <Notice>
            {interimTranscript
              ? `Đang nghe: “${interimTranscript}”`
              : 'Đang nghe tiếng Việt… Nhấn dừng khi hoàn tất. Lời nói được chuyển thành chữ trước khi gửi; dịch vụ giọng nói phụ thuộc trình duyệt.'}
          </Notice>
        )}
        {suggestions.length > 0 && (
          <div className="suggestions">
            {suggestions.map((text, index) => (
              <button key={`${text}-${index}`} onClick={() => send(text)} disabled={busy || sendPaused}>
                {text}<Icon name="arrow" size={14} />
              </button>
            ))}
          </div>
        )}
        <ChatInput key={draftKey} draftKey={draftKey}
          ref={inputRef}
          onSend={send}
          onStop={stopGeneration}
          canStop={busy}
          busy={busy || historyLoading}
          sendPaused={sendPaused}
          onVoice={voice}
          listening={listening}
          attachedBook={attachedBook}
          onClearBook={() => setAttachedBook(null)}
        />
        <p className="composer-note">
          {user
            ? 'Lịch sử được lưu trong tài khoản.'
            : persistGuest
              ? 'Phiên khách lưu tạm trong tab hiện tại.'
              : 'Phiên khách chỉ lưu khi trang này còn mở.'}
        </p>
      </div>
      {detailBookId !== null && (
        <ErrorBoundary resetKey={detailBookId} onClose={() => setDetailBookId(null)}>
          <Suspense fallback={<div className="loading-state" role="status">Đang mở chi tiết tài liệu…</div>}>
            <BookDetails
              id={detailBookId}
              user={user}
              circulationEnabled={circulationEnabled}
              onLogin={onLogin}
              onClose={() => setDetailBookId(null)}
              onSelectBook={setDetailBookId}
              onAskAssistant={book => {
                setDetailBookId(null)
                const text = `Cho tôi biết thông tin và tóm tắt tài liệu ${quoteBookTitle(book.title)}`
                if (getServerRetryUntil()) {
                  keepDraft(text, book.id, book.title)
                  inputRef.current?.focus()
                } else void send(text, { bookId: book.id, bookTitle: book.title })
              }}
            />
          </Suspense>
        </ErrorBoundary>
      )}
    </section>
  )
}
