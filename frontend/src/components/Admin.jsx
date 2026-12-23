import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import '../admin.css'
import { api, downloadApiFile } from '../services/chatApi.js'
import { countFaqGuidesForKnowledge } from '../utils/faqGuideIndex.js'
import { localTodayIso } from '../utils/download.js'
import { displayDate, Empty, ErrorBoundary, ErrorNotice, ExternalLink, Field, Icon, Modal, Notice, Status } from './UI.jsx'
import { foldSearch, knowledgeCategoryLabel, safeTruncate } from '../utils/text.js'
import {
  AdminOverview,
  AuditAdmin,
  BookAdmin,
  CirculationAdmin,
  Editorial,
  FeedbackAdmin,
  ImportModal,
  KnowledgeForm,
  KnowledgeGapAdmin,
  preloadAdminTab,
  RenewalAdmin,
  SyncAdmin,
  Tasks,
  UsersAdmin,
} from '@adminViews'

function AdminLoading({ children }) {
  return <div className="admin-skeleton" role="status">{children}<i /><i /><i /></div>
}
const panelFallback = <AdminLoading>Đang tải công cụ…</AdminLoading>

const tabs = [
  { id:'tasks', label:'Công việc hôm nay' },
  { id: 'knowledge', label: 'Kho tri thức' },
  { id: 'books', label: 'Danh mục' },
  { id: 'jobs', label: 'Thu thập dữ liệu', adminOnly: true },
  { id: 'sync', label: 'Đồng bộ OPAC / DSpace', adminOnly: true },
  { id: 'schedules', label: 'Lịch phục vụ' },
  { id: 'users', label: 'Bạn đọc', adminOnly: true },
  { id: 'circulation', label: 'Mượn trả', requiresCirculation: true },
  { id: 'renewals', label: 'Gia hạn' },
  { id: 'feedback', label: 'Phản hồi chatbot' },
  { id: 'gaps', label: 'Khoảng trống tri thức' },
  { id: 'audit', label: 'Nhật ký kiểm duyệt', adminOnly: true },
  { id: 'status', label: 'Hệ thống', adminOnly: true },
]
const ADMIN_ONLY_TABS = new Set(tabs.filter(item => item.adminOnly).map(item => item.id))
const TAB_META = {
  tasks: { title: 'Hôm nay ở thư viện', description: 'Những việc đang chờ, lối tắt tới việc hay làm và phần việc đã phân công.' },
  status: { title: 'Tổng quan & Giám sát dự án', description: 'Theo dõi sức khỏe hệ thống, hiệu năng AI, chất lượng dữ liệu, sao lưu và nhật ký vận hành.' },
  feedback: { title: 'Phản hồi & Đánh giá chatbot', description: 'Theo dõi mức độ hài lòng của bạn đọc và tạo bản nháp tri thức từ phản hồi thực tế.' },
  gaps: { title: 'Khoảng trống tri thức & Câu hỏi cần bổ sung', description: 'Rà soát câu hỏi chưa đủ căn cứ, cần xác nhận hoặc dùng chế độ dự phòng để cập nhật FAQ.' },
  jobs: { title: 'Thu thập dữ liệu tự động', description: 'Khởi chạy và theo dõi các tác vụ thu thập dữ liệu từ nguồn thư viện chính thức.' },
  sync: { title: 'Đồng bộ & Đối soát OPAC / DSpace', description: 'Chạy thử, áp dụng đối soát tài liệu số DSpace, nhập gói bản chụp OPAC từ tệp đã lưu.' },
  audit: { title: 'Nhật ký kiểm duyệt hệ thống', description: 'Tra cứu, lọc theo phân hệ, cán bộ, khoảng thời gian và xuất CSV toàn bộ lịch sử thao tác.' },
  knowledge: { title: 'Quản trị kho tri thức', description: 'Kiểm duyệt, cập nhật, nhập tệp hàng loạt và xuất bản câu hỏi thường gặp cùng quy định thư viện.' },
  books: { title: 'Quản trị danh mục tài liệu', description: 'Rà soát, tìm kiếm, nhập và công bố các biểu ghi sách in và tài liệu số.' },
  schedules: { title: 'Quản trị lịch phục vụ', description: 'Cập nhật giờ mở cửa và lịch nghỉ lễ có nguồn đối chiếu theo từng cơ sở.' },
  users: { title: 'Quản trị tài khoản & Phân quyền', description: 'Tạo tài khoản thủ thư, phân quyền Quản trị viên / Thủ thư / Bạn đọc và quản lý trạng thái hoạt động.' },
  circulation: { title: 'Quản lý mượn trả tài liệu', description: 'Theo dõi phiếu đăng ký, sách đang mượn, khoản quá hạn và số bản tài liệu giấy trong kho.' },
  renewals: { title: 'Theo dõi yêu cầu gia hạn', description: 'Kiểm tra trạng thái đối soát các yêu cầu gia hạn với hệ thống thư viện.' },
}
const weekdays = ['Thứ Hai', 'Thứ Ba', 'Thứ Tư', 'Thứ Năm', 'Thứ Sáu', 'Thứ Bảy', 'Chủ Nhật']
const formatBranch = value => (/^[123]$/.test(String(value ?? '').trim()) ? `Cơ sở ${String(value).trim()}` : String(value || ''))
const closedGaps = data => (data?.closed_gaps ? ` Đã tự đóng ${data.closed_gaps} câu hỏi của bạn đọc mà mục này trả lời.` : '')

function scheduleValidityBadge(row) {
  const todayStr = localTodayIso()
  const from = String(row.valid_from || '').slice(0, 10)
  const until = String(row.valid_until || '').slice(0, 10)
  if (until && until < todayStr) return { label: 'Đã hết hạn', tone: 'warning' }
  if (from && from > todayStr) return { label: 'Sắp áp dụng', tone: 'info' }
  return { label: 'Đang hiệu lực', tone: 'success' }
}

function knowledgeExpiryInfo(row) {
  const until = String(row?.valid_until || '').slice(0, 10)
  if (!until) return null
  const todayStr = localTodayIso()
  const diffDays = Math.ceil((new Date(`${until}T00:00:00Z`) - new Date(`${todayStr}T00:00:00Z`)) / 86400000)
  if (diffDays < 0) return { state: 'expired', label: 'Đã hết hiệu lực', tone: 'warning' }
  if (diffDays <= 14) return { state: 'expiring', label: diffDays === 0 ? 'Hết hạn hôm nay' : `Sắp hết hạn (${diffDays} ngày)`, tone: 'warning' }
  return null
}

function ScheduleFormFields({ initial = null, closed, onWeekday }) {
  return (
    <div className="form-grid">
      <Field label="Cơ sở / địa điểm">
        <select name="branch" defaultValue={initial ? String(initial.branch) : '1'}>
          <option value="1">Cơ sở 1</option>
          <option value="2">Cơ sở 2</option>
          <option value="3">Cơ sở 3</option>
        </select>
      </Field>
      <Field label="Ngày trong tuần">
        <select name="weekday" onChange={event => onWeekday?.(Number(event.target.value))} defaultValue={initial ? String(initial.weekday) : '0'}>
          {weekdays.map((day, index) => <option key={day} value={index}>{day}</option>)}
        </select>
      </Field>
      <Field label="Giờ mở cửa"><input type="time" name="opens" defaultValue={initial?.opens || ''} required={!closed} disabled={closed} /></Field>
      <Field label="Giờ đóng cửa"><input type="time" name="closes" defaultValue={initial?.closes || ''} required={!closed} disabled={closed} /></Field>
      <Field label="Hiệu lực từ"><input type="date" name="valid_from" defaultValue={initial?.valid_from?.slice(0, 10) || ''} required /></Field>
      <Field label="Hiệu lực đến"><input type="date" name="valid_until" defaultValue={initial?.valid_until?.slice(0, 10) || ''} required /></Field>
      <Field label="Người / đơn vị xác minh"><input name="verified_by" defaultValue={initial?.verified_by || ''} required maxLength={100} /></Field>
      <Field label="Ghi chú"><input name="note" defaultValue={initial?.note || ''} required maxLength={1000} /></Field>
      <Field label="URL nguồn xác minh"><input name="source_url" type="url" pattern="https://.*" placeholder={initial ? undefined : 'https://…'} defaultValue={initial?.source_url || ''} required maxLength={1000} /></Field>
      <Field label="Tên nguồn"><input name="source_title" defaultValue={initial?.source_title || 'Lịch thư viện'} required maxLength={200} /></Field>
      <Field label="Ngày đối chiếu nguồn"><input name="checked_at" type="date" defaultValue={initial?.checked_at?.slice(0, 10) || localTodayIso()} required /></Field>
    </div>
  )
}

