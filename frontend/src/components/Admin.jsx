import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../services/chatApi.js'
import { displayDate, displayTime, Empty, ErrorNotice, ExternalLink, Field, Icon, Modal, Notice, Status } from './UI.jsx'
import BookAdmin from './BookAdmin.jsx'
import RenewalAdmin from './RenewalAdmin.jsx'
import FeedbackAdmin from './FeedbackAdmin.jsx'

const tabs = [
  { id: 'knowledge', label: 'Kho tri thức' },
  { id: 'books', label: 'Danh mục' },
  { id: 'jobs', label: 'Thu thập dữ liệu' },
  { id: 'schedules', label: 'Lịch phục vụ' },
  { id: 'users', label: 'Bạn đọc' },
  { id: 'renewals', label: 'Gia hạn' },
  { id: 'feedback', label: 'Phản hồi chatbot' },
  { id: 'status', label: 'Hệ thống' },
]
const weekdays = ['Thứ Hai', 'Thứ Ba', 'Thứ Tư', 'Thứ Năm', 'Thứ Sáu', 'Thứ Bảy', 'Chủ Nhật']
const listValue = value => Array.isArray(value) ? value.join(', ') : value || ''
const splitList = value => String(value || '').split(/[,;\n]/).map(item => item.trim()).filter(Boolean)

function formatUptime(seconds) {
  if (typeof seconds !== 'number' || !Number.isFinite(seconds) || seconds < 0) return '—'
  const hrs = Math.floor(seconds / 3600)
  const mins = Math.floor((seconds % 3600) / 60)
  if (hrs > 0) return `${hrs}g ${mins}p`
  if (mins > 0) return `${mins} phút`
  return `${Math.round(seconds)} giây`
}

function formatModelLabel(modelName) {
  if (!modelName) return 'Chưa xác định'
  const raw = String(modelName).trim()
  if (raw.startsWith('local/')) {
    const slug = raw.slice('local/'.length)
    const match = slug.match(/^uth-minilm-(.+)$/i)
    if (match) {
      const suffix = match[1]
      return `UTH MiniLM (${suffix.length > 12 ? suffix.slice(0, 8) : suffix})`
    }
    return slug.length > 36 ? `${slug.slice(0, 33)}…` : slug
  }
  const tail = raw.includes('/') ? raw.split('/').pop() : raw
  return tail.length > 40 ? `${tail.slice(0, 37)}…` : tail
}

function resolveQuantization(vectors) {
  if (!vectors) return null
  const q = String(vectors.quantization || '').toLowerCase()
  if (q === 'int8') return { label: 'INT8 ONNX', tone: 'success' }
  if (q === 'fp32') return { label: 'FP32 ONNX', tone: 'info' }
  if (q === 'base') return { label: 'Base', tone: '' }
  if (vectors.model_file && String(vectors.model_file).toLowerCase().includes('quantized')) {
    return { label: 'INT8 ONNX', tone: 'success' }
  }
  if (vectors.local_export || String(vectors.model || '').startsWith('local/')) {
    return { label: 'FP32 ONNX', tone: 'info' }
  }
  if (vectors.model) return { label: 'Base', tone: '' }
  return null
}

const namespaceLabels = {
  knowledge: 'Kho tri thức',
  books: 'Danh mục sách',
}

