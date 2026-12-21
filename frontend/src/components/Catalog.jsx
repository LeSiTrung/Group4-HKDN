import { Suspense, useEffect, useRef, useState } from 'react'
import { api, pickSafeUrl } from '../services/chatApi.js'
import { cleanBookDescription, displayDate, Empty, ErrorNotice, ExternalLink, Field, formatCirculationBadge, Icon, Modal, Notice } from './UI.jsx'
import { BookDetails } from '@views'
import { subscribeBookmarks, clearBookmarks, getBookmarks, removeBookmark, toggleBookmark } from '../utils/bookmarks.js'
import { formatCitation } from '../utils/citations.js'
import { copyText } from '../utils/clipboard.js'

const fieldLabels = { all: 'Tất cả nội dung', title: 'Tên tài liệu', author: 'Tác giả', smart: 'Câu hỏi tự nhiên' }
const extraKeys = ['author', 'publisher', 'subject', 'campus', 'language', 'material', 'available', 'rerank']
const advancedValues = (values, sort = values?.sort || 'relevance') => Object.fromEntries(
  extraKeys.filter(k => values?.[k] && (k !== 'rerank' || sort === 'relevance')).map(k => [k, values[k]]),
)
const sortLabels = {
  relevance: 'Mức độ phù hợp',
  year_desc: 'Năm mới nhất',
  year_asc: 'Năm cũ nhất',
  title_asc: 'Nhan đề A → Z',
}
const semanticMessages = {
  preparing: 'Đang chuẩn bị tìm kiếm theo nội dung. Bạn có thể thử lại sau ít phút.',
  busy: 'Tìm kiếm theo nội dung đang bận. Bạn có thể thử lại sau.',
  unavailable: 'Tìm kiếm theo nội dung tạm thời chưa sẵn sàng. Bạn có thể đổi từ khóa hoặc thử lại sau.',
}
const popularTopics = [
  { label: 'Python', icon: 'code', meta: 'Lập trình & thuật toán' },
  { label: 'Logistics', icon: 'parcel', meta: 'Chuỗi cung ứng & vận tải' },
  { label: 'Kỹ thuật ô tô', icon: 'filters', meta: 'Động cơ & cơ điện tử' },
  { label: 'Hàng hải', icon: 'globe', meta: 'Điều khiển tàu & cảng biển' },
  { label: 'Cơ sở dữ liệu', icon: 'file', meta: 'SQL & thiết kế hệ thống' },
  { label: 'Trí tuệ nhân tạo', icon: 'sparkle', meta: 'Học máy & khoa học dữ liệu' },
]

const advancedFilterLabels = {
  author: v => `Tác giả: ${v}`,
  publisher: v => `NXB: ${v}`,
  subject: v => `Chuyên ngành: ${v}`,
  campus: v => `Cơ sở ${v}`,
  language: v => (v === 'vi' ? 'Tiếng Việt' : v === 'en' ? 'Tiếng Anh' : `Ngôn ngữ: ${v}`),
  material: v => ({ 'giao trinh': 'Giáo trình', 'luan van': 'Luận văn', 'khoa luan': 'Khóa luận' }[v] || v),
  available: () => 'Chỉ sách còn bản',
  rerank: () => 'Xếp hạng lại AI',
}
const kindLabels = { books: 'Sách và tài liệu khác', digital: 'Tài liệu số' }

function parseCatalogHash() {
  const hash = location.hash || ''
  const queryIndex = hash.indexOf('?')
  if (!hash.startsWith('#catalog') || queryIndex === -1) return null
  const params = new URLSearchParams(hash.slice(queryIndex + 1))
  const q = (params.get('q') || '').trim()
  if (!q) return null
  const cleanYear = value => (/^\d{4}$/.test(String(value || '').trim()) ? String(value).trim() : '')
  const sort = ['relevance', 'year_desc', 'year_asc', 'title_asc'].includes(params.get('sort')) ? params.get('sort') : 'relevance'
  const advanced = advancedValues(Object.fromEntries(params), sort)
  if (advanced.campus && !['1', '2', '3'].includes(advanced.campus)) delete advanced.campus
  if (advanced.language && !['vi', 'en'].includes(advanced.language)) delete advanced.language
  if (advanced.material && !['giao trinh', 'luan van', 'khoa luan'].includes(advanced.material)) delete advanced.material
  const rawPage = Number(params.get('page'))
  const page = Number.isFinite(rawPage) ? Math.max(1, Math.floor(rawPage)) : 1
  return {
    q,
    field: ['all', 'title', 'author', 'smart'].includes(params.get('field')) ? params.get('field') : 'all',
    kind: ['all', 'books', 'digital'].includes(params.get('kind')) ? params.get('kind') : 'all',
    source: 'local',
    sort,
    year_from: cleanYear(params.get('year_from')),
    ...advanced,
    year_to: cleanYear(params.get('year_to')),
    page,
  }
}

