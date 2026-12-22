import { recordServerRetry } from './serverCooldown.js'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '')
let sessionVersion = 0
let sessionMarker = null
const READ_CACHE_MAX = 24
const fetchCaches = new WeakMap()

function cacheBucket() {
  if (typeof fetch !== 'function') return null
  let bucket = fetchCaches.get(fetch)
  if (!bucket) {
    bucket = new Map()
    fetchCaches.set(fetch, bucket)
  }
  return bucket
}

function readCacheTtl(path) {
  if (/^\/catalog\/\d+$/.test(path)) return 12000
  if (path === '/study-updates') return 8000
  return 0
}

export function clearApiCache() {
  cacheBucket()?.clear()
}

export function resetApiSession(marker = null) {
  sessionVersion++
  sessionMarker = marker
  clearApiCache()
}

function parseRetrySeconds(value) {
  const seconds = typeof value === 'number' || (typeof value === 'string' && /^\d+$/.test(value.trim()))
    ? Number(value) : NaN
  return Number.isSafeInteger(seconds) && seconds > 0 && seconds <= 86400 ? seconds : 0
}

function buildError(data, status, response) {
  const detail = data?.detail
  const error = new Error(typeof detail === 'string' ? detail
    : Array.isArray(detail) ? detail.map(item => String(item.msg).replace(/^Value error, /, '')).join(' ')
    : detail?.message || `Yêu cầu chưa thực hiện được (${status}).`)
  error.status = status
  error.code = detail?.code ?? data?.code
  if (response?.status === 503 && ['machine_cooldown', 'origin_unavailable'].includes(error.code)) {
    const wait = parseRetrySeconds(response.headers?.get?.('Retry-After')) ||
      parseRetrySeconds(data?.retryAfterSeconds ?? detail?.retryAfterSeconds)
    if (wait) {
      error.retryUntil = recordServerRetry(wait)
      error.message += ' Có thể thử lại sau ' + wait + ' giây.'
    }
  }
  error.search_url = data?.search_url
  return error
}

export function quoteBookTitle(title) {
  const clean = String(title || '').trim()
  if (!clean.includes('"')) return `"${clean}"`
  if (!clean.includes('«') && !clean.includes('»')) return `«${clean}»`
  return `«${clean.replace(/[«»]/g, '')}»`
}

function createRequestSignal(externalSignal, timeoutMs = 90000) {
  const controller = new AbortController()
  let abortedByUser = false
  const onExternalAbort = () => {
    abortedByUser = true
    controller.abort()
  }
  if (externalSignal) {
    if (externalSignal.aborted) {
      abortedByUser = true
      controller.abort()
    } else {
      externalSignal.addEventListener('abort', onExternalAbort, { once: true })
    }
  }
  const timeout = setTimeout(() => controller.abort(), timeoutMs)
  return {
    signal: controller.signal,
    isUserAbort: () => abortedByUser,
    cleanup() {
      clearTimeout(timeout)
      externalSignal?.removeEventListener('abort', onExternalAbort)
    },
  }
}