function AIDiagnostics({ busy }) {
  const [pending, setPending] = useState('')
  const [error, setError] = useState('')
  const [model, setModel] = useState(null)
  const [showModelRaw, setShowModelRaw] = useState(false)
  const [query, setQuery] = useState('')
  const [retrieval, setRetrieval] = useState(null)

  async function checkModel() {
    setPending('model'); setError(''); setModel(null); setShowModelRaw(false)
    try { setModel(await api('/admin/ai/check', { method: 'POST' })) }
    catch (err) { setError(err.message) }
    finally { setPending('') }
  }

  async function preview(event) {
    event.preventDefault()
    setPending('retrieval'); setError(''); setRetrieval(null)
    try { setRetrieval(await api('/admin/retrieval', { method: 'POST', body: { query: query.trim() } })) }
    catch (err) { setError(err.message) }
    finally { setPending('') }
  }

  const modelStatusMessage = model
    ? (model.ready
      ? 'Mô hình đã có trên máy chủ'
      : !model.configured
        ? 'Chưa cấu hình mô hình.'
        : !model.reachable
          ? 'Chưa kết nối được máy chủ mô hình.'
          : !model.model_available
            ? 'Chưa tìm thấy mô hình đã cấu hình trên máy chủ.'
            : 'Mô hình chưa sẵn sàng.')
    : ''

  return (
    <>
      <div className="panel stack">
        <h3>Mô hình AI cục bộ</h3>
        <p className="subtle">Kiểm tra kết nối và danh sách mô hình; chưa xác minh khả năng sinh câu trả lời.</p>
        <div className="ai-check-row">
          <button className="secondary fit" disabled={busy || Boolean(pending)} onClick={checkModel}>
            {pending === 'model' ? 'Đang kiểm tra…' : 'Kiểm tra mô hình'}
          </button>
          {model && (
            <div className={`ai-check-result ${model.ready ? 'is-ready' : 'is-error'}`} role="status">
              <div className="inline-actions ai-check-head">
                <span className={`badge ${model.ready ? 'success' : 'warning'}`}>
                  {model.ready ? 'Sẵn sàng' : 'Chưa sẵn sàng'}
                </span>
                <strong className="ai-check-model">{model.provider} · {model.model}</strong>
              </div>
              <p className="ai-check-message">{modelStatusMessage}</p>
              {model.error && <p className="destructive-text ai-check-error">{model.error}</p>}
              <details className="inline-json-disclosure" onToggle={event => setShowModelRaw(event.currentTarget.open)}>
                <summary>Chi tiết kiểm tra (JSON)</summary>
                {showModelRaw && <pre className="status-json">{JSON.stringify(model, null, 2)}</pre>}
              </details>
            </div>
          )}
        </div>
      </div>
      <form className="panel stack" onSubmit={preview}>
        <h3>Kiểm tra nguồn truy xuất</h3>
        <p className="subtle">Xem các trích đoạn được chọn từ kho tri thức đã duyệt trước khi tạo câu trả lời.</p>
        <Field label="Câu hỏi kiểm tra truy xuất">
          <input value={query} onChange={event => { setQuery(event.target.value); setRetrieval(null); setError('') }} required maxLength={1000} disabled={Boolean(pending)} />
        </Field>
        <button className="primary fit" disabled={busy || Boolean(pending) || !query.trim()}>
          {pending === 'retrieval' ? 'Đang truy xuất…' : 'Kiểm tra truy xuất'}
        </button>
        {retrieval && (
          <div className="stack retrieval-results" aria-live="polite">
            <p className="subtle">Phương thức: {retrieval.method}</p>
            {retrieval.degraded && <Notice>Truy xuất đang dùng chế độ dự phòng.</Notice>}
            {retrieval.sources.length ? retrieval.sources.map(source => (
              <article className="retrieval-card" key={source.id}>
                <h4>{source.question}</h4>
                <small className="block subtle">Đối chiếu: {displayDate(source.checked_at)} · Điểm truy xuất: {source.score}</small>
                {source.excerpts.map((excerpt, index) => <p key={index}>{excerpt}</p>)}
                <ExternalLink className="text-button" href={source.source_url}>Nguồn: {source.question}</ExternalLink>
              </article>
            )) : <Empty title="Không có nguồn phù hợp">Thử diễn đạt khác hoặc kiểm tra nội dung đã xuất bản.</Empty>}
          </div>
        )}
      </form>
      <ErrorNotice>{error}</ErrorNotice>
    </>
  )
}

