import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, quoteBookTitle, sendMessage, streamChat } from '../services/chatApi.js'
import ChatInput from './ChatInput.jsx'
import ChatMessage from './ChatMessage.jsx'
import { ErrorBoundary, ErrorNotice, Icon, Notice } from './UI.jsx'
import { BookDetails, RagXRayPanel } from '@views'
import { SafeMarkdown } from '../utils/safeMarkdown.jsx'
import readingRoom from '../assets/reading-room.webp'
import './chatXRayTrigger.css'

export const GUEST_CHAT_STORAGE_KEY = 'uth_guest_chat_v1'

const starters = [
  { icon: 'search', title: 'Cách tra cứu tài liệu', text: 'Làm thế nào để tra cứu sách tại thư viện?' },
  { icon: 'book', title: 'Mượn & trả sách', text: 'Tôi cần chuẩn bị gì để mượn sách?' },
  { icon: 'clock', title: 'Giờ phục vụ', text: 'Tôi có thể kiểm tra giờ mở cửa ở đâu?' },
  { icon: 'globe', title: 'Thư viện số', text: 'Làm thế nào để truy cập tài liệu điện tử?' },
  { icon: 'code', title: 'Gợi ý sách Python', text: 'Gợi ý sách tự học lập trình Python cho người mới bắt đầu' },
  { icon: 'parcel', title: 'Tài liệu Logistics', text: 'Tìm giáo trình quản trị chuỗi cung ứng và logistics' },
]

const contextExcerptMarker = '\n[Trích đoạn ngữ cảnh; phần còn lại không được gửi.]'
const waitingLabels = [
  'Trợ lý đang trả lời…',
  'Đang đối chiếu danh mục và nguồn tài liệu…',
  'Đang tổng hợp câu trả lời từ nguồn thư viện, vui lòng đợi thêm giây lát…',
]