export async function api(path, { body, responseType, timeoutMs = 90000, fresh = false, ...options } = {}) {
  const version = sessionVersion
  const method = (options.method || 'GET').toUpperCase()
  const isGet = method === 'GET' && body === undefined && !responseType
  if (method !== 'GET' && method !== 'HEAD') clearApiCache()
  const cacheTtl = isGet && !fresh ? readCacheTtl(path) : 0
  const bucket = cacheTtl > 0 ? cacheBucket() : null
  const cacheKey = bucket ? `${version}:${path}` : ''
  if (bucket && cacheKey) {
    const cached = bucket.get(cacheKey)
    if (cached && Date.now() - cached.ts < cacheTtl) {
      if (options.signal?.aborted) {
        const cancelled = new Error('Đã dừng yêu cầu.')
        cancelled.aborted = true
        throw cancelled
      }
      return cached.data
    }
    if (cached) bucket.delete(cacheKey)
  }
  const loadsIdentity = ['/auth/login', '/auth/register'].includes(path) || (path === '/auth/me' && method === 'GET')
  const publicResource = path === '/health' || path.startsWith('/catalog')
  const credentials = options.credentials ?? (publicResource ? 'omit' : 'include')
  const bindSession = credentials !== 'omit' && !loadsIdentity
  const isFormData = typeof FormData !== 'undefined' && body instanceof FormData
  const req = createRequestSignal(options.signal, timeoutMs)
  try {
    const response = await fetch(`${API_BASE_URL}${path === '/health' ? '' : '/api'}${path}`, {
      ...options,
      credentials,
      signal: req.signal,
      headers: {
        'X-Requested-With': 'LibraryAssistant',
        ...(bindSession && sessionMarker ? { 'X-Library-Session': sessionMarker } : {}),
        ...(body === undefined || isFormData ? {} : { 'Content-Type': 'application/json' }),
        ...options.headers,
      },
      ...(body === undefined ? {} : { body: isFormData ? body : JSON.stringify(body) }),
    })
    if (response.ok && responseType === 'audio') return await response.blob()
    if (response.ok && responseType === 'blob') {
      return {
        blob: await response.blob(),
        disposition: response.headers?.get?.('content-disposition') || '',
      }
    }
    const data = response.status === 204 ? null : await response.json().catch(error => { if (error.name === 'AbortError') throw error; return null })
    if (!response.ok) {
      if (response.status === 401 && version === sessionVersion && bindSession) window.dispatchEvent(new Event('library-session-expired'))
      throw buildError(data, response.status, response)
    }
    if (data === null && response.status !== 204) throw new Error('Máy chủ trả về dữ liệu không hợp lệ. Vui lòng thử lại.')
    if (loadsIdentity) return { ...data, sessionMarker: response.headers?.get('X-Library-Session') ?? null }
    if (version === sessionVersion && path === '/auth/password') {
      sessionMarker = response.headers?.get('X-Library-Session') ?? null
    }
    if (bucket && cacheKey && version === sessionVersion) {
      if (bucket.size >= READ_CACHE_MAX) bucket.delete(bucket.keys().next().value)
      bucket.set(cacheKey, { ts: Date.now(), data })
    }
    return data
  } catch (error) {
    if (error.name === 'AbortError') {
      if (req.isUserAbort()) {
        const cancelled = new Error('Đã dừng yêu cầu.')
        cancelled.aborted = true
        throw cancelled
      }
      throw new Error('Máy chủ chưa phản hồi kịp. Hãy kiểm tra trạng thái trước khi gửi lại thao tác.')
    }
    if (error instanceof TypeError && loadsIdentity) throw new Error('Không thể kết nối máy chủ. Vui lòng kiểm tra kết nối mạng rồi thử lại.')
    if (error instanceof TypeError) throw new Error('Không thể kết nối máy chủ. Câu hỏi của bạn vẫn được giữ lại.')
    throw error
  } finally { req.cleanup() }
}

export async function downloadApiFile(path, fallbackFilename, options = {}) {
  const { blob, disposition } = await api(path, { ...options, responseType: 'blob' })
  const match = /filename="?([^";]+)"?/i.exec(disposition || '')
  const rawName = (match?.[1] || '').replace(/[\u0000-\u001f\u007f]/g, '').split(/[/\\]/).pop()?.trim()
  const filename = rawName && rawName !== '.' && rawName !== '..' ? rawName : fallbackFilename
  const { downloadBlob } = await import('../utils/download.js')
  downloadBlob(blob, filename)
  return filename
}

const CONTROL_CHAR_RE = /[\u0000-\u001f\u007f]/