function SystemOverview({ rows, busy, onReindex }) {
  const counts = rows?.counts
  const vectors = rows?.vectors
  const llm = rows?.llm
  const runtime = rows?.runtime
  const audit = Array.isArray(rows?.audit) ? rows.audit : []
  const kpis = [
    counts?.books !== undefined && { label: 'Sách trong danh mục', value: counts.books },
    counts?.knowledge !== undefined && { label: 'Kho tri thức', value: counts.knowledge },
    rows?.drafts !== undefined && { label: 'Bản nháp chờ duyệt', value: rows.drafts, warn: rows.drafts > 0 },
    counts?.users !== undefined && { label: 'Tài khoản bạn đọc', value: counts.users },
    counts?.conversations !== undefined && { label: 'Cuộc trò chuyện', value: counts.conversations },
    counts?.feedback !== undefined && { label: 'Phản hồi bạn đọc', value: counts.feedback },
  ].filter(Boolean)

  const quantization = resolveQuantization(vectors)
  const namespaceEntries = Object.entries(vectors?.namespaces || {})
  const totalPoints = namespaceEntries.reduce((sum, [, ns]) => sum + Number(ns?.chunks ?? ns?.points ?? 0), 0)
  const hasNamespaceStats = namespaceEntries.length > 0

  const healthItems = [
    {
      label: 'Mô hình AI (LLM)',
      ok: Boolean(llm?.configured),
      detail: llm?.configured ? `${llm.provider || 'ollama'} · ${llm.model || 'mặc định'}` : 'Chưa cấu hình',
    },
    {
      label: 'Kết nối lưu thông thư viện',
      ok: Boolean(rows?.library?.configured),
      detail: rows?.library?.configured ? 'Đã cấu hình' : 'Chưa kết nối',
    },
    {
      label: 'Kênh Messenger / Zalo',
      ok: Boolean(rows?.channels?.messenger || rows?.channels?.zalo),
      detail: [rows?.channels?.messenger && 'Messenger', rows?.channels?.zalo && 'Zalo'].filter(Boolean).join(', ') || 'Chưa cấu hình',
    },
  ]

  return (
    <>
      {kpis.length > 0 && (
        <section className="kpi-grid" aria-label="Tổng quan hệ thống thư viện">
          {kpis.map(kpi => (
            <article className={`panel kpi-card ${kpi.warn ? 'kpi-warn' : ''}`} key={kpi.label}>
              <span className="kpi-label">{kpi.label}</span>
              <strong className="kpi-value">{Number(kpi.value).toLocaleString('vi-VN')}</strong>
            </article>
          ))}
        </section>
      )}
      {(vectors || runtime) && (
        <section className="showcase-grid" aria-label="Trạng thái mô hình embedding và chỉ mục tìm kiếm">
          {vectors && (
            <article className="panel showcase-card">
              <div className="inline-actions space-between showcase-head">
                <h3>Embedding & Tìm kiếm ngữ nghĩa</h3>
                <span className={`badge ${vectors.ready ? 'success' : 'warning'}`}>
                  {vectors.ready ? 'Sẵn sàng' : vectors.configured ? 'Đang chuẩn bị' : 'Chưa bật'}
                </span>
              </div>
              <div className="model-identity">
                <span className="eyebrow">MÔ HÌNH NHÚNG ĐANG HOẠT ĐỘNG</span>
                <strong className="model-label" title={vectors.model || ''}>
                  {formatModelLabel(vectors.model)}
                </strong>
                <div className="inline-actions model-pills">
                  {quantization && (
                    <span className={`badge ${quantization.tone}`}>{quantization.label}</span>
                  )}
                  {vectors.compact_book_chunks !== undefined && (
                    <span
                      className={`badge ${vectors.compact_book_chunks ? 'info' : ''}`}
                      title="Chế độ phân đoạn gọn cho danh mục sách (COMPACT_BOOK_CHUNKS)"
                    >
                      {vectors.compact_book_chunks ? 'Phân đoạn gọn: Bật' : 'Phân đoạn gọn: Tắt'}
                    </span>
                  )}
                  {vectors.model_file && <code className="model-file-pill">{vectors.model_file}</code>}
                </div>
              </div>
              <dl className="metric-pairs">
                <div>
                  <dt>Tổng điểm vector</dt>
                  <dd>{hasNamespaceStats ? totalPoints.toLocaleString('vi-VN') : '—'}</dd>
                </div>
                <div>
                  <dt>Cấu hình vector</dt>
                  <dd>{vectors.configured ? 'Đang bật' : 'Đang tắt'}</dd>
                </div>
              </dl>
              {hasNamespaceStats && (
                <div className="namespace-list">
                  {namespaceEntries.map(([name, info]) => (
                    <div className="namespace-row" key={name}>
                      <div>
                        <strong>{namespaceLabels[name] || name}</strong>
                        <small className="block subtle">
                          {Number(info?.sources ?? 0).toLocaleString('vi-VN')} nguồn · {Number(info?.chunks ?? info?.points ?? 0).toLocaleString('vi-VN')} điểm vector
                        </small>
                      </div>
                      <span className={`badge ${info?.ready ? 'success' : 'warning'}`}>
                        {info?.ready ? 'Sẵn sàng' : 'Đang nạp'}
                      </span>
                    </div>
                  ))}
                </div>
              )}
              {vectors.error && <p className="destructive-text model-error-note">Lỗi chỉ mục: {vectors.error}</p>}
            </article>
          )}
          {runtime && (
            <article className="panel showcase-card">
              <div className="inline-actions space-between showcase-head">
                <h3>Tìm kiếm FTS5 & Cơ sở dữ liệu</h3>
                <div className="inline-actions">
                  <span className="badge info">SQLite FTS5</span>
                  {runtime.fts5_available !== undefined && (
                    <span className={`badge ${runtime.fts5_available ? 'success' : 'warning'}`}>
                      {runtime.fts5_available ? 'Đã kích hoạt' : 'Tắt'}
                    </span>
                  )}
                </div>
              </div>
              <dl className="metric-pairs">
                <div>
                  <dt>Sách lập chỉ mục FTS5</dt>
                  <dd>{runtime.books_fts_rows !== undefined ? Number(runtime.books_fts_rows).toLocaleString('vi-VN') : '—'}</dd>
                </div>
                <div>
                  <dt>Phiên bản lược đồ DB</dt>
                  <dd>{runtime.schema_version !== undefined ? `v${runtime.schema_version}` : '—'}</dd>
                </div>
                <div>
                  <dt>Thời gian chạy</dt>
                  <dd>{formatUptime(runtime.uptime_seconds)}</dd>
                </div>
                <div>
                  <dt>Lượt yêu cầu</dt>
                  <dd>{runtime.requests_total !== undefined ? Number(runtime.requests_total).toLocaleString('vi-VN') : '—'}</dd>
                </div>
                <div>
                  <dt>Độ trễ trung bình</dt>
                  <dd>{runtime.avg_latency_ms !== undefined ? `${Number(runtime.avg_latency_ms).toFixed(1)} ms` : '—'}</dd>
                </div>
                <div>
                  <dt>Lỗi 5xx</dt>
                  <dd className={runtime.errors_5xx > 0 ? 'destructive-text' : ''}>
                    {runtime.errors_5xx !== undefined ? Number(runtime.errors_5xx).toLocaleString('vi-VN') : '—'}
                  </dd>
                </div>
              </dl>
            </article>
          )}
        </section>
      )}
      <section className="panel stack">
        <h3>Tình trạng dịch vụ & tích hợp</h3>
        <div className="health-grid health-grid-3">
          {healthItems.map(item => (
            <div className="health-tile" key={item.label}>
              <div className="inline-actions space-between">
                <strong>{item.label}</strong>
                <span className={`badge ${item.ok ? 'success' : 'warning'}`}>{item.ok ? 'Hoạt động' : 'Chưa sẵn sàng'}</span>
              </div>
              <small className="subtle">{item.detail}</small>
            </div>
          ))}
        </div>
      </section>
      <AIDiagnostics busy={busy} />
      <div className="panel">
        <h3>Chỉ mục tìm kiếm</h3>
        <p className="subtle">Cập nhật chỉ mục sau khi kiểm duyệt nguồn. Mục chưa xuất bản hoặc hết hiệu lực không được dùng để trả lời.</p>
        <button className="primary" disabled={busy} onClick={onReindex}>
          <Icon name="refresh" size={18} />{busy ? 'Đang cập nhật…' : 'Cập nhật chỉ mục'}
        </button>
      </div>
      {audit.length > 0 && (
        <section className="panel table-wrap">
          <h3>Nhật ký kiểm duyệt gần đây</h3>
          <table>
            <caption className="sr-only">Nhật ký thao tác quản trị</caption>
            <thead>
              <tr>
                <th scope="col">Thời gian</th>
                <th scope="col">Quản trị viên</th>
                <th scope="col">Thao tác</th>
                <th scope="col">Đối tượng</th>
              </tr>
            </thead>
            <tbody>
              {audit.map((entry, index) => (
                <tr key={entry.id ?? index}>
                  <td>{entry.created_at ? `${displayDate(entry.created_at)} ${displayTime(entry.created_at)}`.trim() : '—'}</td>
                  <td>#{entry.actor_id ?? '—'}</td>
                  <td><code>{entry.action}</code></td>
                  <td className="break-all">{entry.target}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
      <details className="panel json-disclosure">
        <summary>Xem dữ liệu kỹ thuật (JSON)</summary>
        <p className="subtle">Khả năng và trạng thái được trả về trực tiếp từ máy chủ.</p>
        <pre className="status-json">{JSON.stringify(rows, null, 2)}</pre>
      </details>
    </>
  )
}

export default function Admin({ user }) {
  const [tab, setTab] = useState('knowledge')
  const [rowsState, setRowsState] = useState({ tab: 'knowledge', data: null })
  const [version, setVersion] = useState(0)
  const [loading, setLoading] = useState(false)
  const [busy, setBusy] = useState(false)
  const mutating = useRef(false)
  const [error, setError] = useState('')
  const [modalError, setModalError] = useState('')
  const [notice, setNotice] = useState('')
  const [editing, setEditing] = useState(null)
  const [removing, setRemoving] = useState(null)
  const [filter, setFilter] = useState('all')
  const [search, setSearch] = useState('')
  const [scheduleClosed, setScheduleClosed] = useState(false)
  const [feedbackQuery, setFeedbackQuery] = useState({ rating: '', page: 1 })
  const [bookQuery, setBookQuery] = useState({ q: '', page: 1 })

  const rows = rowsState.tab === tab ? rowsState.data : null
  const clearModalError = useCallback(() => setModalError(''), [])

  function selectTab(next) {
    if (next === tab) return
    setTab(next)
    setRowsState({ tab: next, data: null })
    setLoading(true)
    setNotice('')
    setError('')
    setModalError('')
  }

  function moveTab(event) {
    const index = tabs.findIndex(item => item.id === tab)
    const next = event.key === 'ArrowRight' ? (index + 1) % tabs.length : event.key === 'ArrowLeft' ? (index + tabs.length - 1) % tabs.length : event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : null
    if (next === null) return
    event.preventDefault()
    selectTab(tabs[next].id)
    document.getElementById(`tab-${tabs[next].id}`)?.focus()
  }

  useEffect(() => {
    let ignore = false
    setLoading(true)
    setError('')
    const params = tab === 'feedback'
      ? `?${new URLSearchParams({ page: feedbackQuery.page, page_size: 20, ...(feedbackQuery.rating ? { rating: feedbackQuery.rating } : {}) })}`
      : tab === 'books'
        ? `?${new URLSearchParams({ page: bookQuery.page, page_size: 20, ...(bookQuery.q ? { q: bookQuery.q } : {}) })}`
        : ''
    api(`/admin/${tab}${params}`)
      .then(data => { if (!ignore) setRowsState({ tab, data }) })
      .catch(err => { if (!ignore) setError(err.message) })
      .finally(() => { if (!ignore) setLoading(false) })
    return () => { ignore = true }
  }, [tab, version, feedbackQuery, bookQuery])

  async function mutate(path, { body, method = 'POST', message = 'Đã cập nhật dữ liệu.', inModal = false } = {}) {
    if (mutating.current) return false
    mutating.current = true
    setBusy(true)
    if (inModal) setModalError('')
    else setError('')
    setNotice('')
    try {
      const data = await api(`/admin/${path}`, { method, body })
      setNotice(message)
      setVersion(current => current + 1)
      return data ?? true
    } catch (err) {
      if (inModal) setModalError(err.message)
      else setError(err.message)
      return false
    } finally {
      mutating.current = false
      setBusy(false)
    }
  }

  async function saveKnowledge(event) {
    event.preventDefault()
    const data = Object.fromEntries(new FormData(event.currentTarget))
    data.aliases = splitList(data.aliases); data.keywords = splitList(data.keywords); data.published = data.published === 'on'
    for (const key of ['valid_from', 'valid_until', 'verified_by']) if (!data[key]) data[key] = null
    const result = await mutate(`knowledge${editing.id ? `/${editing.id}` : ''}`, {
      method: editing.id ? 'PUT' : 'POST',
      body: data,
      message: 'Đã lưu mục tri thức. Chỉ mục đã xuất bản và còn hiệu lực mới được dùng để trả lời.',
      inModal: true,
    })
    if (result) {
      setModalError('')
      setEditing(null)
    }
  }

  async function crawl(event) {
    event.preventDefault()
    const form = event.currentTarget
    const data = Object.fromEntries(new FormData(form)); data.max_pages = Number(data.max_pages)
    const result = await mutate('crawl', { body: data, message: 'Đã tạo tác vụ thu thập. Nội dung nhập vào luôn là bản nháp chờ duyệt.' })
    if (result) form.reset()
  }

  async function schedule(event) {
    event.preventDefault()
    const form = event.currentTarget
    const data = Object.fromEntries(new FormData(form)); data.weekday = Number(data.weekday); data.closed = data.closed === 'on'
    const result = await mutate('schedules', { body: data, message: 'Đã lưu lịch phục vụ với thông tin người xác minh.' })
    if (result) { form.reset(); setScheduleClosed(false) }
  }

  function createKnowledgeFromFeedback(item) {
    setModalError('')
    setEditing({
      title: String(item.question || '').slice(0, 120),
      question: item.question || '',
      answer: item.comment ? `Ghi chú cần cập nhật: ${item.comment}\n\n${item.answer || ''}` : (item.answer || ''),
      source_url: item.sources?.[0]?.url || '',
      source_title: item.sources?.[0]?.title || '',
      status: 'needs_confirmation',
      published: false,
    })
  }

  const knowledge = Array.isArray(rows) ? rows.filter(row => (filter === 'all' || (filter === 'draft' ? !row.published : row.status === filter)) && `${row.title} ${row.question} ${row.category}`.toLocaleLowerCase('vi').includes(search.toLocaleLowerCase('vi'))) : []

  return (
    <div className="content-page admin-page">
      <div className="page-heading">
        <span className="eyebrow">KHÔNG GIAN QUẢN TRỊ</span>
        <h1>Thông tin đáng tin cậy,<br /><em>từ sự kiểm duyệt cẩn thận.</em></h1>
        <p>Quản lý tri thức, nguồn dữ liệu và dịch vụ dành cho bạn đọc.</p>
      </div>
      <div className="admin-tabs" role="tablist" aria-label="Chức năng quản trị" onKeyDown={moveTab}>
        {tabs.map(item => (
          <button key={item.id} role="tab" id={`tab-${item.id}`} tabIndex={tab === item.id ? 0 : -1} aria-controls={`panel-${item.id}`} aria-selected={tab === item.id} onClick={() => selectTab(item.id)}>
            {item.label}
          </button>
        ))}
      </div>
      <ErrorNotice>{error}</ErrorNotice>
      {notice && <div className="notice success-notice" role="status"><Icon name="check" /><span>{notice}</span></div>}
      <section id={`panel-${tab}`} role="tabpanel" aria-labelledby={`tab-${tab}`}>
        <div className="section-heading">
          <h2>{tabs.find(item => item.id === tab).label}</h2>
          <div className="inline-actions">
            <button className="secondary" onClick={() => setVersion(current => current + 1)} disabled={loading || busy}><Icon name="refresh" size={16} />Làm mới</button>
            {tab === 'knowledge' && <button className="primary" onClick={() => { setModalError(''); setEditing({}) }} disabled={busy}><Icon name="plus" size={16} />Thêm tri thức</button>}
          </div>
        </div>
        {tab === 'books' && <BookAdmin rows={rows} busy={busy || loading} error={error} modalError={modalError} clearModalError={clearModalError} query={bookQuery} onQuery={setBookQuery} onMutate={mutate} />}
        {tab === 'renewals' && <RenewalAdmin rows={rows} busy={busy} error={error} modalError={modalError} clearModalError={clearModalError} onMutate={mutate} />}
        {tab === 'feedback' && <FeedbackAdmin rows={rows} loading={loading} query={feedbackQuery} onQuery={setFeedbackQuery} onCreateKnowledge={createKnowledgeFromFeedback} />}
        {tab === 'knowledge' && (
          <>
            <Notice>Dữ liệu thu thập cần được đối chiếu trước khi xuất bản. Chính sách, phí và giờ phục vụ cần nguồn xác minh còn hiệu lực.</Notice>
            <div className="filter-row">
              <label className="input-with-icon"><Icon name="search" /><input aria-label="Tìm trong kho tri thức" value={search} onChange={event => setSearch(event.target.value)} placeholder="Tìm tiêu đề, câu hỏi, danh mục…" /></label>
              <select aria-label="Lọc trạng thái tri thức" value={filter} onChange={event => setFilter(event.target.value)}>
                <option value="all">Tất cả trạng thái</option>
                <option value="draft">Chưa xuất bản</option>
                <option value="needs_confirmation">Cần xác nhận</option>
                <option value="reviewed_public">Đã duyệt nguồn công khai</option>
                <option value="verified">Đã xác minh</option>
              </select>
            </div>
            {Array.isArray(rows) && (
              <div className={`knowledge-list ${loading ? 'is-refreshing' : ''}`}>
                {knowledge.length ? knowledge.map(row => (
                  <article className="panel knowledge-card" key={row.id}>
                    <div>
                      <div className="inline-actions">
                        <span className="eyebrow">{row.category || 'THÔNG TIN CHUNG'}</span>
                        <Status value={row.status} />
                        <span className={`badge ${row.published ? '' : 'warning'}`}>{row.published ? 'Đã xuất bản' : 'Bản nháp'}</span>
                      </div>
                      <h3>{row.title}</h3>
                      <p>{row.question}</p>
                      <ExternalLink className="text-button" href={row.source_url}><Icon name="link" size={14} />{row.source_title || 'Nguồn tham khảo'}</ExternalLink>
                      <small className="block subtle">Đối chiếu: {displayDate(row.checked_at)}{row.valid_until ? ` · Hết hiệu lực: ${displayDate(row.valid_until)}` : ''}</small>
                    </div>
                    <div className="inline-actions">
                      <button className="icon-button" aria-label={`Sửa ${row.title}`} onClick={() => { setModalError(''); setEditing(row) }}><Icon name="edit" size={18} /></button>
                      <button className="icon-button destructive-text" aria-label={`Thu hồi ${row.title}`} onClick={() => { setModalError(''); setRemoving({ path: `knowledge/${row.id}`, title: row.title, kind: 'knowledge' }) }}><Icon name="trash" size={18} /></button>
                    </div>
                  </article>
                )) : <Empty title="Không có mục phù hợp">Thêm mục tri thức hoặc thay đổi bộ lọc để tiếp tục.</Empty>}
              </div>
            )}
          </>
        )}
        {tab === 'jobs' && (
          <>
            <form className="panel stack" onSubmit={crawl}>
              <h3>Thu thập từ nguồn cho phép</h3>
              <p className="subtle">Tác vụ giới hạn số trang, tuân thủ robots và chỉ nhập nội dung thành bản nháp.</p>
              <div className="form-grid">
                <Field label="URL nguồn"><input name="url" type="url" placeholder="https://…" required maxLength={1000} /></Field>
                <Field label="Số trang tối đa"><input name="max_pages" type="number" defaultValue={3} min={1} max={5} required /></Field>
              </div>
              <button className="primary fit" disabled={busy}><Icon name="globe" size={18} />{busy ? 'Đang tạo…' : 'Tạo tác vụ thu thập'}</button>
            </form>
            <Notice>Lịch thu thập định kỳ do máy chủ cấu hình. Dùng “Làm mới” để kiểm tra tác vụ; xem và duyệt bản nháp ở Kho tri thức.</Notice>
            {Array.isArray(rows) && (
              <div className="results-list">
                {rows.length ? rows.map(row => (
                  <article className="panel job-card" key={row.id || row.job_id}>
                    <div>
                      <h3>Tác vụ #{row.id || row.job_id}</h3>
                      <p className="break-all">{row.url || row.seed_url || row.kind || 'Thu thập dữ liệu'}</p>
                      <small>{displayDate(row.created_at)}{row.pages_count !== undefined ? ` · ${row.pages_count} trang` : ''}</small>
                      {row.error && <p className="destructive-text">{row.error}</p>}
                    </div>
                    <Status value={row.status} />
                  </article>
                )) : <Empty icon="globe" title="Chưa có tác vụ">Tạo tác vụ từ một nguồn thư viện đã được cho phép.</Empty>}
              </div>
            )}
          </>
        )}
        {tab === 'schedules' && (
          <>
            <Notice>Mỗi lịch cần ngày hiệu lực, nguồn và người xác minh. Không nhập thời gian phỏng đoán. Thứ trong tuần tính theo múi giờ Việt Nam.</Notice>
            <form className="panel stack" onSubmit={schedule}>
              <h3>Thêm lịch đã đối chiếu</h3>
              <div className="form-grid">
                <Field label="Cơ sở / địa điểm"><select name="branch"><option value="1">Cơ sở 1</option><option value="2">Cơ sở 2</option><option value="3">Cơ sở 3</option></select></Field>
                <Field label="Ngày trong tuần"><select name="weekday">{weekdays.map((day, index) => <option key={day} value={index}>{day}</option>)}</select></Field>
                <Field label="Giờ mở cửa"><input type="time" name="opens" required={!scheduleClosed} disabled={scheduleClosed} /></Field>
                <Field label="Giờ đóng cửa"><input type="time" name="closes" required={!scheduleClosed} disabled={scheduleClosed} /></Field>
                <Field label="Hiệu lực từ"><input type="date" name="valid_from" required /></Field>
                <Field label="Hiệu lực đến"><input type="date" name="valid_until" required /></Field>
                <Field label="Người / đơn vị xác minh"><input name="verified_by" required maxLength={100} /></Field>
                <Field label="Ghi chú"><input name="note" required maxLength={1000} /></Field>
                <Field label="URL nguồn xác minh"><input name="source_url" type="url" pattern="https://.*" placeholder="https://…" required maxLength={1000} /></Field>
                <Field label="Tên nguồn"><input name="source_title" defaultValue="Lịch thư viện" required maxLength={200} /></Field>
                <Field label="Ngày đối chiếu nguồn"><input name="checked_at" type="date" required /></Field>
              </div>
              <label className="checkbox-field"><input type="checkbox" name="closed" checked={scheduleClosed} onChange={event => setScheduleClosed(event.target.checked)} /><span>Nghỉ phục vụ cả ngày trong khoảng hiệu lực (lịch ngoại lệ)</span></label>
              <button className="primary fit" disabled={busy}>Lưu lịch phục vụ</button>
            </form>
            {Array.isArray(rows) && (
              <div className="results-list">
                {rows.length ? rows.map(row => (
                  <article className="panel job-card" key={row.id}>
                    <div>
                      <h3>{row.branch} · {weekdays[row.weekday] || row.weekday}</h3>
                      <p>{row.closed ? <Status value="closed" /> : `${row.opens} – ${row.closes}`} · {displayDate(row.valid_from)} đến {displayDate(row.valid_until)}</p>
                      <small>{row.note} · Xác minh: {row.verified_by}</small>
                      <ExternalLink className="text-button" href={row.source_url}>{row.source_title || 'Nguồn lịch phục vụ'}<Icon name="link" size={14} /></ExternalLink>
                    </div>
                    <button className="icon-button destructive-text" aria-label={`Xóa lịch ${row.branch} ${weekdays[row.weekday]}`} onClick={() => { setModalError(''); setRemoving({ path: `schedules/${row.id}`, title: `${row.branch} · ${weekdays[row.weekday]}`, kind: 'schedule' }) }}>
                      <Icon name="trash" size={18} />
                    </button>
                  </article>
                )) : <Empty icon="clock" title="Chưa có lịch đã xác minh">Thêm lịch khi có nguồn đối chiếu và thời gian hiệu lực cụ thể.</Empty>}
              </div>
            )}
          </>
        )}
        {tab === 'users' && Array.isArray(rows) && (
          <div className="panel table-wrap">
            <table>
              <caption className="sr-only">Danh sách tài khoản bạn đọc</caption>
              <thead><tr><th scope="col">Bạn đọc</th><th scope="col">Vai trò</th><th scope="col">Trạng thái</th><th scope="col">Thao tác</th></tr></thead>
              <tbody>
                {rows.map(row => (
                  <tr key={row.id}>
                    <td><strong>{row.name}</strong><small className="block">{row.email}</small></td>
                    <td>{row.role === 'admin' ? 'Quản trị viên' : 'Bạn đọc'}</td>
                    <td><span className={`badge ${row.active ? 'success' : 'warning'}`}>{row.active ? 'Hoạt động' : 'Đã khóa'}</span></td>
                    <td><button className="secondary" disabled={busy || row.id === user.id} onClick={() => mutate(`users/${row.id}`, { method: 'PATCH', body: { active: !row.active }, message: row.active ? 'Đã khóa tài khoản và thu hồi phiên truy cập.' : 'Đã mở lại tài khoản.' })}>{row.id === user.id ? 'Tài khoản của bạn' : row.active ? 'Khóa tài khoản' : 'Mở khóa'}</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!rows.length && <Empty icon="user" title="Chưa có tài khoản">Danh sách bạn đọc sẽ xuất hiện tại đây.</Empty>}
          </div>
        )}
        {tab === 'status' && rows && (
          <SystemOverview
            rows={rows}
            busy={busy}
            onReindex={() => mutate('reindex', { message: 'Đã yêu cầu cập nhật chỉ mục. Xem trạng thái hệ thống để kiểm tra kết quả.' })}
          />
        )}
        {loading && !rows && <div className="loading-state" role="status">Đang tải dữ liệu quản trị…</div>}
      </section>
      {editing && (
        <Modal title={editing.id ? 'Chỉnh sửa tri thức' : 'Thêm mục tri thức'} onClose={() => { if (!busy) { setModalError(''); setEditing(null) } }}>
          <form className="stack" onSubmit={saveKnowledge}>
            <div className="form-grid">
              <Field label="Tiêu đề"><input name="title" defaultValue={editing.title || ''} required maxLength={200} /></Field>
              <Field label="Danh mục"><input name="category" defaultValue={editing.category || 'general'} required maxLength={50} /></Field>
            </div>
            <Field label="Câu hỏi chính"><input name="question" defaultValue={editing.question || ''} required maxLength={500} /></Field>
            <Field label="Câu hỏi tương đương" hint="Ngăn cách bằng dấu phẩy, chấm phẩy hoặc xuống dòng."><textarea name="aliases" rows={2} defaultValue={listValue(editing.aliases)} maxLength={4000} /></Field>
            <Field label="Từ khóa"><input name="keywords" defaultValue={listValue(editing.keywords)} maxLength={2000} /></Field>
            <Field label="Nội dung trả lời"><textarea name="answer" rows={6} defaultValue={editing.answer || ''} required maxLength={12000} /></Field>
            <div className="form-grid">
              <Field label="Tên nguồn"><input name="source_title" defaultValue={editing.source_title || ''} required maxLength={200} /></Field>
              <Field label="URL nguồn"><input name="source_url" type="url" defaultValue={editing.source_url || ''} required maxLength={1000} /></Field>
              <Field label="Ngày đối chiếu"><input name="checked_at" type="date" defaultValue={editing.checked_at?.slice(0, 10) || ''} required /></Field>
              <Field label="Trạng thái kiểm duyệt"><select name="status" defaultValue={editing.status || 'needs_confirmation'}><option value="needs_confirmation">Cần xác nhận</option><option value="reviewed_public">Đã duyệt nguồn công khai</option><option value="verified">Đã xác minh</option></select></Field>
              <Field label="Hiệu lực từ (nếu có)"><input name="valid_from" type="date" defaultValue={editing.valid_from?.slice(0, 10) || ''} /></Field>
              <Field label="Hiệu lực đến (nếu có)"><input name="valid_until" type="date" defaultValue={editing.valid_until?.slice(0, 10) || ''} /></Field>
            </div>
            <Field label="Người / đơn vị xác minh"><input name="verified_by" defaultValue={editing.verified_by || ''} maxLength={100} /></Field>
            <label className="checkbox-field"><input name="published" type="checkbox" defaultChecked={Boolean(editing.published)} /><span>Xuất bản sau khi đã kiểm tra nội dung và nguồn</span></label>
            <ErrorNotice>{modalError}</ErrorNotice>
            <div className="form-actions">
              <button className="secondary" type="button" disabled={busy} onClick={() => { setModalError(''); setEditing(null) }}>Hủy</button>
              <button className="primary" disabled={busy}>{busy ? 'Đang lưu…' : 'Lưu mục tri thức'}</button>
            </div>
          </form>
        </Modal>
      )}
      {removing && (
        <Modal title={removing.kind === 'knowledge' ? 'Thu hồi mục tri thức?' : 'Xóa lịch phục vụ?'} onClose={() => { if (!busy) { setModalError(''); setRemoving(null) } }}>
          <p><strong>{removing.title}</strong></p>
          <p>{removing.kind === 'knowledge' ? 'Nội dung sẽ ngừng được dùng để trả lời. Thao tác này xóa hoặc thu hồi mục ở máy chủ.' : 'Lịch này sẽ bị xóa khỏi dữ liệu phục vụ.'}</p>
          <ErrorNotice>{modalError}</ErrorNotice>
          <div className="form-actions">
            <button className="secondary" disabled={busy} onClick={() => { setModalError(''); setRemoving(null) }}>Hủy</button>
            <button className="danger" disabled={busy} onClick={async () => { if (await mutate(removing.path, { method: 'DELETE', message: 'Đã thu hồi dữ liệu.', inModal: true })) { setModalError(''); setRemoving(null) } }}>
              {busy ? 'Đang xử lý…' : 'Xác nhận thu hồi'}
            </button>
          </div>
        </Modal>
      )}
    </div>
  )
}
