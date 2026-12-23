import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { api, downloadApiFile, safeUrl } from '../services/chatApi.js'
import { localTodayIso } from '../utils/download.js'
import BookColumns from './BookColumns.jsx'
import CategoryField from './CategoryField.jsx'
import SourcePicker from './SourcePicker.jsx'
import { foldSearch, importErrorText, KNOWLEDGE_CATEGORY_CODES, knowledgeCategoryLabel, safeTruncate } from '../utils/text.js'
import { Empty, ErrorNotice, Field, Icon, Modal, Notice } from './UI.jsx'
import './importReview.css'

const MAX_FILES = 10
const PREVIEW_PAGE_SIZE = 20
const BATCH_DUP_BOOK_ERR = 'source_url: URL biểu ghi bị trùng lặp trong cùng lô nhập.'
function importKey(data, knowledge) {
  return JSON.stringify([data.source_url, knowledge && (data.question || '').normalize('NFC').trim().replace(/\s+/gu, ' ').toLowerCase()])
}

function isValidIsoDate(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(value || ''))) return false
  const date = new Date(value + 'T00:00:00Z')
  return !Number.isNaN(date.getTime()) && date.toISOString().slice(0, 10) === value
}

function classifyRows(items, knowledge) {
  const first = new Map()
  return items.map(item => {
    const key = importKey(item.data, knowledge)
    const previous = first.get(key)
    if ((item.valid || (!knowledge && item.data.source_url)) && !previous) first.set(key, item)
    const duplicate = Boolean((item.valid || !knowledge) && (item.knownKey === key || previous))
    const conflict = Boolean(duplicate && previous && knowledge && previous.data.answer !== item.data.answer)
    return { ...item, duplicate, conflict, earlier: previous?.index }
  })
}
const MAX_TOTAL_BYTES = 10 * 1024 * 1024
const ACCEPT_ATTR = '.docx,.pdf,.xlsx,.csv,.json,.pptx,.txt,.md'

function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes < 1024) return `${bytes || 0} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function isValidHttpsUrl(value) {
  const safe = safeUrl(value)
  if (!safe) return false
  try {
    const parsed = new URL(safe)
    return !parsed.port || parsed.port === '443'
  } catch {
    return false
  }
}

function validatePreviewData(target, data) {
  const errors = []
  if (!isValidHttpsUrl(data.source_url) || /[\s<>\\]/u.test(data.source_url) || data.source_url.length > 1000) {
    errors.push('source_url: Nguồn phải là URL HTTPS hợp lệ (không chứa thông tin đăng nhập).')
  }
  if (!data.checked_at) {
    errors.push('checked_at: Cần ngày đối chiếu.')
  } else if (!isValidIsoDate(data.checked_at) || data.checked_at > localTodayIso()) {
    errors.push('checked_at: Ngày đối chiếu không hợp lệ hoặc ở tương lai.')
  }
  if (target === 'knowledge') {
    if (!String(data.title || '').trim()) errors.push('title: Tiêu đề không được để trống.')
    if (!String(data.question || '').trim()) errors.push('question: Câu hỏi không được để trống.')
    if (!String(data.answer || '').trim()) errors.push('answer: Nội dung trả lời không được để trống.')
    if (!String(data.source_title || '').trim()) errors.push('source_title: Tên nguồn không được để trống.')
    if (!['needs_confirmation', 'reviewed_public', 'verified'].includes(data.status)) {
      errors.push('status: Chọn trạng thái kiểm duyệt hợp lệ.')
    }
    if (data.valid_from && !isValidIsoDate(data.valid_from)) {
      errors.push('valid_from: Ngày hiệu lực từ không hợp lệ.')
    }
    if (data.valid_until && !isValidIsoDate(data.valid_until)) {
      errors.push('valid_until: Ngày hiệu lực đến không hợp lệ.')
    }
    if (data.valid_from && data.valid_until && isValidIsoDate(data.valid_from) && isValidIsoDate(data.valid_until) && data.valid_from > data.valid_until) {
      errors.push('valid_from/valid_until: Khoảng hiệu lực không hợp lệ.')
    }
    if (data.status === 'verified' && !String(data.verified_by || '').trim()) {
      errors.push('verified_by: Cần ghi người xác minh nghiệp vụ khi chọn Đã xác minh.')
    }
    if (data.status === 'verified' && ['hours', 'fees', 'policy'].includes(data.category) && (!data.valid_from || !data.valid_until)) {
      errors.push('valid_from/valid_until: Quy định đã xác minh cần khoảng ngày hiệu lực.')
    }
  } else {
    if (!String(data.title || '').trim()) errors.push('title: Nhan đề không được để trống.')
    if (!['books', 'digital'].includes(data.kind)) errors.push('kind: Chọn sách in hoặc tài liệu số.')
    if (data.year && !/^\d{4}$/.test(String(data.year))) {
      errors.push('year: Năm xuất bản phải gồm 4 chữ số hoặc để trống.')
    }
  }
  return errors
}

function PdfOriginal({ file, origin }) {
  const [url, setUrl] = useState('')
  const isTouchOrSmall = typeof window !== 'undefined' && Boolean(
    window.matchMedia?.('(pointer: coarse)')?.matches || window.matchMedia?.('(max-width: 768px)')?.matches,
  )
  useEffect(() => {
    if (!(file instanceof Blob) || !URL.createObjectURL) return
    const href = URL.createObjectURL(new Blob([file], { type: 'application/pdf' }))
    if (typeof href !== 'string' || !href.startsWith('blob:')) return
    setUrl(href)
    return () => URL.revokeObjectURL(href)
  }, [file])
  const parsedPage = Number.parseInt(typeof origin === 'string' ? origin.match(/Trang (\d+)/)?.[1] : '', 10)
  const page = Number.isSafeInteger(parsedPage) && parsedPage > 0 ? parsedPage : 1
  if (!url || !url.startsWith('blob:')) return null
  const src = `${url}#page=${page}`
  return <aside className="original-pdf">
    <a className={isTouchOrSmall ? 'secondary compact-action' : undefined} href={src} target="_blank" rel="noopener noreferrer">
      Mở PDF gốc · Trang {page}
    </a>
    {isTouchOrSmall
      ? <small className="subtle">Trên điện thoại/máy tính bảng, hãy mở PDF trong thẻ mới để đọc rõ từng trang.</small>
      : <iframe title="Đối chiếu PDF gốc" src={src} referrerPolicy="no-referrer" />}
  </aside>
}