export default function Admin({ user, mobilePicker, activeTab, onTabChange, onStatusSummary, onBadgesDirty, circulationEnabled = true }) {
  const [panel, setPanel] = useState(null)
  function showPanel(kind, row) { setModalError(''); setPanel({ kind, row }) }
  const isAdmin = user?.role === 'admin'
  const visibleTabs = useMemo(() => tabs.filter(item => (isAdmin || !item.adminOnly) && (!item.requiresCirculation || circulationEnabled)), [isAdmin, circulationEnabled])
  const controlled = Boolean(onTabChange)
  const [internalTab, setInternalTab] = useState(activeTab || 'knowledge')
  const requestedTab = controlled ? (activeTab || (isAdmin ? 'status' : 'tasks')) : internalTab
  const forbiddenTab = !isAdmin && ADMIN_ONLY_TABS.has(requestedTab)
  const tab = requestedTab
  const [rowsState, setRowsState] = useState({ tab, data: null })
  const [version, setVersion] = useState(0)
  const refreshStatus = useRef(false)
  const [loading, setLoading] = useState(false)
  const [busy, setBusy] = useState(false)
  const mutating = useRef(false)
  const mounted = useRef(true)
  const [error, setError] = useState('')
  const [modalError, setModalError] = useState('')
  const [notice, setNotice] = useState('')
  const [editing, setEditing] = useState(null)
  const [conflict, setConflict] = useState(null)
  useEffect(() => { setConflict(null) }, [editing])
  const [removing, setRemoving] = useState(null)
  const [importingKnowledge, setImportingKnowledge] = useState(false)
  const [importedIds, setImportedIds] = useState([])
  const startWith = useRef(null)
  const [loanFilter, setLoanFilter] = useState('all')
  const [exportingKnowledge, setExportingKnowledge] = useState(false)
  const [knowledgeBulkMode, setKnowledgeBulkMode] = useState(false)
  const [toolsOpen, setToolsOpen] = useState(false)
  const [selectedKnowledgeIds, setSelectedKnowledgeIds] = useState([])
  const [bulkDeletingKnowledge, setBulkDeletingKnowledge] = useState(false)
  const [knowledgeOrder, setKnowledgeOrder] = useState('default')
  const resultsRef = useRef(null)
  const [knowledgePage, setKnowledgePage] = useState(1)
  const [primaryDay, setPrimaryDay] = useState(0)
  const [filter, setFilter] = useState('all')
  const [categoryFilter, setCategoryFilter] = useState('all')
  const [search, setSearch] = useState('')
  const [scheduleClosed, setScheduleClosed] = useState(false)
  const [scheduleDays, setScheduleDays] = useState([0])
  const [branchFilter, setBranchFilter] = useState('all')
  const [editingSchedule, setEditingSchedule] = useState(null)
  const [scheduleDirty, setScheduleDirty] = useState(false)
  const [editScheduleClosed, setEditScheduleClosed] = useState(false)
  useEffect(() => { setScheduleDirty(false) }, [editingSchedule])
  const [feedbackQuery, setFeedbackQuery] = useState({ rating: '', page: 1 })
  const [gapQuery, setGapQuery] = useState({ kind: 'all', state: 'open', q: '', page: 1 })
  const [bookQuery, setBookQuery] = useState({ q: '', page: 1, published: 'all', kind: 'all' })
  const [auditQuery, setAuditQuery] = useState({ q: '', category: 'all', actor_id: '', date_from: '', date_to: '', page: 1 })
  const [renewalQuery, setRenewalQuery] = useState({ state: 'all', q: '', page: 1 })
  const [userQuery, setUserQuery] = useState({ q: '', role: 'all', active: 'all', page: 1 })

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  const rows = rowsState.tab === tab ? rowsState.data : null
  const clearModalError = useCallback(() => setModalError(''), [])
  const handleRefresh = useCallback(() => setVersion(c => c + 1), [])

  const resetTabTransientState = useCallback(() => {
    setNotice('')
    setError('')
    setModalError('')
    setEditing(null)
    setEditingSchedule(null)
    setRemoving(null)
    setImportingKnowledge(false)
    setBulkDeletingKnowledge(false)
    setKnowledgeBulkMode(false)
    setToolsOpen(false)
    setSelectedKnowledgeIds([])
    setImportedIds([])
  }, [])

  const beginWith = useCallback(start => {
    setLoanFilter(start?.loans || 'all')
    if (start?.filter) {
      setSearch('')
      setCategoryFilter('all')
      setFilter(start.filter)
    }
    if (start?.open === 'write') setEditing({})
    if (start?.open === 'import') setImportingKnowledge(true)
  }, [])

  // Open a tab with its form or filter ready, for the shortcuts on the start pages.
  function startOn(next, start) {
    if (next === tab) { beginWith(start); return }
    if (controlled) { startWith.current = start || null; onTabChange(next); return }
    selectTab(next)
    beginWith(start)
  }

  function selectTab(next) {
    if (next === tab) return
    if (controlled) onTabChange(next)
    else setInternalTab(next)
    setRowsState({ tab: next, data: null })
    setLoading(true)
    resetTabTransientState()
  }

  useEffect(() => {
    setPanel(null)
    if (!controlled) return
    resetTabTransientState()
    const start = startWith.current
    startWith.current = null
    beginWith(start)
  }, [controlled, tab, resetTabTransientState, beginWith])

  function moveTab(event) {
    const index = visibleTabs.findIndex(item => item.id === tab)
    const next = event.key === 'ArrowRight' ? (index + 1) % visibleTabs.length : event.key === 'ArrowLeft' ? (index + visibleTabs.length - 1) % visibleTabs.length : event.key === 'Home' ? 0 : event.key === 'End' ? visibleTabs.length - 1 : null
    if (next === null) return
    event.preventDefault()
    selectTab(visibleTabs[next].id)
    document.getElementById(`tab-${visibleTabs[next].id}`)?.focus()
  }

  useEffect(() => {
    if (!forbiddenTab) void preloadAdminTab(tab)
  }, [tab, forbiddenTab])

  useEffect(() => {
    if (tab === 'circulation' || forbiddenTab) {
      setLoading(false)
      setError('')
      return
    }
    let ignore = false
    const controller = new AbortController()
    setLoading(true)
    setError('')
    const params = tab === 'feedback'
      ? `?${new URLSearchParams({ page: feedbackQuery.page, page_size: 20, insights: true, ...(feedbackQuery.rating ? { rating: feedbackQuery.rating } : {}) })}`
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
          : tab === 'audit'
            ? `?${new URLSearchParams({
              page: auditQuery.page,
              page_size: 25,
              ...(auditQuery.q ? { q: auditQuery.q } : {}),
              ...(auditQuery.category && auditQuery.category !== 'all' ? { category: auditQuery.category } : {}),
              ...(auditQuery.actor_id ? { actor_id: auditQuery.actor_id } : {}),
              ...(auditQuery.date_from ? { date_from: auditQuery.date_from } : {}),
              ...(auditQuery.date_to ? { date_to: auditQuery.date_to } : {}),
            })}`
            : tab === 'renewals' && (renewalQuery.page > 1 || renewalQuery.q || renewalQuery.state !== 'all')
              ? `?${new URLSearchParams({
                page: renewalQuery.page,
                page_size: 20,
                ...(renewalQuery.state && renewalQuery.state !== 'all' ? { state: renewalQuery.state } : {}),
                ...(renewalQuery.q ? { q: renewalQuery.q } : {}),
              })}`
              : tab === 'users' && (userQuery.page > 1 || userQuery.q || userQuery.role !== 'all' || userQuery.active !== 'all')
                ? `?${new URLSearchParams({
                  page: userQuery.page,
                  page_size: 25,
                  ...(userQuery.q ? { q: userQuery.q } : {}),
                  ...(userQuery.role && userQuery.role !== 'all' ? { role: userQuery.role } : {}),
                  ...(userQuery.active && userQuery.active !== 'all' ? { active: userQuery.active } : {}),
                })}`
                : ''
    const query = tab === 'status' && refreshStatus.current ? '?refresh=true' : params
    refreshStatus.current = false
    api(`/admin/${tab}${query}`, { signal: controller.signal })
      .then(data => {
        if (ignore) return
        setRowsState({ tab, data })
        if (tab === 'status' && data && onStatusSummary) {
          onStatusSummary({
            knowledge: Number(data.drafts || 0),
            gaps: Number(data.overview?.chatbot?.open_gaps ?? 0),
            renewals: Number(data.overview?.operations?.renewals_pending ?? 0),
            circulation: Number(data.overview?.operations?.circulation_overdue ?? 0) + Number(data.overview?.operations?.circulation_reserved ?? 0),
          })
        }
      })
      .catch(err => { if (!ignore && !err.aborted) setError(err.message) })
      .finally(() => { if (!ignore) setLoading(false) })
    return () => { ignore = true; controller.abort() }
  }, [tab, forbiddenTab, version, feedbackQuery, gapQuery, bookQuery, auditQuery, renewalQuery, userQuery, onStatusSummary])

  useEffect(() => {
    if (tab !== 'status' || forbiddenTab || loading || busy) return
    const refresh = () => {
      if (document.visibilityState === 'visible') setVersion(current => current + 1)
    }
    const timer = setInterval(refresh, 60000)
    return () => clearInterval(timer)
  }, [tab, forbiddenTab, loading, busy])

  const hasActiveJobs = tab === 'jobs' && Array.isArray(rows) && rows.some(job => ['queued', 'running'].includes(job.status))
  useEffect(() => {
    if (!hasActiveJobs || loading || busy) return
    const refresh = () => {
      if (document.visibilityState === 'visible') handleRefresh()
    }
    const timer = setInterval(refresh, 4000)
    document.addEventListener('visibilitychange', refresh)
    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', refresh)
    }
  }, [hasActiveJobs, loading, busy, handleRefresh])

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
      setNotice(typeof message === 'function' ? message(data) : message)
      setVersion(current => current + 1)
      onBadgesDirty?.()
      return data ?? true
    } catch (err) {
      if (mounted.current) {
        if (inModal && path.startsWith('knowledge/') && err.status === 409 && (method === 'PUT' || path.endsWith('/propose'))) {
          setVersion(current => current + 1)
          setConflict(path)
        }
        if (inModal) setModalError(err.message)
        else setError(err.message)
      }
      return false
    } finally {
      mutating.current = false
      if (mounted.current) setBusy(false)
    }
  }

  async function saveKnowledge(values, step) {
    const { id, revision, _gapMessageId: gapId } = editing
    const proposing = step === 'propose'
    const done = {
      propose: 'Đã gửi đề xuất sửa. Bạn đọc vẫn thấy nội dung cũ cho tới khi quản trị viên duyệt.',
      submit: 'Đã lưu và gửi duyệt. Mục sẽ dùng để trả lời khi quản trị viên khác duyệt.',
      publish: 'Đã lưu và xuất bản. Chatbot dùng mục này từ bây giờ.',
      draft: 'Đã lưu bản nháp. Bạn đọc chưa thấy mục này.',
    }[step]
    const result = await mutate(`knowledge${id ? `/${id}` : ''}${proposing ? '/propose' : ''}`, {
      method: id && !proposing ? 'PUT' : 'POST',
      body: {
        ...values,
        published: step === 'publish',
        ...(step === 'submit' ? { submit: true } : {}),
        ...(revision ? { revision } : {}),
        ...(gapId ? { gap_id: gapId } : {}),
      },
      message: data => done + closedGaps(data)
        + (gapId && !data?.closed_gaps ? ' Câu hỏi vẫn mở và sẽ tự đóng khi có mục đã xuất bản trả lời đúng câu đó.' : ''),
      inModal: true,
    })
    if (result) {
      setModalError('')
      setEditing(null)
    }
  }

  async function openEntry(id) {
    try {
      const held = tab === 'knowledge' && Array.isArray(rows) ? rows : await api('/admin/knowledge')
      const row = held.find(item => item.id === id)
      if (!mounted.current || !row) return
      if (row.review_state === 'pending') { setModalError('Mục này đang chờ duyệt. Hãy rút lại hoặc duyệt xong trước khi sửa.'); return }
      setModalError('')
      setEditing(row)
    } catch (err) {
      if (mounted.current) setModalError(err.message)
    }
  }

  async function crawl(event) {
    event.preventDefault()
    const form = event.currentTarget
    const data = Object.fromEntries(new FormData(form)); data.max_pages = Number(data.max_pages)
    const result = await mutate('crawl', { body: data, message: 'Đã tạo tác vụ thu thập. Nội dung nhập vào luôn là bản nháp chờ duyệt.' })
    if (result) form.reset()
  }

  function validateScheduleData(data) {
    if (data.valid_from && data.valid_until && data.valid_from > data.valid_until) {
      return 'Ngày kết thúc hiệu lực phải sau hoặc bằng ngày bắt đầu.'
    }
    if (!data.closed && data.opens && data.closes && data.opens >= data.closes) {
      return 'Giờ đóng cửa phải sau giờ mở cửa.'
    }
    return ''
  }

  async function schedule(event) {
    event.preventDefault()
    const form = event.currentTarget
    const data = Object.fromEntries(new FormData(form))
    const primaryWeekday = Number(data.weekday)
    data.closed = data.closed === 'on'
    const invalid = validateScheduleData(data)
    if (invalid) { setError(invalid); return }
    const days = [...new Set(scheduleDays.length ? scheduleDays : [primaryWeekday])].sort((a, b) => a - b)
    if (days.length > 1) {
      delete data.weekday
      data.weekdays = days
      const result = await mutate('schedules/bulk', {
        body: data,
        message: `Đã lưu ${days.length} lịch phục vụ với thông tin người xác minh.`,
      })
      if (result) { form.reset(); setScheduleClosed(false); setPrimaryDay(0); setScheduleDays([0]) }
      return
    }
    data.weekday = days[0]
    const result = await mutate('schedules', { body: data, message: 'Đã lưu lịch phục vụ với thông tin người xác minh.' })
    if (result) { form.reset(); setScheduleClosed(false); setPrimaryDay(0); setScheduleDays([0]) }
  }

  async function saveScheduleEdit(event) {
    event.preventDefault()
    if (!editingSchedule) return
    const data = Object.fromEntries(new FormData(event.currentTarget))
    data.weekday = Number(data.weekday)
    data.closed = data.closed === 'on'
    if (data.closed) {
      data.opens = ''
      data.closes = ''
    }
    const invalid = validateScheduleData(data)
    if (invalid) { setModalError(invalid); return }
    const result = await mutate(`schedules/${editingSchedule.id}`, {
      method: 'PUT',
      body: data,
      message: 'Đã cập nhật lịch phục vụ.',
      inModal: true,
    })
    if (result) {
      setModalError('')
      setEditingSchedule(null)
    }
  }

  async function runKnowledgeBulk(ids, action, { inModal = false } = {}) {
    if (!ids.length) return false
    const labels = {
      publish: `Đã xuất bản ${ids.length} mục tri thức.`,
      unpublish: `Đã chuyển ${ids.length} mục tri thức sang bản nháp.`,
      delete: `Đã thu hồi ${ids.length} mục tri thức.`,
    }
    const reviewed = data => {
      const count = data?.affected ?? ids.length
      const skipped = Array.isArray(data?.skipped) ? data.skipped : []
      return (action === 'submit' ? `Đã gửi duyệt ${count} mục.` : `Đã duyệt và xuất bản ${count} mục.`)
        + (skipped.length ? ` Còn ${skipped.length} mục giữ nguyên: ${skipped.slice(0, 3).map(row => `“${safeTruncate(row.title, 60)}” (${row.reason})`).join('; ')}${skipped.length > 3 ? '…' : ''}` : '')
    }
    const result = await mutate('knowledge/bulk', {
      body: { ids, action },
      message: data => (labels[action] || reviewed(data)) + closedGaps(data),
      inModal,
    })
    if (result) {
      setSelectedKnowledgeIds(current => current.filter(id => !ids.includes(id)))
    }
    return result
  }

  async function handleExportKnowledge() {
    setExportingKnowledge(true)
    setError('')
    try {
      await downloadApiFile('/admin/knowledge/export', `uth-kho-tri-thuc-${localTodayIso()}.xlsx`)
      setNotice('Đã xuất toàn bộ kho tri thức ra tệp Excel (.xlsx).')
    } catch (err) {
      setError(err.message)
    } finally {
      setExportingKnowledge(false)
    }
  }

  function createKnowledgeFromFeedback(item, { fromGap = false } = {}) {
    setModalError('')
    setEditing({
      ...(fromGap && item.message_id ? { _gapMessageId: item.message_id } : {}),
      title: safeTruncate(item.question || '', 120, { wordBoundary: true }),
      question: item.question || '',
      _readerComment: item.comment,
      _previousAnswer: item.answer,
      answer: '',
      source_url: item.sources?.[0]?.url || '',
      source_title: item.sources?.[0]?.title || '',
      status: 'needs_confirmation',
      published: false,
    })
  }

  function resolveGap(messageId, resolution, match, note = '') {
    return mutate(`gaps/${messageId}/resolve`, {
      method: 'POST',
      body: {
        resolution,
        ...(match ? { knowledge_id: match.id, revision: match.revision } : {}),
        ...(note ? { note } : {}),
      },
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

  const knowledgeCategories = useMemo(() => {
    if (!Array.isArray(rows) || tab !== 'knowledge') return []
    return [...new Set(rows.map(row => row.category).filter(Boolean))].sort((a, b) => knowledgeCategoryLabel(a).localeCompare(knowledgeCategoryLabel(b), 'vi'))
  }, [rows, tab])

  useEffect(() => {
    setKnowledgePage(1)
    setSelectedKnowledgeIds([])
  }, [search, categoryFilter, filter, knowledgeOrder])

  const knowledge = useMemo(() => {
    if (!Array.isArray(rows) || tab !== 'knowledge') return []
    const term = foldSearch(search)
    const matches = rows.filter(row => (
      (
        filter === 'all'
        || row.review_state === filter
        || (filter === 'unsent' && !row.published && row.review_state !== 'pending')
        || (filter === 'imported' && importedIds.includes(row.id))
        || (filter === 'draft' ? !row.published : filter === 'expiring' ? Boolean(knowledgeExpiryInfo(row)) : row.status === filter)
      )
      && (categoryFilter === 'all' || row.category === categoryFilter)
      && (!term || foldSearch([row.title, row.question, row.category, knowledgeCategoryLabel(row.category), row.answer, row.source_title].join(' ')).includes(term))
    ))
    if (knowledgeOrder === 'title') matches.sort((a, b) => a.title.localeCompare(b.title, 'vi'))
    if (knowledgeOrder === 'expiry') matches.sort((a, b) => (a.valid_until || '9999').localeCompare(b.valid_until || '9999'))
    return matches
  }, [rows, tab, search, categoryFilter, filter, knowledgeOrder, importedIds])
  const pageCount = Math.max(1, Math.ceil(knowledge.length / 20))
  const currentPage = Math.min(pageCount, knowledgePage)
  const pageRows = knowledge.slice((currentPage - 1) * 20, currentPage * 20)
  function turnKnowledgePage(page) {
    setKnowledgePage(page)
    resultsRef.current?.focus({ preventScroll: true })
    resultsRef.current?.scrollIntoView?.({ block: 'start' })
  }
  function clearFilters() {
    setSearch('')
    setCategoryFilter('all')
    setFilter('all')
    setKnowledgeOrder('default')
    setKnowledgePage(1)
  }
  const expiringKnowledgeCount = Array.isArray(rows) && tab === 'knowledge'
    ? rows.filter(row => Boolean(knowledgeExpiryInfo(row))).length
    : 0
  const editable = row => row.review_state !== 'pending' && (isAdmin || !row.published)
  // Someone else's submission can be approved in a batch. Nobody approves their own.
  const approvable = row => isAdmin && row.review_state === 'pending' && row.submitter !== user?.id
  const selectable = row => editable(row) || approvable(row)
  const visibleKnowledgeIds = pageRows.filter(selectable).map(row => row.id)
  const selectedSet = new Set(selectedKnowledgeIds)
  const selectedRows = knowledge.filter(row => selectedSet.has(row.id) && selectable(row))
  const activeSelectedKnowledge = selectedRows.map(row => row.id)
  const selectedToApprove = selectedRows.filter(approvable).map(row => row.id)
  const selectedToEdit = selectedRows.filter(editable).map(row => row.id)
  const selectedDrafts = selectedRows.filter(row => editable(row) && !row.published).map(row => row.id)
  const pendingCount = Array.isArray(rows) && tab === 'knowledge' ? rows.filter(row => row.review_state === 'pending').length : 0
  const importedDrafts = Array.isArray(rows) && tab === 'knowledge' && importedIds.length
    ? rows.filter(row => importedIds.includes(row.id) && !row.published && row.review_state !== 'pending').map(row => row.id)
    : []
  const allKnowledgeSelected = visibleKnowledgeIds.length > 0 && visibleKnowledgeIds.every(id => selectedSet.has(id))

  const filteredSchedules = Array.isArray(rows) && tab === 'schedules'
    ? rows.filter(row => branchFilter === 'all' || String(row.branch) === branchFilter)
    : []
  const latestSchedule = Array.isArray(rows) && tab === 'schedules' && rows.length
    ? rows.reduce((latest, row) => (row.id > latest.id ? row : latest))
    : null
  const expiredSchedulesCount = Array.isArray(rows) && tab === 'schedules'
    ? rows.filter(row => scheduleValidityBadge(row).label === 'Đã hết hạn').length
    : 0
  const importedJobDrafts = tab === 'jobs' && Array.isArray(rows)
    ? rows.reduce((sum, row) => sum + Number(row.imported || 0), 0)
    : 0
  const refreshButton = (
    <button className="secondary panel-refresh" aria-label="Làm mới" onClick={() => {
      refreshStatus.current = tab === 'status'
      handleRefresh()
    }} disabled={loading || busy}><Icon name="refresh" size={16} /><span>Làm mới</span></button>
  )
  const currentMeta = TAB_META[tab] || { title: tabs.find(item => item.id === tab)?.label || 'Quản trị', description: '' }

  return (
    <div className="content-page admin-page">
      {mobilePicker && <div className="mobile-admin-jump">{mobilePicker}{refreshButton}</div>}
      <div className="page-heading admin-page-heading">
        <h1>{currentMeta.title}</h1>
        {currentMeta.description && <p>{currentMeta.description}</p>}
      </div>
      {!controlled && (
        <div className="admin-tabs" role="tablist" aria-label="Chức năng quản trị" onKeyDown={moveTab}>
          {visibleTabs.map(item => (
            <button
              key={item.id}
              role="tab"
              id={`tab-${item.id}`}
              tabIndex={tab === item.id ? 0 : -1}
              aria-controls={`panel-${item.id}`}
              aria-selected={tab === item.id}
              onMouseEnter={() => { void preloadAdminTab(item.id) }}
              onFocus={() => { void preloadAdminTab(item.id) }}
              onClick={() => selectTab(item.id)}
            >
              {item.label}
            </button>
          ))}
        </div>
      )}
      <ErrorNotice>{error}</ErrorNotice>
      {notice && <div className="notice success-notice" role="status"><Icon name="check" /><span>{notice}</span></div>}
      {forbiddenTab ? (
        <div className="panel">
          <Empty icon="shield" title="Chỉ dành cho quản trị viên">
            Tài khoản Thủ thư không có quyền truy cập mục quản trị hệ thống này.
          </Empty>
        </div>
      ) : tab === 'circulation' && !circulationEnabled ? (
        <div className="panel">
          <Empty icon="book" title="Chức năng mượn trả đang tắt">
            Quản lý mượn trả tài liệu giấy hiện chưa được bật trên máy chủ.
          </Empty>
        </div>
      ) : (
      <section id={`panel-${tab}`} data-tools-open={toolsOpen} role={controlled ? undefined : 'tabpanel'} aria-labelledby={controlled ? undefined : `tab-${tab}`}>
        <div className="section-heading">
          <h2>{tabs.find(item => item.id === tab)?.label || 'Quản trị'}</h2>
          <div className="inline-actions">
            {tab === 'status' && <small className="subtle">Tự cập nhật mỗi phút khi đang xem</small>}
            {!mobilePicker && refreshButton}
            {['knowledge', 'books'].includes(tab) && (
              <button type="button" className="secondary mobile-tools-toggle" aria-expanded={toolsOpen}
                aria-controls={`tools-${tab}`} onClick={() => setToolsOpen(open => !open)}>
                {tab === 'books' ? 'Nhập tài liệu' : 'Công cụ'}<Icon name="chevronDown" size={16} />
              </button>
            )}
            {tab === 'knowledge' && (
              <>
                {knowledge.length > 0 && (
                  <button
                    type="button"
                    className="secondary"
                    aria-pressed={knowledgeBulkMode}
                    onClick={() => { setKnowledgeBulkMode(cur => !cur); setSelectedKnowledgeIds([]) }}
                    disabled={busy}
                  >
                    {knowledgeBulkMode ? 'Xong chọn nhiều' : 'Chọn nhiều'}
                  </button>
                )}
                <button type="button" className="secondary extra-tool" onClick={handleExportKnowledge} disabled={busy || exportingKnowledge}>
                  <Icon name="download" size={16} />{exportingKnowledge ? 'Đang xuất…' : 'Xuất Excel'}
                </button>
                <button type="button" className="secondary extra-tool" onMouseEnter={() => { void ImportModal.preload() }} onFocus={() => { void ImportModal.preload() }} onClick={() => { setModalError(''); setImportingKnowledge(true) }} disabled={busy}>
                  <Icon name="upload" size={16} />Nhập từ tệp
                </button>
                <button className="primary" onClick={() => { setModalError(''); setEditing({}) }} disabled={busy}><Icon name="plus" size={16} />Thêm tri thức</button>
              </>
            )}
          </div>
        </div>
        {['knowledge', 'books'].includes(tab) && <div id={`tools-${tab}`} className="inline-actions editorial-tools">
          <button className="secondary compact-action" onMouseEnter={() => { void Editorial.preload() }} onFocus={() => { void Editorial.preload() }} onClick={() => showPanel('imports')}>Lịch sử nhập liệu</button>
          {tab === 'knowledge' && <>
            <button className="secondary compact-action" onMouseEnter={() => { void Editorial.preload() }} onFocus={() => { void Editorial.preload() }} onClick={() => showPanel('similar')}>Tìm câu hỏi trùng</button>
            <button className="secondary compact-action" onClick={() => { setSearch(''); setCategoryFilter('all'); setFilter('pending') }}>Chờ duyệt ({pendingCount})</button>
          </>}
        </div>}
        {panel && (
          <ErrorBoundary resetKey={`${panel.kind}-${panel.row?.id ?? ''}`} onClose={() => setPanel(null)}>
            <Suspense fallback={panelFallback}>
              <Editorial key={`${panel.kind}-${panel.row?.id ?? ''}`} panel={panel} isAdmin={isAdmin} userId={user?.id} mutate={mutate} busy={busy} error={modalError}
                onClose={() => setPanel(null)} inspect={id => { const target = Array.isArray(rows) ? rows.find(r => r.id === id) : null; if (target) showPanel('versions', target) }} />
            </Suspense>
          </ErrorBoundary>
        )}
        <ErrorBoundary resetKey={`${tab}-${version}`}>
        <Suspense fallback={panelFallback}>
          {tab === 'books' && <BookAdmin rows={rows} busy={busy || loading} error={error} modalError={modalError} clearModalError={clearModalError} query={bookQuery} onQuery={setBookQuery} onMutate={mutate} circulationEnabled={circulationEnabled} />}
          {tab === 'renewals' && <RenewalAdmin rows={rows} busy={busy || loading} error={error} modalError={modalError} clearModalError={clearModalError} query={renewalQuery} onQuery={setRenewalQuery} onMutate={mutate} />}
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
          {tab === 'tasks' && <Tasks data={rows} user={user} busy={busy} mutate={mutate} onStart={startOn} circulationEnabled={circulationEnabled} />}
        {tab === 'knowledge' && (
          <>
            <details className="kb-howto">
              <summary>Cách thêm một câu trả lời cho chatbot</summary>
              <ol>
                <li>Bấm <strong>Thêm tri thức</strong>, viết câu hỏi như bạn đọc sẽ hỏi rồi viết câu trả lời. Có sẵn văn bản thì bấm <strong>Nhập từ tệp</strong>.</li>
                <li>Chọn nguồn đã dùng hoặc nhập nguồn mới. Giờ mở cửa, mức phí và quy định cần thư viện xác minh và có thời gian hiệu lực.</li>
                <li>Bấm <strong>Hỏi thử</strong> để xem chatbot sẽ trả lời ra sao, rồi {isAdmin ? <strong>Lưu và xuất bản</strong> : <strong>Lưu và gửi duyệt</strong>}.</li>
              </ol>
            </details>
            {importedDrafts.length > 0 && (
              <div className="panel expiring-banner" role="status">
                <div className="expiring-banner-copy">
                  <strong>{importedDrafts.length} mục vừa nhập đang là bản nháp</strong>
                  <p className="subtle">{isAdmin ? 'Xem lại nội dung rồi xuất bản để chatbot dùng.' : 'Xem lại nội dung rồi gửi duyệt. Quản trị viên duyệt xong thì chatbot mới dùng.'}</p>
                </div>
                <div className="inline-actions">
                  {filter !== 'imported' && <button type="button" className="secondary compact-action" onClick={() => { setSearch(''); setCategoryFilter('all'); setFilter('imported') }}>Xem các mục này</button>}
                  <button type="button" className="primary compact-action" disabled={busy} onClick={() => runKnowledgeBulk(importedDrafts, isAdmin ? 'publish' : 'submit')}>
                    {isAdmin ? `Xuất bản cả ${importedDrafts.length} mục` : `Gửi duyệt cả ${importedDrafts.length} mục`}
                  </button>
                </div>
              </div>
            )}
            {expiringKnowledgeCount > 0 && (
              <div className="panel expiring-banner" role="status">
                <div className="expiring-banner-copy">
                  <strong>Có {expiringKnowledgeCount} mục tri thức sắp hoặc đã hết hiệu lực</strong>
                  <p className="subtle">Các mục hết hiệu lực sẽ tự động ngừng dùng để trả lời bạn đọc. Hãy rà soát và gia hạn nếu quy định vẫn còn áp dụng.</p>
                </div>
                <button
                  type="button"
                  className="secondary compact-action"
                  onClick={() => setFilter(cur => (cur === 'expiring' ? 'all' : 'expiring'))}
                >
                  {filter === 'expiring' ? 'Hiện tất cả tri thức' : 'Lọc mục sắp/đã hết hạn'}
                </button>
              </div>
            )}
            <div className="filter-row filter-row-3">
              <label className="input-with-icon"><Icon name="search" /><input aria-label="Tìm trong kho tri thức" value={search} onChange={event => setSearch(event.target.value)} placeholder="Tìm tiêu đề, câu hỏi, nội dung, danh mục…" /></label>
              <select aria-label="Lọc danh mục tri thức" value={categoryFilter} onChange={event => setCategoryFilter(event.target.value)}>
                <option value="all">Tất cả danh mục</option>
                {knowledgeCategories.map(cat => <option key={cat} value={cat}>{knowledgeCategoryLabel(cat)}</option>)}
              </select>
              <select aria-label="Lọc trạng thái tri thức" value={filter} onChange={event => setFilter(event.target.value)}>
                <option value="all">Tất cả trạng thái</option>
                <option value="draft">Chưa xuất bản</option>
                <option value="unsent">Bản nháp chưa gửi duyệt</option>
                {importedIds.length > 0 && <option value="imported">Vừa nhập từ tệp ({importedIds.length})</option>}
                <option value="pending">Chờ duyệt</option><option value="returned">Đã trả lại</option>
                <option value="expiring">Sắp / đã hết hiệu lực{expiringKnowledgeCount > 0 ? ` (${expiringKnowledgeCount})` : ''}</option>
                <option value="needs_confirmation">Cần xác nhận</option>
                <option value="reviewed_public">Đã duyệt nguồn công khai</option>
                <option value="verified">Đã xác minh</option>
              </select>
            </div>
            {Array.isArray(rows) && <div className="admin-results" ref={resultsRef} tabIndex={-1}>
              <span aria-live="polite"><strong>{knowledge.length}</strong> / {rows.length} mục</span>
              {(search || filter !== 'all' || categoryFilter !== 'all' || knowledgeOrder !== 'default') &&
                <button className="text-button" onClick={clearFilters}>Đặt lại bộ lọc</button>}
              <select aria-label="Sắp xếp tri thức" value={knowledgeOrder} onChange={e => setKnowledgeOrder(e.target.value)}>
                <option value="default">Thứ tự mặc định</option>
                <option value="title">Tiêu đề A – Z</option>
                <option value="expiry">Hết hạn sớm nhất</option>
              </select>
              {pageCount > 1 && <>
                <button className="secondary" disabled={currentPage === 1} onClick={() => setKnowledgePage(currentPage - 1)}>Trước</button>
                <span>Trang {currentPage} / {pageCount}</span>
                <button className="secondary" disabled={currentPage === pageCount} onClick={() => setKnowledgePage(currentPage + 1)}>Sau</button>
              </>}
            </div>}
            {knowledgeBulkMode && knowledge.length > 0 && (
              <div className="panel bulk-toolbar">
                <label className="checkbox-field">
                  <input
                    type="checkbox"
                    checked={allKnowledgeSelected}
                    disabled={busy || !visibleKnowledgeIds.length}
                    onChange={() => setSelectedKnowledgeIds(allKnowledgeSelected
                      ? activeSelectedKnowledge.filter(id => !visibleKnowledgeIds.includes(id))
                      : [...new Set([...activeSelectedKnowledge, ...visibleKnowledgeIds])])}
                  />
                  <span>{activeSelectedKnowledge.length ? `Đã chọn ${activeSelectedKnowledge.length} mục` : `Chọn tất cả trên trang (${visibleKnowledgeIds.length} mục)`}</span>
                </label>
                {activeSelectedKnowledge.length > 0 && (
                  <div className="inline-actions">
                    {selectedToApprove.length > 0 && <button type="button" className="secondary compact-action" disabled={busy} onClick={() => runKnowledgeBulk(selectedToApprove, 'approve')}>
                      <Icon name="check" size={14} />Duyệt và xuất bản ({selectedToApprove.length})
                    </button>}
                    {!isAdmin && selectedDrafts.length > 0 && <button type="button" className="secondary compact-action" disabled={busy} onClick={() => runKnowledgeBulk(selectedDrafts, 'submit')}>
                      <Icon name="send" size={14} />Gửi duyệt ({selectedDrafts.length})
                    </button>}
                    {isAdmin && selectedToEdit.length > 0 && <><button type="button" className="secondary compact-action" disabled={busy} onClick={() => runKnowledgeBulk(selectedToEdit, 'publish')}>
                      <Icon name="check" size={14} />Xuất bản ({selectedToEdit.length})
                    </button>
                    <button type="button" className="secondary compact-action" disabled={busy} onClick={() => runKnowledgeBulk(selectedToEdit, 'unpublish')}>
                      Chuyển bản nháp
                    </button></>}
                    {selectedToEdit.length > 0 && <button type="button" className="danger-outline compact-action" disabled={busy} onClick={() => { setModalError(''); setBulkDeletingKnowledge(true) }}>
                      <Icon name="trash" size={14} />Xóa đã chọn
                    </button>}
                  </div>
                )}
              </div>
            )}
            {Array.isArray(rows) && (
              <div className={`knowledge-list ${loading ? 'is-refreshing' : ''}`}>
                {pageRows.length ? pageRows.map(row => (
                  <article className="panel knowledge-card" key={row.id}>
                    <div>
                      <div className="inline-actions">
                        {knowledgeBulkMode && selectable(row) && (
                          <input
                            type="checkbox"
                            className="card-select-check"
                            aria-label={`Chọn mục tri thức ${row.title}`}
                            checked={selectedSet.has(row.id)}
                            disabled={busy}
                            onChange={() => setSelectedKnowledgeIds(current => (current.includes(row.id) ? current.filter(id => id !== row.id) : [...current, row.id]))}
                          />
                        )}
                        <span className="eyebrow">{knowledgeCategoryLabel(row.category)}</span>
                        <Status value={row.status} />
                        <span className={`badge ${row.published ? 'success' : 'warning'}`}>{row.published ? 'Đã xuất bản' : 'Bản nháp'}</span>
                        {row.status === 'reviewed_public' && countFaqGuidesForKnowledge(row) > 0 && (
                          <span className="badge info">Có {countFaqGuidesForKnowledge(row)} hình minh họa</span>
                        )}
                        {knowledgeExpiryInfo(row) && (
                          <span className="badge warning">{knowledgeExpiryInfo(row).label}</span>
                        )}
                      </div>
                      <h3>{row.title}</h3>
                      {row.question !== row.title && <p>{row.question}</p>}
                      {row.review_state === 'pending' && <span className="badge info">{row.proposal ? 'Có đề xuất sửa chờ duyệt' : 'Chờ duyệt'}</span>}
                      {row.review_state === 'returned' && <p className="destructive-text">{row.proposal ? 'Đề xuất sửa bị trả lại' : 'Trả lại'} · {row.review_note}</p>}
                      {row.answer && <p className="subtle clamp-2">{row.answer.replace(/\*\*/g, '')}</p>}
                      {row.ai_instruction && <p className="destructive-text">Có câu giống chỉ dẫn gửi cho AI: “{row.ai_instruction}”. Hãy sửa trước khi xuất bản.</p>}
                      <ExternalLink className="text-button" href={row.source_url} fallback={<span className="subtle">{row.source_title || 'Nguồn tham khảo'}</span>}><Icon name="link" size={14} />{row.source_title || 'Nguồn tham khảo'}</ExternalLink>
                      <small className="block subtle">Đối chiếu: {displayDate(row.checked_at)}{row.valid_until ? ` · Hết hiệu lực: ${displayDate(row.valid_until)}` : ''}</small>
                    </div>
                    <div className="inline-actions">
                      <button className="text-button" onMouseEnter={() => { void Editorial.preload() }} onFocus={() => { void Editorial.preload() }} onClick={() => showPanel('versions', row)}>Phiên bản</button>
                      {(!row.published || row.review_state === 'pending') && <button className="secondary compact-action" onMouseEnter={() => { void Editorial.preload() }} onFocus={() => { void Editorial.preload() }} onClick={() => showPanel('review', row)}>
                        {row.review_state === 'pending' ? (isAdmin ? 'Kiểm duyệt' : 'Xem bản gửi') : 'Gửi duyệt'}
                      </button>}
                      {!isAdmin && row.published && row.review_state !== 'pending' && <button className="secondary compact-action" disabled={busy} onClick={() => { setModalError(''); setEditing(row) }}>
                        <Icon name="edit" size={14} />Đề xuất sửa
                      </button>}
                      {editable(row) && <>
                      {isAdmin && <button
                        type="button"
                        className="secondary compact-action"
                        disabled={busy}
                        onClick={() => runKnowledgeBulk([row.id], row.published ? 'unpublish' : 'publish')}
                      >
                        {row.published ? 'Gỡ xuất bản' : 'Xuất bản'}
                      </button>}
                      <span className="record-actions">
                        <button className="icon-button" aria-label={`Sửa ${row.title}`} onClick={() => { setModalError(''); setEditing(row) }}><Icon name="edit" size={18} /></button>
                        <button className="icon-button destructive-text" aria-label={`Thu hồi ${row.title}`} onClick={() => { setModalError(''); setRemoving({ path: `knowledge/${row.id}`, title: row.title, kind: 'knowledge' }) }}><Icon name="trash" size={18} /></button>
                      </span></>}
                    </div>
                  </article>
                )) : <Empty title="Không có mục phù hợp">Thêm mục tri thức, nhập từ tệp hoặc thay đổi bộ lọc để tiếp tục.</Empty>}
                {pageCount > 1 && (
                  <nav className="inline-actions pagination" aria-label="Phân trang kho tri thức">
                    <button className="secondary" disabled={currentPage === 1} onClick={() => turnKnowledgePage(currentPage - 1)}>Trang trước</button>
                    <span aria-live="polite">{currentPage} / {pageCount}</span>
                    <button className="secondary" disabled={currentPage === pageCount} onClick={() => turnKnowledgePage(currentPage + 1)}>Trang sau</button>
                  </nav>
                )}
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
                <Field label="Số trang tối đa"><input name="max_pages" type="number" defaultValue={3} min={1} max={10} required /></Field>
              </div>
              <button className="primary fit" disabled={busy}><Icon name="globe" size={18} />{busy ? 'Đang tạo…' : 'Tạo tác vụ thu thập'}</button>
            </form>
            <div className="inline-actions space-between">
              <Notice>Lịch thu thập định kỳ do máy chủ cấu hình. {hasActiveJobs ? 'Đang tự động cập nhật tiến độ mỗi 4 giây…' : 'Xem và duyệt bản nháp ở Kho tri thức.'}</Notice>
              {importedJobDrafts > 0 && (
                <button
                  type="button"
                  className="secondary fit"
                  onClick={() => { clearFilters(); setFilter('draft'); selectTab('knowledge') }}
                >
                  Duyệt bản nháp tại Kho tri thức
                </button>
              )}
            </div>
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
            {expiredSchedulesCount > 0 && (
              <Notice>Hiện có {expiredSchedulesCount} lịch phục vụ đã hết hạn hiệu lực — hãy cập nhật ngày hiệu lực hoặc xóa lịch cũ để tránh nhầm lẫn.</Notice>
            )}
            <form className="panel stack" onSubmit={schedule}>
              <div className="inline-actions space-between">
                <h3>Thêm lịch đã đối chiếu</h3>
                {latestSchedule && <button type="button" className="text-button" onClick={event => {
                  const { elements } = event.currentTarget.form
                  for (const key of ['verified_by', 'source_url', 'source_title']) elements[key].value = latestSchedule[key] || ''
                }}>Dùng nguồn và người xác minh của lịch gần nhất</button>}
              </div>
              <ScheduleFormFields closed={scheduleClosed} onWeekday={day => { setPrimaryDay(day); setScheduleDays(cur => (cur.includes(day) ? cur : [...cur, day])) }} />
              <div className="weekday-quick-box">
                <div className="inline-actions space-between">
                  <small className="subtle">Chọn các thứ trong tuần áp dụng:</small>
                  <div className="inline-actions">
                    <button type="button" className="text-button" onClick={() => setScheduleDays([0, 1, 2, 3, 4])}>Thứ 2 – Thứ 6</button>
                    <button type="button" className="text-button" onClick={() => setScheduleDays([0, 1, 2, 3, 4, 5])}>Thứ 2 – Thứ 7</button>
                    <button type="button" className="text-button" onClick={() => setScheduleDays([0, 1, 2, 3, 4, 5, 6])}>Cả tuần</button>
                    {scheduleDays.length > 1 && <button type="button" className="text-button" onClick={() => setScheduleDays([primaryDay])}>Chỉ ngày chính</button>}
                  </div>
                </div>
                <div className="inline-actions weekday-chips">
                  {weekdays.map((day, idx) => {
                    const active = scheduleDays.includes(idx)
                    return (
                      <button
                        key={day}
                        type="button"
                        className={`pill-button ${active ? 'active' : ''}`}
                        aria-pressed={active}
                        onClick={() => setScheduleDays(cur => (
                          cur.includes(idx) ? (cur.length > 1 ? cur.filter(d => d !== idx) : cur) : [...cur, idx]
                        ))}
                      >
                        {day}
                      </button>
                    )
                  })}
                </div>
              </div>
              <label className="checkbox-field"><input type="checkbox" name="closed" checked={scheduleClosed} onChange={event => setScheduleClosed(event.target.checked)} /><span>Nghỉ phục vụ cả ngày trong khoảng hiệu lực (lịch ngoại lệ)</span></label>
              <small className="subtle" aria-live="polite">Ngày sẽ lưu · {weekdays.filter((_, day) => scheduleDays.includes(day)).join(', ')}</small>
              <button className="primary fit" disabled={busy}>Lưu lịch phục vụ</button>
            </form>
            {Array.isArray(rows) && rows.length > 0 && (
              <div className="inline-actions admin-pills" role="group" aria-label="Lọc lịch theo cơ sở">
                {[
                  ['all', `Tất cả cơ sở (${rows.length})`],
                  ['1', `Cơ sở 1 (${rows.filter(r => String(r.branch) === '1').length})`],
                  ['2', `Cơ sở 2 (${rows.filter(r => String(r.branch) === '2').length})`],
                  ['3', `Cơ sở 3 (${rows.filter(r => String(r.branch) === '3').length})`],
                ].map(([val, label]) => (
                  <button key={val} type="button" className={`pill-button ${branchFilter === val ? 'active' : ''}`} aria-pressed={branchFilter === val} onClick={() => setBranchFilter(val)}>
                    {label}
                  </button>
                ))}
              </div>
            )}
            {Array.isArray(rows) && (
              <div className="results-list">
                {filteredSchedules.length ? filteredSchedules.map(row => {
                  const branchName = formatBranch(row.branch)
                  const validity = scheduleValidityBadge(row)
                  return (
                  <article className="panel job-card" key={row.id}>
                    <div>
                      <div className="inline-actions">
                        <span className={`badge ${validity.tone}`}>{validity.label}</span>
                        {row.closed && <Status value="closed" />}
                      </div>
                      <h3>{branchName} · {weekdays[row.weekday] || row.weekday}</h3>
                      <p>{row.closed ? 'Nghỉ phục vụ cả ngày' : `${row.opens} – ${row.closes}`} · {displayDate(row.valid_from)} đến {displayDate(row.valid_until)}</p>
                      <small>{row.note} · Xác minh: {row.verified_by}</small>
                      <ExternalLink className="text-button" href={row.source_url} fallback={<span className="subtle">{row.source_title || 'Nguồn lịch phục vụ'}</span>}>{row.source_title || 'Nguồn lịch phục vụ'}<Icon name="link" size={14} /></ExternalLink>
                    </div>
                    <div className="inline-actions">
                      <button
                        type="button"
                        className="icon-button"
                        aria-label={`Sửa lịch ${branchName} ${weekdays[row.weekday]}`}
                        onClick={() => {
                          setModalError('')
                          setEditScheduleClosed(Boolean(row.closed))
                          setEditingSchedule(row)
                        }}
                      >
                        <Icon name="edit" size={18} />
                      </button>
                      <button className="icon-button destructive-text" aria-label={`Xóa lịch ${branchName} ${weekdays[row.weekday]}`} onClick={() => { setModalError(''); setRemoving({ path: `schedules/${row.id}`, title: `${branchName} · ${weekdays[row.weekday]}`, kind: 'schedule' }) }}>
                        <Icon name="trash" size={18} />
                      </button>
                    </div>
                  </article>
                  )
                }) : <Empty icon="clock" title="Chưa có lịch đã xác minh">Thêm lịch khi có nguồn đối chiếu và thời gian hiệu lực cụ thể.</Empty>}
              </div>
            )}
          </>
        )}
          {tab === 'users' && rows && (
            <UsersAdmin
              rows={rows}
              currentUser={user}
              busy={busy || loading}
              modalError={modalError}
              clearModalError={clearModalError}
              query={userQuery}
              onQuery={setUserQuery}
              onMutate={mutate}
            />
          )}
          {tab === 'audit' && (
            <AuditAdmin
              rows={rows}
              loading={loading}
              query={auditQuery}
              onQuery={setAuditQuery}
            />
          )}
          {tab === 'sync' && rows && (
            <SyncAdmin
              rows={rows}
              loading={loading}
              onRefresh={handleRefresh}
            />
          )}
          {tab === 'circulation' && circulationEnabled && <CirculationAdmin key={loanFilter} initialFilter={loanFilter} refreshVersion={version} />}
          {tab === 'status' && rows && (
            <AdminOverview
              rows={rows}
              busy={busy}
              circulationEnabled={circulationEnabled}
              onNavigateTab={selectTab}
              onStart={startOn}
              onReindex={(namespace = 'knowledge') => mutate(
                namespace === 'knowledge' ? 'reindex' : `reindex?namespace=${namespace}`,
                {
                  message: namespace === 'books'
                    ? 'Đã cập nhật chỉ mục ngữ nghĩa cho danh mục sách.'
                    : 'Đã yêu cầu cập nhật chỉ mục. Xem trạng thái hệ thống để kiểm tra kết quả.',
                },
              )}
            />
          )}
          {tab !== 'circulation' && !rows && !error && <AdminLoading>Đang tải dữ liệu quản trị…</AdminLoading>}
        </Suspense>
        </ErrorBoundary>
      </section>
      )}
      {editing && (
        <ErrorBoundary resetKey={`knowledge-form-${editing.id ?? 'new'}`} onClose={() => setEditing(null)}>
          <Suspense fallback={panelFallback}>
            <KnowledgeForm
              key={editing.id ?? 'new'}
              entry={editing}
              isAdmin={isAdmin}
              busy={busy}
              error={modalError}
              conflict={conflict}
              current={conflict && Array.isArray(rows) ? rows.find(row => row.id === editing.id) : null}
              onSave={saveKnowledge}
              onOpenEntry={openEntry}
              onClose={() => { setModalError(''); setEditing(null) }}
            />
          </Suspense>
        </ErrorBoundary>
      )}
      {importingKnowledge && (
        <ErrorBoundary resetKey="knowledge-import" onClose={() => setImportingKnowledge(false)}>
          <Suspense fallback={panelFallback}>
            <ImportModal
              target="knowledge" canPublish={isAdmin}
              busy={busy}
              error={modalError}
              onClearError={clearModalError}
              onMutate={mutate}
              onImported={result => { if (Array.isArray(result?.ids)) setImportedIds(result.ids) }}
              onClose={() => setImportingKnowledge(false)}
            />
          </Suspense>
        </ErrorBoundary>
      )}
      {bulkDeletingKnowledge && (
        <Modal title={`Thu hồi ${selectedToEdit.length} mục tri thức đã chọn?`} onClose={() => { if (!busy) { setModalError(''); setBulkDeletingKnowledge(false) } }}>
          <p>Các mục này sẽ bị xóa vĩnh viễn và ngừng được dùng để trả lời bạn đọc.</p>
          <ErrorNotice>{modalError}</ErrorNotice>
          <div className="form-actions">
            <button type="button" className="secondary" disabled={busy} onClick={() => { setModalError(''); setBulkDeletingKnowledge(false) }}>Hủy</button>
            <button
              type="button"
              className="danger"
              disabled={busy}
              onClick={async () => {
                if (await runKnowledgeBulk(selectedToEdit, 'delete', { inModal: true })) {
                  setModalError('')
                  setBulkDeletingKnowledge(false)
                }
              }}
            >
              {busy ? 'Đang xử lý…' : `Xác nhận thu hồi (${selectedToEdit.length})`}
            </button>
          </div>
        </Modal>
      )}
      {editingSchedule && (
        <Modal title="Sửa lịch phục vụ" unsavedChanges={scheduleDirty} onClose={() => { if (!busy) { setModalError(''); setScheduleDirty(false); setEditingSchedule(null) } }}>
          <form className="stack" key={editingSchedule.id} onInput={() => setScheduleDirty(true)} onChange={() => setScheduleDirty(true)} onSubmit={saveScheduleEdit}>
            <ScheduleFormFields initial={editingSchedule} closed={editScheduleClosed} />
            <label className="checkbox-field"><input type="checkbox" name="closed" checked={editScheduleClosed} onChange={event => setEditScheduleClosed(event.target.checked)} /><span>Nghỉ phục vụ cả ngày trong khoảng hiệu lực</span></label>
            <ErrorNotice>{modalError}</ErrorNotice>
            <div className="form-actions">
              <button type="button" className="secondary" disabled={busy} onClick={() => { setModalError(''); setEditingSchedule(null) }}>Hủy</button>
              <button className="primary" disabled={busy}>{busy ? 'Đang lưu…' : 'Cập nhật lịch'}</button>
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
