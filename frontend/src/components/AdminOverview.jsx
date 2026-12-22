import './overview.css'
import { useEffect, useRef, useState } from 'react'
import { api, downloadApiFile } from '../services/chatApi.js'
import { downloadBlob, localTodayIso } from '../utils/download.js'
import { displayDate, displayTime, Empty, ErrorNotice, ExternalLink, Field, Icon, Notice } from './UI.jsx'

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

const AUDIT_ACTION_LABELS = {
  'knowledge.submit': 'Gửi duyệt tri thức',
  'knowledge.approve': 'Duyệt và xuất bản tri thức',
  'knowledge.return': 'Trả lại bản nháp',
  'knowledge.restore': 'Khôi phục phiên bản tri thức',
  'knowledge.undo': 'Hoàn tác lô tri thức',
  'book.undo': 'Hoàn tác lô tài liệu',
  'knowledge.create': 'Tạo tri thức',
  'knowledge.update': 'Cập nhật tri thức',
  'knowledge.delete': 'Xóa tri thức',
  'knowledge.import': 'Nhập hàng loạt tri thức',
  'knowledge.bulk.publish': 'Xuất bản tri thức',
  'knowledge.bulk.unpublish': 'Gỡ xuất bản tri thức',
  'knowledge.bulk.delete': 'Xóa hàng loạt tri thức',
  'book.create': 'Tạo biểu ghi tài liệu',
  'book.update': 'Cập nhật tài liệu',
  'book.delete': 'Xóa tài liệu',
  'book.import': 'Nhập danh mục tài liệu',
  'book.bulk.publish': 'Xuất bản tài liệu',
  'book.bulk.unpublish': 'Gỡ xuất bản tài liệu',
  'book.bulk.delete': 'Xóa hàng loạt tài liệu',
  'book.indexing.approve': 'Duyệt gợi ý biên mục',
  'schedule.create': 'Thêm lịch phục vụ',
  'schedule.bulk.create': 'Thêm nhanh nhiều lịch phục vụ',
  'schedule.update': 'Sửa lịch phục vụ',
  'schedule.delete': 'Xóa lịch phục vụ',
  'crawl.start': 'Tạo tác vụ thu thập',
  'user.create': 'Tạo tài khoản mới',
  'user.active': 'Đổi trạng thái tài khoản',
  'user.role': 'Thay đổi vai trò phân quyền',
  'renewal.reconcile': 'Đối soát gia hạn',
  'gap.resolved': 'Đã xử lý khoảng trống tri thức',
  'gap.dismissed': 'Bỏ qua khoảng trống tri thức',
  'gap.reopen': 'Mở lại khoảng trống tri thức',
  'system.backup': 'Tải bản sao lưu CSDL',
  'sync.dspace.apply': 'Áp dụng đối soát DSpace',
  'sync.dspace.collect': 'Thu thập cập nhật DSpace',
  'sync.opac.apply': 'Nhập gói danh mục OPAC',
  'sync.opac.cache_clear': 'Xóa bộ đệm tồn kho OPAC',
  'book.opac_import': 'Nhập danh mục OPAC (CLI)',
  'book.dspace_reconcile': 'Đối soát DSpace (CLI)',
  'outbox.process': 'Xử lý hàng đợi Outbox',
  'outbox.retry': 'Thử lại sự kiện Outbox lỗi',
  'outbox.reconcile': 'Đối soát PostgreSQL với Qdrant',
}