export default function ImportModal({
  canPublish = true,
  target = 'knowledge',
  busy = false,
  error = '',
  onClearError,
  onMutate,
  onClose,
  onImported,
}) {
  const isKnowledge = target === 'knowledge'
  const inputId = useId()
  const fileInputRef = useRef(null)
  const [mapping, setMapping] = useState('')
  const [columnEdits, setColumnEdits] = useState({})
  const [modified, setModified] = useState(false)
  const mappingPending = Object.keys(columnEdits).length > 0
  const [suggesting,setSuggesting] = useState(false)
  const [batchField, setBatchField] = useState(() => (target === 'knowledge' ? 'category' : 'author'))
  const [batchValue,setBatchValue] = useState('')
  const [files, setFiles] = useState([])
  const [dragging, setDragging] = useState(false)
  const [progress, setProgress] = useState(0)
  const queue = useRef(null)
  const jobAbortRef = useRef(null)
  const actionPendingRef = useRef(false)
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      queue.current?.abort()
      jobAbortRef.current?.abort()
    }
  }, [])
  const [parsing, setParsing] = useState(false)
  const [downloadingTemplate, setDownloadingTemplate] = useState(false)
  const [localError, setLocalError] = useState('')
  const [preview, setPreview] = useState(null)
  const [reviewItems, setReviewItems] = useState([])
  const [expandedId, setExpandedId] = useState(null)
  const [filterMode, setFilterMode] = useState('all')
  const [reviewPage, setReviewPage] = useState(1)
  const [reviewSearch, setReviewSearch] = useState('')
  const previewList = useRef(null)
  const [skipDuplicates, setSkipDuplicates] = useState(true)
  const [duplicateMode, setDuplicateMode] = useState('skip')
  const [overwriteConfirmed, setOverwriteConfirmed] = useState(false)
  const [enableOcr, setEnableOcr] = useState(true)
  const [ocrInfo, setOcrInfo] = useState(null)
  const [jobs, setJobs] = useState([])
  const [discardId, setDiscardId] = useState(null)
  const [queueNotice, setQueueNotice] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [backgroundId, setBackgroundId] = useState(null)
  const [sending, setSending] = useState(false)

  useEffect(() => {
    if (preview) return
    const controller = new AbortController()
    let timer
    let retryDelay = 2500
    async function update() {
      try {
        const result = await api('/admin/import-jobs?target=' + target, { signal: controller.signal })
        if (controller.signal.aborted || !Array.isArray(result)) return
        setQueueNotice('')
        retryDelay = 2500
        setJobs(result)
        if (result.some(job => ['queued','running'].includes(job.state))) timer = setTimeout(update, 2500)
        else if (result.length) {
          const expiry = Math.min(...result.map(job => job.deadline || Infinity))
          if (Number.isFinite(expiry)) timer = setTimeout(update, Math.max(5000, expiry * 1000 - Date.now() + 1000))
        }
      } catch (err) {
        if (controller.signal.aborted) return
        if (err.status >= 400 && err.status < 500) {
          setJobs([])
          setQueueNotice(err.message)
          return
        }
        setQueueNotice('Tạm mất kết nối với hàng đợi. Đang thử lại…')
        timer = setTimeout(update, retryDelay)
        retryDelay = Math.min(30000, retryDelay * 2)
      }
    }
    update()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [target, refresh, preview])

  function showPreview(data) {
    setPreview(data)
    setColumnEdits({})
    setModified(false)
    const items = classifyRows(data.items.map(item => ({
      ...item, knownKey: (item.already_saved ?? item.duplicate) ? importKey(item.data, isKnowledge) : null,
      originalURL: item.data.source_url,
    })), isKnowledge).map(item => ({ ...item, selected: Boolean(item.valid) && !item.duplicate }))
    setReviewItems(items)
    setDiscardId(null)
    setFilterMode('all')
    setReviewPage(1)
    setReviewSearch('')
    setBatchValue('')
    setSkipDuplicates(true)
    setDuplicateMode('skip')
    setOverwriteConfirmed(false)
    setExpandedId(items.slice(0, PREVIEW_PAGE_SIZE).find(item => !item.valid)?.index ?? null)
  }

  async function openJob(job) {
    if (actionPendingRef.current) return
    actionPendingRef.current = true
    jobAbortRef.current?.abort()
    const controller = new AbortController()
    jobAbortRef.current = controller
    setSending(true)
    setLocalError('')
    try {
      const data = await api('/admin/import-jobs/' + job.id, { signal: controller.signal })
      if (controller.signal.aborted || !mounted.current) return
      const originals = await Promise.all(job.files.map(async (name, i) => {
        if (!name.toLowerCase().endsWith('.pdf')) return { name, size: 0 }
        const { blob } = await api('/admin/import-jobs/' + job.id + '/pdf/' + i, { responseType: 'blob', signal: controller.signal })
        return new File([blob], name, { type: 'application/pdf' })
      }))
      if (controller.signal.aborted || !mounted.current) return
      setFiles(originals)
      setBackgroundId(job.id)
      showPreview(data)
    } catch (err) {
      if (controller.signal.aborted || err.aborted || !mounted.current) return
      if (err.status === 404) setRefresh(n => n + 1)
      setLocalError(err.message)
    } finally {
      if (jobAbortRef.current === controller) jobAbortRef.current = null
      actionPendingRef.current = false
      if (mounted.current) setSending(false)
    }
  }

  async function discardJob(id) {
    if (actionPendingRef.current || sending) return
    actionPendingRef.current = true
    setSending(true)
    try {
      await api('/admin/import-jobs/' + id, { method: 'DELETE' })
      if (mounted.current) setRefresh(n => n + 1)
    } catch (err) {
      if (mounted.current) setLocalError(err.message)
    } finally {
      actionPendingRef.current = false
      if (mounted.current) setSending(false)
    }
  }

  useEffect(() => {
    let ignore = false
    const controller = new AbortController()
    api('/admin/ocr/status', { signal: controller.signal })
      .then(data => {
        if (!ignore && data && typeof data === 'object' && !Array.isArray(data) && 'configured' in data) {
          setOcrInfo(data)
        }
      })
      .catch(() => {
        if (!ignore) setOcrInfo({ configured: false, detail: 'Không kiểm tra được trạng thái OCR. Hãy đối chiếu các trang quét sau khi phân tích.' })
      })
    return () => { ignore = true; controller.abort() }
  }, [])

  const [defaults, setDefaults] = useState(() => ({
    source_url: '',
    source_title: '',
    category: 'general',
    checked_at: localTodayIso(),
    status: 'needs_confirmation',
    published: false,
    verified_by: '',
    kind: 'books',
  }))

  const [usedSources, setUsedSources] = useState([])
  useEffect(() => {
    if (!isKnowledge) return
    const controller = new AbortController()
    api('/admin/knowledge/sources', { signal: controller.signal })
      .then(data => { if (!controller.signal.aborted && Array.isArray(data)) setUsedSources(data.filter(row => row?.url && row.title)) })
      .catch(() => { /* The source can still be typed. */ })
    return () => controller.abort()
  }, [isKnowledge])
  const [pasted, setPasted] = useState('')
  const pastedCount = useRef(0)
  function addPastedText() {
    pastedCount.current += 1
    addSelectedFiles([new File([pasted.trim()], `noi-dung-dan-${pastedCount.current}.txt`, { type: 'text/plain' })])
    setPasted('')
  }

  const activeBusy = busy || parsing || sending || suggesting
  const displayError = localError || error
  const errorSummary = useRef(null)
  useEffect(() => {
    if (displayError) errorSummary.current?.focus()
  }, [displayError])
  const errorNotice = displayError && (
    <div tabIndex={-1} ref={errorSummary}>
      <ErrorNotice>{displayError}</ErrorNotice>
    </div>
  )

  function addSelectedFiles(fileList) {
    if (activeBusy) return
    const incoming = Array.from(fileList || [])
    if (!incoming.length) return
    setLocalError('')
    onClearError?.()
    const merged = [...files]
    const rejected = []
    for (const file of incoming) {
      if (!file.size || !ACCEPT_ATTR.split(',').some(ext => file.name.toLowerCase().endsWith(ext))) {
        rejected.push(file.name + (file.size ? ' (sai định dạng)' : ' (tệp rỗng)'))
        continue
      }
      if (merged.some(existing => existing.name === file.name && existing.size === file.size && existing.lastModified === file.lastModified)) {
        rejected.push(file.name + ' (đã chọn)')
        continue
      }
      merged.push(file)
    }
    if (merged.length > MAX_FILES) {
      setLocalError(`Mỗi lần chỉ tải lên tối đa ${MAX_FILES} tệp.`)
      setFiles(merged.slice(0, MAX_FILES))
      return
    }
    if (rejected.length) setLocalError('Đã bỏ qua: ' + rejected.join(', '))
    setFiles(merged)
  }

  function removeFile(index) {
    setFiles(current => current.filter((_, idx) => idx !== index))
    setLocalError('')
  }

  async function handleDownloadTemplate() {
    setDownloadingTemplate(true)
    setLocalError('')
    try {
      await downloadApiFile(
        isKnowledge ? '/admin/knowledge/template' : '/admin/books/template',
        isKnowledge ? 'mau-kho-tri-thuc.xlsx' : 'mau-danh-muc-tai-lieu.xlsx',
      )
    } catch (err) {
      setLocalError(err.message)
    } finally {
      setDownloadingTemplate(false)
    }
  }

  async function handleParse(event, background = false, rules = mapping) {
    event?.preventDefault()
    if (rules.length > 1500) {
      setLocalError('Quá nhiều quy tắc ghép cột. Hãy chia nhỏ lô tệp hoặc rút gọn tên cột.')
      return
    }
    if (actionPendingRef.current || parsing || sending) return
    setLocalError('')
    onClearError?.()
    if (!files.length) {
      setLocalError('Vui lòng chọn ít nhất một tệp được hỗ trợ.')
      return
    }
    const totalBytes = files.reduce((sum, file) => sum + (file.size || 0), 0)
    if (totalBytes > MAX_TOTAL_BYTES) {
      setLocalError('Tổng dung lượng các tệp vượt quá 10 MiB. Hãy chia thành các lần tải nhỏ hơn.')
      return
    }
    if (defaults.source_url.trim() && !isValidHttpsUrl(defaults.source_url)) {
      setLocalError('URL nguồn mặc định phải bắt đầu bằng https:// và không chứa thông tin đăng nhập.')
      return
    }

    const formData = new FormData()
    if (rules.trim()) formData.append('column_map', rules.trim())
    formData.append('source_url', defaults.source_url.trim())
    formData.append('checked_at', defaults.checked_at)
    formData.append('published', String(Boolean(defaults.published)))
    formData.append('enable_ocr', String(Boolean(enableOcr)))
    if (isKnowledge) {
      formData.append('source_title', defaults.source_title.trim())
      formData.append('category', defaults.category.trim() || 'general')
      formData.append('status', defaults.status)
      formData.append('verified_by', defaults.verified_by.trim())
    } else {
      formData.append('kind', defaults.kind)
    }

    if (background) {
      actionPendingRef.current = true
      setSending(true)
      try {
        formData.append('background', 'true')
        for (const file of files) formData.append('files', file, file.name)
        await api('/admin/' + target + '/import/parse', { method: 'POST', body: formData })
        if (!mounted.current) return
        setFiles([])
        if (fileInputRef.current) fileInputRef.current.value = ''
        setRefresh(n => n + 1)
      } catch (err) { if (mounted.current) setLocalError(err.message) }
      finally {
        actionPendingRef.current = false
        if (mounted.current) setSending(false)
      }
      return
    }
    actionPendingRef.current = true
    setParsing(true)
    setProgress(0)
    const controller = new AbortController()
    queue.current = controller
    try {
      const data = { items: [], warnings: [], files: [] }
      for (const [position, file] of files.entries()) {
        if (controller.signal.aborted) return
        const payload = new FormData()
        for (const [key, value] of formData.entries()) payload.append(key, value)
        payload.append('files', file, file.name)
        if (!isKnowledge && files.length > 1 && defaults.source_url.trim()) {
          payload.set('source_url', defaults.source_url.trim().split('#')[0] + '#file=' + encodeURIComponent(file.name))
        }
        try {
          const result = await api(isKnowledge ? '/admin/knowledge/import/parse' : '/admin/books/import/parse',
            { method: 'POST', body: payload, signal: controller.signal, timeoutMs: 600000 })
          if (controller.signal.aborted) return
          data.files.push(...(result.files || []))
          data.warnings.push(...(result.warnings || []))
          for (const item of result.items || []) {
            if (data.items.length >= 200) throw new Error('Vượt 200 mục. Vui lòng chia thành lô nhỏ hơn.')
            data.items.push({ ...item, index: data.items.length + 1, filePosition: position })
          }
        } catch (err) {
          if (controller.signal.aborted) return
          if (files.length === 1 || data.items.length >= 200) throw err
          data.warnings.push(file.name + ' · ' + err.message)
        }
        setProgress(position + 1)
      }
      if (!data.files.length && !data.items.length) throw new Error(data.warnings.join(' · '))
      setMapping(rules)
      showPreview(data)
    } catch (err) {
      if (mounted.current && !controller.signal.aborted && !err.aborted) setLocalError(err.message)
    } finally {
      actionPendingRef.current = false
      if (mounted.current) setParsing(false)
    }
  }

  function reparseColumns() {
    const retained = mapping.split(/\r?\n/).filter(line => {
      const key = foldSearch(line.split('=')[0]).replace(/[^a-z0-9_]+/g, ' ').trim()
      return key && !Object.hasOwn(columnEdits, key)
    })
    const added = Object.values(columnEdits).map(({ name, field }) => name + '=' + field)
    void handleParse(null, false, [...retained, ...added].join('\n'))
  }

  function updateItemField(index, field, value) {
    setModified(true)
    setOverwriteConfirmed(false)
    setReviewItems(current => {
      const updated = current.map(item => {
        if (index === 'selected' ? !item.selected || !item.valid : item.index !== index) return item
        const nextData = { ...item.data, [field]: value }
        const nextErrors = validatePreviewData(target, nextData)
        const nextValid = nextErrors.length === 0
        return {
          ...item,
          // The server scans again on save, so an edited row does not keep the old warning.
          ai_instruction: field === 'published' ? item.ai_instruction : null,
          data: nextData,
          errors: nextErrors,
          valid: nextValid,
          selected: nextValid ? item.selected || !item.valid : false,
        }
      })
      if (!isKnowledge && field === 'source_url') {
        const seen = new Set()
        return classifyRows(updated.map(item => {
          const url = item.data.source_url
          const hasBatchDup = item.errors?.includes(BATCH_DUP_BOOK_ERR)
          const collided = Boolean(url && seen.has(url))
          if (url) seen.add(url)
          if (hasBatchDup && !collided) {
            const nextErrors = item.errors.filter(msg => msg !== BATCH_DUP_BOOK_ERR)
            const nextValid = nextErrors.length === 0
            return {
              ...item,
              errors: nextErrors,
              valid: nextValid,
              selected: nextValid ? item.selected || !(item.knownKey && item.knownKey === importKey(item.data, false)) : false,
            }
          }
          return item
        }), false)
      }
      return classifyRows(updated, isKnowledge)
    })
  }

  // Files rarely carry their own address, so one source can be filled in for every row that has none.
  const withoutSource = reviewItems.filter(item => !isValidHttpsUrl(item.data.source_url))
  const [missingSource, setMissingSource] = useState({ url: '', title: '' })
  function fillMissingSource() {
    const url = missingSource.url.trim()
    if (!isValidHttpsUrl(url)) { setLocalError('Địa chỉ nguồn bắt đầu bằng https:// và không chứa thông tin đăng nhập.'); return }
    setLocalError('')
    setModified(true)
    setReviewItems(current => classifyRows(current.map(item => {
      if (isValidHttpsUrl(item.data.source_url)) return item
      const data = { ...item.data, source_url: isKnowledge ? url : `${url.split('#')[0]}#muc=${item.index}`, ...(isKnowledge && missingSource.title.trim() ? { source_title: missingSource.title.trim() } : {}) }
      const errors = validatePreviewData(target, data)
      return { ...item, data, errors, valid: !errors.length, selected: !errors.length }
    }), isKnowledge))
    if (filterMode === 'invalid') setFilterMode('all')
  }

  function toggleItemSelected(index) {
    setModified(true)
    setOverwriteConfirmed(false)
    setReviewItems(current => current.map(item => (
      item.index === index ? { ...item, selected: !item.selected } : item
    )))
  }

  function selectAllValid() {
    setModified(true)
    setOverwriteConfirmed(false)
    setReviewItems(current => current.map(item => ({
      ...item,
      selected: Boolean(item.valid) && (isKnowledge ? (!skipDuplicates || !item.duplicate) : (duplicateMode !== 'skip' || !item.duplicate)),
    })))
  }

  function clearSelection() {
    setModified(true)
    setOverwriteConfirmed(false)
    setReviewItems(current => current.map(item => ({ ...item, selected: false })))
  }

  const stats = useMemo(() => {
    const total = reviewItems.length
    const valid = reviewItems.filter(item => item.valid).length
    const invalid = total - valid
    const duplicates = reviewItems.filter(item => item.duplicate).length
    const selectedValid = reviewItems.filter(item => item.selected && item.valid).length
    const publishing = reviewItems.filter(item => item.selected && item.valid && item.data.published).length
    return { total, valid, invalid, duplicates, selectedValid, publishing }
  }, [reviewItems])

  const filteredItems = useMemo(() => {
    const needle = foldSearch(reviewSearch)
    return reviewItems.filter(item => {
      if (filterMode === 'valid' && !item.valid) return false
      if (filterMode === 'invalid' && item.valid && item.index !== expandedId) return false
      if (filterMode === 'duplicate' && !item.duplicate) return false
      if (filterMode === 'selected' && !item.selected) return false
      return !needle || [item.data.title, item.data.question, item.data.category, item.data.source_title, item.data.author, item.data.year, item.data.subjects, item.data.source_url, item.source_file, item.origin]
        .some(value => foldSearch(String(value ?? '')).includes(needle))
    })
  }, [reviewItems, filterMode, reviewSearch, expandedId])
  const pages = Math.max(1, Math.ceil(filteredItems.length / PREVIEW_PAGE_SIZE))
  const overwriteCount = !isKnowledge && duplicateMode === 'update'
    ? reviewItems.filter(item => item.selected && item.valid && item.knownKey && item.knownKey === importKey(item.data, false)).length : 0
  const page = Math.min(pages, reviewPage)
  const visibleItems = filteredItems.slice((page - 1) * PREVIEW_PAGE_SIZE, page * PREVIEW_PAGE_SIZE)

  function changePage(next) {
    setReviewPage(next)
    if (previewList.current) {
      previewList.current.scrollTop = 0
      if (window.matchMedia?.('(max-width: 600px)')?.matches) previewList.current.scrollIntoView?.({ block: 'start' })
    }
  }

  async function handleCommit() {
    if (activeBusy || mappingPending || (overwriteCount && !overwriteConfirmed)) return
    setLocalError('')
    onClearError?.()
    const chosen = reviewItems.filter(item => item.selected && item.valid).map(item => canPublish ? item.data : { ...item.data, published: false })
    if (!chosen.length) {
      setLocalError('Chưa có mục hợp lệ nào được chọn để lưu.')
      return
    }
    if (isKnowledge && new Set(chosen.map(item => importKey(item, true))).size !== chosen.length) {
      setLocalError('Có nhiều phiên bản cùng câu hỏi và URL. Hãy chọn một bản cho mỗi câu hỏi trước khi lưu.')
      return
    }
    if (!isKnowledge) {
      const urlSet = new Set(chosen.map(item => item.source_url))
      if (urlSet.size !== chosen.length) {
        setLocalError('Có các biểu ghi trùng URL nguồn trong danh sách đã chọn. Hãy chỉnh sửa hoặc bỏ chọn mục trùng.')
        return
      }
    }

    const result = isKnowledge
      ? await onMutate('knowledge/import', {
        body: { items: chosen, skip_duplicates: skipDuplicates },
        message: ({ imported, skipped }) => `Đã thêm ${imported} mục tri thức, bỏ qua ${skipped} mục trùng.`,
        inModal: true,
      })
      : await onMutate('books/import/batch', {
        body: {
          items: chosen, duplicate_mode: duplicateMode,
          ...(duplicateMode === 'update' && {
            expected_versions: Object.fromEntries(reviewItems.filter(item => item.selected && item.valid)
              .map(item => [item.data.source_url, item.originalURL === item.data.source_url ? item.revision ?? null : null])),
          }),
        },
        message: ({ imported, updated, skipped }) => `Đã thêm ${imported} tài liệu, cập nhật ${updated}, bỏ qua ${skipped}.`,
        inModal: true,
      })

    if (result) {
      if (backgroundId) await discardJob(backgroundId)
      onClearError?.()
      onImported?.(result)
      onClose()
    }
  }

  const totalBytes = files.reduce((sum, file) => sum + (file.size || 0), 0)

  return (
    <Modal
      title={isKnowledge ? 'Nhập tri thức từ tệp (DOCX / PDF / Excel)' : 'Nhập danh mục tài liệu từ tệp (Excel / DOCX / PDF)'}
      className="import-modal"
      focusResetKey={Boolean(preview)}
      unsavedChanges={Boolean(preview && modified)}
      onClose={() => { if (!activeBusy) { onClearError?.(); onClose() } }}
    >
      {!preview ? (
        <form className="stack" onSubmit={handleParse}>
          {queueNotice && <small role="status">{queueNotice}</small>}
          {jobs.length > 0 && <section className="panel stack">
            <div className="inline-actions space-between">
              <strong>Phân tích trên máy chủ</strong>
              <button type="button" disabled={activeBusy} className="text-button" onClick={() => setRefresh(n => n + 1)}>Làm mới tác vụ</button>
            </div>
            <small>Có thể đóng cửa sổ và quay lại đây. Nếu máy chủ khởi động lại trong vòng 1 giờ từ lúc tải lên, lô bị gián đoạn sẽ được đọc lại từ đầu. Kết quả giữ trong 1 giờ sau khi xử lý xong.</small>
            {jobs.map(job => <div key={job.id} className="stack">
              <span>{job.files.join(', ')} · {({queued:'Đang chờ', running:'Đang đọc', ready:'Sẵn sàng', failed:'Lỗi'})[job.state]} ({job.completed}/{job.files.length})</span>
              {job.temporary && <ErrorNotice>Kết quả chỉ còn trong bộ nhớ. Hãy mở và lưu trước khi máy chủ khởi động lại.</ErrorNotice>}
              {job.deadline && <small>{job.state === 'ready' || job.state === 'failed' ? 'Hết hạn' : 'Có thể khôi phục đến'} {new Date(job.deadline * 1000).toLocaleString('vi-VN')}</small>}
              {job.error && <ErrorNotice>{job.error}</ErrorNotice>}
              <div className="inline-actions">
                {job.state === 'ready' && <button type="button" disabled={activeBusy} className="primary" onClick={() => openJob(job)}>Mở kết quả</button>}
                {discardId === job.id ? (
                  <div className="inline-actions">
                    <span role="alert">Hủy và xóa kết quả của lô này? Bạn sẽ phải tải lại tệp để phân tích.</span>
                    <button type="button" className="secondary" disabled={activeBusy} onClick={() => setDiscardId(null)}>Giữ lại</button>
                    <button type="button" className="danger" disabled={activeBusy} onClick={() => {
                      setDiscardId(null)
                      discardJob(job.id)
                    }}>Xác nhận xóa tác vụ</button>
                  </div>
                ) : (
                  <button type="button" disabled={activeBusy} className="secondary" onClick={() => setDiscardId(job.id)}>
                    {['running','queued'].includes(job.state) ? 'Hủy tác vụ' : 'Xóa kết quả'}
                  </button>
                )}
              </div>
            </div>)}
          </section>}
          <div className="import-head-banner">
            <div className="import-head-copy">
              <strong>Chọn tệp, xem trước rồi xác nhận. Chưa có gì được lưu trước bước xác nhận.</strong>
              <p className="subtle">
                {isKnowledge
                  ? 'Mỗi cặp câu hỏi và câu trả lời thành một mục. Văn bản thường được tách theo tiêu đề.'
                  : 'Mỗi dòng Excel là một tài liệu, nên có nhan đề và URL nguồn riêng. Có thể ghép lại cột sau khi phân tích.'}
              </p>
            </div>
            <button
              type="button"
              className="secondary fit"
              disabled={activeBusy || downloadingTemplate}
              onClick={handleDownloadTemplate}
            >
              <Icon name="download" size={16} />
              {downloadingTemplate ? 'Đang tải mẫu…' : 'Tải tệp mẫu Excel (.xlsx)'}
            </button>
          </div>

          <div
            className={`upload-dropzone ${dragging ? 'is-dragging' : ''}`}
            onDragOver={event => { event.preventDefault(); setDragging(true) }}
            onDragLeave={() => setDragging(false)}
            onDrop={event => {
              event.preventDefault()
              setDragging(false)
              addSelectedFiles(event.dataTransfer?.files)
            }}
          >
            <input
              ref={fileInputRef}
              id={inputId}
              type="file"
              multiple
              accept={ACCEPT_ATTR}
              className="sr-only"
              aria-label="Chọn tệp tài liệu tải lên"
              disabled={activeBusy}
              onChange={event => {
                addSelectedFiles(event.target.files)
                event.target.value = ''
              }}
            />
            <div className="upload-dropzone-icon"><Icon name="upload" size={26} /></div>
            <p className="upload-dropzone-title">Kéo thả tệp vào đây hoặc nhấn để chọn từ máy tính</p>
            <p className="subtle">Tối đa {MAX_FILES} tệp · Tổng dung lượng ≤ 10 MiB · DOCX, PDF, XLSX, CSV, JSON, PPTX, TXT, MD</p>
            <button
              type="button"
              className="secondary fit"
              disabled={activeBusy}
              onClick={() => fileInputRef.current?.click()}
            >
              <Icon name="file" size={16} />Chọn tệp tải lên
            </button>
          </div>

          {files.length > 0 && (
            <div className="upload-file-list" aria-label="Danh sách tệp đã chọn">
              <div className="inline-actions space-between">
                <small className="subtle">Đã chọn {files.length} tệp ({formatBytes(totalBytes)})</small>
                <button type="button" className="text-button" disabled={activeBusy} onClick={() => setFiles([])}>Xóa tất cả tệp</button>
              </div>
              {files.map((file, idx) => (
                <div className="upload-file-chip" key={`${file.name}-${file.size}-${idx}`}>
                  <div className="inline-actions">
                    <Icon name="file" size={15} />
                    <span className="upload-file-name">{file.name}</span>
                    <small className="subtle">({formatBytes(file.size)})</small>
                  </div>
                  <button
                    type="button"
                    className="icon-button"
                    aria-label={`Bỏ tệp ${file.name}`}
                    disabled={activeBusy}
                    onClick={() => removeFile(idx)}
                  >
                    <Icon name="close" size={16} />
                  </button>
                </div>
              ))}
            </div>
          )}

          {isKnowledge && (
            <details className="import-paste">
              <summary>Hoặc dán nội dung có sẵn</summary>
              <div className="stack">
                <Field label="Nội dung dán vào" hint="Viết “Hỏi: …” rồi “Đáp: …” cho từng câu, hoặc dán cả văn bản có tiêu đề.">
                  <textarea rows={6} maxLength={60000} value={pasted} disabled={activeBusy} onChange={event => setPasted(event.target.value)} />
                </Field>
                <button type="button" className="secondary fit" disabled={activeBusy || !pasted.trim()} onClick={addPastedText}><Icon name="plus" size={16} />Thêm nội dung này</button>
              </div>
            </details>
          )}

          <fieldset className="import-defaults-box">
            <legend>Nguồn của nội dung</legend>
            <p className="subtle">Dùng cho những mục trong tệp chưa ghi nguồn riêng.</p>
            <SourcePicker sources={usedSources} title={defaults.source_title} url={defaults.source_url}
              onPick={row => setDefaults(d => ({ ...d, source_url: row.url, source_title: row.title }))} />
            <div className="form-grid">
              <Field
                label="URL nguồn mặc định (HTTPS)"
                hint={isKnowledge ? 'Ví dụ: https://lic.ut.edu.vn/noi-quy-thu-vien/' : 'Ví dụ: https://opacthuvien.ut.edu.vn/opac/'}
              >
                <input
                  type="url"
                  placeholder="https://lic.ut.edu.vn/…"
                  value={defaults.source_url}
                  onChange={event => setDefaults(d => ({ ...d, source_url: event.target.value }))}
                  maxLength={1000}
                />
              </Field>
              {isKnowledge ? (
                <>
                  <Field label="Tên nguồn mặc định" hint="Để trống sẽ tự lấy theo tên tệp.">
                    <input
                      value={defaults.source_title}
                      placeholder="VD: Quy định thư viện UTH 2026"
                      onChange={event => setDefaults(d => ({ ...d, source_title: event.target.value }))}
                      maxLength={200}
                    />
                  </Field>
                  <CategoryField label="Danh mục mặc định" value={defaults.category} onChange={category => setDefaults(d => ({ ...d, category }))} />
                </>
              ) : (
                <Field label="Loại tài liệu mặc định">
                  <select value={defaults.kind} onChange={event => setDefaults(d => ({ ...d, kind: event.target.value }))}>
                    <option value="books">Sách in / loại khác</option>
                    <option value="digital">Tài liệu số</option>
                  </select>
                </Field>
              )}
            </div>
            {canPublish && <label className="checkbox-field">
              <input
                type="checkbox"
                checked={defaults.published}
                onChange={event => setDefaults(d => ({ ...d, published: event.target.checked }))}
              />
              <span>Cho phép xuất bản khi nhập. Nếu tắt, tất cả {isKnowledge ? 'mục tri thức' : 'tài liệu'} được lưu nháp kể cả khi tệp ghi “Có”.</span>
            </label>}
          </fieldset>

          <details className="import-more">
            <summary>Tùy chọn thêm <small>{isKnowledge ? 'trạng thái, người xác minh, ngày đối chiếu, PDF quét, ghép cột' : 'ngày đối chiếu, PDF quét, ghép cột'}</small></summary>
            <div className="stack">
            <div className="form-grid">
              <Field label="Ngày đối chiếu mặc định">
                <input
                  type="date"
                  value={defaults.checked_at}
                  onChange={event => setDefaults(d => ({ ...d, checked_at: event.target.value }))}
                  required
                />
              </Field>
              {isKnowledge && (
                <>
                  <Field label="Trạng thái kiểm duyệt mặc định">
                    <select value={defaults.status} onChange={event => setDefaults(d => ({ ...d, status: event.target.value }))}>
                      <option value="needs_confirmation">Cần xác nhận</option>
                      <option value="reviewed_public">Đã duyệt nguồn công khai</option>
                      <option value="verified">Đã xác minh</option>
                    </select>
                  </Field>
                  <Field label="Người / đơn vị xác minh (nếu có)">
                    <input
                      value={defaults.verified_by}
                      onChange={event => setDefaults(d => ({ ...d, verified_by: event.target.value }))}
                      maxLength={100}
                    />
                  </Field>
                </>
              )}
            </div>
            <div className="ocr-option-row">
              <label className="checkbox-field">
                <input
                  type="checkbox"
                  checked={enableOcr}
                  onChange={event => setEnableOcr(event.target.checked)}
                />
                <span>Tự động chạy OCR cho trang PDF ảnh quét (scan)</span>
              </label>
              {ocrInfo && (
                <span
                  className={`badge ${ocrInfo.configured ? (ocrInfo.vietnamese_ready ? 'success' : 'info') : 'warning'}`}
                  title={ocrInfo.detail || ''}
                >
                  {ocrInfo.configured
                    ? (ocrInfo.engine === 'tesseract'
                      ? `Tesseract (${ocrInfo.active_lang || 'vie+eng'})`
                      : 'RapidOCR')
                    : 'OCR chưa sẵn sàng'}
                </span>
              )}
            </div>
            {ocrInfo && (!ocrInfo.configured || !ocrInfo.vietnamese_ready) && ocrInfo.detail && (
              <small className="subtle">{ocrInfo.detail}</small>
            )}
          <details className="book-columns">
            <summary>
              Ánh xạ cột Excel / CSV
              {mapping.trim() && ` · ${mapping.trim().split(/\r?\n/).filter(Boolean).length} quy tắc`}
            </summary>
            <label>Mỗi dòng ghi Tên cột=trường. Ví dụ {isKnowledge ? 'Nội dung=answer' : 'Tên tài liệu=title'}.
            <textarea maxLength={1500} value={mapping} onChange={e => setMapping(e.target.value)} /></label>
            <div className="inline-actions space-between">
              <p className="subtle">{isKnowledge ? 'title, question, aliases, keywords, answer, category, source_title, source_url, checked_at, status, published, valid_from, valid_until, verified_by, ignore' : 'title, author, year, kind, source_url, subjects, description, checked_at, published, ignore'}</p>
              {mapping.trim() && <button type="button" className="text-button" onClick={() => setMapping('')}>Xóa quy tắc</button>}
            </div>
          </details>
            </div>
          </details>

          {parsing && <div className="stack" role="status">
            <span>Đã xử lý {progress}/{files.length} tệp · {files[progress]?.name}</span>
            <progress max={files.length} value={progress} aria-label="Tiến độ xử lý tệp" />
            <button type="button" className="secondary" onClick={() => queue.current?.abort()}>Dừng hàng đợi</button>
          </div>}
          {errorNotice}
          <small className="subtle">Tệp lớn có thể chọn “Phân tích nền” rồi đóng cửa sổ. Mở lại đây để lấy kết quả.</small>
          <div className="form-actions">
            <button type="button" className="secondary" disabled={activeBusy} onClick={() => { onClearError?.(); onClose() }}>Hủy</button>
            <button type="button" className="secondary" disabled={activeBusy || !files.length} onClick={e => handleParse(e, true)}>
              {sending ? 'Đang tải…' : 'Phân tích nền'}
            </button>
            <button type="submit" className="primary" disabled={activeBusy || !files.length}>
              <Icon name="upload" size={16} />
              {parsing ? 'Đang trích xuất tệp…' : 'Phân tích & Xem trước'}
            </button>
          </div>
        </form>
      ) : (
        <div className="stack">
          <div className="import-file-summary">
            {(preview.files || []).map((file, idx) => (
              <div className="import-file-summary-item" key={`${file.filename}-${idx}`}>
                <span className="badge info">{String(file.format || '').toUpperCase()}</span>
                <strong>{file.filename}</strong>
                <span className="subtle">{file.extracted} mục trích xuất</span>
                {Number(file.partial_pages || 0) > 0 && <span className="badge warning">Lớp chữ thưa: {file.partial_pages} trang</span>}
                {Number(file.ocr_pages || 0) > 0 && (
                  <span className="badge success">OCR: {file.ocr_pages} trang</span>
                )}
                {Number(file.needs_ocr_pages || 0) > 0 && (
                  <span className="badge warning">Cần OCR: {file.needs_ocr_pages} trang</span>
                )}
              </div>
            ))}
          </div>

          <div className="book-import-summary" role="status">
            <span><strong>{stats.total}</strong> {isKnowledge ? 'mục tri thức' : 'tài liệu'}</span>
            <span><strong>{stats.invalid}</strong> cần sửa</span>
            <span><strong>{stats.duplicates}</strong> trùng nguồn</span>
            {stats.invalid > 0 && <button type="button" className="text-button" onClick={() => {
              const first = reviewItems.find(item => !item.valid)
              setReviewSearch('')
              setFilterMode('invalid')
              setExpandedId(first.index)
              setReviewPage(1)
              requestAnimationFrame(() => {
                previewList.current?.focus({ preventScroll: true })
                previewList.current?.scrollIntoView?.({ block: 'start' })
                if (previewList.current) previewList.current.scrollTop = 0
              })
            }}>Đến dòng lỗi đầu tiên</button>}
          </div>
          {withoutSource.length > 0 && (
            <div className="notice warning-notice import-missing-source">
              <Icon name="info" />
              <div className="stack">
                <strong>{withoutSource.length} mục chưa có nguồn. Điền một lần cho tất cả:</strong>
                <div className="form-grid">
                  {isKnowledge && <Field label="Tên nguồn chung"><input maxLength={200} value={missingSource.title} onChange={event => setMissingSource(held => ({ ...held, title: event.target.value }))} /></Field>}
                  <Field label="Địa chỉ nguồn chung"><input type="url" maxLength={1000} placeholder="https://…" value={missingSource.url} onChange={event => setMissingSource(held => ({ ...held, url: event.target.value }))} /></Field>
                </div>
                <button type="button" className="secondary fit" disabled={activeBusy || !missingSource.url.trim()} onClick={fillMissingSource}>Điền cho {withoutSource.length} mục</button>
              </div>
            </div>
          )}
          <BookColumns target={target} files={preview.files || []} edits={columnEdits}
            onChange={setColumnEdits} onApply={reparseColumns} busy={activeBusy}
            background={Boolean(backgroundId)} modified={modified} />
          {preview.warnings?.length > 0 && (
            <Notice>{preview.warnings.join(' · ')}</Notice>
          )}

          <div className="inline-actions import-batch-tools">
            {stats.invalid>0 && <button type="button" className="secondary" disabled={activeBusy} onClick={async () => {
              try {
                const { invalidRows, report } = await import('../utils/report.js')
                await report(invalidRows(reviewItems), 'muc-can-sua')
              } catch {
                setLocalError('Không tạo được tệp Excel. Hãy thử lại hoặc lọc các mục cần sửa.')
              }
            }}>Tải Excel các dòng lỗi</button>}
            <label>
              Trường áp dụng hàng loạt
              <select
                aria-label="Chọn trường áp dụng hàng loạt"
                value={batchField}
                onChange={e => { setBatchField(e.target.value); setBatchValue('') }}
              >
                {isKnowledge ? (
                  <>
                    <option value="category">Danh mục chung</option>
                    <option value="verified_by">Người / đơn vị xác minh</option>
                    <option value="source_title">Tên nguồn chung</option>
                  </>
                ) : (
                  <>
                    <option value="author">Tác giả chung</option>
                    <option value="subjects">Chủ đề chung</option>
                    <option value="year">Năm xuất bản (4 số)</option>
                  </>
                )}
              </select>
            </label>
            <label>
              Giá trị áp dụng
              {batchField === 'category' ? (
                <select aria-label="Giá trị áp dụng hàng loạt" value={batchValue} onChange={e => setBatchValue(e.target.value)}>
                  <option value="">Chọn danh mục…</option>
                  {KNOWLEDGE_CATEGORY_CODES.map(code => <option key={code} value={code}>{knowledgeCategoryLabel(code)}</option>)}
                </select>
              ) : <input
                aria-label="Giá trị áp dụng hàng loạt"
                maxLength={batchField === 'year' ? 4 : isKnowledge ? 100 : 200}
                value={batchValue}
                onChange={e => setBatchValue(e.target.value)}
                placeholder={batchField === 'year' ? 'VD: 2025' : 'Nhập giá trị…'}
              />}
            </label>
            <button type="button" className="secondary" disabled={!batchValue.trim()||!stats.selectedValid||activeBusy}
              onClick={() => updateItemField('selected', batchField, batchValue.trim())}>Áp dụng cho mục đã chọn</button>
          </div>
          <div className="inline-actions space-between import-review-toolbar">
            <div className="inline-actions" role="group" aria-label="Lọc mục xem trước">
              {[
                ['all', `Tất cả (${stats.total})`],
                ['valid', `Hợp lệ (${stats.valid})`],
                ['invalid', `Cần sửa (${stats.invalid})`],
                ['duplicate', `Trùng nguồn (${stats.duplicates})`],
                ['selected', `Đã chọn (${stats.selectedValid})`],
              ].map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  className={`pill-button ${filterMode === key ? 'active' : ''}`}
                  aria-pressed={filterMode === key}
                  onClick={() => { setExpandedId(null); setFilterMode(key); changePage(1) }}
                >
                  {label}
                </button>
              ))}
            </div>
            <div className="inline-actions">
              <button type="button" className="text-button" disabled={activeBusy} onClick={selectAllValid}>Chọn mục hợp lệ</button>
              <button type="button" className="text-button" disabled={activeBusy} onClick={clearSelection}>Bỏ chọn</button>
            </div>
          </div>

          {isKnowledge ? (
            <label className="checkbox-field">
              <input type="checkbox" checked={skipDuplicates} onChange={event => setSkipDuplicates(event.target.checked)} />
              <span>Tự động bỏ qua mục trùng (cùng câu hỏi và URL nguồn đã có trong kho tri thức)</span>
            </label>
          ) : (
            <Field label="Xử lý biểu ghi trùng URL nguồn">
              <select value={duplicateMode} disabled={activeBusy} onChange={event => {
                setDuplicateMode(event.target.value)
                setOverwriteConfirmed(false)
              }}>
                <option value="skip">Bỏ qua biểu ghi đã tồn tại</option>
                <option value="update">Cập nhật đè biểu ghi đã tồn tại</option>
              </select>
            </Field>
          )}

          <div className="inline-actions import-page-tools">
            <label className="input-with-icon">
              <Icon name="search" size={16} />
              <input type="search" aria-label="Tìm trong bản xem trước" placeholder={isKnowledge ? 'Tiêu đề, câu hỏi, URL hoặc tệp' : 'Nhan đề, tác giả, năm, dòng, URL…'}
                value={reviewSearch} onChange={event => { setReviewSearch(event.target.value); changePage(1) }} />
            </label>
            <small role="status">{filteredItems.length} kết quả · Đã chọn {stats.selectedValid}/{stats.total} mục trên toàn lô</small>
            {pages > 1 && <nav className="inline-actions" aria-label="Phân trang xem trước">
              <button type="button" className="secondary" disabled={page === 1} onClick={() => changePage(page - 1)}>Trang trước</button>
              <span aria-live="polite">Trang {page} / {pages}</span>
              <button type="button" className="secondary" disabled={page === pages} onClick={() => changePage(page + 1)}>Trang sau</button>
            </nav>}
          </div>
          <div ref={previewList} className="import-preview-list" role="region" tabIndex={0} aria-label="Danh sách mục xem trước trước khi nhập">
            {visibleItems.length ? visibleItems.map(item => {
              const isExpanded = expandedId === item.index
              const pdf = files[item.filePosition]?.name.toLowerCase().endsWith('.pdf') ? files[item.filePosition] : null
              return (
                <article
                  className={`import-preview-card ${!item.valid ? 'is-invalid' : item.duplicate ? 'is-duplicate' : ''}`}
                  key={item.index}
                >
                  <div className="import-preview-head">
                    <label className="checkbox-field import-preview-check">
                      <input
                        type="checkbox"
                        checked={item.selected}
                        disabled={!item.valid || activeBusy}
                        onChange={() => toggleItemSelected(item.index)}
                      />
                      <span className="import-preview-title">
                        <strong>{item.data.title || item.data.question || `Mục #${item.index}`}</strong>
                        <small className="block subtle">#{item.index} · {item.source_file} · {item.origin}</small>
                      </span>
                    </label>
                    <div className="inline-actions">
                      <span className={`badge ${item.valid ? 'success' : 'warning'}`}>
                        {item.valid ? 'Hợp lệ' : 'Cần sửa'}
                      </span>
                      <span className={`badge ${item.data.published ? 'warning' : ''}`}>
                        {item.data.published ? 'Sẽ xuất bản' : 'Bản nháp'}
                      </span>
                      {item.duplicate && <span className="badge warning">Trùng nguồn</span>}
                      {item.ai_instruction && <span className="badge danger" title={item.ai_instruction}>Có chỉ dẫn gửi cho AI</span>}
                      {!isKnowledge && item.earlier && <small className="import-conflict">
                        Cùng URL với mục #{item.earlier}. Chỉ chọn một bản hoặc sửa URL.
                      </small>}
                      {item.conflict && <span className="import-conflict" role="status">Khác câu trả lời ở dòng {item.earlier}. Hãy chọn bản cần giữ.</span>}
                      {isKnowledge && item.data.answer?.length>=20 && <button type="button" className="text-button" disabled={activeBusy||suggesting} onClick={async()=>{
                        setSuggesting(true);setLocalError('')
                        try {
                          const {question}=await api('/admin/draft-question',{method:'POST',body:{answer:safeTruncate(item.data.answer,4000,{wordBoundary:true})}})
                          updateItemField(item.index,'question',question)
                          updateItemField(item.index,'published',false)
                          setExpandedId(item.index)
                        } catch(err){setLocalError(err.message)} finally {setSuggesting(false)}
                      }}>AI gợi ý câu hỏi nháp</button>}
                      {pdf && !isExpanded && <button type="button" className="text-button" onClick={() => setExpandedId(item.index)}>Đối chiếu PDF</button>}
                      <button
                        type="button"
                        className="secondary compact-action"
                        aria-expanded={isExpanded}
                        onClick={() => setExpandedId(isExpanded ? null : item.index)}
                      >
                        {isExpanded ? 'Thu gọn' : 'Chỉnh sửa'}
                      </button>
                    </div>
                  </div>

                  {!isExpanded && (
                    <div className="import-preview-snippet">
                      {isKnowledge ? (
                        <>
                          <p className="subtle"><strong>Câu hỏi:</strong> {item.data.question || '—'}</p>
                          <p className="subtle clamp-2">{item.data.answer || '—'}</p>
                        </>
                      ) : (
                        <p className="subtle">
                          {[item.data.author, item.data.year, item.data.kind === 'digital' ? 'Tài liệu số' : item.data.kind === 'books' ? 'Sách in' : item.data.kind].filter(Boolean).join(' · ')}
                          {item.data.subjects ? ` · ${item.data.subjects}` : ''}
                        </p>
                      )}
                      {item.data.source_url && <small className="subtle break-all">Nguồn: {item.data.source_url}</small>}
                    </div>
                  )}

                  {item.errors?.length > 0 && (
                    <ul className="import-error-list" role="alert">
                      {item.errors.map((msg, idx) => <li key={idx}>{importErrorText(msg)}</li>)}
                    </ul>
                  )}

                  {isExpanded && (
                    <div className={pdf ? 'pdf-compare' : ''}>
                    {pdf && <PdfOriginal file={pdf} origin={item.origin} />}
                    <div className="import-edit-grid stack">
                      {isKnowledge ? (
                        <>
                          <div className="form-grid">
                            <Field label="Tiêu đề">
                              <input value={item.data.title || ''} maxLength={200} onChange={e => updateItemField(item.index, 'title', e.target.value)} />
                            </Field>
                            <CategoryField value={item.data.category || ''} onChange={value => updateItemField(item.index, 'category', value)} />
                          </div>
                          <Field label="Câu hỏi">
                            <input value={item.data.question || ''} maxLength={500} onChange={e => updateItemField(item.index, 'question', e.target.value)} />
                          </Field>
                          <Field label="Nội dung trả lời">
                            <textarea rows={4} value={item.data.answer || ''} maxLength={12000} onChange={e => updateItemField(item.index, 'answer', e.target.value)} />
                          </Field>
                          <div className="form-grid">
                            <Field label="Tên nguồn">
                              <input value={item.data.source_title || ''} maxLength={200} onChange={e => updateItemField(item.index, 'source_title', e.target.value)} />
                            </Field>
                            <Field label="URL nguồn (HTTPS)">
                              <input type="url" value={item.data.source_url || ''} maxLength={1000} onChange={e => updateItemField(item.index, 'source_url', e.target.value)} />
                            </Field>
                            <Field label="Ngày đối chiếu">
                              <input type="date" value={item.data.checked_at || ''} onChange={e => updateItemField(item.index, 'checked_at', e.target.value)} />
                            </Field>
                            <Field label="Trạng thái">
                              <select value={item.data.status || 'needs_confirmation'} onChange={e => updateItemField(item.index, 'status', e.target.value)}>
                                {item.data.status && !['needs_confirmation', 'reviewed_public', 'verified'].includes(item.data.status) && <option disabled value={item.data.status}>Chưa rõ · {item.data.status}</option>}
                                <option value="needs_confirmation">Cần xác nhận</option>
                                <option value="reviewed_public">Đã duyệt nguồn công khai</option>
                                <option value="verified">Đã xác minh</option>
                              </select>
                            </Field>
                            <Field label="Hiệu lực từ (nếu có)">
                              <input type="date" value={item.data.valid_from?.slice(0, 10) || ''} onChange={e => updateItemField(item.index, 'valid_from', e.target.value || null)} />
                            </Field>
                            <Field label="Hiệu lực đến (nếu có)">
                              <input type="date" value={item.data.valid_until?.slice(0, 10) || ''} onChange={e => updateItemField(item.index, 'valid_until', e.target.value || null)} />
                            </Field>
                          </div>
                          <Field label="Người / đơn vị xác minh">
                            <input value={item.data.verified_by || ''} maxLength={100} onChange={e => updateItemField(item.index, 'verified_by', e.target.value || null)} />
                          </Field>
                        </>
                      ) : (
                        <>
                          <Field label="Nhan đề">
                            <input value={item.data.title || ''} maxLength={500} onChange={e => updateItemField(item.index, 'title', e.target.value)} />
                          </Field>
                          <div className="form-grid">
                            <Field label="Tác giả">
                              <input value={item.data.author || ''} maxLength={300} onChange={e => updateItemField(item.index, 'author', e.target.value)} />
                            </Field>
                            <Field label="Năm xuất bản">
                              <input inputMode="numeric" value={item.data.year || ''} maxLength={4} onChange={e => updateItemField(item.index, 'year', e.target.value)} />
                            </Field>
                            <Field label="Loại tài liệu">
                              <select value={item.data.kind || 'books'} onChange={e => updateItemField(item.index, 'kind', e.target.value)}>
                                {item.data.kind && !['books', 'digital'].includes(item.data.kind) && <option disabled value={item.data.kind}>Chưa rõ · {item.data.kind}</option>}
                                <option value="books">Sách in / loại khác</option>
                                <option value="digital">Tài liệu số</option>
                              </select>
                            </Field>
                            <Field label="Chủ đề">
                              <input value={item.data.subjects || ''} maxLength={1000} onChange={e => updateItemField(item.index, 'subjects', e.target.value)} />
                            </Field>
                          </div>
                          <Field label="Mô tả">
                            <textarea rows={3} value={item.data.description || ''} maxLength={8000} onChange={e => updateItemField(item.index, 'description', e.target.value)} />
                          </Field>
                          <div className="form-grid">
                            <Field label="URL nguồn (HTTPS)">
                              <input type="url" value={item.data.source_url || ''} maxLength={1000} onChange={e => updateItemField(item.index, 'source_url', e.target.value)} />
                            </Field>
                            <Field label="Ngày đối chiếu">
                              <input type="date" value={item.data.checked_at || ''} onChange={e => updateItemField(item.index, 'checked_at', e.target.value)} />
                            </Field>
                          </div>
                        </>
                      )}
                    </div>
                    </div>
                  )}
                </article>
              )
            }) : (
              <Empty title="Không có mục nào khớp bộ lọc">Thay đổi bộ lọc hoặc quay lại chọn tệp khác.</Empty>
            )}
          </div>

          {errorNotice}
          {stats.selectedValid > 0 && <div className="book-import-summary" role="status">
            <span>Đã chọn <strong>{stats.selectedValid}</strong> {isKnowledge ? 'mục tri thức' : 'tài liệu'}</span>
            <span>Bản nháp <strong>{stats.selectedValid - stats.publishing}</strong></span>
            <span>Xuất bản <strong>{stats.publishing}</strong></span>
          </div>}
          {mappingPending && <Notice>Đã đổi cách ghép cột. Áp dụng và phân tích lại hoặc bỏ thay đổi cột trước khi lưu.</Notice>}
          {overwriteCount > 0 && (
            <label className="checkbox-field import-overwrite">
              <input type="checkbox" checked={overwriteConfirmed} disabled={activeBusy}
                onChange={event => setOverwriteConfirmed(event.target.checked)} />
              <span>Tôi đã rà soát và đồng ý cập nhật đè {overwriteCount} biểu ghi trùng nguồn đã chọn.</span>
            </label>
          )}
          <div className="form-actions space-between">
            <button
              type="button"
              className="secondary"
              disabled={activeBusy}
              onClick={() => {
                if (backgroundId) { setBackgroundId(null); setFiles([]) }
                setColumnEdits({}); setPreview(null); setReviewItems([]); setLocalError(''); onClearError?.()
              }}
            >
              Quay lại chọn tệp
            </button>
            <div className="inline-actions">
              <button type="button" className="secondary" disabled={activeBusy} onClick={() => { onClearError?.(); onClose() }}>Hủy</button>
              <button
                type="button"
                className="primary"
                disabled={activeBusy || mappingPending || stats.selectedValid === 0 || (overwriteCount > 0 && !overwriteConfirmed)}
                onClick={handleCommit}
              >
                <Icon name="check" size={16} />
                {busy ? 'Đang lưu…' : `Xác nhận nhập (${stats.selectedValid} mục)`}
              </button>
            </div>
          </div>
        </div>
      )}
    </Modal>
  )
}
