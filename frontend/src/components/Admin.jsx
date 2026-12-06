import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../services/chatApi.js'
import { displayDate, displayTime, Empty, ErrorNotice, ExternalLink, Field, Icon, Modal, Notice, Status } from './UI.jsx'
import BookAdmin from './BookAdmin.jsx'
import CirculationAdmin from './CirculationAdmin.jsx'
import RenewalAdmin from './RenewalAdmin.jsx'
import FeedbackAdmin from './FeedbackAdmin.jsx'
import KnowledgeGapAdmin from './KnowledgeGapAdmin.jsx'

const tabs = [
  { id: 'knowledge', label: 'Kho tri thức' },
  { id: 'books', label: 'Danh mục' },
  { id: 'jobs', label: 'Thu thập dữ liệu' },
  { id: 'schedules', label: 'Lịch phục vụ' },
  { id: 'users', label: 'Bạn đọc' },
  { id: 'circulation', label: 'Mượn trả' },
  { id: 'renewals', label: 'Gia hạn' },
  { id: 'feedback', label: 'Phản hồi chatbot' },
  { id: 'gaps', label: 'Khoảng trống tri thức' },
  { id: 'status', label: 'Hệ thống' },
]
const TAB_META = {
  status: { title: 'Tổng quan & Giám sát dự án', description: 'Theo dõi sức khỏe hệ thống, hiệu năng AI, chất lượng dữ liệu và nhật ký vận hành.' },
  feedback: { title: 'Phản hồi & Đánh giá chatbot', description: 'Theo dõi mức độ hài lòng của bạn đọc và tạo bản nháp tri thức từ phản hồi thực tế.' },
  gaps: { title: 'Khoảng trống tri thức & Câu hỏi cần bổ sung', description: 'Rà soát câu hỏi chưa đủ căn cứ, cần xác nhận hoặc dùng chế độ dự phòng để cập nhật FAQ.' },
  jobs: { title: 'Thu thập dữ liệu tự động', description: 'Khởi chạy và theo dõi các tác vụ thu thập dữ liệu từ nguồn thư viện chính thức.' },
  knowledge: { title: 'Quản trị kho tri thức', description: 'Kiểm duyệt, cập nhật và xuất bản câu hỏi thường gặp cùng quy định thư viện.' },
  books: { title: 'Quản trị danh mục tài liệu', description: 'Rà soát, tìm kiếm, nhập và công bố các biểu ghi sách in và tài liệu số.' },
  schedules: { title: 'Quản trị lịch phục vụ', description: 'Cập nhật giờ mở cửa và lịch nghỉ lễ có nguồn đối chiếu theo từng cơ sở.' },
  users: { title: 'Quản trị tài khoản người dùng', description: 'Theo dõi danh sách tài khoản, phân quyền và quản lý trạng thái hoạt động.' },
  circulation: { title: 'Quản lý mượn trả tài liệu', description: 'Theo dõi phiếu đăng ký, sách đang mượn, khoản quá hạn và số bản tài liệu giấy trong kho.' },
  renewals: { title: 'Theo dõi yêu cầu gia hạn', description: 'Kiểm tra trạng thái đối soát các yêu cầu gia hạn với hệ thống thư viện.' },
}
const MODE_LABELS = {
  faq: 'Kho tri thức (FAQ)',
  catalog: 'Tra cứu danh mục',
  rag: 'AI có nguồn (RAG)',
  catalog_ai: 'AI gợi ý tài liệu',
  circulation: 'Mượn trả tài liệu',
  fallback: 'Tra cứu dự phòng',
  demo_reservation: 'Thư viện mẫu',
}
const STATUS_LABELS = {
  answered: 'Đã trả lời',
  clarify: 'Cần làm rõ',
  needs_confirmation: 'Cần xác nhận',
  not_found: 'Chưa đủ thông tin',
}
const weekdays = ['Thứ Hai', 'Thứ Ba', 'Thứ Tư', 'Thứ Năm', 'Thứ Sáu', 'Thứ Bảy', 'Chủ Nhật']
const formatBranch = value => (/^[123]$/.test(String(value ?? '').trim()) ? `Cơ sở ${String(value).trim()}` : String(value || ''))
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
  const mounted = useRef(true)
  const reqId = useRef(0)

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      reqId.current++
    }
  }, [])

  async function checkModel() {
    const id = ++reqId.current
    setPending('model'); setError(''); setModel(null); setShowModelRaw(false)
    try {
      const data = await api('/admin/ai/check', { method: 'POST' })
      if (mounted.current && reqId.current === id) setModel(data)
    } catch (err) {
      if (mounted.current && reqId.current === id) setError(err.message)
    } finally {
      if (mounted.current && reqId.current === id) setPending('')
    }
  }

  async function preview(event) {
    event.preventDefault()
    const id = ++reqId.current
    setPending('retrieval'); setError(''); setRetrieval(null)
    try {
      const data = await api('/admin/retrieval', { method: 'POST', body: { query: query.trim() } })
      if (mounted.current && reqId.current === id) setRetrieval(data)
    } catch (err) {
      if (mounted.current && reqId.current === id) setError(err.message)
    } finally {
      if (mounted.current && reqId.current === id) setPending('')
    }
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
          <button type="button" className="secondary fit" disabled={busy || Boolean(pending)} onClick={checkModel}>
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
                {(source.excerpts || []).map((excerpt, index) => <p key={index}>{excerpt}</p>)}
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

function BreakdownBars({ title, entries, labels }) {
  const list = Object.entries(entries || {}).filter(([, count]) => Number(count) > 0)
  const total = list.reduce((sum, [, count]) => sum + Number(count), 0)
  if (!total) return null
  return (
    <div className="breakdown-block">
      <span className="eyebrow">{title}</span>
      <div className="breakdown-list">
        {list.map(([key, count]) => {
          const pct = Math.max(2, Math.round((Number(count) / total) * 100))
          return (
            <div className="breakdown-row" key={key}>
              <div className="breakdown-head">
                <span>{labels[key] || key}</span>
                <strong>{Number(count).toLocaleString('vi-VN')} ({Math.round((Number(count) / total) * 100)}%)</strong>
              </div>
              <div className="breakdown-track" aria-hidden="true">
                <div className="breakdown-fill" style={{ width: `${pct}%` }} />
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}

function DailyTrendChart({ trend }) {
  if (!Array.isArray(trend) || !trend.length) return null
  const maxTotal = Math.max(1, ...trend.map(item => Number(item.total || 0)))
  const sumTotal = trend.reduce((sum, item) => sum + Number(item.total || 0), 0)
  return (
    <div className="breakdown-block">
      <div className="inline-actions space-between">
        <span className="eyebrow">XU HƯỚNG 7 NGÀY GẦN NHẤT</span>
        <small className="subtle">{sumTotal.toLocaleString('vi-VN')} lượt</small>
      </div>
      <div className="trend-chart" role="list" aria-label="Xu hướng câu hỏi 7 ngày gần nhất">
        {trend.map(item => {
          const total = Number(item.total || 0)
          const resolved = Number(item.resolved || 0)
          const unresolved = Number(item.unresolved || 0)
          const totalPct = total > 0 ? Math.max(10, Math.round((total / maxTotal) * 100)) : 0
          const resolvedPct = total > 0 ? Math.round((resolved / total) * 100) : 0
          const unresolvedPct = total > 0 ? Math.max(0, 100 - resolvedPct) : 0
          const shortDate = typeof item.date === 'string' && item.date.length >= 10
            ? `${item.date.slice(8, 10)}/${item.date.slice(5, 7)}`
            : item.date
          return (
            <div
              className="trend-col"
              role="listitem"
              key={item.date}
              title={`${shortDate}: ${total} lượt (${resolved} đã giải quyết, ${unresolved} cần rà soát)`}
            >
              <span className="trend-count">{total > 0 ? total : ''}</span>
              <div className="trend-track" aria-hidden="true">
                {total > 0 && (
                  <div className="trend-bar-stack" style={{ height: `${totalPct}%` }}>
                    {unresolved > 0 && <div className="trend-bar-unresolved" style={{ height: `${unresolvedPct}%` }} />}
                    {resolved > 0 && <div className="trend-bar-resolved" style={{ height: `${resolvedPct}%` }} />}
                  </div>
                )}
              </div>
              <span className="trend-label">{shortDate}</span>
            </div>
          )
        })}
      </div>
      <div className="trend-legend">
        <span><i className="legend-dot legend-resolved" aria-hidden="true" />Đã giải quyết</span>
        <span><i className="legend-dot legend-unresolved" aria-hidden="true" />Cần bổ sung / dự phòng</span>
      </div>
    </div>
  )
}

function downloadStatusSnapshot(rows) {
  if (!rows) return
  const stamp = new Date().toISOString().slice(0, 10)
  const blob = new Blob([JSON.stringify(rows, null, 2)], { type: 'application/json;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `uth-library-status-${stamp}.json`
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function downloadTrendCsv(rows) {
  const trend = rows?.overview?.chatbot?.daily_trend
  if (!Array.isArray(trend) || !trend.length) return
  const stamp = new Date().toISOString().slice(0, 10)
  const header = 'date,total,resolved,unresolved'
  const body = trend.map(item => `${item.date},${Number(item.total || 0)},${Number(item.resolved || 0)},${Number(item.unresolved || 0)}`).join('\n')
  const blob = new Blob([`\uFEFF${header}\n${body}\n`], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `uth-library-trend-${stamp}.csv`
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function SystemOverview({ rows, busy, onReindex, onNavigateTab }) {
  const counts = rows?.counts
  const vectors = rows?.vectors
  const llm = rows?.llm
  const runtime = rows?.runtime
  const overview = rows?.overview
  const audit = Array.isArray(rows?.audit) ? rows.audit : []

  const positive = overview?.chatbot?.feedback_positive ?? 0
  const negative = overview?.chatbot?.feedback_negative ?? 0
  const ratedTotal = positive + negative
  const satisfactionPct = ratedTotal > 0 ? Math.round((positive / ratedTotal) * 100) : null

  const kpis = [
    counts?.books !== undefined && {
      label: 'Sách trong danh mục',
      value: counts.books,
      sub: overview?.catalog
        ? `${Number(overview.catalog.print_books ?? 0).toLocaleString('vi-VN')} sách in · ${Number(overview.catalog.digital_books ?? 0).toLocaleString('vi-VN')} tài liệu số`
        : '',
      target: 'books',
    },
    counts?.knowledge !== undefined && {
      label: 'Kho tri thức',
      value: counts.knowledge,
      sub: overview?.knowledge
        ? `${overview.knowledge.published}/${overview.knowledge.total} đã xuất bản`
        : '',
      target: 'knowledge',
    },
    rows?.drafts !== undefined && {
      label: 'Bản nháp chờ duyệt',
      value: rows.drafts,
      warn: rows.drafts > 0,
      sub: rows.drafts > 0 ? 'Cần kiểm duyệt trước khi công bố' : 'Không còn bản nháp tồn đọng',
      target: 'knowledge',
    },
    counts?.users !== undefined && {
      label: 'Tài khoản bạn đọc',
      value: counts.users,
      sub: overview?.operations
        ? `${overview.operations.users_active} hoạt động · ${overview.operations.active_sessions} phiên`
        : '',
      target: 'users',
    },
    counts?.conversations !== undefined && {
      label: 'Cuộc trò chuyện',
      value: counts.conversations,
      sub: overview?.chatbot
        ? `${Number(overview.chatbot.assistant_messages ?? 0).toLocaleString('vi-VN')} lượt trả lời`
        : '',
      target: 'feedback',
    },
    counts?.feedback !== undefined && {
      label: 'Phản hồi bạn đọc',
      value: counts.feedback,
      sub: satisfactionPct !== null ? `Hài lòng ${satisfactionPct}% (${positive}/${ratedTotal})` : 'Chưa có đánh giá',
      target: 'feedback',
    },
  ].filter(Boolean)

  const quantization = resolveQuantization(vectors)
  const namespaceEntries = Object.entries(vectors?.namespaces || {})
  const totalPoints = namespaceEntries.reduce((sum, [, ns]) => sum + Number(ns?.chunks ?? ns?.points ?? 0), 0)
  const hasNamespaceStats = namespaceEntries.length > 0

  const warmupLabel = llm?.warmup?.enabled
    ? (llm.warmup.status === 'warmed'
      ? `Đã làm ấm${llm.warmup.elapsed_ms ? ` (${(llm.warmup.elapsed_ms / 1000).toFixed(1)}s)` : ''}`
      : llm.warmup.status === 'warming' ? 'Đang làm ấm…' : 'Làm ấm thất bại')
    : ''
  const healthItems = [
    {
      label: 'Mô hình AI (LLM)',
      ok: Boolean(llm?.configured) && !llm?.degraded,
      detail: llm?.degraded
        ? `Đang dự phòng (${llm.degraded_reason || 'ngắt mạch'})`
        : llm?.configured
          ? `${llm.provider || 'ollama'} · ${llm.model || 'mặc định'}${warmupLabel ? ` · ${warmupLabel}` : ''}`
          : 'Chưa cấu hình',
    },
    rows?.speech !== undefined && {
      label: 'Giọng đọc tiếng Việt (Piper TTS)',
      ok: Boolean(rows.speech?.configured),
      detail: rows.speech?.configured ? 'Sẵn sàng trên máy chủ' : 'Chưa cấu hình (dùng giọng trình duyệt)',
    },
    rows?.demo_reservations !== undefined && {
      label: 'Thư viện mẫu',
      ok: Boolean(rows.demo_reservations),
      detail: rows.demo_reservations ? 'Đang bật (cô lập danh mục thật)' : 'Đang tắt',
    },
    {
      label: 'Kết nối lưu thông thư viện',
      ok: Boolean(rows?.library?.configured),
      detail: rows?.library?.configured ? 'Đã cấu hình' : 'Chờ cấp API từ LIC',
    },
    {
      label: 'Kênh Messenger / Zalo',
      ok: Boolean(rows?.channels?.messenger || rows?.channels?.zalo),
      detail: [rows?.channels?.messenger && 'Messenger', rows?.channels?.zalo && 'Zalo'].filter(Boolean).join(', ') || 'Chờ cấu hình OA / Page',
    },
  ].filter(Boolean)

  const openGapCount = overview?.chatbot?.open_gaps ?? overview?.chatbot?.unresolved_messages ?? 0

  return (
    <>
      {llm?.degraded && (
        <Notice>
          Mô hình AI đang tạm chuyển sang chế độ dự phòng có nguồn ({llm.degraded_reason || 'ngắt mạch bảo vệ'}). Câu hỏi vẫn được trả lời từ kho tri thức đã duyệt.
        </Notice>
      )}
      {kpis.length > 0 && (
        <section className="kpi-grid" aria-label="Tổng quan hệ thống thư viện">
          {kpis.map(kpi => {
            const interactive = Boolean(onNavigateTab && kpi.target)
            if (interactive) {
              return (
                <button
                  type="button"
                  className={`panel kpi-card kpi-interactive ${kpi.warn ? 'kpi-warn' : ''}`}
                  key={kpi.label}
                  onClick={() => onNavigateTab(kpi.target)}
                >
                  <span className="kpi-label">{kpi.label}</span>
                  <strong className="kpi-value">{Number(kpi.value).toLocaleString('vi-VN')}</strong>
                  {kpi.sub && <small className="kpi-sub">{kpi.sub}</small>}
                </button>
              )
            }
            return (
              <article className={`panel kpi-card ${kpi.warn ? 'kpi-warn' : ''}`} key={kpi.label}>
                <span className="kpi-label">{kpi.label}</span>
                <strong className="kpi-value">{Number(kpi.value).toLocaleString('vi-VN')}</strong>
                {kpi.sub && <small className="kpi-sub">{kpi.sub}</small>}
              </article>
            )
          })}
        </section>
      )}
      {overview && (
        <section className="showcase-grid" aria-label="Phân tích hoạt động và chất lượng dữ liệu dự án">
          <article className="panel showcase-card">
            <div className="inline-actions space-between showcase-head">
              <h3>Hoạt động & Chất lượng Chatbot</h3>
              <span className={`badge ${satisfactionPct === null ? '' : satisfactionPct >= 80 ? 'success' : 'warning'}`}>
                {satisfactionPct === null ? 'Chưa có đánh giá' : `Hài lòng ${satisfactionPct}%`}
              </span>
            </div>
            <dl className="metric-pairs">
              <div>
                <dt>Lượt trả lời (24 giờ)</dt>
                <dd>{Number(overview.chatbot?.messages_24h ?? 0).toLocaleString('vi-VN')}</dd>
              </div>
              <div>
                <dt>Lượt trả lời (7 ngày)</dt>
                <dd>{Number(overview.chatbot?.messages_7d ?? 0).toLocaleString('vi-VN')}</dd>
              </div>
              <div>
                <dt>Tổng lượt trợ lý</dt>
                <dd>{Number(overview.chatbot?.assistant_messages ?? 0).toLocaleString('vi-VN')}</dd>
              </div>
              <div>
                <dt>Đánh giá (Hữu ích / Chưa)</dt>
                <dd>{positive} / {negative}</dd>
              </div>
              {overview.chatbot?.resolution_rate_pct !== undefined && overview.chatbot?.resolution_rate_pct !== null && (
                <div>
                  <dt>Tỷ lệ tự giải quyết</dt>
                  <dd>{Number(overview.chatbot.resolution_rate_pct).toFixed(1)}%</dd>
                </div>
              )}
              {overview.chatbot?.unresolved_messages !== undefined && (
                <div>
                  <dt>Khoảng trống chưa xử lý</dt>
                  <dd className={openGapCount > 0 ? 'destructive-text' : ''}>
                    {Number(openGapCount).toLocaleString('vi-VN')}
                  </dd>
                </div>
              )}
            </dl>
            <DailyTrendChart trend={overview.chatbot?.daily_trend} />
            <BreakdownBars title="PHÂN BỐ THEO CHẾ ĐỘ XỬ LÝ" entries={overview.chatbot?.by_mode} labels={MODE_LABELS} />
            <BreakdownBars title="PHÂN BỐ THEO TRẠNG THÁI TRẢ LỜI" entries={overview.chatbot?.by_status} labels={STATUS_LABELS} />
            {onNavigateTab && openGapCount > 0 && (
              <div className="inline-actions quick-jump-row">
                <button type="button" className="secondary" onClick={() => onNavigateTab('gaps')}>
                  Rà soát khoảng trống tri thức
                </button>
              </div>
            )}
            {(overview.chatbot?.assistant_messages ?? 0) === 0 && (
              <p className="subtle">Chưa có lượt hỏi đáp lưu trong tài khoản. Dữ liệu thống kê sẽ tự cập nhật khi có hội thoại.</p>
            )}
          </article>
          <article className="panel showcase-card">
            <div className="inline-actions space-between showcase-head">
              <h3>Chất lượng dữ liệu & Vận hành</h3>
              {overview.catalog?.latest_checked_at && (
                <span className="badge info">Đối chiếu: {displayDate(overview.catalog.latest_checked_at)}</span>
              )}
            </div>
            <dl className="metric-pairs">
              <div>
                <dt>Danh mục đã công bố</dt>
                <dd>{Number(overview.catalog?.published ?? 0).toLocaleString('vi-VN')} / {Number(overview.catalog?.total ?? 0).toLocaleString('vi-VN')}</dd>
              </div>
              <div>
                <dt>Bản ghi làm giàu MARC</dt>
                <dd>{Number(overview.catalog?.marc_enriched ?? 0).toLocaleString('vi-VN')}</dd>
              </div>
              <div>
                <dt>Tri thức đã duyệt / xác minh</dt>
                <dd>{(overview.knowledge?.verified ?? 0) + (overview.knowledge?.reviewed_public ?? 0)} / {overview.knowledge?.total ?? 0}</dd>
              </div>
              <div>
                <dt>Tri thức cần xác nhận</dt>
                <dd>{overview.knowledge?.needs_confirmation ?? 0}</dd>
              </div>
              <div>
                <dt>Tác vụ thu thập</dt>
                <dd className={(overview.operations?.jobs_failed ?? 0) > 0 ? 'destructive-text' : ''}>
                  {overview.operations?.jobs_total ?? 0} tổng{overview.operations?.jobs_running ? ` · ${overview.operations.jobs_running} đang chạy` : ''}{overview.operations?.jobs_failed ? ` · ${overview.operations.jobs_failed} lỗi` : ''}
                </dd>
              </div>
              <div>
                <dt>Lịch phục vụ / Gia hạn chờ</dt>
                <dd>{overview.operations?.schedules_count ?? 0} lịch · {overview.operations?.renewals_pending ?? 0} chờ</dd>
              </div>
            </dl>
            {onNavigateTab && (
              <div className="inline-actions quick-jump-row">
                <button type="button" className="secondary" onClick={() => onNavigateTab('books')}>Mở Danh mục</button>
                <button type="button" className="secondary" onClick={() => onNavigateTab('knowledge')}>Mở Kho tri thức</button>
                <button type="button" className="secondary" onClick={() => onNavigateTab('jobs')}>Mở Thu thập</button>
              </div>
            )}
          </article>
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
                {runtime.p50_latency_ms !== undefined && (
                  <div>
                    <dt>Độ trễ p50 / p95</dt>
                    <dd>{`${Number(runtime.p50_latency_ms).toFixed(1)} / ${Number(runtime.p95_latency_ms ?? 0).toFixed(1)} ms`}</dd>
                  </div>
                )}
                {runtime.max_latency_ms !== undefined && (
                  <div>
                    <dt>Độ trễ tối đa (mẫu)</dt>
                    <dd>{`${Number(runtime.max_latency_ms).toFixed(1)} ms`}</dd>
                  </div>
                )}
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
        <div className="inline-actions space-between">
          <p className="subtle">Khả năng và trạng thái được trả về trực tiếp từ máy chủ.</p>
          <div className="inline-actions">
            {Array.isArray(overview?.chatbot?.daily_trend) && overview.chatbot.daily_trend.length > 0 && (
              <button type="button" className="secondary" onClick={() => downloadTrendCsv(rows)}>
                <Icon name="download" size={15} />Xuất xu hướng (CSV)
              </button>
            )}
            <button type="button" className="secondary" onClick={() => downloadStatusSnapshot(rows)}>
              <Icon name="download" size={15} />Xuất báo cáo hệ thống (JSON)
            </button>
          </div>
        </div>
        <pre className="status-json">{JSON.stringify(rows, null, 2)}</pre>
      </details>
    </>
  )
}

export default function Admin({ user, activeTab, onTabChange }) {
  const controlled = Boolean(onTabChange)
  const [internalTab, setInternalTab] = useState(activeTab || 'knowledge')
  const tab = controlled ? (activeTab || 'status') : internalTab
  const [rowsState, setRowsState] = useState({ tab, data: null })
  const [version, setVersion] = useState(0)
  const [loading, setLoading] = useState(false)
  const [busy, setBusy] = useState(false)
  const mutating = useRef(false)
  const mounted = useRef(true)
  const [error, setError] = useState('')
  const [modalError, setModalError] = useState('')
  const [notice, setNotice] = useState('')
  const [editing, setEditing] = useState(null)
  const [removing, setRemoving] = useState(null)
  const [filter, setFilter] = useState('all')
  const [search, setSearch] = useState('')
  const [userSearch, setUserSearch] = useState('')
  const [userFilter, setUserFilter] = useState('all')
  const [scheduleClosed, setScheduleClosed] = useState(false)
  const [feedbackQuery, setFeedbackQuery] = useState({ rating: '', page: 1 })
  const [gapQuery, setGapQuery] = useState({ kind: 'all', state: 'open', q: '', page: 1 })
  const [bookQuery, setBookQuery] = useState({ q: '', page: 1, published: 'all', kind: 'all' })

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  const rows = rowsState.tab === tab ? rowsState.data : null
  const clearModalError = useCallback(() => setModalError(''), [])

  function selectTab(next) {
    if (next === tab) return
    if (controlled) onTabChange(next)
    else setInternalTab(next)
    setRowsState({ tab: next, data: null })
    setLoading(true)
    setNotice('')
    setError('')
    setModalError('')
    setEditing(null)
    setRemoving(null)
  }

  useEffect(() => {
    if (!controlled) return
    setNotice('')
    setError('')
    setModalError('')
    setEditing(null)
    setRemoving(null)
  }, [controlled, tab])

  function moveTab(event) {
    const index = tabs.findIndex(item => item.id === tab)
    const next = event.key === 'ArrowRight' ? (index + 1) % tabs.length : event.key === 'ArrowLeft' ? (index + tabs.length - 1) % tabs.length : event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : null
    if (next === null) return
    event.preventDefault()
    selectTab(tabs[next].id)
    document.getElementById(`tab-${tabs[next].id}`)?.focus()
  }

  useEffect(() => {
    if (tab === 'circulation') {
      setLoading(false)
      setError('')
      return
    }
    let ignore = false
    const controller = new AbortController()
    setLoading(true)
    setError('')
    const params = tab === 'feedback'
      ? `?${new URLSearchParams({ page: feedbackQuery.page, page_size: 20, ...(feedbackQuery.rating ? { rating: feedbackQuery.rating } : {}) })}`
      : tab === 'gaps'
        ? `?${new URLSearchParams({
          page: gapQuery.page,
          page_size: 20,
          kind: gapQuery.kind || 'all',
          ...(gapQuery.state && gapQuery.state !== 'open' ? { state: gapQuery.state } : {}),
          ...(gapQuery.q ? { q: gapQuery.q } : {}),
        })}`
        : tab === 'books'
          ? `?${new URLSearchParams({
            page: bookQuery.page,
            page_size: 20,
            ...(bookQuery.q ? { q: bookQuery.q } : {}),
            ...(bookQuery.kind && bookQuery.kind !== 'all' ? { kind: bookQuery.kind } : {}),
            ...(bookQuery.published && bookQuery.published !== 'all' ? { published: bookQuery.published } : {}),
          })}`
          : ''
    api(`/admin/${tab}${params}`, { signal: controller.signal })
      .then(data => { if (!ignore) setRowsState({ tab, data }) })
      .catch(err => { if (!ignore && !err.aborted) setError(err.message) })
      .finally(() => { if (!ignore) setLoading(false) })
    return () => { ignore = true; controller.abort() }
  }, [tab, version, feedbackQuery, gapQuery, bookQuery])

  async function mutate(path, { body, method = 'POST', message = 'Đã cập nhật dữ liệu.', inModal = false } = {}) {
    if (mutating.current) return false
    mutating.current = true
    setBusy(true)
    if (inModal) setModalError('')
    else setError('')
    setNotice('')
    try {
      const data = await api(`/admin/${path}`, { method, body })
      if (!mounted.current) return false
      setNotice(message)
      setVersion(current => current + 1)
      return data ?? true
    } catch (err) {
      if (mounted.current) {
        if (inModal) setModalError(err.message)
        else setError(err.message)
      }
      return false
    } finally {
      mutating.current = false
      if (mounted.current) setBusy(false)
    }
  }

  async function saveKnowledge(event) {
    event.preventDefault()
    const data = Object.fromEntries(new FormData(event.currentTarget))
    data.aliases = splitList(data.aliases); data.keywords = splitList(data.keywords); data.published = data.published === 'on'
    for (const key of ['valid_from', 'valid_until', 'verified_by']) if (!data[key]) data[key] = null
    const linkedGapId = editing._gapMessageId
    const result = await mutate(`knowledge${editing.id ? `/${editing.id}` : ''}`, {
      method: editing.id ? 'PUT' : 'POST',
      body: data,
      message: linkedGapId
        ? 'Đã lưu mục tri thức mới và tự động đánh dấu đã xử lý khoảng trống tri thức.'
        : 'Đã lưu mục tri thức. Chỉ mục đã xuất bản và còn hiệu lực mới được dùng để trả lời.',
      inModal: true,
    })
    if (result) {
      if (linkedGapId && result?.id) {
        try {
          await api(`/admin/gaps/${linkedGapId}/resolve`, {
            method: 'POST',
            body: { resolution: 'resolved', knowledge_id: result.id },
          })
          if (mounted.current) setVersion(current => current + 1)
        } catch {
          // Knowledge item is already saved; operator can still resolve manually if needed.
        }
      }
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

  function createKnowledgeFromFeedback(item, { fromGap = false } = {}) {
    setModalError('')
    setEditing({
      ...(fromGap && item.message_id ? { _gapMessageId: item.message_id } : {}),
      title: String(item.question || '').slice(0, 120),
      question: item.question || '',
      answer: item.comment ? `Ghi chú cần cập nhật: ${item.comment}\n\n${item.answer || ''}` : (item.answer || ''),
      source_url: item.sources?.[0]?.url || '',
      source_title: item.sources?.[0]?.title || '',
      status: 'needs_confirmation',
      published: false,
    })
  }

  function resolveGap(messageId, resolution) {
    return mutate(`gaps/${messageId}/resolve`, {
      method: 'POST',
      body: { resolution },
      message: resolution === 'resolved'
        ? 'Đã đánh dấu khoảng trống tri thức là đã xử lý.'
        : 'Đã bỏ qua câu hỏi ngoài phạm vi khỏi hàng đợi.',
    })
  }

  function reopenGap(messageId) {
    return mutate(`gaps/${messageId}/resolve`, {
      method: 'DELETE',
      message: 'Đã mở lại khoảng trống tri thức vào hàng đợi rà soát.',
    })
  }

  const knowledge = Array.isArray(rows) && tab === 'knowledge'
    ? rows.filter(row => (filter === 'all' || (filter === 'draft' ? !row.published : row.status === filter)) && `${row.title} ${row.question} ${row.category}`.toLocaleLowerCase('vi').includes(search.toLocaleLowerCase('vi')))
    : []
  const filteredUsers = Array.isArray(rows) && tab === 'users'
    ? rows.filter(row => {
      if (userFilter === 'admin' && row.role !== 'admin') return false
      if (userFilter === 'reader' && row.role !== 'reader') return false
      if (userFilter === 'active' && !row.active) return false
      if (userFilter === 'inactive' && row.active) return false
      const needle = userSearch.trim().toLocaleLowerCase('vi')
      if (!needle) return true
      return `${row.name} ${row.email}`.toLocaleLowerCase('vi').includes(needle)
    })
    : []
  const currentMeta = TAB_META[tab] || { title: tabs.find(item => item.id === tab)?.label || 'Quản trị', description: '' }

  return (
    <div className="content-page admin-page">
      <div className="page-heading admin-page-heading">
        <span className="eyebrow">CỔNG THEO DÕI & QUẢN TRỊ DỰ ÁN</span>
        <h1>{currentMeta.title}</h1>
        <p>{currentMeta.description}</p>
      </div>
      {!controlled && (
        <div className="admin-tabs" role="tablist" aria-label="Chức năng quản trị" onKeyDown={moveTab}>
          {tabs.map(item => (
            <button key={item.id} role="tab" id={`tab-${item.id}`} tabIndex={tab === item.id ? 0 : -1} aria-controls={`panel-${item.id}`} aria-selected={tab === item.id} onClick={() => selectTab(item.id)}>
              {item.label}
            </button>
          ))}
        </div>
      )}
      <ErrorNotice>{error}</ErrorNotice>
      {notice && <div className="notice success-notice" role="status"><Icon name="check" /><span>{notice}</span></div>}
      <section id={`panel-${tab}`} role={controlled ? undefined : 'tabpanel'} aria-labelledby={controlled ? undefined : `tab-${tab}`}>
        <div className="section-heading">
          <h2>{tabs.find(item => item.id === tab)?.label || 'Quản trị'}</h2>
          <div className="inline-actions">
            <button className="secondary" onClick={() => setVersion(current => current + 1)} disabled={loading || busy}><Icon name="refresh" size={16} />Làm mới</button>
            {tab === 'knowledge' && <button className="primary" onClick={() => { setModalError(''); setEditing({}) }} disabled={busy}><Icon name="plus" size={16} />Thêm tri thức</button>}
          </div>
        </div>
        {tab === 'books' && <BookAdmin rows={rows} busy={busy || loading} error={error} modalError={modalError} clearModalError={clearModalError} query={bookQuery} onQuery={setBookQuery} onMutate={mutate} />}
        {tab === 'renewals' && <RenewalAdmin rows={rows} busy={busy} error={error} modalError={modalError} clearModalError={clearModalError} onMutate={mutate} />}
        {tab === 'feedback' && <FeedbackAdmin rows={rows} loading={loading} query={feedbackQuery} onQuery={setFeedbackQuery} onCreateKnowledge={createKnowledgeFromFeedback} />}
        {tab === 'gaps' && (
          <KnowledgeGapAdmin
            rows={rows}
            loading={loading}
            busy={busy}
            query={gapQuery}
            onQuery={setGapQuery}
            onCreateKnowledge={item => createKnowledgeFromFeedback(item, { fromGap: true })}
            onResolveGap={resolveGap}
            onReopenGap={reopenGap}
          />
        )}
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
                      <small>
                        {displayDate(row.created_at)}
                        {row.imported !== undefined
                          ? ` · ${row.imported} bản nháp`
                          : row.pages_count !== undefined
                            ? ` · ${row.pages_count} trang`
                            : ''}
                      </small>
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
                {rows.length ? rows.map(row => {
                  const branchName = formatBranch(row.branch)
                  return (
                  <article className="panel job-card" key={row.id}>
                    <div>
                      <h3>{branchName} · {weekdays[row.weekday] || row.weekday}</h3>
                      <p>{row.closed ? <Status value="closed" /> : `${row.opens} – ${row.closes}`} · {displayDate(row.valid_from)} đến {displayDate(row.valid_until)}</p>
                      <small>{row.note} · Xác minh: {row.verified_by}</small>
                      <ExternalLink className="text-button" href={row.source_url}>{row.source_title || 'Nguồn lịch phục vụ'}<Icon name="link" size={14} /></ExternalLink>
                    </div>
                    <button className="icon-button destructive-text" aria-label={`Xóa lịch ${branchName} ${weekdays[row.weekday]}`} onClick={() => { setModalError(''); setRemoving({ path: `schedules/${row.id}`, title: `${branchName} · ${weekdays[row.weekday]}`, kind: 'schedule' }) }}>
                      <Icon name="trash" size={18} />
                    </button>
                  </article>
                  )
                }) : <Empty icon="clock" title="Chưa có lịch đã xác minh">Thêm lịch khi có nguồn đối chiếu và thời gian hiệu lực cụ thể.</Empty>}
              </div>
            )}
          </>
        )}
        {tab === 'users' && Array.isArray(rows) && (
          <>
            <div className="filter-row">
              <label className="input-with-icon">
                <Icon name="search" />
                <input
                  aria-label="Tìm tài khoản người dùng"
                  value={userSearch}
                  onChange={event => setUserSearch(event.target.value)}
                  placeholder="Tìm theo tên hoặc email…"
                />
              </label>
              <select aria-label="Lọc vai trò hoặc trạng thái tài khoản" value={userFilter} onChange={event => setUserFilter(event.target.value)}>
                <option value="all">Tất cả tài khoản ({rows.length})</option>
                <option value="admin">Quản trị viên ({rows.filter(r => r.role === 'admin').length})</option>
                <option value="reader">Bạn đọc ({rows.filter(r => r.role === 'reader').length})</option>
                <option value="active">Đang hoạt động ({rows.filter(r => r.active).length})</option>
                <option value="inactive">Đã khóa ({rows.filter(r => !r.active).length})</option>
              </select>
            </div>
            <div className="panel table-wrap">
              <table>
                <caption className="sr-only">Danh sách tài khoản người dùng</caption>
                <thead><tr><th scope="col">Tài khoản</th><th scope="col">Vai trò</th><th scope="col">Ngày tạo</th><th scope="col">Trạng thái</th><th scope="col">Thao tác</th></tr></thead>
                <tbody>
                  {filteredUsers.map(row => (
                    <tr key={row.id}>
                      <td><strong>{row.name}</strong><small className="block">{row.email}</small></td>
                      <td><span className={`badge ${row.role === 'admin' ? 'info' : ''}`}>{row.role === 'admin' ? 'Quản trị viên' : 'Bạn đọc'}</span></td>
                      <td>{row.created_at ? displayDate(row.created_at) : '—'}</td>
                      <td><span className={`badge ${row.active ? 'success' : 'warning'}`}>{row.active ? 'Hoạt động' : 'Đã khóa'}</span></td>
                      <td><button className="secondary" disabled={busy || row.id === user.id} onClick={() => mutate(`users/${row.id}`, { method: 'PATCH', body: { active: !row.active }, message: row.active ? 'Đã khóa tài khoản và thu hồi phiên truy cập.' : 'Đã mở lại tài khoản.' })}>{row.id === user.id ? 'Tài khoản của bạn' : row.active ? 'Khóa tài khoản' : 'Mở khóa'}</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!filteredUsers.length && <Empty icon="user" title="Không có tài khoản phù hợp">Thay đổi từ khóa hoặc bộ lọc để xem tài khoản.</Empty>}
            </div>
          </>
        )}
        {tab === 'circulation' && <CirculationAdmin />}
        {tab === 'status' && rows && (
          <SystemOverview
            rows={rows}
            busy={busy}
            onNavigateTab={selectTab}
            onReindex={() => mutate('reindex', { message: 'Đã yêu cầu cập nhật chỉ mục. Xem trạng thái hệ thống để kiểm tra kết quả.' })}
          />
        )}
        {tab !== 'circulation' && !rows && !error && <div className="loading-state" role="status">Đang tải dữ liệu quản trị…</div>}
      </section>
      {editing && (
        <Modal title={editing.id ? 'Chỉnh sửa tri thức' : 'Thêm mục tri thức'} onClose={() => { if (!busy) { setModalError(''); setEditing(null) } }}>
          <form className="stack" key={editing.id ?? 'new'} onSubmit={saveKnowledge}>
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