const NAMESPACE_LABELS = {
  knowledge: 'Kho tri thức',
  books: 'Danh mục sách',
}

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
    const match = slug.match(/^uth-(minilm|e5small)-(.+)$/i)
    if (match) {
      const suffix = match[2]
      return `UTH ${match[1].toLowerCase() === 'e5small' ? 'E5-small' : 'MiniLM'} (${suffix.length > 12 ? suffix.slice(0, 8) : suffix})`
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

function AIDiagnostics({ busy }) {
  const [pending, setPending] = useState('')
  const [error, setError] = useState('')
  const [model, setModel] = useState(null)
  const [showModelRaw, setShowModelRaw] = useState(false)
  const [query, setQuery] = useState('')
  const [compare, setCompare] = useState(false)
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
      const body = { query: query.trim() }
      if (compare) body.compare = true
      const data = await api('/admin/retrieval', { method: 'POST', body })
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
        <label className="checkbox-field">
          <input type="checkbox" checked={compare} disabled={Boolean(pending)}
            onChange={e => { setCompare(e.target.checked); setRetrieval(null) }} />
          <span>So sánh với BM25 toàn văn</span>
        </label>
        <button className="primary fit" disabled={busy || Boolean(pending) || !query.trim()}>
          {pending === 'retrieval' ? 'Đang truy xuất…' : 'Kiểm tra truy xuất'}
        </button>
        {retrieval && (
          <div className="stack retrieval-results" aria-live="polite">
            <p className="subtle">Phương thức: {retrieval.method}</p>
            {retrieval.degraded && <Notice>Truy xuất đang dùng chế độ dự phòng.</Notice>}
            {retrieval.baseline && (
              <section className="retrieval-card">
                <h4>Ba kết quả đầu của BM25</h4>
                <p className="subtle">Tìm trong câu hỏi, tên gọi khác, từ khóa và câu trả lời. Danh sách này chỉ dùng để đối chiếu.</p>
                {!retrieval.baseline.length && <p>Không có từ trùng khớp.</p>}
                <ol>{retrieval.baseline.map(item => {
                  const rank = retrieval.sources.findIndex(source => source.id === item.id)
                  return <li key={item.id}>
                    <strong>{item.question}</strong>
                    <p>{rank < 0 ? 'Ngoài nhóm nguồn được chọn' : 'Hệ thống chọn ở vị trí ' + (rank + 1)}</p>
                    <ExternalLink href={item.source_url} fallback={<span className="subtle">Nguồn #{item.id}</span>}>Xem nguồn #{item.id}</ExternalLink>
                  </li>
                })}</ol>
                <h4>Nguồn hệ thống chọn bên dưới</h4>
                {retrieval.combined && <>
                  <p>Thứ hạng kết hợp · {retrieval.combined.ids.map(id=>'#'+id).join(' → ') || 'Không có nguồn'}</p>
                  <ol>{retrieval.combined.coverage.map((part, i) => (
                    <li key={i}>{part.part} — {part.ambiguous
                      ? 'Nhiều nguồn khớp ngang nhau. Cần đối chiếu trước khi trả lời.'
                      : part.question ? 'Khớp từ khóa với #' + part.id + ' · ' + part.question
                        : 'Chưa đủ từ khóa đối chiếu'}</li>
                  ))}</ol>
                  {retrieval.combined.overflow && <p>Chỉ phân tích bốn ý đầu. Hãy chia nhỏ câu hỏi.</p>}
                </>}
              </section>
            )}
            {retrieval.sources.length ? retrieval.sources.map(source => (
              <article className="retrieval-card" key={source.id}>
                <h4>{source.question}</h4>
                <small className="block subtle">Đối chiếu: {displayDate(source.checked_at)} · Điểm truy xuất: {source.score}</small>
                {(source.excerpts || []).map((excerpt, index) => <p key={index}>{excerpt}</p>)}
                <ExternalLink className="text-button" href={source.source_url} fallback={<span className="subtle">Nguồn: {source.question}</span>}>Nguồn: {source.question}</ExternalLink>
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
    <article className="panel work-trend">
      <div className="inline-actions space-between">
        <h3>Trả lời của chatbot · 7 ngày</h3>
        <small className="subtle">{sumTotal.toLocaleString('vi-VN')} lượt</small>
      </div>
      {sumTotal === 0 && <p className="subtle">Chưa ghi nhận lượt trả lời trong giai đoạn này.</p>}
      <div className="trend-chart" role="list" aria-label="Xu hướng câu hỏi 7 ngày gần nhất">
        {trend.map(item => {
          const total = Number(item.total || 0)
          const resolved = Number(item.resolved || 0)
          const unresolved = Number(item.unresolved || 0)
          const totalPct = total > 0 ? (total / maxTotal) * 100 : 0
          const caveated = Number(item.caveated || 0)
          const missing = Math.max(0, unresolved - caveated)
          const share = count => `${total > 0 ? (count / total) * 100 : 0}%`
          const shortDate = typeof item.date === 'string' && item.date.length >= 10
            ? `${item.date.slice(8, 10)}/${item.date.slice(5, 7)}`
            : item.date
          return (
            <div
              className="trend-col"
              role="listitem"
              key={item.date}
              title={`${shortDate}: ${total} lượt (${resolved} trọn vẹn, ${caveated} kèm lưu ý, ${missing} chưa trả lời được)`}
            >
              <span className="trend-count">{total.toLocaleString('vi-VN')}</span>
              <div className="trend-track" aria-hidden="true">
                {total > 0 && (
                  <div className="trend-bar-stack" style={{ height: `${totalPct}%` }}>
                    {missing > 0 && <div className="trend-bar-unresolved" style={{ height: share(missing) }} />}
                    {caveated > 0 && <div className="trend-bar-caveated" style={{ height: share(caveated) }} />}
                    {resolved > 0 && <div className="trend-bar-resolved" style={{ height: share(resolved) }} />}
                  </div>
                )}
              </div>
              <span className="trend-label">{shortDate}</span>
            </div>
          )
        })}
      </div>
      <div className="trend-legend">
        <span><i className="legend-dot legend-resolved" aria-hidden="true" />Trả lời trọn vẹn</span>
        <span><i className="legend-dot legend-caveated" aria-hidden="true" />Kèm lưu ý hỏi lại thủ thư</span>
        <span><i className="legend-dot legend-unresolved" aria-hidden="true" />Chưa trả lời được</span>
      </div>
      <details>
        <summary>Xem số liệu từng ngày</summary>
        <table>
          <caption className="sr-only">Số lượt trả lời theo ngày UTC</caption>
          <thead><tr><th scope="col">Ngày</th><th scope="col">Tổng</th><th scope="col">Trọn vẹn</th><th scope="col">Kèm lưu ý</th><th scope="col">Chưa được</th></tr></thead>
          <tbody>{trend.map(day => <tr key={day.date}>
            <th scope="row">{day.date.slice(8)}/{day.date.slice(5, 7)}</th>
            <td>{day.total}</td><td>{day.resolved}</td><td>{day.caveated || 0}</td><td>{Math.max(0, day.unresolved - (day.caveated || 0))}</td>
          </tr>)}</tbody>
        </table>
      </details>
    </article>
  )
}

function downloadStatusSnapshot(rows) {
  if (!rows) return
  const stamp = new Date().toISOString().slice(0, 10)
  downloadBlob(
    new Blob([JSON.stringify(rows, null, 2)], { type: 'application/json;charset=utf-8' }),
    `uth-library-status-${stamp}.json`,
  )
}

async function exportReport(rows) {
  const chat = rows.overview.chatbot
  const { report } = await import('../utils/report.js')
  report([['Chỉ số','Giá trị'],['Người dùng',rows.counts?.users],['Sách',rows.counts?.books],
    ['Phản hồi tốt',chat.feedback_positive],['Phản hồi chưa tốt',chat.feedback_negative],
    ['Tỷ lệ dự phòng (%)',chat.fallback_rate_pct],['Tỷ lệ giải quyết (%)',chat.resolution_rate_pct],
    ['HTTP p50 (ms)',rows.runtime?.p50_latency_ms],['HTTP p95 (ms)',rows.runtime?.p95_latency_ms],
    [],['Ngày','Tổng','Đã giải quyết','Cần xử lý'],
    ...(chat.daily_trend || []).map(t=>[t.date,t.total,t.resolved,t.unresolved])], 'bao-cao-thu-vien')
}

function downloadTrendCsv(rows) {
  const trend = rows?.overview?.chatbot?.daily_trend
  if (!Array.isArray(trend) || !trend.length) return
  const stamp = new Date().toISOString().slice(0, 10)
  const header = 'date,total,resolved,unresolved'
  const body = trend.map(item => `${item.date},${Number(item.total || 0)},${Number(item.resolved || 0)},${Number(item.unresolved || 0)}`).join('\n')
  downloadBlob(
    new Blob([`\uFEFF${header}\n${body}\n`], { type: 'text/csv;charset=utf-8' }),
    `uth-library-trend-${stamp}.csv`,
  )
}

function useRuntime(snapshot) {
  const [sample, setSample] = useState(null)
  useEffect(() => {
    if (!snapshot) return
    let timer
    let pending = false
    let due = Date.now() + 15000
    const controller = new AbortController()
    const poll = async () => {
      if (pending || document.hidden || controller.signal.aborted) return
      pending = true
      try {
        const data = await api('/admin/runtime', { signal: controller.signal })
        if (!controller.signal.aborted) setSample({ snapshot, data, time: new Date() })
      } catch {
        if (!controller.signal.aborted) setSample(prev => ({
          ...(prev?.snapshot === snapshot ? prev : {}), snapshot, stale: true,
        }))
      } finally {
        pending = false
        due = Date.now() + 15000
        schedule()
      }
    }
    function schedule() {
      clearTimeout(timer)
      if (!document.hidden && !pending && !controller.signal.aborted) {
        timer = setTimeout(poll, Math.max(0, due - Date.now()))
      }
    }
    schedule()
    document.addEventListener('visibilitychange', schedule)
    return () => {
      document.removeEventListener('visibilitychange', schedule)
      clearTimeout(timer)
      controller.abort()
    }
  }, [snapshot])
  return sample?.snapshot === snapshot ? sample : null
}

function formatNodeLabel(name) {
  if (name === 'instabox') return 'Máy chủ'
  return String(name || 'Máy chủ')
}

function TechnicalSnapshot({ data }) {
  const [open, setOpen] = useState(false)
  return (
    <details className="json-disclosure" onToggle={event => setOpen(event.currentTarget.open)}>
      <summary>Xem dữ liệu kỹ thuật (JSON)</summary>
      {open && <pre className="status-json">{JSON.stringify(data, null, 2)}</pre>}
    </details>
  )
}

export default function AdminOverview({ rows, busy, onReindex, onNavigateTab, circulationEnabled = true }) {
  const [reportError, setReportError] = useState('')
  const [reportBusy, setReportBusy] = useState(false)
  const [backupBusy, setBackupBusy] = useState(false)
  const [backupError, setBackupError] = useState('')
  const [backupNotice, setBackupNotice] = useState('')
  const [outboxBusy, setOutboxBusy] = useState('')
  const [outboxError, setOutboxError] = useState('')
  const [outboxNotice, setOutboxNotice] = useState('')
  const [outboxOverride, setOutboxOverride] = useState(null)
  const mounted = useRef(true)
  const outboxPending = useRef(false)
  const backupPending = useRef(false)

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  const counts = rows?.counts
  const vectors = rows?.vectors
  const sample = useRuntime(rows?.runtime)
  const runtime = rows?.runtime && { ...rows.runtime, ...sample?.data }
  const database = (sample?.data?.database && rows?.database)
    ? { ...rows.database, ...sample.data.database }
    : (sample?.data?.database || rows?.database)
  const isPostgres = database?.engine === 'postgresql'
  const isSqlite = database?.engine === 'sqlite'
  const runtimeOutboxNewer = Boolean(
    outboxOverride
    && sample?.time
    && !sample?.stale
    && sample?.data?.database?.outbox
    && sample.time.getTime() > outboxOverride.at,
  )
  const outbox = (outboxOverride?.snapshot === rows && !runtimeOutboxNewer)
    ? outboxOverride.data
    : (database?.outbox || null)
  const retrieval = sample?.data?.retrieval || rows?.retrieval || null
  const schemaVersion = runtime?.schema_version ?? database?.schema_version
  const resources = runtime?.resources
  const gib = bytes => (bytes / 1073741824).toLocaleString('vi-VN', { maximumFractionDigits: 1 })
  const llm = rows?.llm
  const overview = rows?.overview
  const audit = Array.isArray(rows?.audit) ? rows.audit : []

  const positive = overview?.chatbot?.feedback_positive ?? 0
  const negative = overview?.chatbot?.feedback_negative ?? 0
  const weekly = overview?.chatbot?.weekly_quality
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
      sub: rows.drafts > 0 ? 'Cần duyệt trước khi công bố' : 'Không có bản nháp tồn',
      target: 'knowledge',
    },
    counts?.users !== undefined && {
      label: 'Tổng tài khoản',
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
  const circulation = rows?.circulation
  const channels = rows?.channels || {}
  const activeChannels = [
    channels.messenger && 'Messenger',
    channels.zalo && (channels.zalo_auto_refresh ? 'Zalo OA (tự làm mới token)' : 'Zalo OA'),
  ].filter(Boolean)
  const partialMissing = [
    ...(Array.isArray(channels.messenger_missing) && channels.messenger_missing.length > 0 && channels.messenger_missing.length < 5
      ? channels.messenger_missing
      : []),
    ...(Array.isArray(channels.zalo_missing) && channels.zalo_missing.length > 0 && channels.zalo_missing.length < 4
      ? channels.zalo_missing
      : []),
  ]
  const channelEvents = channels.events
  const channelIssues = Number(channelEvents?.failed || 0) + Number(channelEvents?.uncertain || 0)
  const channelEventSummary = channelEvents && Number(channelEvents.total || 0) > 0
    ? ` · ${Number(channelEvents.sent || 0).toLocaleString('vi-VN')} đã gửi${channelIssues > 0 ? ` · ${channelIssues} lỗi/đối soát` : ''}`
    : ''
  const showDemoTile = rows?.demo_reservations === true
    || (rows?.demo_reservations !== undefined && !circulation?.enabled)

  const healthItems = [
    ...(isPostgres ? [{
      label: 'Cơ sở dữ liệu PostgreSQL',
      tone: database.healthy === false ? 'warning' : 'success',
      status: database.healthy === false ? 'Gián đoạn' : 'Hoạt động',
      detail: database.pool
        ? `Pool ${database.pool.in_use}/${database.pool.size} (tối đa ${database.pool.max})${database.pool.waiting > 0 ? ` · ${database.pool.waiting} đang chờ` : ''}${database.latency?.sample_window > 0 ? ` · p95 ${database.latency.p95_ms} ms` : ''}`
        : (database.search_engine || 'PostgreSQL FTS + GIN + pg_trgm'),
    }] : isSqlite ? [{
      label: 'Cơ sở dữ liệu SQLite',
      tone: 'success',
      status: 'Hoạt động',
      detail: runtime?.fts5_available ? 'WAL · FTS5 sẵn sàng' : 'SQLite cục bộ',
    }] : []),
    ...((database?.nodes || []).filter(node => node.name !== 'laptop').map(node => ({
      label: formatNodeLabel(node.name) + (node.name === database.node ? ' · Đang phục vụ' : ''),
      tone: node.online ? 'success' : 'warning',
      status: node.online ? 'Đã kết nối' : 'Chưa có tín hiệu',
      detail: node.age == null ? 'Chưa ghi nhận kết nối' : `Lần cuối cách đây ${node.age} giây · PostgreSQL trực tiếp`,
    }))),
    ...(rows?.ha?.nodes || []).filter(node => node.name !== 'laptop').map(node => ({
      label: formatNodeLabel(node.name) + (node.name === rows.ha.node ? ' · Đang phục vụ' : ''),
      tone: node.online && node.revision === rows.ha.revision ? 'success' : 'warning',
      status: node.online ? 'Đã kết nối' : 'Chưa có tín hiệu',
      detail: node.age == null ? 'Chưa ghi nhận kết nối' : `Lần cuối cách đây ${node.age} giây · Phiên bản dữ liệu ${node.revision}/${rows.ha.revision}`,
    })),
    vectors !== undefined && {
      label: 'Tìm kiếm ngữ nghĩa (Qdrant)',
      tone: vectors?.configured ? (vectors.ready ? 'success' : 'warning') : '',
      status: vectors?.configured ? (vectors.ready ? 'Hoạt động' : 'Đang đồng bộ') : 'Đang tắt',
      detail: vectors?.configured
        ? `${totalPoints > 0 ? `${totalPoints.toLocaleString('vi-VN')} đoạn vectơ` : 'Đang khởi tạo'}${quantization?.label ? ` · ${quantization.label}` : ''}`
        : 'Đang dùng tìm kiếm từ khóa trực tiếp',
    },
    {
      label: 'Mô hình AI (LLM)',
      tone: llm?.degraded ? 'warning' : llm?.configured ? 'success' : '',
      status: llm?.degraded ? 'Đang dự phòng' : llm?.configured ? 'Hoạt động' : 'Đang tắt',
      detail: llm?.degraded
        ? `Đang dự phòng (${llm.degraded_reason || 'ngắt mạch'})`
        : llm?.configured
          ? `${llm.provider || 'ollama'} · ${llm.model || 'mặc định'}${warmupLabel ? ` · ${warmupLabel}` : ''}`
          : 'Chưa cấu hình (chỉ dùng FAQ / tra cứu)',
    },
    rows?.speech !== undefined && {
      label: 'Giọng đọc tiếng Việt (Piper TTS)',
      tone: rows.speech?.configured ? 'success' : '',
      status: rows.speech?.configured ? 'Hoạt động' : 'Trình duyệt',
      detail: rows.speech?.configured ? 'Sẵn sàng trên máy chủ' : 'Chưa cấu hình (dùng giọng trình duyệt)',
    },
    rows?.ocr !== undefined && {
      label: 'OCR tài liệu scan (PDF)',
      tone: rows.ocr?.configured ? (rows.ocr.vietnamese_ready ? 'success' : 'warning') : '',
      status: rows.ocr?.configured ? (rows.ocr.vietnamese_ready ? 'Hoạt động' : 'Thiếu tiếng Việt') : 'Chưa bật',
      detail: rows.ocr?.detail || (rows.ocr?.configured ? `Động cơ: ${rows.ocr.engine}` : 'Chưa cài Tesseract trên máy chủ'),
    },
    circulation !== undefined && {
      label: 'Mượn trả tài liệu giấy',
      tone: circulation.enabled ? 'success' : '',
      status: circulation.enabled ? 'Hoạt động' : 'Đang tắt',
      detail: circulation.enabled
        ? `Kho trên website · ${Number(circulation.checked_out || 0)} đang mượn · ${Number(circulation.reserved || 0)} chờ nhận${Number(circulation.overdue || 0) > 0 ? ` · ${Number(circulation.overdue)} quá hạn` : ''}`
        : 'Đang tắt (ENABLE_CIRCULATION=false)',
    },
    showDemoTile && {
      label: 'Thư viện mẫu',
      tone: rows.demo_reservations ? 'info' : '',
      status: rows.demo_reservations ? 'Đang bật' : 'Đang tắt',
      detail: rows.demo_reservations
        ? 'Đang bật (cô lập danh mục thật)'
        : 'Chế độ mô phỏng cũ đang tắt',
    },
    {
      label: 'Cầu nối lưu thông LIC',
      tone: rows?.library?.configured ? 'success' : '',
      status: rows?.library?.configured ? 'Hoạt động' : 'Chờ API trường',
      detail: rows?.library?.configured
        ? 'Đã kết nối API lưu thông trường'
        : circulation?.enabled
          ? 'Chưa kết nối API trường · Đang dùng mượn trả tích hợp'
          : 'Chờ cấp API từ LIC',
    },
    {
      label: 'Kênh Messenger / Zalo',
      tone: partialMissing.length > 0
        ? 'warning'
        : activeChannels.length > 0
          ? (channelIssues > 0 ? 'warning' : 'success')
          : '',
      status: partialMissing.length > 0
        ? 'Thiếu cấu hình'
        : activeChannels.length > 0
          ? (channelIssues > 0 ? 'Cần kiểm tra' : 'Hoạt động')
          : 'Chưa cấu hình',
      detail: partialMissing.length > 0
        ? `Thiếu biến: ${partialMissing.slice(0, 3).join(', ')}${partialMissing.length > 3 ? ` (+${partialMissing.length - 3})` : ''}`
        : activeChannels.length > 0
          ? `${activeChannels.join(', ')}${channelEventSummary}`
          : 'Chờ cấu hình OA / Page (.env)',
    },
  ].filter(Boolean)

  const openGapCount = overview?.chatbot?.open_gaps ?? overview?.chatbot?.unresolved_messages ?? 0
  const expiring = overview?.expiring
  const expiringTotal = (expiring?.expired_total ?? 0) + (expiring?.expiring_total ?? 0)

  async function handleOutboxAction(action) {
    if (outboxPending.current) return
    outboxPending.current = true
    setOutboxBusy(action)
    setOutboxError('')
    setOutboxNotice('')
    try {
      const data = await api(`/admin/outbox/${action}`, { method: 'POST' })
      if (!mounted.current) return
      if (data?.outbox) setOutboxOverride({ snapshot: rows, at: Date.now(), data: data.outbox })
      if (action === 'process') {
        const s = data?.stats || {}
        setOutboxNotice(`Đã xử lý ${s.claimed ?? 0} sự kiện Outbox (${s.succeeded ?? 0} thành công, ${s.deferred ?? 0} hoãn thử lại, ${s.failed ?? 0} lỗi).`)
      } else if (action === 'retry') {
        setOutboxNotice(`Đã đưa ${data?.requeued ?? 0} sự kiện lỗi trở lại hàng đợi chờ xử lý.`)
      } else if (data?.report && typeof data.report === 'object') {
        const entries = Object.values(data.report)
        const enqueued = entries.reduce((sum, item) => sum + Number(item?.missing_enqueued ?? item?.missing ?? 0), 0)
        const deleted = entries.reduce((sum, item) => sum + Number(item?.orphans_deleted ?? item?.orphans ?? 0), 0)
        setOutboxNotice(
          enqueued === 0 && deleted === 0
            ? 'Đã đối soát PostgreSQL với Qdrant: không phát hiện sai lệch.'
            : `Đã đối soát PostgreSQL với Qdrant: xếp hàng lại ${enqueued} mục thiếu, gỡ ${deleted} điểm dư thừa.`,
        )
      } else {
        setOutboxNotice('Đã hoàn tất đối soát PostgreSQL với Qdrant.')
      }
    } catch (err) {
      if (mounted.current) setOutboxError(err.message)
    } finally {
      outboxPending.current = false
      if (mounted.current) setOutboxBusy('')
    }
  }

  async function handleDatabaseBackup() {
    if (!isSqlite || backupPending.current) return
    backupPending.current = true
    setBackupBusy(true)
    setBackupError('')
    setBackupNotice('')
    try {
      const filename = await downloadApiFile(
        '/admin/backup',
        `uth-library-backup-${localTodayIso()}.sqlite3`,
        { method: 'POST' },
      )
      if (!mounted.current) return
      setBackupNotice(`Đã tải bản sao lưu nhất quán (${filename}). Phiên đăng nhập hiện hành đã được loại bỏ khỏi tệp sao lưu.`)
    } catch (err) {
      if (mounted.current) setBackupError(err.message)
    } finally {
      backupPending.current = false
      if (mounted.current) setBackupBusy(false)
    }
  }

  const queue = [
    circulationEnabled && ['circulation', 'Phiếu mượn quá hạn', overview?.operations?.circulation_overdue, 'loans'],
    ['renewals', 'Gia hạn chờ xử lý', overview?.operations?.renewals_pending, 'clock'],
    ['knowledge', 'Tri thức cần xác minh', overview?.knowledge?.needs_confirmation, 'book'],
    ['gaps', 'Câu hỏi cần bổ sung', overview?.chatbot?.open_gaps, 'chat'],
    ['jobs', 'Tác vụ thu thập lỗi', overview?.operations?.jobs_failed, 'refresh'],
  ].filter(item => item && Number.isFinite(item[2]))
  const trend = overview?.chatbot?.daily_trend
  const hasTrend = Array.isArray(trend) && trend.length > 0
  const reportData = { ...rows, runtime, database: database && { ...database, outbox }, retrieval }

  function jump(id) {
    const target = document.getElementById(id)
    target?.focus({ preventScroll: true })
    target?.scrollIntoView?.({ block: 'start' })
  }

  return (
    <div className="uth-overview">
      {llm?.degraded && (
        <Notice>
          Mô hình AI đang tạm chuyển sang chế độ dự phòng có nguồn ({llm.degraded_reason || 'ngắt mạch bảo vệ'}). Câu hỏi vẫn được trả lời từ kho tri thức đã duyệt.
        </Notice>
      )}
      {expiringTotal > 0 && (
        <section className="panel expiring-banner" aria-label="Cảnh báo hiệu lực tri thức và lịch phục vụ">
          <div className="expiring-banner-copy">
            <strong>Cảnh báo hiệu lực dữ liệu thư viện</strong>
            <p className="subtle">
              {[
                expiring?.knowledge_expired > 0 && `${expiring.knowledge_expired} mục tri thức đã hết hiệu lực`,
                expiring?.knowledge_expiring > 0 && `${expiring.knowledge_expiring} mục tri thức sắp hết hạn (≤14 ngày)`,
                expiring?.schedules_expired > 0 && `${expiring.schedules_expired} lịch phục vụ đã hết hạn`,
                expiring?.schedules_expiring > 0 && `${expiring.schedules_expiring} lịch phục vụ sắp hết hạn`,
              ].filter(Boolean).join(' · ')}.
            </p>
          </div>
          {onNavigateTab && (
            <div className="inline-actions">
              {(expiring?.knowledge_expired > 0 || expiring?.knowledge_expiring > 0) && (
                <button type="button" className="secondary compact-action" onClick={() => onNavigateTab('knowledge')}>
                  Rà soát Kho tri thức
                </button>
              )}
              {(expiring?.schedules_expired > 0 || expiring?.schedules_expiring > 0) && (
                <button type="button" className="secondary compact-action" onClick={() => onNavigateTab('schedules')}>
                  Cập nhật Lịch phục vụ
                </button>
              )}
            </div>
          )}
        </section>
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
      {(hasTrend || (onNavigateTab && queue.length > 0)) && (
        <section className="work-pulse" aria-label="Theo dõi trong ca">
          <DailyTrendChart trend={trend} />
          {onNavigateTab && queue.length > 0 && (
            <article className="panel work-queue">
              <h3>Việc cần theo dõi</h3>
              {queue.map(([target, label, count, icon]) => (
                <button type="button" key={target} aria-label={label + ' ' + count.toLocaleString('vi-VN')} onClick={() => onNavigateTab(target)}>
                  <Icon name={icon} size={17} />
                  <span>{label}</span>
                  <strong className={count > 0 ? 'pending-count' : ''}>{count.toLocaleString('vi-VN')}</strong>
                  <Icon name="arrow" size={16} />
                </button>
              ))}
            </article>
          )}
        </section>
      )}
      <nav className="work-index" aria-label="Chuyển nhanh trong tổng quan">
        {overview && <button type="button" onClick={() => jump('overview-data')}>Phân tích</button>}
        {(vectors || runtime) && <button type="button" onClick={() => jump('overview-host')}>Máy chủ</button>}
        <button type="button" onClick={() => jump('overview-services')}>Dịch vụ</button>
        <button type="button" onClick={() => jump('overview-ai')}>Kiểm tra AI</button>
        <button type="button" onClick={() => jump('overview-backup')}>Chỉ mục &amp; sao lưu</button>
        <button type="button" onClick={() => jump('overview-exports')}><Icon name="download" size={16} /> Xuất báo cáo</button>
      </nav>
      {overview && (
        <section id="overview-data" tabIndex={-1} className="showcase-grid" aria-label="Phân tích hoạt động và chất lượng dữ liệu dự án">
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
              {overview.chatbot?.citation_rate_pct !== undefined && overview.chatbot?.citation_rate_pct !== null && (
                <div>
                  <dt>Tỷ lệ câu trả lời có nguồn</dt>
                  <dd>{Number(overview.chatbot.citation_rate_pct).toFixed(1)}%</dd>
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
            {weekly && <section className="quality-week">
              <strong>Tỷ lệ tự giải quyết theo tuần</strong>
              {[[weekly.current, '7 ngày gần nhất'], [weekly.previous, '7 ngày trước đó']].map(([period, label]) =>
                <div key={label}>
                  <span>{label} · {period.total ? period.resolved + '/' + period.total + ' lượt (' + period.rate + '%)' : 'Chưa có dữ liệu'}</span>
                  <progress value={period.rate ?? 0} max="100" aria-label={label} />
                </div>)}
              <small>Chỉ tính lượt trả lời không dùng phương án dự phòng. Ngày tính theo UTC, có cả hôm nay.</small>
              {weekly.current.total > weekly.current.resolved && onNavigateTab && <button className="text-button" onClick={() => onNavigateTab('gaps')}>Rà soát câu hỏi chưa giải quyết</button>}
            </section>}
            {overview.reader_demand && <section>
              <h3>Tài liệu nhiều bạn đọc đang lưu</h3>
              <p className="subtle">Tối đa 8 nhan đề công khai có ít nhất 3 người lưu. Số liệu phản ánh tủ sách hiện tại.</p>
              {overview.reader_demand.length ? <ol>{overview.reader_demand.map((row,i)=>
                <li key={i}>{row.title} · <strong>{row.readers} bạn đọc</strong> <meter min="0" max={overview.reader_demand[0].readers} value={row.readers} aria-label={row.title}/></li>
              )}</ol> : <p>Chưa đủ lượt lưu để tổng hợp.</p>}
            </section>}
            <BreakdownBars title="PHÂN BỐ THEO CHẾ ĐỘ XỬ LÝ" entries={overview.chatbot?.by_mode} labels={MODE_LABELS} />
            <BreakdownBars title="PHÂN BỐ THEO TRẠNG THÁI TRẢ LỜI" entries={overview.chatbot?.by_status} labels={STATUS_LABELS} />
            {retrieval && (isPostgres || (retrieval.knowledge?.total ?? 0) > 0 || (retrieval.catalog?.total ?? 0) > 0) && (
              <div className="breakdown-block">
                <div className="inline-actions space-between">
                  <span className="eyebrow">HYBRID SEARCH &amp; DỰ PHÒNG (PHIÊN HIỆN TẠI)</span>
                  {retrieval.hybrid_enabled === false && <span className="badge warning">Hybrid: Tắt</span>}
                </div>
                <dl className="metric-pairs">
                  <div>
                    <dt>Tri thức (Hybrid / Tổng)</dt>
                    <dd>
                      {retrieval.knowledge?.hybrid ?? 0} / {retrieval.knowledge?.total ?? 0}
                      {retrieval.knowledge?.degraded > 0 ? ` · ${retrieval.knowledge.degraded} dự phòng` : ''}
                    </dd>
                  </div>
                  <div>
                    <dt>Danh mục (Hybrid / Tổng)</dt>
                    <dd>
                      {retrieval.catalog?.hybrid ?? 0} / {retrieval.catalog?.total ?? 0}
                      {retrieval.catalog?.degraded > 0 ? ` · ${retrieval.catalog.degraded} dự phòng` : ''}
                    </dd>
                  </div>
                </dl>
              </div>
            )}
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
              {circulationEnabled && overview.operations?.circulation_checked_out !== undefined && (
                <div>
                  <dt>Mượn trả tích hợp</dt>
                  <dd className={(overview.operations?.circulation_overdue ?? 0) > 0 ? 'destructive-text' : ''}>
                    {overview.operations?.circulation_checked_out ?? 0} đang mượn · {overview.operations?.circulation_reserved ?? 0} chờ nhận{(overview.operations?.circulation_overdue ?? 0) > 0 ? ` · ${overview.operations.circulation_overdue} quá hạn` : ''}
                  </dd>
                </div>
              )}
            </dl>
            {overview.knowledge?.review && <details>
              <summary>Rà soát FAQ đã công bố</summary>
              <p>Trùng câu hỏi: {overview.knowledge.review.duplicate} · Thiếu nguồn: {overview.knowledge.review.missing_source} · Quá 365 ngày chưa đối chiếu: {overview.knowledge.review.stale} · Hết hiệu lực: {overview.knowledge.review.expired}</p>
              <ul>{overview.knowledge.review.examples.map(item => (
                <li key={item.id}>#{item.id} {item.question} — {item.reasons.map(key => ({
                  duplicate: 'trùng với #' + item.duplicate_of, missing_source: 'thiếu nguồn',
                  stale: 'cần đối chiếu lại', expired: 'hết hiệu lực',
                })[key]).join(', ')}</li>
              ))}</ul>
            </details>}
            {onNavigateTab && (
              <div className="inline-actions quick-jump-row">
                <button type="button" className="secondary" onClick={() => onNavigateTab('books')}>Mở Danh mục</button>
                <button type="button" className="secondary" onClick={() => onNavigateTab('knowledge')}>Mở Kho tri thức</button>
                {circulationEnabled && <button type="button" className="secondary" onClick={() => onNavigateTab('circulation')}>Mở Mượn trả</button>}
                <button type="button" className="secondary" onClick={() => onNavigateTab('jobs')}>Mở Thu thập</button>
                <button type="button" className="secondary" onClick={() => onNavigateTab('sync')}>Đồng bộ OPAC / DSpace</button>
              </div>
            )}
          </article>
        </section>
      )}
      {(vectors || runtime) && (
        <section id="overview-host" tabIndex={-1} className="showcase-grid" aria-label="Trạng thái mô hình embedding và chỉ mục tìm kiếm">
          {vectors && (
            <article className="panel showcase-card">
              <div className="inline-actions space-between showcase-head">
                <h3>Embedding & Tìm kiếm ngữ nghĩa</h3>
                <span className={`badge ${vectors.ready && !vectors.error ? 'success' : 'warning'}`}>
                  {vectors.error ? 'Lỗi chỉ mục' : vectors.ready ? 'Sẵn sàng' : vectors.configured ? 'Đang chuẩn bị' : 'Chưa bật'}
                </span>
              </div>
              <div className="model-identity">
                <span className="eyebrow">Mô hình nhúng</span>
                <strong className="model-label" title={vectors.model || ''}>
                  {formatModelLabel(vectors.model)}
                </strong>
                <div className="inline-actions model-pills">
                  {vectors.configured && ['server', 'embedded'].includes(vectors.storage) && (
                    <span className="badge info">{vectors.storage === 'server' ? 'Qdrant Server' : 'Qdrant cục bộ'}</span>
                  )}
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
                  {vectors.storage === 'server' && vectors.aliases && (
                    <span className="badge" title="Alias Qdrant dùng cho chuyển đổi không gián đoạn">
                      Alias: {vectors.aliases.books} / {vectors.aliases.knowledge}
                    </span>
                  )}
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
                        <strong>{NAMESPACE_LABELS[name] || name}</strong>
                        <small className="block subtle">
                          {Number(info?.sources ?? 0).toLocaleString('vi-VN')} nguồn · {Number(info?.chunks ?? info?.points ?? 0).toLocaleString('vi-VN')}{info?.target_chunks ? ' / ' + info.target_chunks.toLocaleString('vi-VN') : ''} điểm vector
                        </small>
                      </div>
                      <span className={`badge ${info?.ready ? 'success' : 'warning'}`}>
                        {info?.ready ? 'Sẵn sàng' : vectors.error ? 'Chưa sẵn sàng' : vectors.configured ? 'Đang nạp' : 'Chưa bật'}
                      </span>
                    </div>
                  ))}
                </div>
              )}
              {vectors.error && <p role="alert" className="destructive-text model-error-note">
                Lỗi chỉ mục: {vectors.error}. {vectors.error === 'MemoryError'
                  ? 'Không đủ bộ nhớ khi xử lý chỉ mục. Kiểm tra RAM và bộ nhớ ảo trước khi thử lại.'
                  : vectors.storage === 'server' && 'Kiểm tra kết nối Qdrant trước khi lập lại chỉ mục.'}
              </p>}
              {outbox && (
                <div className="breakdown-block" aria-busy={Boolean(outboxBusy)}>
                  <div className="inline-actions space-between">
                    <span className="eyebrow">HÀNG ĐỢI ĐỒNG BỘ (OUTBOX)</span>
                    <span className={`badge ${outbox.failed > 0 ? 'warning' : outbox.pending > 0 ? 'info' : 'success'}`}>
                      {outbox.failed > 0 ? `${outbox.failed} lỗi` : outbox.pending > 0 ? `${outbox.pending} chờ` : 'Đã đồng bộ'}
                    </span>
                  </div>
                  <dl className="metric-pairs">
                    <div><dt>Đang chờ</dt><dd>{Number(outbox.pending ?? 0).toLocaleString('vi-VN')}</dd></div>
                    <div><dt>Đang xử lý</dt><dd>{Number(outbox.processing ?? 0).toLocaleString('vi-VN')}</dd></div>
                    <div><dt>Lỗi</dt><dd className={outbox.failed > 0 ? 'destructive-text' : ''}>{Number(outbox.failed ?? 0).toLocaleString('vi-VN')}</dd></div>
                    <div><dt>Hoàn tất</dt><dd>{Number(outbox.done ?? 0).toLocaleString('vi-VN')}</dd></div>
                  </dl>
                  {outbox.pending > 0 && Number(outbox.oldest_pending_seconds) > 0 && (
                    <small className="subtle">Độ trễ sự kiện chờ lâu nhất: {formatUptime(Number(outbox.oldest_pending_seconds))}</small>
                  )}
                  <div className="inline-actions">
                    <button type="button" className="secondary compact-action" disabled={busy || Boolean(outboxBusy)} onClick={() => handleOutboxAction('process')}>
                      {outboxBusy === 'process' ? 'Đang xử lý…' : 'Xử lý ngay'}
                    </button>
                    {outbox.failed > 0 && (
                      <button type="button" className="secondary compact-action" disabled={busy || Boolean(outboxBusy)} onClick={() => handleOutboxAction('retry')}>
                        {outboxBusy === 'retry' ? 'Đang thử lại…' : 'Thử lại lỗi'}
                      </button>
                    )}
                    <button type="button" className="secondary compact-action" disabled={busy || Boolean(outboxBusy)} onClick={() => handleOutboxAction('reconcile')}>
                      {outboxBusy === 'reconcile' ? 'Đang đối soát…' : 'Đối soát Qdrant'}
                    </button>
                  </div>
                  <ErrorNotice>{outboxError}</ErrorNotice>
                  {outboxNotice && <small className="subtle" role="status" aria-atomic="true">{outboxNotice}</small>}
                </div>
              )}
            </article>
          )}
          {runtime && (
            <article className="panel showcase-card">
              <div className="inline-actions space-between showcase-head">
                <h3>{isPostgres ? 'Tìm kiếm FTS & PostgreSQL' : 'Tìm kiếm FTS5 & Cơ sở dữ liệu'}</h3>
                <div className="inline-actions">
                  <span className="badge info">{isPostgres ? 'PostgreSQL' : 'SQLite FTS5'}</span>
                  {isPostgres ? (
                    <span className="badge success">GIN + pg_trgm</span>
                  ) : runtime.fts5_available !== undefined && (
                    <span className={`badge ${runtime.fts5_available ? 'success' : 'warning'}`}>
                      {runtime.fts5_available ? 'Đã kích hoạt' : 'Tắt'}
                    </span>
                  )}
                </div>
              </div>
              <p className="muted">
                {sample?.stale ? 'Chưa thể cập nhật số liệu' : 'Tự cập nhật sau mỗi 15 giây'}
                {sample?.time && ' · Lần cuối ' + sample.time.toLocaleTimeString('vi-VN')}
              </p>
              {resources && <>
                <h4>Tài nguyên máy chủ</h4>
                <dl className="metric-pairs">
                  {runtime.catalog_warmup && <div><dt>Khởi động tra cứu</dt><dd>{({
                    ready: 'Sẵn sàng', warming: 'Đang chuẩn bị', failed: 'Chưa thành công', disabled: 'Đã tắt',
                  })[runtime.catalog_warmup]}</dd></div>}
                  <div><dt>CPU</dt><dd>{resources.cpus} vCPU</dd></div>
                  {resources.cpu_percent != null && <div><dt>CPU đang dùng</dt><dd>{resources.cpu_percent}%</dd></div>}
                  {resources.load_1m != null && <div><dt>Tải trung bình 1 phút</dt><dd>{resources.load_1m}</dd></div>}
                  {resources.ram_total > 0 && <div><dt>RAM khả dụng</dt><dd>{gib(resources.ram_available)} / {gib(resources.ram_total)} GiB</dd></div>}
                  {resources.disk_total > 0 && <div><dt>Dung lượng trống</dt><dd>{gib(resources.disk_free)} / {gib(resources.disk_total)} GiB</dd></div>}
                </dl>
                {resources.disk_free < resources.disk_total * 0.2 && <p className="destructive-text">Ổ dữ liệu còn dưới 20% dung lượng trống.</p>}
              </>}
              <dl className="metric-pairs">
                <div>
                  <dt>{isPostgres ? 'Sách lập chỉ mục FTS' : 'Sách lập chỉ mục FTS5'}</dt>
                  <dd>
                    {isPostgres
                      ? Number(database?.indexed_books ?? runtime.books_fts_rows ?? 0).toLocaleString('vi-VN')
                      : (runtime.books_fts_rows !== undefined ? Number(runtime.books_fts_rows).toLocaleString('vi-VN') : '—')}
                  </dd>
                </div>
                <div>
                  <dt>Phiên bản lược đồ DB</dt>
                  <dd>
                    {schemaVersion !== undefined
                      ? (typeof schemaVersion === 'string' && schemaVersion.includes('_')
                        ? schemaVersion
                        : `v${schemaVersion}`)
                      : '—'}
                  </dd>
                </div>
                {isPostgres && database?.pool && (
                  <div>
                    <dt>Kết nối pool (đang dùng / tổng)</dt>
                    <dd>
                      {database.pool.in_use} / {database.pool.size} (tối đa {database.pool.max})
                      {database.pool.waiting > 0 ? ` · ${database.pool.waiting} chờ` : ''}
                    </dd>
                  </div>
                )}
                {isPostgres && database?.latency && (
                  <div>
                    <dt>Độ trễ DB p50 / p95</dt>
                    <dd>{Number(database.latency.p50_ms ?? 0).toFixed(1)} / {Number(database.latency.p95_ms ?? 0).toFixed(1)} ms</dd>
                  </div>
                )}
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
                {runtime.chat?.sample_window > 0 && (
                  <div>
                    <dt>Chat p50 / p95 ({runtime.chat.sample_window} lượt gần nhất)</dt>
                    <dd>{runtime.chat.p50_latency_ms} / {runtime.chat.p95_latency_ms} ms</dd>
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
      <section id="overview-services" tabIndex={-1} className="panel stack">
        <h3>Tình trạng dịch vụ & tích hợp</h3>
        <div className={`health-grid ${healthItems.length % 3 === 0 ? 'health-grid-3' : 'health-grid-2'}`}>
          {healthItems.map(item => (
            <div className="health-tile" key={item.label}>
              <div className="health-tile-head">
                <strong>{item.label}</strong>
                <span className={`badge ${item.tone}`}>{item.status}</span>
              </div>
              <small className="subtle">{item.detail}</small>
            </div>
          ))}
        </div>
      </section>
      <div id="overview-ai" tabIndex={-1}><AIDiagnostics busy={busy} /></div>
      <div id="overview-backup" tabIndex={-1} className="showcase-grid">
        <div className="panel stack">
          <h3>Chỉ mục tìm kiếm</h3>
          <p className="subtle">Cập nhật chỉ mục sau khi kiểm duyệt nguồn. Mục chưa xuất bản hoặc hết hiệu lực không được dùng để trả lời.</p>
          <div className="inline-actions">
            <button type="button" className="primary" disabled={busy} onClick={() => onReindex('knowledge')}>
              <Icon name="refresh" size={18} />{busy ? 'Đang cập nhật…' : 'Cập nhật chỉ mục'}
            </button>
            <button type="button" className="secondary" disabled={busy} onClick={() => onReindex('books')}>
              <Icon name="book" size={16} />Cập nhật chỉ mục sách
            </button>
          </div>
        </div>
        <div className="panel stack backup-panel">
          <h3>
            {isPostgres ? 'Sao lưu cơ sở dữ liệu (PostgreSQL)'
              : isSqlite ? 'Sao lưu cơ sở dữ liệu (SQLite)' : 'Sao lưu cơ sở dữ liệu'}
          </h3>
          {isPostgres && (
            <p className="subtle">
              Chế độ PostgreSQL dùng <code>pg_dump -Fc -n uth_library</code> ngoài ứng dụng hoặc <code>scripts/export_postgres_snapshot.py</code> để xuất bản chụp SQLite dự phòng.
            </p>
          )}
          {isSqlite && (
            <>
              <p className="subtle">Tạo bản chụp nhất quán trực tuyến (loại bỏ phiên đăng nhập để bảo mật) và lưu về máy quản trị viên.</p>
              <div className="inline-actions">
                <button type="button" className="secondary" disabled={busy || backupBusy} onClick={handleDatabaseBackup}>
                  <Icon name="download" size={16} />{backupBusy ? 'Đang tạo bản sao lưu…' : 'Tải bản sao lưu (.sqlite3)'}
                </button>
              </div>
              <ErrorNotice>{backupError}</ErrorNotice>
              {backupNotice && <small className="subtle" role="status" aria-atomic="true">{backupNotice}</small>}
            </>
          )}
          {!isPostgres && !isSqlite && (
            <p className="subtle">Chưa xác định loại cơ sở dữ liệu. Hãy kiểm tra lại trạng thái hệ thống trước khi sao lưu.</p>
          )}
        </div>
      </div>
      {audit.length > 0 && (
        <section className="panel table-wrap mobile-records">
          <div className="inline-actions space-between showcase-head">
            <h3>Nhật ký kiểm duyệt gần đây</h3>
            {onNavigateTab && (
              <button type="button" className="secondary compact-action" onClick={() => onNavigateTab('audit')}>
                Xem toàn bộ nhật ký
              </button>
            )}
          </div>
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
                  <td>{entry.actor_name ? `${entry.actor_name} (#${entry.actor_id})` : `#${entry.actor_id ?? '—'}`}</td>
                  <td>
                    {AUDIT_ACTION_LABELS[entry.action] && <span className="block">{AUDIT_ACTION_LABELS[entry.action]}</span>}
                    <code>{entry.action}</code>
                  </td>
                  <td className="break-all">{entry.target}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
      <section className="panel" id="overview-exports" tabIndex={-1}>
        <h3>Báo cáo hệ thống</h3>
        <ErrorNotice>{reportError}</ErrorNotice>
        <div className="inline-actions space-between">
          <p className="subtle">Khả năng và trạng thái được trả về trực tiếp từ máy chủ.</p>
          <div className="inline-actions">
            {hasTrend && (
              <><button type="button" className="secondary" disabled={reportBusy} onClick={async () => {
                setReportBusy(true)
                setReportError('')
                try { await exportReport(reportData) }
                catch { setReportError('Không thể tạo báo cáo Excel. Vui lòng thử lại.') }
                finally { setReportBusy(false) }
              }}>{reportBusy ? 'Đang tạo báo cáo…' : 'Báo cáo Excel'}</button>
              <button type="button" className="secondary" onClick={()=>window.print()}>In / lưu PDF</button>
              <button type="button" className="secondary" onClick={() => downloadTrendCsv(rows)}>
                <Icon name="download" size={15} />Xuất xu hướng (CSV)
              </button></>
            )}
            <button type="button" className="secondary" onClick={() => downloadStatusSnapshot(reportData)}>
              <Icon name="download" size={15} />Xuất báo cáo hệ thống (JSON)
            </button>
          </div>
        </div>
        <TechnicalSnapshot data={reportData} />
      </section>
    </div>
  )
}