function loadGuestSession() {
  try {
    const raw = window.sessionStorage.getItem(GUEST_CHAT_STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw)
    if (!parsed || !Array.isArray(parsed.messages)) return null
    return {
      messages: parsed.messages
        .filter(item => item && ['user', 'assistant'].includes(item.role) && typeof item.content === 'string')
        .map(item => (item._xray && typeof item._xray === 'object'
          ? { ...item, _xray: { ...item._xray, origin: 'history' } }
          : item)),
      suggestions: Array.isArray(parsed.suggestions) ? parsed.suggestions.filter(item => typeof item === 'string') : [],
    }
  } catch {
    return null
  }
}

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
  const draftKey = user || persistGuest ? 'uth-draft:' + (user?.id || 'guest') + ':' + (conversationId || 'new') : null
  const savedDraft = useMemo(() => {
    try { return draftKey ? sessionStorage.getItem(draftKey) : null } catch { return null }
  },[draftKey])
  const initialGuest = !user && !conversationId && persistGuest ? loadGuestSession() : null
  const [messages, setMessages] = useState(() => initialGuest?.messages || [])
  const [busy, setBusy] = useState(false)
  const [waitStage, setWaitStage] = useState(0)
  const [streamStatus, setStreamStatus] = useState('')
  const [streamText, setStreamText] = useState('')
  const [historyLoading, setHistoryLoading] = useState(Boolean(user && conversationId))
  const [error, setError] = useState('')
  const [suggestions, setSuggestions] = useState(() => initialGuest?.suggestions || [])
  const [listening, setListening] = useState(false)
  const [speechView, setSpeechView] = useState(null)
  const [detailBookId, setDetailBookId] = useState(null)
  const [showScrollBottom, setShowScrollBottom] = useState(false)
  const [announcement, setAnnouncement] = useState('')
  const [xrayOpen, setXrayOpen] = useState(false)
  const [selectedXRayKey, setSelectedXRayKey] = useState(null)
  const [liveStages, setLiveStages] = useState([])
  const [isXRayOverlay, setIsXRayOverlay] = useState(() => Boolean(window.matchMedia?.('(max-width: 1023px)')?.matches))

  const activeId = useRef(conversationId)
  const inputRef = useRef(null)
  const scrollRef = useRef(null)
  const nearBottom = useRef(true)
  const recognition = useRef(null)
  const speech = useRef(null)
  const requestAbort = useRef(null)
  const end = useRef(null)
  const mounted = useRef(true)
  const sending = useRef(false)
  const conversationVersion = useRef(0)
  const lastConsumedPrompt = useRef(null)
  const xrayToggleRef = useRef(null)
  const xrayReturnFocusRef = useRef(null)
  const shouldRestoreXRayFocus = useRef(false)
  const wasXRayOpen = useRef(false)
  const messagesRef = useRef(messages)
  messagesRef.current = messages

  useEffect(() => {
    const media = window.matchMedia?.('(max-width: 1023px)')
    if (!media) return
    setIsXRayOverlay(Boolean(media.matches))
    const onChange = event => setIsXRayOverlay(Boolean(event.matches))
    media.addEventListener?.('change', onChange)
    return () => media.removeEventListener?.('change', onChange)
  }, [])

  useEffect(() => {
    if (xrayOpen) {
      wasXRayOpen.current = true
      return
    }
    if (wasXRayOpen.current) {
      wasXRayOpen.current = false
      if (shouldRestoreXRayFocus.current) {
        shouldRestoreXRayFocus.current = false
        const target = xrayReturnFocusRef.current
        if (target && target.isConnected && typeof target.focus === 'function') {
          target.focus()
        }
      }
    }
  }, [xrayOpen])

  const stopVoice = useCallback(() => {
    const active = recognition.current
    recognition.current = null
    if (active) {
      try { active.abort() } catch { /* ignore */ }
    }
    setListening(false)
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
    return () => {
      mounted.current = false
      requestAbort.current?.abort()
      stopVoice()
      clearSpeech()
    }
  }, [stopVoice])

  useEffect(() => {
    const version = ++conversationVersion.current
    activeId.current = conversationId
    sending.current = false
    requestAbort.current?.abort()
    requestAbort.current = null
    stopVoice()
    stopSpeech()
    const restored = !user && !conversationId && persistGuest ? loadGuestSession() : null
    setMessages(restored?.messages || [])
    inputRef.current?.setText(savedDraft || '')
    setSuggestions(restored?.suggestions || [])
    setError('')
    setBusy(false)
    setStreamStatus('')
    setStreamText('')
    setLiveStages([])
    setSelectedXRayKey(null)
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
      else window.sessionStorage.setItem(GUEST_CHAT_STORAGE_KEY, JSON.stringify({ messages: messages.slice(-40), suggestions }))
    } catch {
      // Ignore storage quota/privacy failures.
    }
  }, [messages, suggestions, persistGuest, user, conversationId])

  useEffect(() => {
    if (nearBottom.current) {
      end.current?.scrollIntoView({ behavior: 'instant', block: 'end' })
    }
  }, [messages, busy, streamText])

  useEffect(() => {
    if (!busy) { setWaitStage(0); return }
    const first = setTimeout(() => setWaitStage(1), 2500)
    const second = setTimeout(() => setWaitStage(2), 8000)
    return () => { clearTimeout(first); clearTimeout(second) }
  }, [busy])

  const send = useCallback(async (text, bookIdOrOptions) => {
    const question = text
    if (!question.trim() || sending.current || historyLoading) return
    const targetBookId = Number.isSafeInteger(bookIdOrOptions) && bookIdOrOptions > 0
      ? bookIdOrOptions
      : (Number.isSafeInteger(bookIdOrOptions?.bookId) && bookIdOrOptions.bookId > 0 ? bookIdOrOptions.bookId : null)
    stopVoice()
    const version = conversationVersion.current
    const turn = {
      role: 'user',
      content: question,
      ...(targetBookId ? { book_id: targetBookId } : {}),
      created_at: new Date().toISOString(),
    }
    const previousMessages = messagesRef.current
    sending.current = true
    nearBottom.current = true
    setShowScrollBottom(false)
    setBusy(true); setError(''); setSuggestions([]); setStreamStatus(''); setStreamText(''); setLiveStages([])
    setMessages(current => [...current, turn])
    inputRef.current?.clear()
    const controller = new AbortController()
    requestAbort.current = controller
    const collectedStages = []
    let responseMeta = null
    const recordStage = payload => {
      if (!payload || typeof payload !== 'object') return
      const stage = typeof payload.stage === 'string' ? payload.stage.trim() : ''
      const label = typeof payload.label === 'string' ? payload.label.trim() : ''
      if (!stage && !label) return
      const last = collectedStages.at(-1)
      if (last && last.stage === (stage || 'status') && last.label === label) return
      const entry = { stage: stage || 'status', label }
      collectedStages.push(entry)
      if (mounted.current && version === conversationVersion.current) {
        setLiveStages([...collectedStages])
      }
    }
    try {
      const history = user ? undefined : previousMessages
        .filter(item => ['user', 'assistant'].includes(item.role))
        .slice(-6)
        .map(item => ({
          role: item.role,
          ...(item === previousMessages.at(-1) && item.summary ? { summary: item.summary } : {}),
          content: item.content.length > 2000
            ? `${item.content.slice(0, 2000 - contextExcerptMarker.length)}${contextExcerptMarker}`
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
            onMeta: meta => { responseMeta = meta },
            onStatus: payload => {
              recordStage(payload)
              if (mounted.current && version === conversationVersion.current && payload?.label) {
                setStreamStatus(payload.label)
              }
            },
            onDelta: chunk => {
              if (mounted.current && version === conversationVersion.current && chunk) {
                setStreamText(current => current + chunk)
              }
            },
          })
        : await sendMessage(question, activeId.current, history, {
            signal: controller.signal,
            bookId: targetBookId,
            onMeta: meta => { responseMeta = meta },
          })

      if (!mounted.current || version !== conversationVersion.current) return
      activeId.current = result.conversation_id
      const apiLatencyMs = typeof result.latency_ms === 'number' && Number.isFinite(result.latency_ms) && result.latency_ms >= 0
        ? result.latency_ms
        : null
      const reply = {
        role: 'assistant',
        content: result.answer,
        id: result.message_id,
        conversation_id: result.conversation_id ?? null,
        sources: result.sources,
        status: result.status,
        mode: result.mode,
        books: result.books,
        list_book_ids: result.list_book_ids,
        summary: result.summary,
        circulation_action: result.circulation_action || null,
        created_at: new Date().toISOString(),
        _xray: {
          origin: 'live',
          transport: responseMeta?.transport || (streaming ? 'sse' : 'json'),
          requestId: responseMeta?.requestId || null,
          serverTiming: responseMeta?.serverTiming || null,
          apiLatencyMs,
          stages: collectedStages,
          suggestions: Array.isArray(result.suggestions) ? result.suggestions : [],
          conversationId: result.conversation_id ?? null,
        },
      }
      setMessages(current => [...current, reply])
      setSelectedXRayKey(null)
      setSuggestions(result.suggestions || [])
      setAnnouncement(`Trợ lý Thư viện đã trả lời: ${String(result.answer || '').slice(0, 140)}`)
      onCreated?.(result.conversation_id)
    } catch (err) {
      if (mounted.current && version === conversationVersion.current) {
        setMessages(current => current.filter(item => item !== turn))
        if (err.aborted) {
          inputRef.current?.restoreIfEmpty(question)
          setAnnouncement('Đã dừng câu trả lời.')
        } else {
          setError(err.message)
          inputRef.current?.restoreIfEmpty(question)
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
        setBusy(false)
        setStreamStatus('')
        setStreamText('')
        setLiveStages([])
      }
    }
  }, [historyLoading, onCreated, stopVoice, streaming, user])

  useEffect(() => {
    if (!pendingPrompt?.text || historyLoading || busy) return
    if (lastConsumedPrompt.current === pendingPrompt) return
    lastConsumedPrompt.current = pendingPrompt
    const text = pendingPrompt.text
    const bookId = pendingPrompt.bookId
    onConsumePrompt?.()
    if (pendingPrompt.autoSend) void send(text, bookId)
    else {
      inputRef.current?.setText(text)
      inputRef.current?.focus()
    }
  }, [pendingPrompt, historyLoading, busy, onConsumePrompt, send])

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
    instance.lang = 'vi-VN'; instance.interimResults = false; instance.maxAlternatives = 1
    instance.onresult = event => {
      const transcript = event?.results?.[0]?.[0]?.transcript
      if (mounted.current && recognition.current === instance && transcript) {
        inputRef.current?.appendText(transcript)
      }
    }
    instance.onerror = event => {
      if (mounted.current && recognition.current === instance) {
        setListening(false)
        recognition.current = null
        setError(event?.error === 'not-allowed'
          ? 'Chưa được cấp quyền micro. Hãy cho phép micro trong cài đặt trình duyệt.'
          : 'Không nhận được giọng nói. Hãy thử lại hoặc nhập câu hỏi bằng bàn phím.')
      }
    }
    instance.onend = () => {
      if (mounted.current && recognition.current === instance) {
        setListening(false)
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
    const text = String(item.content || '').replace(/\[([^\]\n]+)\]\(https?:\/\/[^)\s]+\)/g, '$1')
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
    const chosenVoice = voices.find(v => v.lang.toLowerCase() === 'vi-vn') || voices[0]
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
    nearBottom.current = atBottom
    setShowScrollBottom(!atBottom)
  }

  function scrollToBottom() {
    nearBottom.current = true
    setShowScrollBottom(false)
    const prefersReducedMotion = Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches)
    end.current?.scrollIntoView({ behavior: prefersReducedMotion ? 'auto' : 'smooth', block: 'end' })
  }

  const assistantEntries = useMemo(() => {
    const entries = []
    let lastUserPrompt = ''
    for (let idx = 0; idx < messages.length; idx++) {
      const item = messages[idx]
      if (item.role === 'user') {
        lastUserPrompt = item.content || ''
      } else if (item.role === 'assistant') {
        entries.push({
          key: item.id ? `id-${item.id}` : `idx-${idx}`,
          index: idx,
          turnNumber: entries.length + 1,
          item,
          promptText: lastUserPrompt,
        })
      }
    }
    return entries
  }, [messages])

  const effectiveXRayKey = useMemo(() => {
    if (!assistantEntries.length) return null
    if (selectedXRayKey && assistantEntries.some(entry => entry.key === selectedXRayKey)) {
      return selectedXRayKey
    }
    return assistantEntries.at(-1)?.key ?? null
  }, [assistantEntries, selectedXRayKey])

  const toggleXRay = useCallback(() => {
    setXrayOpen(current => {
      const next = !current
      if (next) xrayReturnFocusRef.current = xrayToggleRef.current
      else shouldRestoreXRayFocus.current = false
      return next
    })
  }, [])

  const closeXRay = useCallback((restoreFocus = true) => {
    shouldRestoreXRayFocus.current = Boolean(restoreFocus)
    setXrayOpen(false)
  }, [])

  const preloadXRay = useCallback(() => {
    void RagXRayPanel.preload?.()
  }, [])

  const handleInspectXRay = useCallback((targetItem, triggerElement) => {
    const idx = messagesRef.current.indexOf(targetItem)
    const key = targetItem?.id ? `id-${targetItem.id}` : (idx >= 0 ? `idx-${idx}` : null)
    xrayReturnFocusRef.current = triggerElement || xrayToggleRef.current
    setSelectedXRayKey(key)
    setXrayOpen(true)
  }, [])

  const lastAssistantIndex = (() => {
    for (let idx = messages.length - 1; idx >= 0; idx--) {
      if (messages[idx].role === 'assistant') return idx
    }
    return -1
  })()

  const lastRetryPrompt = (() => {
    for (let idx = lastAssistantIndex - 1; idx >= 0; idx--) {
      if (messages[idx].role === 'user') return messages[idx]
    }
    return null
  })()

  const retryLastPrompt = useCallback(() => {
    if (busy || !lastRetryPrompt) return
    void send(lastRetryPrompt.content, lastRetryPrompt.book_id)
  }, [busy, lastRetryPrompt, send])

  return (
    <section className="chat-workspace" aria-label="Trợ lý thư viện">
      {(historyLoading || messages.length > 0) && <h1 className="sr-only">Trợ lý thư viện</h1>}
      <div className="sr-only" aria-live="polite" aria-atomic="true">{announcement}</div>
      <div className="chat-utility-bar">
        <button
          ref={xrayToggleRef}
          type="button"
          className="xray-toggle"
          aria-expanded={xrayOpen}
          aria-controls="rag-xray-panel"
          onMouseEnter={preloadXRay}
          onFocus={preloadXRay}
          onClick={toggleXRay}
        >
          <Icon name="eye" size={16} />
          <span>RAG X-Ray</span>
          {assistantEntries.length > 0 && (
            <span className="xray-toggle-meta">{assistantEntries.length}</span>
          )}
        </button>
      </div>
      <div className="chat-body-layout">
        <div className="chat-main-column" inert={xrayOpen && isXRayOverlay}>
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
                <button key={item.title} className="starter-card" onClick={() => send(item.text)} disabled={busy}>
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
              const msgKey = item.id ? `id-${item.id}` : `idx-${index}`
              return (
                <ChatMessage
                  item={item}
                  user={user}
                  onSpeak={speak}
                  onOpenBook={setDetailBookId}
                  onFollowUp={send}
                  onRetry={isLastAssistant && lastRetryPrompt ? retryLastPrompt : undefined}
                  onInspectXRay={item.role === 'assistant' ? handleInspectXRay : undefined}
                  onPreloadXRay={item.role === 'assistant' ? preloadXRay : undefined}
                  isXRaySelected={xrayOpen && effectiveXRayKey === msgKey}
                  circulationEnabled={circulationEnabled}
                  onLogin={onLogin}
                  busy={busy}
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
            {busy && streamText && (
              <article className="message assistant streaming-preview">
                <div className="avatar" aria-hidden="true"><Icon name="book" size={19} /></div>
                <div className="message-main">
                  <div className="message-meta"><strong>Trợ lý Thư viện</strong></div>
                  <div className="message-content"><SafeMarkdown text={streamText} /></div>
                </div>
              </article>
            )}
            {busy && (
              <div className="typing" role="status">
                <svg className="reading-book" aria-hidden="true" width="24" height="20" viewBox="0 0 24 20">
                  <path d="M12 5Q8 2 2 3V16Q8 15 12 18Q16 15 22 16V3Q16 2 12 5V18" />
                  <path className="turning-page" d="M12 5Q16 2 22 3V16Q16 15 12 18Z" />
                </svg>
                <span className="typing-label">{streamText ? 'Đang lưu hội thoại…' : streamStatus || waitingLabels[waitStage]}</span>
              </div>
            )}
            <div ref={end} />
          </div>
        )}
      </div>
      {showScrollBottom && messages.length > 0 && (
        <button type="button" className="scroll-bottom-btn" onClick={scrollToBottom} aria-label="Cuộn xuống cuối">
          <Icon name="chevronDown" size={16} />
          <span>Cuộn xuống cuối</span>
        </button>
      )}
          </div>
          <div className="chat-bottom">
            <ErrorNotice>{error}</ErrorNotice>
            {listening && <Notice>Đang nghe tiếng Việt… Nhấn dừng khi hoàn tất. Lời nói được chuyển thành chữ trước khi gửi; dịch vụ giọng nói phụ thuộc trình duyệt.</Notice>}
            {suggestions.length > 0 && (
              <div className="suggestions">
                {suggestions.map((text, index) => (
                  <button key={`${text}-${index}`} onClick={() => send(text)} disabled={busy}>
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
              onVoice={voice}
              listening={listening}
            />
            <p className="composer-note">
              {user
                ? 'Lịch sử được lưu trong tài khoản.'
                : persistGuest
                  ? 'Phiên khách được lưu tạm trong tab hiện tại và xóa khi đóng tab hoặc tạo hội thoại mới.'
                  : 'Phiên khách chỉ lưu trò chuyện khi trang này còn mở.'}
            </p>
          </div>
        </div>
        {xrayOpen && (
          <ErrorBoundary onClose={() => closeXRay(true)}>
            <Suspense fallback={null}>
              <RagXRayPanel
                open={xrayOpen}
                isOverlay={isXRayOverlay}
                assistantEntries={assistantEntries}
                selectedKey={effectiveXRayKey}
                onSelectKey={setSelectedXRayKey}
                onClose={closeXRay}
                busy={busy}
                liveStages={liveStages}
              />
            </Suspense>
          </ErrorBoundary>
        )}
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
                void send(`Cho tôi biết thông tin và tóm tắt tài liệu ${quoteBookTitle(book.title)}`, book.id)
              }}
            />
          </Suspense>
        </ErrorBoundary>
      )}
    </section>
  )
}