function buildSearchParams(params, page) {
  const queryParams = {
    q: params.q,
    kind: params.kind,
    source: params.source,
    field: params.field,
    page,
    page_size: 20,
  }
  Object.assign(queryParams, advancedValues(params))
  if (params.sort && params.sort !== 'relevance') queryParams.sort = params.sort
  if (params.year_from && /^\d{4}$/.test(String(params.year_from))) queryParams.year_from = String(params.year_from)
  if (params.year_to && /^\d{4}$/.test(String(params.year_to))) queryParams.year_to = String(params.year_to)
  return new URLSearchParams(queryParams)
}

export default function Catalog({ persistHash = false, onAskAssistant, user = null, circulationEnabled = false, onLogin }) {
  const initialHash = persistHash ? parseCatalogHash() : null
  const [query, setQuery] = useState(() => initialHash?.q || '')
  const [field, setField] = useState(() => initialHash?.field || 'all')
  const [kind, setKind] = useState(() => initialHash?.kind || 'all')
  const [sort, setSort] = useState(() => initialHash?.sort || 'relevance')
  const [yearFrom, setYearFrom] = useState(() => initialHash?.year_from || '')
  const [yearTo, setYearTo] = useState(() => initialHash?.year_to || '')
  const [filters, setFilters] = useState(() => advancedValues(initialHash))
  const [filtersOpen, setFiltersOpen] = useState(false)
  const queryInput = useRef(null)
  const activeAdvanced = advancedValues(filters, sort)
  const filterCount = [kind !== 'all', field !== 'all'].filter(Boolean).length +
    ([yearFrom.trim(), yearTo.trim(), sort !== 'relevance'].filter(Boolean).length + Object.keys(activeAdvanced).length)
  const changeFilter = key => event => setFilters(current => ({ ...current, [key]: event.target.type === 'checkbox' ? (event.target.checked ? 'true' : '') : event.target.value }))
  const [submitted, setSubmitted] = useState(null)
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [pageError, setPageError] = useState('')
  const [pageMove, setPageMove] = useState(null)
  const [detailId, setDetailId] = useState(null)
  const [bookmarks, setBookmarks] = useState(() => getBookmarks())
  const [showSaved, setShowSaved] = useState(false)
  const [confirmClearSaved, setConfirmClearSaved] = useState(false)
  const [copiedId, setCopiedId] = useState(null)
  const [userLoans, setUserLoans] = useState({})
  const [borrowTarget, setBorrowTarget] = useState(null)
  const [borrowBusy, setBorrowBusy] = useState(false)
  const [borrowNotice, setBorrowNotice] = useState('')
  const [borrowError, setBorrowError] = useState('')
  const [liveStatus, setLiveStatus] = useState('')

  const searching = useRef(false)
  const borrowPending = useRef(false)
  const abortRef = useRef(null)
  const copyTimer = useRef(null)
  const lastHashRef = useRef(persistHash ? location.hash : '')
  const mounted = useRef(true)
  const resultsHeading = useRef(null)

  useEffect(() => {
    const heading = resultsHeading.current
    if (!pageMove || !heading) return
    // Only move readers still at the pager. Do not steal focus from a filter,
    // result link, or dialog the reader chose while the request was in flight.
    const focused = document.activeElement
    if (focused !== pageMove.trigger && focused !== document.body) return
    heading.focus({ preventScroll: true })
    heading.scrollIntoView?.({ behavior: 'instant', block: 'start' })
  }, [pageMove])

  useEffect(() => {
    mounted.current = true
    const unsubscribe = subscribeBookmarks(() => setBookmarks(getBookmarks()))
    return () => {
      mounted.current = false
      abortRef.current?.abort()
      abortRef.current = null
      searching.current = false
      clearTimeout(copyTimer.current)
      unsubscribe()
    }
  }, [])

  useEffect(() => {
    if (!circulationEnabled || !user) {
      setUserLoans({})
      return
    }
    let ignore = false
    const controller = new AbortController()
    api('/circulation/loans?status=active&page_size=50', { signal: controller.signal })
      .then(payload => {
        if (ignore) return
        const mapped = {}
        for (const loan of payload.items || []) mapped[loan.book_id] = loan
        setUserLoans(mapped)
      })
      .catch(() => {})
    return () => { ignore = true; controller.abort() }
  }, [circulationEnabled, user])

  async function confirmBorrow() {
    if (borrowPending.current || !borrowTarget || borrowBusy) return
    borrowPending.current = true
    setBorrowBusy(true); setBorrowError(''); setBorrowNotice('')
    const book = borrowTarget
    try {
      const payload = await api(`/circulation/books/${book.id}/reserve`, { method: 'POST' })
      if (!mounted.current) return
      setBorrowTarget(null)
      setUserLoans(current => ({ ...current, [book.id]: payload.loan }))
      setResult(current => current ? {
        ...current,
        items: (current.items || []).map(entry => (entry.id === book.id ? { ...entry, circulation: payload.circulation } : entry)),
      } : current)
      setBorrowNotice(`Đã đăng ký mượn “${book.title}” thành công.`)
    } catch (err) {
      if (mounted.current) {
        setBorrowTarget(null)
        setBorrowError(err.message)
      }
    } finally {
      borrowPending.current = false
      if (mounted.current) setBorrowBusy(false)
    }
  }

  useEffect(() => {
    if (!initialHash) return
    const { page, ...rest } = initialHash
    void search(rest, page)
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!persistHash) return
    const onHashChange = () => {
      if (!location.hash.startsWith('#catalog')) return
      if (location.hash === lastHashRef.current) return
      lastHashRef.current = location.hash
      const parsed = parseCatalogHash()
      abortRef.current?.abort()
      abortRef.current = null
      searching.current = false
      if (!parsed) {
        setFilters({})
        setBusy(false)
        setQuery(''); setField('all'); setKind('all'); setSort('relevance'); setYearFrom(''); setYearTo('')
        setSubmitted(null); setResult(null); setError('')
        setPageError(''); setPageMove(null)
        return
      }
      const { page: nextPage, ...rest } = parsed
      setQuery(rest.q); setField(rest.field); setKind(rest.kind)
      setFilters(advancedValues(rest))
      setSort(rest.sort || 'relevance'); setYearFrom(rest.year_from || ''); setYearTo(rest.year_to || '')
      void search(rest, nextPage)
    }
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [persistHash]) // eslint-disable-line react-hooks/exhaustive-deps

  function writeHash(params, page) {
    if (!persistHash) return
    const qs = new URLSearchParams({ q: params.q })
    if (params.field && params.field !== 'all') qs.set('field', params.field)
    if (params.kind && params.kind !== 'all') qs.set('kind', params.kind)
    if (params.source && params.source !== 'auto') qs.set('source', params.source)
    for (const [key, value] of Object.entries(advancedValues(params))) qs.set(key, value)
    if (params.sort && params.sort !== 'relevance') qs.set('sort', params.sort)
    if (params.year_from && /^\d{4}$/.test(String(params.year_from))) qs.set('year_from', String(params.year_from))
    if (params.year_to && /^\d{4}$/.test(String(params.year_to))) qs.set('year_to', String(params.year_to))
    if (page > 1) qs.set('page', String(page))
    const nextHash = `#catalog?${qs.toString()}`
    lastHashRef.current = nextHash
    if (location.hash !== nextHash) {
      try { history.replaceState(null, '', nextHash) } catch { /* ignore */ }
    }
  }

  async function search(params, page = 1, { pageTrigger = null, keepPrevious = false } = {}) {
    if (searching.current) return
    searching.current = true
    const controller = new AbortController()
    abortRef.current = controller
    setSubmitted(params)
    setBusy(true); setError('')
    setPageError(''); setPageMove(null)
    if (!pageTrigger && !keepPrevious) {
      setResult(null)
      writeHash(params, page)
    } else if (!pageTrigger) {
      writeHash(params, page)
    }
    try {
      const data = await api(`/catalog?${buildSearchParams(params, page)}`, { signal: controller.signal })
      if (mounted.current && abortRef.current === controller) {
        setResult(data)
        if (pageTrigger) {
          writeHash(params, data?.page || page)
          setPageMove({ trigger: pageTrigger })
        }
        const count = data?.total ?? data?.items?.length ?? 0
        setLiveStatus(`Tìm thấy ${Number(count).toLocaleString('vi-VN')} tài liệu cho "${params.q}".`)
      }
    } catch (err) {
      if (mounted.current && abortRef.current === controller && !err.aborted) {
        if (pageTrigger) {
          setPageError(`Không tải được trang ${page}. ${err.message}`)
        } else {
          setResult(null)
          setError(err.message)
        }
      }
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null
        searching.current = false
        if (mounted.current) setBusy(false)
      }
    }
  }

  function cancelSearch() {
    if (!abortRef.current) return
    abortRef.current.abort()
    abortRef.current = null
    searching.current = false
    setBusy(false)
    setLiveStatus('Đã hủy lượt tra cứu.')
  }

  function rerunWithPatch(patch) {
    const q = (query.trim() || submitted?.q || '').trim()
    if (!q || !submitted) return
    abortRef.current?.abort()
    abortRef.current = null
    searching.current = false
    const nextParams = { ...currentParams(q), ...patch }
    if (nextParams.sort === 'relevance') delete nextParams.sort
    if (nextParams.sort && nextParams.sort !== 'relevance') delete nextParams.rerank
    for (const k of [...extraKeys, 'year_from', 'year_to']) {
      if (!nextParams[k]) delete nextParams[k]
    }
    void search(nextParams, 1, { keepPrevious: true })
  }

  function removeFilterChip(key) {
    if (key === 'field') { setField('all'); rerunWithPatch({ field: 'all' }); return }
    if (key === 'kind') { setKind('all'); rerunWithPatch({ kind: 'all' }); return }
    if (key === 'sort') { setSort('relevance'); rerunWithPatch({ sort: 'relevance' }); return }
    if (key === 'year_from') { setYearFrom(''); rerunWithPatch({ year_from: '' }); return }
    if (key === 'year_to') { setYearTo(''); rerunWithPatch({ year_to: '' }); return }
    setFilters(current => ({ ...current, [key]: '' }))
    rerunWithPatch({ [key]: '' })
  }

  function currentParams(overrideQ) {
    const localFilters = {
      ...(sort !== 'relevance' ? { sort } : {}),
      ...(yearFrom.trim() ? { year_from: yearFrom.trim() } : {}),
      ...(yearTo.trim() ? { year_to: yearTo.trim() } : {}),
      ...advancedValues(filters, sort),
    }
    return {
      q: (overrideQ ?? query).trim(),
      kind,
      source: 'local',
      field,
      ...localFilters,
    }
  }

  function submit(event) {
    event.preventDefault()
    if (!query.trim()) return
    const fromVal = yearFrom.trim()
    const toVal = yearTo.trim()
    if (/^\d{4}$/.test(fromVal) && /^\d{4}$/.test(toVal) && Number(fromVal) > Number(toVal)) {
      setError('Năm bắt đầu không thể lớn hơn năm kết thúc.')
      setFiltersOpen(true)
      return
    }
    setFiltersOpen(false)
    void search(currentParams())
  }

  function selectTopic(topic) {
    if (searching.current) return
    setQuery(topic); setField('all'); setKind('all'); setSort('relevance'); setYearFrom(''); setYearTo('')
    setFilters({})
    void search({ q: topic, kind: 'all', source: 'local', field: 'all' })
  }

  function selectKeyword(text) {
    if (searching.current) return
    const base = submitted || currentParams()
    setFilters(advancedValues(base))
    setQuery(text); setField('smart'); setKind(base.kind)
    setSort(base.sort || 'relevance'); setYearFrom(base.year_from || ''); setYearTo(base.year_to || '')
    void search({ ...base, q: text, source: 'local', field: 'smart' })
  }

  function retrySearch() {
    if (!submitted) return
    setQuery(submitted.q); setField(submitted.field); setKind(submitted.kind)
    setFilters(advancedValues(submitted))
    setSort(submitted.sort || 'relevance'); setYearFrom(submitted.year_from || ''); setYearTo(submitted.year_to || '')
    void search(submitted)
  }

  function clearFilters() {
    const q = query.trim()
    setFilters({})
    setQuery(q); setField('all'); setKind('all'); setSort('relevance'); setYearFrom(''); setYearTo('')
    queryInput.current?.focus()
    if (q && !hasAppliedFilters) {
      setError('')
      return
    }
    abortRef.current?.abort()
    abortRef.current = null
    searching.current = false
    if (q) {
      void search({ q, kind: 'all', source: 'local', field: 'all' })
      return
    }
    setBusy(false)
    setSubmitted(null); setResult(null); setError('')
    setPageError(''); setPageMove(null)
    if (persistHash) {
      lastHashRef.current = '#catalog'
      try { history.replaceState(null, '', '#catalog') } catch { /* ignore */ }
    }
  }

  async function quickCopyCitation(item) {
    setError('')
    try {
      const { text } = formatCitation(item, 'apa')
      await copyText(text)
      if (!mounted.current) return
      const key = item.id || item.title
      setCopiedId(key)
      setLiveStatus(`Đã sao chép trích dẫn APA cho ${item.title}.`)
      clearTimeout(copyTimer.current)
      copyTimer.current = setTimeout(() => {
        if (mounted.current) setCopiedId(current => (current === key ? null : current))
      }, 2000)
    } catch {
      if (mounted.current) setError('Không sao chép được trích dẫn.')
    }
  }

  const local = result?.source === 'local'
  const semanticMessage = semanticMessages[result?.semantic_status]
  const interpretation = result?.interpretation
  const total = result?.total ?? result?.items?.length ?? 0
  const page = result?.page || 1
  const pages = Math.max(1, Math.ceil(total / (result?.page_size || 20)))
  const hasAppliedFilters = submitted && (
    submitted.field !== 'all' || submitted.kind !== 'all' ||
    (submitted.sort && submitted.sort !== 'relevance') || submitted.year_from || submitted.year_to ||
    Object.keys(advancedValues(submitted)).length
  )
  const hasFilters = Boolean(filterCount || hasAppliedFilters)
  const hasPendingFilterChanges = Boolean(submitted) && (
    query.trim() !== submitted.q ||
    field !== submitted.field ||
    kind !== submitted.kind ||
    sort !== (submitted.sort || 'relevance') ||
    yearFrom.trim() !== (submitted.year_from || '') ||
    yearTo.trim() !== (submitted.year_to || '') ||
    JSON.stringify(activeAdvanced) !== JSON.stringify(advancedValues(submitted))
  )
  const activeFilterChips = [
    ...(field !== 'all' ? [{ key: 'field', label: `Tìm theo: ${fieldLabels[field] || field}` }] : []),
    ...(kind !== 'all' ? [{ key: 'kind', label: kindLabels[kind] || kind }] : []),
    ...(sort !== 'relevance' ? [{ key: 'sort', label: `Sắp xếp: ${sortLabels[sort] || sort}` }] : []),
    ...(yearFrom.trim() ? [{ key: 'year_from', label: `Từ năm ${yearFrom.trim()}` }] : []),
    ...(yearTo.trim() ? [{ key: 'year_to', label: `Đến năm ${yearTo.trim()}` }] : []),
    ...Object.entries(activeAdvanced).map(([k, v]) => ({
      key: k,
      label: advancedFilterLabels[k] ? advancedFilterLabels[k](v) : `${k}: ${v}`,
    })),
  ]
  const savedIds = new Set(bookmarks.map(b => String(b.id)))

  return (
    <div className="content-page">
      <div className="sr-only" aria-live="polite" aria-atomic="true">{liveStatus}</div>
      <div className="page-heading page-heading-row">
        <div>
          <h1>Tra cứu tài liệu</h1>
          <p>Tìm theo nhan đề, tác giả, chủ đề hoặc mô tả tài liệu bạn cần.</p>
        </div>
        <button
          type="button"
          className="secondary saved-toggle"
          aria-expanded={showSaved}
          aria-controls="catalog-saved-panel"
          onClick={() => { setShowSaved(open => !open); setConfirmClearSaved(false) }}
        >
          <Icon name="bookmark" size={16} filled={bookmarks.length > 0} />
          Tủ sách đã lưu ({bookmarks.length})
        </button>
      </div>

      {showSaved && (
        <section id="catalog-saved-panel" className="panel saved-panel" aria-label="Tủ sách đã lưu">
          <div className="section-heading compact-heading">
            <h2>Tủ sách đã lưu ({bookmarks.length})</h2>
            <div className="inline-actions">
              {user && (
                <a className="text-button" href="#study">Mở Góc học tập <Icon name="arrow" size={14} /></a>
              )}
              {bookmarks.length > 0 && !confirmClearSaved && (
                <button type="button" className="text-button destructive-text" onClick={() => setConfirmClearSaved(true)}>
                  Xóa tất cả
                </button>
              )}
            </div>
          </div>
          {confirmClearSaved && bookmarks.length > 0 && (
            <div className="notice warning-notice inline-confirm-bar" role="alert">
              <span>Xóa toàn bộ {bookmarks.length} tài liệu đã lưu trên thiết bị này?</span>
              <div className="inline-actions">
                <button type="button" className="secondary compact-action" onClick={() => setConfirmClearSaved(false)}>Hủy</button>
                <button type="button" className="danger compact-action" onClick={() => { setBookmarks(clearBookmarks()); setConfirmClearSaved(false); setLiveStatus('Đã xóa toàn bộ tài liệu đã lưu.') }}>
                  Xác nhận xóa
                </button>
              </div>
            </div>
          )}
          {bookmarks.length === 0 ? (
            <p className="subtle">Nhấn “Lưu sách” ở kết quả tra cứu hoặc trong cuộc trò chuyện để giữ danh sách tài liệu tham khảo của bạn.</p>
          ) : (
            <div className="saved-list">
              {bookmarks.map(item => (
                <article className="saved-item" key={item.id}>
                  <div className="saved-item-info">
                    <strong>{item.title}</strong>
                    <small className="subtle block">{item.author || 'Chưa có tác giả'}{item.year ? ` · ${item.year}` : ''}</small>
                  </div>
                  <div className="inline-actions">
                    <button type="button" className="text-button" onMouseEnter={() => { void BookDetails.preload() }} onFocus={() => { void BookDetails.preload() }} onClick={() => setDetailId(item.id)}>Chi tiết</button>
                    {user && <a className="text-button" href={'#study?book=' + encodeURIComponent(item.id)}>Ghi chú học tập</a>}
                    <button type="button" className="text-button" onClick={() => quickCopyCitation(item)}>
                      {copiedId === item.id ? 'Đã chép APA' : 'Trích dẫn APA'}
                    </button>
                    <button type="button" className="icon-button destructive-text" aria-label={`Bỏ lưu ${item.title}`} onClick={() => setBookmarks(removeBookmark(item.id))}>
                      <Icon name="trash" size={15} />
                    </button>
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>
      )}

      <form className="panel catalog-search" onSubmit={submit}>
        <div className="catalog-hero-row">
          <Field label="Từ khóa tìm kiếm">
            <div className="input-with-icon input-clearable">
              <Icon name="search" />
              <input ref={queryInput} value={query} enterKeyHint="search" onChange={event => setQuery(event.target.value)} placeholder="Tên sách, tác giả hoặc chủ đề…" required maxLength={200} />
              {query && (
                <button
                  type="button"
                  className="input-clear-btn"
                  aria-label="Xóa từ khóa"
                  onClick={() => { setQuery(''); queryInput.current?.focus() }}
                >
                  <Icon name="close" size={14} />
                </button>
              )}
            </div>
          </Field>
          <div className="catalog-submit-group">
            <button className="primary" disabled={busy || !query.trim()}>
              <Icon name="search" size={18} />{busy ? 'Đang tìm…' : 'Tra cứu'}
            </button>
            {busy && (
              <button type="button" className="secondary" onClick={cancelSearch}>Hủy tìm</button>
            )}
            {hasFilters && (
              <button type="button" className="secondary" onClick={clearFilters}>Xóa bộ lọc</button>
            )}
          </div>
        </div>
        <button className="catalog-filter-toggle secondary" type="button" aria-expanded={filtersOpen}
          aria-controls="catalog-filters" onClick={() => setFiltersOpen(open => !open)}>
          <Icon name="filters" size={18} />{filtersOpen ? 'Ẩn bộ lọc' : 'Bộ lọc'}{filterCount > 0 && ' (' + filterCount + ')'}
        </button>
        <div id="catalog-filters" className={filtersOpen ? 'is-expanded' : ''} onInvalid={() => setFiltersOpen(true)}>
          <Field label="Tìm theo">
            <select value={field} onChange={event => setField(event.target.value)}>
              {Object.entries(fieldLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </Field>
          <Field label="Loại tài liệu">
            <select value={kind} onChange={event => setKind(event.target.value)}>
              <option value="all">Tất cả tài liệu</option>
              <option value="books">Sách và tài liệu khác</option>
              <option value="digital">Tài liệu số</option>
            </select>
          </Field>
          <Field label="Sắp xếp">
            <select value={sort} onChange={event => {
              const nextSort = event.target.value
              setSort(nextSort)
              if (nextSort !== 'relevance') setFilters(current => (current.rerank ? { ...current, rerank: '' } : current))
            }}>
              {Object.entries(sortLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </Field>
          <details className="catalog-advanced">
            <summary>Bộ lọc nâng cao ({Object.keys(activeAdvanced).length + (yearFrom.trim() ? 1 : 0) + (yearTo.trim() ? 1 : 0)})</summary>
            <div className="form-grid">
              <Field label="Từ năm">
                <input value={yearFrom} onChange={event => setYearFrom(event.target.value)} placeholder="VD: 2018" maxLength={4} inputMode="numeric" pattern="[0-9]{4}" />
              </Field>
              <Field label="Đến năm">
                <input value={yearTo} onChange={event => setYearTo(event.target.value)} placeholder="VD: 2026" maxLength={4} inputMode="numeric" pattern="[0-9]{4}" />
              </Field>
              {[['author','Tên tác giả'],['publisher','Nhà xuất bản'],['subject','Chuyên ngành']].map(([key,label]) =>
                <Field key={key} label={label}><input maxLength={100} value={filters[key] || ''} onChange={changeFilter(key)} /></Field>)}
              {[['campus','Cơ sở',{'1':'Cơ sở 1','2':'Cơ sở 2','3':'Cơ sở 3'}],['language','Ngôn ngữ',{vi:'Tiếng Việt',en:'Tiếng Anh'}],
                ['material','Nhóm tài liệu',{'giao trinh':'Giáo trình','luan van':'Luận văn','khoa luan':'Khóa luận'}]].map(([key,label,values]) =>
                <Field key={key} label={label}><select value={filters[key] || ''} onChange={changeFilter(key)}>
                  <option value="">Tất cả</option>
                  {Object.entries(values).map(([v,name]) => <option key={v} value={v}>{name}</option>)}
                </select></Field>)}
            </div>
            <label><input type="checkbox" checked={filters.available === 'true'} onChange={changeFilter('available')} /> Chỉ sách có số bản còn mượn được đã đối chiếu</label>
            <label><input type="checkbox" disabled={sort !== 'relevance'} checked={sort === 'relevance' && filters.rerank === 'true'} onChange={changeFilter('rerank')} /> Xếp hạng lại 40 kết quả đầu khi sắp xếp theo mức độ phù hợp</label>
          </details>
        </div>
      </form>

      {hasPendingFilterChanges && !busy && (
        <p className="subtle" role="status">Bạn vừa thay đổi điều kiện lọc — nhấn <strong>Tra cứu</strong> để áp dụng.</p>
      )}
      {activeFilterChips.length > 0 && (
        <div className="active-filter-chips" role="group" aria-label="Bộ lọc đang áp dụng">
          {activeFilterChips.map(chip => (
            <span className="filter-chip" key={chip.key}>
              <span>{chip.label}</span>
              <button
                type="button"
                className="icon-button"
                aria-label={`Bỏ lọc ${chip.label}`}
                onClick={() => removeFilterChip(chip.key)}
              >
                <Icon name="close" size={12} />
              </button>
            </span>
          ))}
        </div>
      )}

      {field === 'smart' && <p className="subtle">Ví dụ “Tôi muốn học quản lý kho từ đầu” hoặc “Tìm theo tác giả Nguyễn Văn An”.</p>}

      {!result && !busy && !error && (
        <section className="panel topic-discovery" aria-label="Chủ đề phổ biến tại UTH">
          <h2 className="topic-heading">Gợi ý chủ đề tra cứu nhanh</h2>
          <div className="topic-grid">
            {popularTopics.map(topic => (
              <button key={topic.label} type="button" className="topic-card" aria-label={topic.label} onClick={() => selectTopic(topic.label)}>
                <span className="topic-card-icon" aria-hidden="true"><Icon name={topic.icon} size={18} /></span>
                <span className="topic-card-copy">
                  <strong>{topic.label}</strong>
                  <span aria-hidden="true">{topic.meta}</span>
                </span>
                <Icon className="card-arrow" name="arrow" size={15} />
              </button>
            ))}
          </div>
        </section>
      )}

      <ErrorNotice>{error}</ErrorNotice>
      <ErrorNotice>{borrowError}</ErrorNotice>
      {borrowNotice && (
        <div className="notice success-notice" role="status">
          <Icon name="check" />
          <span>{borrowNotice} <a href="#loans">Mở Sách đang mượn</a></span>
        </div>
      )}
      {local && !result.warning && <Notice>Thông tin được lưu từ mục lục thư viện, không phản ánh tình trạng mượn hiện tại hoặc số bản còn trên kệ.</Notice>}
      {result?.warning && !circulationEnabled && <Notice>{result.warning}</Notice>}
      {busy && !result && (
        <div className="catalog-skeleton" role="status" aria-label="Đang tra cứu tài liệu…">
          <span className="sr-only">Đang tra cứu tài liệu…</span>
          <i aria-hidden="true" /><i aria-hidden="true" /><i aria-hidden="true" />
        </div>
      )}
      {result?.guidance && <Empty icon="chat" title="Bạn đang hỏi cách sử dụng thư viện">Trợ lý có thể hướng dẫn quy trình tra cứu và mượn sách. <a href="#chat">Hỏi Trợ lý thư viện</a></Empty>}

      {result && !result.guidance && (
        <>
          {interpretation?.query && <Notice>{fieldLabels[interpretation.field]} · “{interpretation.query}”</Notice>}
          {result.learning_goal && total > 0 && <p className="subtle">Ưu tiên giáo trình, bài giảng và tài liệu tự học dựa trên nhan đề. Mở chi tiết để kiểm tra tài liệu có phù hợp với trình độ của bạn.</p>}
          {result.suggested_keywords?.length > 0 && (
            <div className="inline-actions" role="group" aria-label="Từ khóa liên quan">
              <span className="subtle">Từ khóa liên quan</span>
              {result.suggested_keywords.map(term => <button type="button" className="secondary" key={term} onClick={() => selectKeyword(term)}>{term}</button>)}
            </div>
          )}
          <div className="section-heading">
            <h2 className="catalog-results-heading" ref={resultsHeading} tabIndex={-1}>{semanticMessage && !total ? 'Danh mục đã đối chiếu' : `${Number(total).toLocaleString('vi-VN')} tài liệu · Danh mục đã đối chiếu`}</h2>
            <div className="inline-actions">
              {busy && <span className="subtle inline-loading" role="status">Đang cập nhật kết quả…</span>}
              <label className="catalog-quick-sort">
                <span className="sr-only">Sắp xếp nhanh kết quả</span>
                <select
                  aria-label="Sắp xếp nhanh kết quả"
                  value={sort}
                  disabled={busy}
                  onChange={event => {
                    const nextSort = event.target.value
                    setSort(nextSort)
                    if (nextSort !== 'relevance') setFilters(current => (current.rerank ? { ...current, rerank: '' } : current))
                    rerunWithPatch({ sort: nextSort, ...(nextSort !== 'relevance' ? { rerank: '' } : {}) })
                  }}
                >
                  {Object.entries(sortLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
              </label>
            </div>
          </div>
          {semanticMessage && !total && (
            <div role="status">
              <Notice>{semanticMessage} Danh mục chưa có kết quả khớp từ khóa.</Notice>
              <button type="button" className="secondary" onClick={retrySearch}>Thử lại lượt tra cứu</button>
            </div>
          )}
          {semanticMessage && total > 0 && <Notice>{semanticMessage}</Notice>}
          <div className={`results-list ${busy ? 'is-refreshing' : ''}`}>
            {result.items?.length ? result.items.map((item, index) => {
              const saved = item.id ? savedIds.has(String(item.id)) : false
              const copyKey = item.id || item.title
              const isDigital = item.kind === 'digital'
              const safeBookUrl = pickSafeUrl(item.url, item.source_url)
              const circ = item.circulation
              const circBadge = circulationEnabled && local && !isDigital && circ ? formatCirculationBadge(circ) : null
              const activeLoan = item.id ? (userLoans[item.id] || circ?.user_loan || null) : null
              return (
                <article className="panel catalog-card" key={item.id || `${item.url}-${index}`}>
                  <div className="book-cover" aria-hidden="true"><Icon name="book" size={25} /></div>
                  <div className="catalog-detail">
                    <div className="catalog-card-head">
                      <h3><ExternalLink href={safeBookUrl}>{item.title}</ExternalLink></h3>
                      <div className="inline-actions">
                        {item.kind && <span className="badge">{isDigital ? 'Tài liệu số' : 'Sách in'}</span>}
                        {circBadge && (
                          <span
                            className={`badge ${activeLoan ? 'info' : circ.available > 0 ? 'success' : 'warning'}`}
                            title={activeLoan ? undefined : circBadge.title}
                          >
                            {activeLoan
                              ? (activeLoan.status === 'reserved' ? 'Bạn đã đăng ký' : 'Bạn đang mượn')
                              : circBadge.label}
                          </span>
                        )}
                      </div>
                    </div>
                    <p>{item.author || 'Chưa có tác giả'}{item.year ? ` · ${item.year}` : ''}</p>
                    {cleanBookDescription(item.description) && <p className="catalog-description">{cleanBookDescription(item.description)}</p>}
                    {item.marc_match && <small className="subtle block">{item.marc_match === 'subjects' ? 'Khớp chủ đề OPAC' : 'Khớp mô tả nội dung OPAC'} · {displayDate(item.marc?.checked_at)}</small>}
                    {item.checked_at && <small className="subtle block">Đối chiếu: {displayDate(item.checked_at)}</small>}
                    <div className="inline-actions catalog-actions">
                      {circulationEnabled && local && item.id && isDigital && safeBookUrl && (
                        <ExternalLink className="primary compact-action" href={safeBookUrl}>
                          Đọc trực tuyến <Icon name="link" size={15} />
                        </ExternalLink>
                      )}
                      {circulationEnabled && local && item.id && !isDigital && (
                        activeLoan ? (
                          <a className="secondary compact-action" href="#loans">
                            Quản lý khoản mượn <Icon name="arrow" size={14} />
                          </a>
                        ) : (
                          <button
                            type="button"
                            className="primary compact-action"
                            disabled={borrowBusy || (circ && circ.available <= 0)}
                            onClick={() => {
                              if (!user) { onLogin?.(); return }
                              setBorrowError(''); setBorrowNotice(''); setBorrowTarget(item)
                            }}
                          >
                            Đăng ký mượn
                          </button>
                        )
                      )}
                      {local && item.id && <button type="button" className="text-button" onMouseEnter={() => { void BookDetails.preload() }} onFocus={() => { void BookDetails.preload() }} onClick={() => setDetailId(item.id)}>Xem chi tiết <Icon name="arrow" size={16} /></button>}
                      {local && item.id && (
                        <button type="button" className="text-button" aria-pressed={saved} onClick={() => {
                          const next = toggleBookmark(item)
                          setBookmarks(next.items)
                          setLiveStatus(next.saved ? `Đã lưu "${item.title}" vào tủ sách.` : `Đã bỏ lưu "${item.title}".`)
                        }}>
                          <Icon name="bookmark" size={15} filled={saved} />{saved ? 'Đã lưu' : 'Lưu sách'}
                        </button>
                      )}
                      <button type="button" className="text-button" onClick={() => quickCopyCitation(item)}>
                        <Icon name={copiedId === copyKey ? 'check' : 'quote'} size={15} />{copiedId === copyKey ? 'Đã chép APA' : 'Trích dẫn'}
                      </button>
                      {safeBookUrl && (
                        <ExternalLink className="text-button" href={safeBookUrl}>Xem thông tin gốc <Icon name="link" size={16} /></ExternalLink>
                      )}
                    </div>
                  </div>
                </article>
              )
            }) : !semanticMessage && <Empty icon="search" title="Chưa tìm thấy tài liệu phù hợp">Thử từ khóa ngắn hơn, bỏ bớt bộ lọc hoặc tìm theo tác giả.</Empty>}
          </div>
          {pages > 1 && (
            <nav className="pagination" aria-label="Phân trang tài liệu">
              <button type="button" className="secondary" disabled={page <= 1} aria-disabled={busy || undefined} onClick={event => search(submitted, page - 1, { pageTrigger: event.currentTarget })}>Trang trước</button>
              <span aria-live="polite">Trang {page} / {pages}</span>
              <button type="button" className="secondary" disabled={page >= pages} aria-disabled={busy || undefined} onClick={event => search(submitted, page + 1, { pageTrigger: event.currentTarget })}>Trang sau</button>
            </nav>
          )}
          <ErrorNotice>{pageError}</ErrorNotice>
          <p className="subtle">Tình trạng còn sách có thể thay đổi. Hãy kiểm tra trên mục lục hoặc liên hệ thư viện trước khi đến.</p>
        </>
      )}
      {detailId !== null && (
        <Suspense fallback={null}>
          <BookDetails
            id={detailId}
            user={user}
            circulationEnabled={circulationEnabled}
            onLogin={onLogin}
            onCirculationChanged={(bookId, payload) => {
              if (payload?.circulation) {
                setResult(current => current ? {
                  ...current,
                  items: (current.items || []).map(entry => (entry.id === bookId ? { ...entry, circulation: payload.circulation } : entry)),
                } : current)
                setUserLoans(current => {
                  const next = { ...current }
                  if (payload.circulation.user_loan) next[bookId] = payload.circulation.user_loan
                  else delete next[bookId]
                  return next
                })
              }
            }}
            onClose={() => setDetailId(null)}
            onSelectBook={setDetailId}
            onAskAssistant={onAskAssistant ? book => { setDetailId(null); onAskAssistant(book) } : undefined}
          />
        </Suspense>
      )}
      {borrowTarget && (
        <Modal title="Xác nhận đăng ký mượn sách" onClose={() => { if (!borrowBusy) setBorrowTarget(null) }}>
          <p><strong>{borrowTarget.title}</strong></p>
          <p>{borrowTarget.author || 'Chưa có tác giả'}{borrowTarget.year ? ` · ${borrowTarget.year}` : ''}</p>
          <p className="subtle">Sau khi đăng ký, bạn có thể nhấn “Nhận sách”, “Gia hạn” và “Trả sách” trong mục Sách đang mượn.</p>
          <div className="form-actions">
            <button type="button" className="secondary" disabled={borrowBusy} onClick={() => setBorrowTarget(null)}>Quay lại</button>
            <button type="button" className="primary" disabled={borrowBusy} onClick={confirmBorrow}>
              {borrowBusy ? 'Đang xử lý…' : 'Xác nhận đăng ký mượn'}
            </button>
          </div>
        </Modal>
      )}
    </div>
  )
}
