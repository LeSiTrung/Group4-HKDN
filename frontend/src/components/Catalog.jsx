import { useEffect, useRef, useState } from 'react'
import { api } from '../services/chatApi.js'
import { cleanBookDescription, displayDate, Empty, ErrorNotice, ExternalLink, Field, formatCirculationBadge, Icon, Modal, Notice } from './UI.jsx'
import BookDetails from './BookDetails.jsx'
import { BOOKMARKS_EVENT, BOOKMARKS_STORAGE_KEY, clearBookmarks, getBookmarks, removeBookmark, toggleBookmark } from '../utils/bookmarks.js'
import { formatCitation } from '../utils/citations.js'
import { copyText } from '../utils/clipboard.js'

const fieldLabels = { all: 'Tất cả nội dung', title: 'Tên tài liệu', author: 'Tác giả', smart: 'Câu hỏi tự nhiên' }
const extraKeys = ['author', 'publisher', 'subject', 'campus', 'language', 'material', 'available', 'rerank']
const advancedValues = values => Object.fromEntries(extraKeys.filter(k => values?.[k]).map(k => [k, values[k]]))
const sortLabels = {
  relevance: 'Mức độ phù hợp',
  year_desc: 'Năm mới nhất',
  year_asc: 'Năm cũ nhất',
  title_asc: 'Nhan đề A → Z',
}
const semanticMessages = {
  preparing: 'Đang chuẩn bị tìm kiếm theo nội dung. Bạn có thể thử lại sau ít phút.',
  busy: 'Tìm kiếm theo nội dung đang bận. Bạn có thể thử lại sau.',
  unavailable: 'Tìm kiếm theo nội dung tạm thời chưa sẵn sàng. Bạn có thể đổi từ khóa hoặc mở mục lục gốc.',
}
const popularTopics = [
  'Python',
  'Logistics',
  'Kỹ thuật ô tô',
  'Hàng hải',
  'Cơ sở dữ liệu',
  'Trí tuệ nhân tạo',
]