export function safeUrl(value) {
  if (typeof value !== 'string' || !value || CONTROL_CHAR_RE.test(value)) return undefined
  const trimmed = value.trim().normalize('NFC')
  if (!trimmed || CONTROL_CHAR_RE.test(trimmed) || !/^https:\/\/[^/\\]/i.test(trimmed)) return undefined
  const authority = trimmed.slice(8).split(/[/?#]/, 1)[0]
  if (!authority || authority.includes('@') || authority.includes('\\')) return undefined
  try {
    const url = new URL(trimmed)
    return url.protocol === 'https:' && Boolean(url.hostname) && !url.username && !url.password
      ? url.href
      : undefined
  } catch {
    return undefined
  }
}

export function pickSafeUrl(...values) {
  for (const value of values) {
    const safe = safeUrl(value)
    if (safe) return safe
  }
  return undefined
}

function buildChatBody(message, conversationId, guestHistory, bookId) {
  return {
    message,
    ...(conversationId ? { conversation_id: conversationId } : {}),
    ...(Number.isSafeInteger(bookId) && bookId > 0 ? { book_id: bookId } : {}),
    ...(guestHistory?.length ? { history: guestHistory } : {}),
  }
}

export const sendMessage = (message, conversationId, guestHistory, { signal, bookId } = {}) => api('/chat', {
  method: 'POST',
  credentials: guestHistory === undefined ? 'include' : 'omit',
  signal,
  body: buildChatBody(message, conversationId, guestHistory, bookId),
})

function parseSseFrames(buffer, onFrame) {
  let remaining = buffer.replace(/\r\n/g, '\n')
  let boundary = remaining.indexOf('\n\n')
  while (boundary !== -1) {
    const rawFrame = remaining.slice(0, boundary)
    remaining = remaining.slice(boundary + 2)
    let eventName = 'message'
    const dataLines = []
    for (const line of rawFrame.split('\n')) {
      if (!line || line.startsWith(':')) continue
      if (line.startsWith('event:')) eventName = line.slice(6).trim()
      else if (line.startsWith('data:')) dataLines.push(line.startsWith('data: ') ? line.slice(6) : line.slice(5))
    }
    if (dataLines.length > 0) onFrame(eventName, dataLines.join('\n'))
    boundary = remaining.indexOf('\n\n')
  }
  return remaining
}

export async function streamChat(message, conversationId, guestHistory, { signal, onStatus, onDelta, bookId } = {}) {
  const version = sessionVersion
  const credentials = guestHistory === undefined ? 'include' : 'omit'
  const bindSession = credentials !== 'omit'
  const payload = buildChatBody(message, conversationId, guestHistory, bookId)
  const req = createRequestSignal(signal, 90000)
  let fallback = false
  let streamStarted = false
  try {
    const response = await fetch(`${API_BASE_URL}/api/chat/stream`, {
      method: 'POST',
      credentials,
      signal: req.signal,
      headers: {
        'X-Requested-With': 'LibraryAssistant',
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
        ...(bindSession && sessionMarker ? { 'X-Library-Session': sessionMarker } : {}),
      },
      body: JSON.stringify(payload),
    })
    if (!response.ok) {
      const data = await response.json().catch(error => { if (error.name === 'AbortError') throw error; return null })
      // A routing error proves the stream handler was not reached. An application
      // 404 (e.g. a deleted conversation) is not an invitation to repeat the POST.
      if ((response.status === 404 && data?.detail === 'Not Found') ||
          (response.status === 405 && data?.detail === 'Method Not Allowed')) {
        fallback = true
      } else {
        if (response.status === 401 && version === sessionVersion && bindSession) window.dispatchEvent(new Event('library-session-expired'))
        throw buildError(data, response.status, response)
      }
    } else {
      const contentType = response.headers?.get?.('content-type') || ''
      if (!contentType.includes('text/event-stream') || !response.body?.getReader) {
        const direct = typeof response.json === 'function'
          ? await response.json().catch(error => { if (error.name === 'AbortError') throw error; return null })
          : null
        if (typeof direct?.answer === 'string' && typeof direct.status === 'string' && direct.status.trim()) return direct
        // A 2xx without a usable answer is ambiguous: the first request may have
        // already stored the turn, so leave retry to the reader instead of replaying it.
        const invalid = new Error('Máy chủ trả về dữ liệu không hợp lệ. Vui lòng thử lại.')
        invalid.noFallback = true
        throw invalid
      } else {
        streamStarted = true
        const reader = response.body.getReader()
        const decoder = new TextDecoder('utf-8')
        let buffer = ''
        let donePayload = null
        let streamError = null
        let streamClosed = false
        const handleFrame = (eventName, rawData) => {
          if (streamError || donePayload) return
          let parsed = null
          let validJson = false
          try {
            parsed = JSON.parse(rawData)
            validJson = true
          } catch {
            validJson = false
          }
          if (eventName === 'status') {
            if (validJson && parsed && typeof parsed === 'object') onStatus?.(parsed)
          } else if (eventName === 'delta') {
            const text = validJson
              ? (typeof parsed === 'string' ? parsed : (parsed && typeof parsed === 'object' && typeof parsed.text === 'string' ? parsed.text : null))
              : null
            if (text === null) {
              const invalid = new Error('Máy chủ trả về dữ liệu luồng không hợp lệ. Vui lòng thử lại.')
              invalid.noFallback = true
              streamError = invalid
              return
            }
            if (text) onDelta?.(text)
          } else if (eventName === 'done') {
            if (!validJson || !parsed || typeof parsed !== 'object' || typeof parsed.answer !== 'string') {
              const invalid = new Error('Máy chủ trả về dữ liệu không hợp lệ. Vui lòng thử lại.')
              invalid.noFallback = true
              streamError = invalid
              return
            }
            donePayload = parsed
          } else if (eventName === 'error') {
            if (validJson && parsed && typeof parsed === 'object') {
              if (parsed.status === 401 && version === sessionVersion && bindSession) window.dispatchEvent(new Event('library-session-expired'))
              streamError = buildError(parsed, parsed.status || 500)
            } else {
              streamError = buildError({ detail: rawData?.trim() || 'Yêu cầu chưa thực hiện được.' }, 500)
            }
          }
        }
        try {
          while (true) {
            const { value, done } = await reader.read()
            if (done) {
              streamClosed = true
              break
            }
            buffer += decoder.decode(value, { stream: true })
            buffer = parseSseFrames(buffer, handleFrame)
            if (streamError) throw streamError
            if (donePayload) break
          }
          if (streamClosed) {
            buffer += decoder.decode()
            if (buffer.trim()) parseSseFrames(`${buffer}\n\n`, handleFrame)
          }
        } finally {
          if (!streamClosed) {
            try { await reader.cancel?.() } catch { /* ignore cancel errors */ }
          }
          reader.releaseLock?.()
        }
        if (streamError) throw streamError
        if (donePayload) return donePayload
        const invalid = new Error('Máy chủ trả về dữ liệu không hợp lệ. Vui lòng thử lại.')
        invalid.noFallback = true
        throw invalid
      }
    }
  } catch (error) {
    if (error.name === 'AbortError') {
      if (req.isUserAbort()) {
        const cancelled = new Error('Đã dừng yêu cầu.')
        cancelled.aborted = true
        throw cancelled
      }
      throw new Error('Máy chủ chưa phản hồi kịp. Hãy kiểm tra trạng thái trước khi gửi lại thao tác.')
    }
    if (error instanceof TypeError) throw new Error('Không thể kết nối máy chủ. Câu hỏi của bạn vẫn được giữ lại.')
    if (error.status !== undefined || error.aborted || error.noFallback) throw error
    if (streamStarted) throw new Error('Kết nối luồng phản hồi bị gián đoạn. Câu hỏi của bạn vẫn được giữ lại.')
    throw new Error('Không thể kết nối máy chủ. Câu hỏi của bạn vẫn được giữ lại.')
  } finally { req.cleanup() }
  if (fallback) return sendMessage(message, conversationId, guestHistory, { signal, bookId })
  throw new Error('Yêu cầu chưa thực hiện được.')
}