function parseCatalogHash() {
  const hash = location.hash || ''
  const queryIndex = hash.indexOf('?')
  if (!hash.startsWith('#catalog') || queryIndex === -1) return null
  const params = new URLSearchParams(hash.slice(queryIndex + 1))
  const q = (params.get('q') || '').trim()
  if (!q) return null
  const cleanYear = value => (/^\d{4}$/.test(String(value || '').trim()) ? String(value).trim() : '')
  return {
    q,
    field: ['all', 'title', 'author', 'smart'].includes(params.get('field')) ? params.get('field') : 'all',
    kind: ['all', 'books', 'digital'].includes(params.get('kind')) ? params.get('kind') : 'all',
    source: ['auto', 'local', 'opac'].includes(params.get('source')) ? params.get('source') : 'auto',
    sort: ['relevance', 'year_desc', 'year_asc', 'title_asc'].includes(params.get('sort')) ? params.get('sort') : 'relevance',
    year_from: cleanYear(params.get('year_from')),
    ...advancedValues(Object.fromEntries(params)),
    year_to: cleanYear(params.get('year_to')),
    page: Math.max(1, Number(params.get('page')) || 1),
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
  if (params.source !== 'opac') {
    Object.assign(queryParams, advancedValues(params))
    if (params.sort && params.sort !== 'relevance') queryParams.sort = params.sort
    if (params.year_from && /^\d{4}$/.test(String(params.year_from))) queryParams.year_from = String(params.year_from)
    if (params.year_to && /^\d{4}$/.test(String(params.year_to))) queryParams.year_to = String(params.year_to)
  }
  return new URLSearchParams(queryParams)
}

export default function Catalog({ persistHash = false, onAskAssistant, user = null, circulationEnabled = false, onLogin }) {
  const initialHash = persistHash ? parseCatalogHash() : null
  const [query, setQuery] = useState(() => initialHash?.q || '')
  const [field, setField] = useState(() => initialHash?.field || 'all')
  const [kind, setKind] = useState(() => initialHash?.kind || 'all')
  const [source, setSource] = useState(() => initialHash?.source || 'auto')
  const [sort, setSort] = useState(() => initialHash?.sort || 'relevance')
  const [yearFrom, setYearFrom] = useState(() => initialHash?.year_from || '')
  const [yearTo, setYearTo] = useState(() => initialHash?.year_to || '')
  const [filters, setFilters] = useState(() => advancedValues(initialHash))
  const [filtersOpen, setFiltersOpen] = useState(false)
  const filterCount = [kind !== 'all', field !== 'all', source !== 'auto'].filter(Boolean).length +
    (source === 'opac' ? 0 : [yearFrom, yearTo, sort !== 'relevance'].filter(Boolean).length + Object.keys(advancedValues(filters)).length)
  const changeFilter = key => event => setFilters(current => ({ ...current, [key]: event.target.type === 'checkbox' ? (event.target.checked ? 'true' : '') : event.target.value }))
  const [submitted, setSubmitted] = useState(null)
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [fallbackUrl, setFallbackUrl] = useState(null)
  const [detailId, setDetailId] = useState(null)
  const [bookmarks, setBookmarks] = useState(() => getBookmarks())
  const [showSaved, setShowSaved] = useState(false)
  const [copiedId, setCopiedId] = useState(null)
  const [userLoans, setUserLoans] = useState({})
  const [borrowTarget, setBorrowTarget] = useState(null)
  const [borrowBusy, setBorrowBusy] = useState(false)
  const [borrowNotice, setBorrowNotice] = useState('')
  const [borrowError, setBorrowError] = useState('')

  const searching = useRef(false)
  const abortRef = useRef(null)
  const copyTimer = useRef(null)
  const lastHashRef = useRef(persistHash ? location.hash : '')
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    const sync = () => setBookmarks(getBookmarks())
    const onStorage = event => {
      if (event.key === BOOKMARKS_STORAGE_KEY || event.key === null) sync()
    }
    window.addEventListener(BOOKMARKS_EVENT, sync)
    window.addEventListener('storage', onStorage)
    return () => {
      mounted.current = false
      abortRef.current?.abort()
      clearTimeout(copyTimer.current)
      window.removeEventListener(BOOKMARKS_EVENT, sync)
      window.removeEventListener('storage', onStorage)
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
    if (!borrowTarget || borrowBusy) return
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
      if (mounted.current) setBorrowBusy(false)
    }
  }

  useEffect(() => {
    if (!initialHash) return
    const { page, ...rest } = initialHash
    void search(rest, page, { keepResults: false })
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!persistHash) return
    const onHashChange = () => {
      if (!location.hash.startsWith('#catalog')) return
      if (location.hash === lastHashRef.current) return
      lastHashRef.current = location.hash
      const parsed = parseCatalogHash()
      abortRef.current?.abort()
      searching.current = false
      if (!parsed) {
        setFilters({})
        setBusy(false)
        setQuery(''); setField('all'); setKind('all'); setSource('auto'); setSort('relevance'); setYearFrom(''); setYearTo('')
        setSubmitted(null); setResult(null); setError(''); setFallbackUrl(null)
        return
      }
      const { page: nextPage, ...rest } = parsed
      setQuery(rest.q); setField(rest.field); setKind(rest.kind); setSource(rest.source)
      setFilters(advancedValues(rest))
      setSort(rest.sort || 'relevance'); setYearFrom(rest.year_from || ''); setYearTo(rest.year_to || '')
      void search(rest, nextPage, { keepResults: false })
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
    if (params.source !== 'opac') {
      for (const [key, value] of Object.entries(advancedValues(params))) qs.set(key, value)
      if (params.sort && params.sort !== 'relevance') qs.set('sort', params.sort)
      if (params.year_from && /^\d{4}$/.test(String(params.year_from))) qs.set('year_from', String(params.year_from))
      if (params.year_to && /^\d{4}$/.test(String(params.year_to))) qs.set('year_to', String(params.year_to))
    }
    if (page > 1) qs.set('page', String(page))
    const nextHash = `#catalog?${qs.toString()}`
    lastHashRef.current = nextHash
    if (location.hash !== nextHash) {
      try { history.replaceState(null, '', nextHash) } catch { /* ignore */ }
    }
  }

  async function search(params, page = 1, { keepResults = false } = {}) {
    if (searching.current) return
    searching.current = true
    const controller = new AbortController()
    abortRef.current = controller
    setSubmitted(params)
    setBusy(true); setError(''); setFallbackUrl(null)
    if (!keepResults) setResult(null)
    writeHash(params, page)
    try {
      const data = await api(`/catalog?${buildSearchParams(params, page)}`, { signal: controller.signal })
      if (mounted.current && abortRef.current === controller) setResult(data)
    } catch (err) {
      if (mounted.current && abortRef.current === controller && !err.aborted) {
        setResult(null)
        setError(err.message)
        setFallbackUrl(err.search_url)
      }
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null
        searching.current = false
        if (mounted.current) setBusy(false)
      }
    }
  }

  function currentParams(overrideQ) {
    const localFilters = source !== 'opac'
      ? {
          ...(sort !== 'relevance' ? { sort } : {}),
          ...(yearFrom.trim() ? { year_from: yearFrom.trim() } : {}),
          ...(yearTo.trim() ? { year_to: yearTo.trim() } : {}),
          ...advancedValues(filters),
        }
      : {}
    return {
      q: (overrideQ ?? query).trim(),
      kind,
      source,
      field,
      ...localFilters,
    }
  }

  function submit(event) {
    event.preventDefault()
    if (!query.trim()) return
    const fromVal = yearFrom.trim()
    const toVal = yearTo.trim()
    if (source !== 'opac' && /^\d{4}$/.test(fromVal) && /^\d{4}$/.test(toVal) && Number(fromVal) > Number(toVal)) {
      setError('Năm bắt đầu không thể lớn hơn năm kết thúc.')
      setFiltersOpen(true)
      return
    }
    setFiltersOpen(false)
    void search(currentParams())
  }

  function selectTopic(topic) {
    if (searching.current) return
    setQuery(topic); setField('all'); setSource('local'); setKind('all'); setSort('relevance'); setYearFrom(''); setYearTo('')
    setFilters({})
    void search({ q: topic, kind: 'all', source: 'local', field: 'all' })
  }

  function selectKeyword(text) {
    if (searching.current) return
    const base = submitted || currentParams()
    setFilters(advancedValues(base))
    setQuery(text); setField('smart'); setSource('local'); setKind(base.kind)
    setSort(base.sort || 'relevance'); setYearFrom(base.year_from || ''); setYearTo(base.year_to || '')
    void search({ ...base, q: text, source: 'local', field: 'smart' })
  }

  function retrySearch() {
    if (!submitted) return
    setQuery(submitted.q); setField(submitted.field); setKind(submitted.kind); setSource(submitted.source)
    setFilters(advancedValues(submitted))
    setSort(submitted.sort || 'relevance'); setYearFrom(submitted.year_from || ''); setYearTo(submitted.year_to || '')
    void search(submitted)
  }

  function clearFilters() {
    setFilters({})
    abortRef.current?.abort()
    searching.current = false
    setBusy(false)
    setQuery(''); setField('all'); setKind('all'); setSource('auto'); setSort('relevance'); setYearFrom(''); setYearTo('')
    setSubmitted(null); setResult(null); setError(''); setFallbackUrl(null)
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
  const hasFilters = Boolean(Object.keys(advancedValues(filters)).length || query || field !== 'all' || kind !== 'all' || source !== 'auto' || sort !== 'relevance' || yearFrom || yearTo || result)
  const savedIds = new Set(bookmarks.map(b => String(b.id)))

  return (
    <div className="content-page">
      <div className="page-heading page-heading-row">
        <div>
          <h1>Tra cứu tài liệu</h1>
          <p>Tìm theo nhan đề, tác giả, chủ đề hoặc mô tả tài liệu bạn cần.</p>
        </div>
        <button
          type="button"
          className="secondary saved-toggle"
          aria-expanded={showSaved}
          onClick={() => setShowSaved(open => !open)}
        >
          <Icon name="bookmark" size={16} filled={bookmarks.length > 0} />
          Tủ sách đã lưu ({bookmarks.length})
        </button>
      </div>

      {showSaved && (
        <section className="panel saved-panel" aria-label="Tủ sách đã lưu">
          <div className="section-heading compact-heading">
            <h2>Tủ sách đã lưu ({bookmarks.length})</h2>
            {bookmarks.length > 0 && (
              <button type="button" className="text-button destructive-text" onClick={() => setBookmarks(clearBookmarks())}>
                Xóa tất cả
              </button>
            )}
          </div>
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
                    <button type="button" className="text-button" onClick={() => setDetailId(item.id)}>Chi tiết</button>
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
        <Field label="Từ khóa tìm kiếm">
          <div className="input-with-icon">
            <Icon name="search" />
            <input value={query} enterKeyHint="search" onChange={event => setQuery(event.target.value)} placeholder="Tên sách, tác giả hoặc chủ đề…" required maxLength={200} />
          </div>
        </Field>
        <button className="catalog-filter-toggle secondary" type="button" aria-expanded={filtersOpen}
          aria-controls="catalog-filters" onClick={() => setFiltersOpen(open => !open)}>
          <Icon name="filters" size={18} />{filtersOpen ? 'Ẩn bộ lọc' : 'Bộ lọc'}{filterCount > 0 && ' (' + filterCount + ')'}
        </button>
        <div id="catalog-filters" className={filtersOpen ? 'is-expanded' : ''} onInvalid={() => setFiltersOpen(true)}>
        <Field label="Tìm theo">
          <select value={field} onChange={event => { setField(event.target.value); if (event.target.value !== 'all') setSource('local') }}>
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
        <Field label="Nguồn tra cứu">
          <select value={source} onChange={event => setSource(event.target.value)} disabled={field === 'smart'}>
            <option value="auto">Tự động</option>
            <option value="local">Danh mục đã đối chiếu</option>
            <option value="opac" disabled={field !== 'all'}>OPAC trực tuyến</option>
          </select>
        </Field>
        <Field label="Sắp xếp">
          <select value={sort} onChange={event => setSort(event.target.value)} disabled={source === 'opac'}>
            {Object.entries(sortLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </Field>
        <Field label="Từ năm">
          <input value={yearFrom} onChange={event => setYearFrom(event.target.value)} placeholder="VD: 2018" maxLength={4} inputMode="numeric" pattern="[0-9]{4}" disabled={source === 'opac'} />
        </Field>
        <Field label="Đến năm">
          <input value={yearTo} onChange={event => setYearTo(event.target.value)} placeholder="VD: 2026" maxLength={4} inputMode="numeric" pattern="[0-9]{4}" disabled={source === 'opac'} />
        </Field>
        {source !== 'opac' && <details className="catalog-advanced">
          <summary>Bộ lọc nâng cao ({Object.keys(advancedValues(filters)).length})</summary>
          <div className="form-grid">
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
          <p className="subtle">Áp dụng cho danh mục đã đối chiếu. Tài liệu thiếu thông tin ở trường đang lọc sẽ được loại khỏi kết quả.</p>
        </details>}
        </div>
        <div className="catalog-submit-group">
          <button className="primary" disabled={busy || !query.trim()}>
            <Icon name="search" size={18} />{busy ? 'Đang tìm…' : 'Tra cứu'}
          </button>
          {hasFilters && (
            <button type="button" className="secondary" onClick={clearFilters}>Xóa bộ lọc</button>
          )}
        </div>
      </form>

      {field === 'smart' && <p className="subtle">Ví dụ “Tôi muốn học quản lý kho từ đầu” hoặc “Tìm theo tác giả Nguyễn Văn An”.</p>}

      {!result && !busy && !error && (
        <section className="panel topic-discovery" aria-label="Chủ đề phổ biến tại UTH">
          <h2 className="topic-heading">Gợi ý chủ đề tra cứu nhanh</h2>
          <div className="inline-actions">
            {popularTopics.map(topic => (
              <button key={topic} type="button" className="secondary topic-chip" onClick={() => selectTopic(topic)}>
                {topic}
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
      {fallbackUrl && <ExternalLink className="secondary" href={fallbackUrl}>Tra cứu trực tiếp trên mục lục <Icon name="link" size={16} /></ExternalLink>}
      {local && !result.warning && <Notice>Thông tin được lưu từ mục lục thư viện, không phản ánh tình trạng mượn hiện tại hoặc số bản còn trên kệ.</Notice>}
      {result?.warning && !circulationEnabled && <Notice>{result.warning}</Notice>}
      {busy && <div className="loading-state" role="status">Đang tra cứu tài liệu…</div>}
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
            <h2>{semanticMessage && !total ? 'Danh mục đã đối chiếu' : `${Number(total).toLocaleString('vi-VN')} tài liệu · ${local ? 'Danh mục đã đối chiếu' : 'Mục lục trực tuyến'}`}</h2>
            <ExternalLink className="text-button" href={result.search_url}>Mở mục lục gốc <Icon name="link" size={16} /></ExternalLink>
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
              const circ = item.circulation
              const circBadge = circulationEnabled && local && !isDigital && circ ? formatCirculationBadge(circ) : null
              const activeLoan = item.id ? (userLoans[item.id] || circ?.user_loan || null) : null
              return (
                <article className="panel catalog-card" key={item.id || `${item.url}-${index}`}>
                  <div className="book-cover" aria-hidden="true"><Icon name="book" size={25} /></div>
                  <div className="catalog-detail">
                    <div className="catalog-card-head">
                      <h3><ExternalLink href={item.url || item.source_url}>{item.title}</ExternalLink></h3>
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
                      {user && local && item.id && <a className="text-button" href={'#study?book='+item.id}>Lưu vào tủ sách</a>}
                      {circulationEnabled && local && item.id && isDigital && (
                        <ExternalLink className="primary compact-action" href={item.url || item.source_url}>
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
                      {local && item.id && <button type="button" className="text-button" onClick={() => setDetailId(item.id)}>Xem chi tiết <Icon name="arrow" size={16} /></button>}
                      {local && item.id && (
                        <button type="button" className="text-button" aria-pressed={saved} onClick={() => setBookmarks(toggleBookmark(item).items)}>
                          <Icon name="bookmark" size={15} filled={saved} />{saved ? 'Đã lưu' : 'Lưu sách'}
                        </button>
                      )}
                      <button type="button" className="text-button" onClick={() => quickCopyCitation(item)}>
                        <Icon name={copiedId === copyKey ? 'check' : 'quote'} size={15} />{copiedId === copyKey ? 'Đã chép APA' : 'Trích dẫn'}
                      </button>
                      <ExternalLink className="text-button" href={item.url || item.source_url}>Xem thông tin gốc <Icon name="link" size={16} /></ExternalLink>
                    </div>
                  </div>
                </article>
              )
            }) : !semanticMessage && <Empty icon="search" title="Chưa tìm thấy tài liệu phù hợp">Thử từ khóa ngắn hơn, đổi nguồn tra cứu hoặc tìm trực tiếp trên mục lục gốc.</Empty>}
          </div>
          {pages > 1 && (
            <nav className="pagination" aria-label="Phân trang tài liệu">
              <button className="secondary" disabled={busy || page <= 1} onClick={() => search(submitted, page - 1, { keepResults: true })}>Trang trước</button>
              <span>Trang {page} / {pages}</span>
              <button className="secondary" disabled={busy || page >= pages} onClick={() => search(submitted, page + 1, { keepResults: true })}>Trang sau</button>
            </nav>
          )}
          <p className="subtle">Tình trạng còn sách có thể thay đổi. Hãy kiểm tra trên mục lục hoặc liên hệ thư viện trước khi đến.</p>
        </>
      )}
      {detailId !== null && (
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
