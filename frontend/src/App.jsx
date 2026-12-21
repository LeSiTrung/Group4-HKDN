import AdminFinder from './components/AdminFinder.jsx'
import Shortcuts from './components/Shortcuts.jsx'
import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, quoteBookTitle, resetApiSession } from './services/chatApi.js'
import { useServerRetryUntil } from './services/serverCooldown.js'
import ChatWindow, { clearGuestSession } from './components/ChatWindow.jsx'
import { Empty, ErrorBoundary, ErrorNotice, Icon, Modal } from './components/UI.jsx'
import { Account, Admin, AuthModal, Catalog, DemoLibrary, Loans, preloadAdminTab, Study } from '@views'
import { applyTheme, getStoredTheme, revealTheme } from './utils/theme.js'
import { firstInitial } from './utils/text.js'
import uthLogo from './assets/uth-logo.png'
const navigation = [
  { id: 'chat', title: 'Trợ lý thư viện', short: 'Trợ lý', icon: 'chat' },
  { id: 'catalog', title: 'Tra cứu tài liệu', short: 'Tra cứu', icon: 'search' },
  { id: 'study', title: 'Góc học tập', short: 'Học tập', icon: 'book' },
  { id: 'loans', title: 'Sách đang mượn', short: 'Mượn trả', icon: 'loans' },
]
const demoLink = { id: 'demo-library', title: 'Thư viện mẫu', icon: 'book' }
const adminGroups = [
  {
    label: 'ĐIỀU HÀNH',
    items: [
      { id: 'status', title: 'Tổng quan & Hệ thống', icon: 'monitor', adminOnly: true },
      { id: 'tasks', title: 'Công việc & đối chiếu', icon: 'check' },
      { id: 'circulation', title: 'Quản lý mượn trả', icon: 'loans', requiresCirculation: true },
      { id: 'renewals', title: 'Yêu cầu gia hạn', icon: 'refresh' },
      { id: 'users', title: 'Tài khoản người dùng', icon: 'user', adminOnly: true },
    ],
  },
  {
    label: 'TÀI NGUYÊN',
    items: [
      { id: 'books', title: 'Danh mục tài liệu', icon: 'book' },
      { id: 'knowledge', title: 'Kho tri thức', icon: 'file' },
      { id: 'schedules', title: 'Lịch phục vụ', icon: 'clock' },
      { id: 'jobs', title: 'Thu thập dữ liệu', icon: 'globe', adminOnly: true },
      { id: 'sync', title: 'Đồng bộ OPAC / DSpace', icon: 'refresh', adminOnly: true },
    ],
  },
  {
    label: 'CHATBOT & KIỂM DUYỆT',
    items: [
      { id: 'feedback', title: 'Phản hồi chatbot', icon: 'thumb' },
      { id: 'gaps', title: 'Khoảng trống tri thức', icon: 'info' },
      { id: 'audit', title: 'Nhật ký kiểm duyệt', icon: 'shield', adminOnly: true },
    ],
  },
]
const adminNavItems = adminGroups.flatMap(group => group.items)
const adminTabIds = new Set(adminNavItems.map(item => item.id))
const adminOnlyTabIds = new Set(adminNavItems.filter(item => item.adminOnly).map(item => item.id))
const isStaffRole = role => role === 'admin' || role === 'librarian'
const defaultPortalTabForRole = role => (role === 'admin' ? 'status' : 'knowledge')
const resolvePortalTabForRole = (tab, role) => {
  const safe = adminTabIds.has(tab) ? tab : defaultPortalTabForRole(role)
  if (role !== 'admin' && adminOnlyTabIds.has(safe)) return defaultPortalTabForRole(role)
  return safe
}
const route = () => {
  const raw = location.hash.slice(1).split('?')[0]
  if (raw === 'admin' || raw.startsWith('admin/')) return 'admin'
  return ['chat', 'study', 'catalog', 'loans', 'account', demoLink.id].includes(raw) ? raw : 'chat'
}
const adminSectionFromHash = () => {
  const raw = location.hash.slice(1).split('?')[0]
  if (raw.startsWith('admin/')) {
    const sub = raw.slice('admin/'.length)
    if (adminTabIds.has(sub)) return sub
  }
  return 'status'
}

const THEME_META = {
  system: { icon: 'monitor', label: 'Giao diện theo hệ thống', next: 'light' },
  light: { icon: 'sun', label: 'Giao diện sáng', next: 'dark' },
  dark: { icon: 'moon', label: 'Giao diện tối', next: 'system' },
}

function groupHistory(items) {
  const hasTimestamps = items.some(item => item.updated_at || item.created_at)
  if (!hasTimestamps) return [{ label: '', items }]
  const now = new Date()
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  const sevenDaysAgo = startOfToday - 6 * 86400000
  const groups = { today: [], week: [], older: [] }
  for (const item of items) {
    const raw = item.updated_at || item.created_at
    const ts = raw ? new Date(raw).getTime() : NaN
    if (!Number.isNaN(ts) && ts >= startOfToday) groups.today.push(item)
    else if (!Number.isNaN(ts) && ts >= sevenDaysAgo) groups.week.push(item)
    else groups.older.push(item)
  }
  return [
    { label: 'Hôm nay', items: groups.today },
    { label: '7 ngày qua', items: groups.week },
    { label: 'Cũ hơn', items: groups.older },
  ].filter(group => group.items.length > 0)
}

function AuthDialog({ onClose, onSuccess }) {
  const [retried, setRetried] = useState(false)
  return (
    <ErrorBoundary onReset={AuthModal.reset} renderFallback={retry => (
      <Modal title="Không tải được hộp đăng nhập" className="auth-modal"
        onClose={() => { AuthModal.reset(); onClose() }}>
        <ErrorNotice>{retried
          ? 'Vẫn không mở được hộp đăng nhập. Bạn có thể đóng để tiếp tục, hoặc tải lại trang.'
          : 'Bạn có thể thử lại hoặc đóng hộp này để tiếp tục soạn câu hỏi.'}</ErrorNotice>
        <div className="inline-actions">
          {!retried && <button type="button" className="primary" data-autofocus
            onClick={() => { setRetried(true); retry() }}>Thử lại</button>}
          <button type="button" className={retried ? 'primary' : 'secondary'} data-autofocus={retried ? true : undefined}
            onClick={() => window.location.reload()}>Tải lại trang</button>
        </div>
      </Modal>
    )}>
      <Suspense fallback={null}>
        <AuthModal onClose={onClose} onSuccess={onSuccess} />
      </Suspense>
    </ErrorBoundary>
  )
}

export default function App() {
  const [view, setView] = useState(route)
  const [adminTab, setAdminTab] = useState(adminSectionFromHash)
  const [user, setUser] = useState(null)
  const [sessionLoading, setSessionLoading] = useState(true)
  const [health, setHealth] = useState(null)
  const [connected, setConnected] = useState(false)
  const resting = Boolean(useServerRetryUntil())
  const connectionLabel = resting ? 'Dịch vụ tạm nghỉ'
    : connected ? 'Đã kết nối dịch vụ thư viện' : 'Chưa kết nối được dịch vụ thư viện'
  const [auth, setAuth] = useState(false)
  const [drawer, setDrawer] = useState(false)
  const [error, setError] = useState('')
  const [deleteError, setDeleteError] = useState('')
  const [history, setHistory] = useState([])
  const [historySearch, setHistorySearch] = useState('')
  const [historyError, setHistoryError] = useState('')
  const [historyVersion, setHistoryVersion] = useState(0)
  const [historyLoading, setHistoryLoading] = useState(false)
  const [activeId, setActiveId] = useState(null)
  const [openedId, setOpenedId] = useState(null)
  const [chatKey, setChatKey] = useState(0)
  const [pendingPrompt, setPendingPrompt] = useState(null)
  const [deleting, setDeleting] = useState(null)
  const [busy, setBusy] = useState(false)
  const [adminBadges, setAdminBadges] = useState({})
  const [badgeTick, setBadgeTick] = useState(0)
  const refreshAdminBadges = useCallback(() => setBadgeTick(c => c + 1), [])
  const [themePref, setThemePref] = useState(getStoredTheme)
  const compactNav = isStaffRole(user?.role) ? '(max-width: 960px)' : '(max-width: 700px)'
  const [isMobile, setIsMobile] = useState(() => Boolean(window.matchMedia?.(compactNav)?.matches))
  const [routeAnnouncement, setRouteAnnouncement] = useState('')
  const sidebar = useRef(null)
  const menuButton = useRef(null)
  const sessionVersion = useRef(0)
  const deletingPending = useRef(false)
  const previousRouteKey = useRef(null)

  const checkHealth = useCallback((isMounted = () => true) => {
    return api('/health')
      .then(data => { if (isMounted()) { setHealth(data); setConnected(true) } })
      .catch(() => { if (isMounted()) setConnected(false) })
  }, [])

  useEffect(() => {
    applyTheme(themePref)
    if (themePref !== 'system') return
    const media = window.matchMedia?.('(prefers-color-scheme: dark)')
    if (!media?.addEventListener) return
    const changed = () => applyTheme('system')
    media.addEventListener('change', changed)
    return () => media.removeEventListener('change', changed)
  }, [themePref])

  useEffect(() => {
    const media = window.matchMedia?.(compactNav)
    setIsMobile(Boolean(media?.matches))
    if (!media?.addEventListener) return
    const changed = () => { setIsMobile(media.matches); setDrawer(false) }
    media.addEventListener('change', changed)
    return () => media.removeEventListener('change', changed)
  }, [compactNav])

  useEffect(() => {
    const expired = () => {
      resetSession()
      navigate('chat')
      setError('Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại để tiếp tục.')
    }
    window.addEventListener('library-session-expired', expired)
    return () => window.removeEventListener('library-session-expired', expired)
  }, [])

  useEffect(() => {
    let ignore = false
    if (route() === 'admin') {
      void Admin.preload()
      // Load the route's code alongside session discovery. Data still waits for authorization.
      void preloadAdminTab(adminSectionFromHash() || 'status')
    }
    api('/auth/me')
      .then(data => { if (!ignore) { resetApiSession(data.sessionMarker); setUser(data.user) } })
      .catch(err => { if (!ignore && err.status !== 401 && !err.retryUntil) setError(err.message) })
      .finally(() => { if (!ignore) setSessionLoading(false) })
    void checkHealth(() => !ignore)
    const hashChanged = () => { setView(route()); setAdminTab(adminSectionFromHash()); setDrawer(false) }
    const handleOnline = () => { void checkHealth(() => !ignore) }
    const handleOffline = () => { if (!ignore) setConnected(false) }
    window.addEventListener('hashchange', hashChanged)
    window.addEventListener('online', handleOnline)
    window.addEventListener('offline', handleOffline)
    return () => {
      ignore = true
      window.removeEventListener('hashchange', hashChanged)
      window.removeEventListener('online', handleOnline)
      window.removeEventListener('offline', handleOffline)
    }
  }, [checkHealth])

  useEffect(() => {
    if (connected || sessionLoading) return
    let ignore = false
    const timer = setInterval(() => {
      if (navigator.onLine !== false) void checkHealth(() => !ignore)
    }, 15000)
    return () => { ignore = true; clearInterval(timer) }
  }, [connected, sessionLoading, checkHealth])

  const isAdmin = user?.role === 'admin'
  const isLibrarian = user?.role === 'librarian'
  const isStaff = isStaffRole(user?.role)

  useEffect(() => {
    if (!isStaff) return
    void Admin.preload()
    void Account.preload()
    const allowedTab = resolvePortalTabForRole(adminSectionFromHash(), user.role)
    if (view !== 'admin' && view !== 'account') {
      const targetHash = allowedTab === 'status' ? 'admin' : `admin/${allowedTab}`
      if (location.hash.slice(1).split('?')[0] !== targetHash) {
        try { window.history.replaceState(null, '', `#${targetHash}`) } catch { location.hash = targetHash }
      }
      setView('admin')
      setAdminTab(allowedTab)
    } else if (view === 'admin' && !isAdmin && adminOnlyTabIds.has(adminTab)) {
      const fallback = defaultPortalTabForRole(user.role)
      const targetHash = `admin/${fallback}`
      try { window.history.replaceState(null, '', `#${targetHash}`) } catch { location.hash = targetHash }
      setAdminTab(fallback)
    }
  }, [isStaff, isAdmin, user?.role, view, adminTab])

  useEffect(() => {
    if (!isStaff) { setAdminBadges({}); return }
    let ignore = false
    const controller = new AbortController()
    api('/admin/badges', { signal: controller.signal })
      .then(data => {
        if (!ignore && data && typeof data === 'object' && !Array.isArray(data)) {
          setAdminBadges({
            knowledge: Number(data.knowledge || 0),
            gaps: Number(data.gaps || 0),
            renewals: Number(data.renewals || 0),
            circulation: Number(data.circulation || 0),
            tasks: Number(data.tasks || 0),
          })
        }
      })
      .catch(() => {})
    return () => { ignore = true; controller.abort() }
  }, [isStaff, user?.id, badgeTick])

  useEffect(() => {
    if (!user || isStaffRole(user.role)) { setHistory([]); setHistorySearch(''); setHistoryError(''); setHistoryLoading(false); return }
    void Account.preload()
    let ignore = false
    setHistoryLoading(true)
    api('/conversations')
      .then(data => { if (!ignore) { setHistory(data); setHistoryError('') } })
      .catch(err => { if (!ignore) setHistoryError(err.message) })
      .finally(() => { if (!ignore) setHistoryLoading(false) })
    return () => { ignore = true }
  }, [user, historyVersion])

  useEffect(() => {
    if (!drawer) return
    sidebar.current?.querySelector('button')?.focus()
    const escape = event => {
      if (event.key === 'Escape') setDrawer(false)
      if (event.key === 'Tab') {
        const controls = [...(sidebar.current?.querySelectorAll('a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])') || [])]
          .filter(el => !el.hidden && !el.closest('[hidden], [inert]') && getComputedStyle(el).display !== 'none' && getComputedStyle(el).visibility !== 'hidden')
        if (!controls.length) return
        const first = controls[0], last = controls.at(-1)
        const outside = !controls.includes(document.activeElement)
        if (event.shiftKey && (document.activeElement === first || outside)) { event.preventDefault(); last.focus() }
        else if (!event.shiftKey && (document.activeElement === last || outside)) { event.preventDefault(); first.focus() }
      }
    }
    window.addEventListener('keydown', escape)
    return () => { window.removeEventListener('keydown', escape); menuButton.current?.focus() }
  }, [drawer])

  useEffect(() => {
    const viewport = window.visualViewport
    if (!isMobile || !viewport) return
    const root = document.documentElement
    function fitKeyboard() {
      const covered = viewport.scale === 1 && window.innerHeight - viewport.height > 120
      root.classList.toggle('keyboard-open', covered)
      if (covered) root.style.setProperty('--keyboard-height-available', viewport.height + 'px')
      else root.style.removeProperty('--keyboard-height-available')
    }
    fitKeyboard()
    viewport.addEventListener('resize', fitKeyboard)
    return () => {
      viewport.removeEventListener('resize', fitKeyboard)
      root.classList.remove('keyboard-open')
      root.style.removeProperty('--keyboard-height-available')
    }
  }, [isMobile])

  useEffect(() => {
    if (isMobile && document.scrollingElement) document.scrollingElement.scrollTop = 0
  }, [isMobile, view, adminTab])

  function navigate(next) {
    if (location.hash.slice(1).split('?')[0] !== next) location.hash = next
    setView(next)
    setDrawer(false)
  }

  const navigateAdmin = useCallback((nextTab = 'status') => {
    const safeTab = resolvePortalTabForRole(nextTab, user?.role || 'admin')
    const targetHash = safeTab === 'status' ? 'admin' : `admin/${safeTab}`
    if (location.hash.slice(1).split('?')[0] !== targetHash) location.hash = targetHash
    setAdminTab(safeTab)
    setView('admin')
    setDrawer(false)
  }, [user?.role])

  function openChat(id = null) {
    if (id === null) clearGuestSession()
    setOpenedId(id)
    setActiveId(id)
    setChatKey(current => current + 1)
    navigate('chat')
  }

  function resetSession(nextUser = null, marker = null) {
    try {
      const draftKeys = []
      for (let i = 0; i < sessionStorage.length; i++) {
        const key = sessionStorage.key(i)
        if (key && key.startsWith('uth-draft:')) draftKeys.push(key)
      }
      for (const key of draftKeys) sessionStorage.removeItem(key)
    } catch { /* Optional session storage. */ }
    sessionVersion.current++
    deletingPending.current = false
    clearGuestSession()
    resetApiSession(marker)
    setUser(nextUser)
    setOpenedId(null)
    setActiveId(null)
    setChatKey(current => current + 1)
    setPendingPrompt(null)
    setAuth(false)
    setDeleting(null)
    setDeleteError('')
    setBusy(false)
    setError('')
    setHistory([])
    setHistorySearch('')
    setHistoryError('')
    setHistoryLoading(false)
    setMatches(null)
    setReminder(null)
    setAdminBadges({})
    if (isStaffRole(nextUser?.role)) {
      const nextTab = resolvePortalTabForRole(adminSectionFromHash(), nextUser.role)
      const targetHash = nextTab === 'status' ? 'admin' : `admin/${nextTab}`
      if (location.hash.slice(1).split('?')[0] !== targetHash) {
        try { history.replaceState(null, '', `#${targetHash}`) } catch { location.hash = targetHash }
      }
      setAdminTab(nextTab)
      setView('admin')
    }
  }

  async function logout() {
    const version = sessionVersion.current
    setError('')
    try {
      await api('/auth/logout', { method: 'POST' })
      if (version !== sessionVersion.current) return
      resetSession()
      navigate('chat')
    } catch (err) {
      if (version === sessionVersion.current) setError(err.message)
      throw err
    }
  }

  async function deleteConversation() {
    if (deletingPending.current || !deleting) return
    deletingPending.current = true
    const version = sessionVersion.current
    setBusy(true); setDeleteError('')
    try {
      await api(`/conversations/${deleting.id}`, { method: 'DELETE' })
      if (version !== sessionVersion.current) return
      if (activeId === deleting.id) openChat()
      setHistoryVersion(current => current + 1)
      setDeleting(null)
      setDeleteError('')
    } catch (err) {
      if (version === sessionVersion.current) setDeleteError(err.message)
    } finally {
      if (version === sessionVersion.current) {
        deletingPending.current = false
        setBusy(false)
      }
    }
  }

  function cycleTheme(event) {
    const next = THEME_META[themePref]?.next || 'light'
    revealTheme(next, event.currentTarget, setThemePref)
  }

  function preloadView(id) {
    if (id === 'catalog') void Catalog.preload()
    else if (id === 'study') void Study.preload()
    else if (id === 'loans') void Loans.preload()
    else if (id === 'demo-library') void DemoLibrary.preload()
    else if (id === 'admin') void Admin.preload()
    else if (id === 'account') void Account.preload()
  }

  const demoEnabled = health?.capabilities?.demo_reservations
  const circulationEnabled = Boolean(health?.capabilities?.circulation)
  const [reminder, setReminder] = useState(null)
  const readingLoans = view === 'loans'
  useEffect(() => {
    setReminder(null)
    if (!user || isStaff || !circulationEnabled || readingLoans) return
    let controller = null
    const load = () => {
      controller?.abort()
      const current = new AbortController()
      controller = current
      api('/circulation/loans?status=checked_out&page_size=1', { signal: current.signal })
        .then(data => {
          if (!current.signal.aborted) setReminder({ owner: user.id, count: data?.summary?.due_soon?.length || 0 })
        }).catch(() => {})
    }
    load()
    window.addEventListener('focus', load)
    return () => { controller?.abort(); window.removeEventListener('focus', load) }
  }, [user, isStaff, circulationEnabled, readingLoans])
  const links = demoEnabled ? [...navigation, demoLink] : navigation
  const visibleAdminGroups = useMemo(() => (
    adminGroups
      .map(group => ({
        ...group,
        items: group.items.filter(item => (isAdmin || !item.adminOnly) && (!item.requiresCirculation || circulationEnabled)),
      }))
      .filter(group => group.items.length > 0)
  ), [isAdmin, circulationEnabled])
  const effectiveAdminTab = isStaff ? resolvePortalTabForRole(adminTab, user.role) : adminTab
  const activeAdminTitle = adminNavItems.find(item => item.id === effectiveAdminTab)?.title || (isAdmin ? 'Tổng quan & Hệ thống' : 'Kho tri thức')
  const title = isStaff
    ? (view === 'account' ? (isAdmin ? 'Tài khoản quản trị' : 'Tài khoản thủ thư') : activeAdminTitle)
    : ([...navigation, demoLink].find(item => item.id === view)?.title || (view === 'admin' ? 'Quản trị dự án' : 'Tài khoản'))
  const activeTab = navigation.findIndex(item => item.id === view)
  const themeInfo = THEME_META[themePref] || THEME_META.system

  useEffect(() => {
    document.title = isAdmin
      ? `Quản trị Thư viện UTH · ${title}`
      : isLibrarian
        ? `Thủ thư UTH · ${title}`
        : `Thư viện UTH · ${title}`
    const routeKey = `${view}:${isStaff ? effectiveAdminTab : ''}`
    if (previousRouteKey.current !== null && previousRouteKey.current !== routeKey) {
      setRouteAnnouncement(`Đã chuyển đến trang ${title}`)
    }
    previousRouteKey.current = routeKey
  }, [isAdmin, isLibrarian, isStaff, title, view, effectiveAdminTab])

  const [matches, setMatches] = useState(null)
  useEffect(() => {
    const q = historySearch.trim()
    if (!q || !user || isStaffRole(user.role)) return
    const controller = new AbortController()
    const timer = setTimeout(async () => {
      try {
        const rows = await api('/conversations?q=' + encodeURIComponent(q), { signal: controller.signal })
        if (!controller.signal.aborted) setMatches({ user, q, historyVersion, ids: new Set(rows.map(row => row.id)) })
      } catch {
        if (!controller.signal.aborted) setMatches({ user, q, historyVersion, failed: true })
      }
    }, 250)
    return () => { clearTimeout(timer); controller.abort() }
  }, [user, historySearch, historyVersion])
  const currentMatches = matches?.user === user && matches?.historyVersion === historyVersion && matches?.q === historySearch.trim() ? matches : null
  const filteredHistory = useMemo(() => {
    const needle = historySearch.trim().toLocaleLowerCase('vi')
    if (!needle) return history
    return history.filter(item => currentMatches?.ids?.has(item.id) || String(item.title || '').toLocaleLowerCase('vi').includes(needle))
  }, [history, historySearch, currentMatches])

  const historyGroups = useMemo(() => groupHistory(filteredHistory), [filteredHistory])

  const handleAskAssistantFromBook = useCallback(book => {
    setPendingPrompt({
      text: `Cho tôi biết thông tin và tóm tắt tài liệu ${quoteBookTitle(book.title)}`,
      bookId: book.id,
      bookTitle: book.title || '',
      autoSend: true,
      id: Date.now(),
    })
    navigate('chat')
  }, [])

  const consumePrompt = useCallback(() => setPendingPrompt(null), [])
  const openAuthModal = useCallback(() => setAuth(true), [])
  const handleChatCreated = useCallback(id => {
    setActiveId(id)
    if (user) setHistoryVersion(current => current + 1)
  }, [user])

  const mobileAdminPicker = isMobile && isStaff && view === 'admin' && (
    <select aria-label="Chuyển mục quản trị" value={effectiveAdminTab} onChange={event => navigateAdmin(event.target.value)}>
      {visibleAdminGroups.map(group => <optgroup key={group.label} label={group.label}>
        {group.items.map(item => {
          const count = Number(adminBadges[item.id] || 0)
          return <option key={item.id} value={item.id}>{item.title}{count > 0 ? ` (${count > 99 ? '99+' : count})` : ''}</option>
        })}
      </optgroup>)}
    </select>
  )

  return (
    <div className={`app-shell ${isStaff ? 'is-admin-shell' : ''}`}>
      <div className="sr-only" aria-live="polite" aria-atomic="true">{routeAnnouncement}</div>
      <a href="#main-content" className="skip-link" onClick={event => { event.preventDefault(); document.getElementById('main-content')?.focus() }}>Chuyển đến nội dung</a>
      {drawer && <button className="sidebar-backdrop" aria-label="Đóng điều hướng" onClick={() => setDrawer(false)} />}
      <aside ref={sidebar} id="app-navigation" className={`sidebar ${drawer ? 'is-open' : ''}`} inert={isMobile && !drawer} role={isMobile && drawer ? 'dialog' : undefined} aria-modal={isMobile && drawer ? 'true' : undefined} aria-label={isStaff ? 'Điều hướng quản trị dự án' : 'Điều hướng thư viện'}>
        <button className="icon-button sidebar-close" aria-label="Đóng điều hướng" onClick={() => setDrawer(false)}><Icon name="close" /></button>
        {isStaff ? (
          <>
            <a className="brand" href={isAdmin ? '#admin' : '#admin/knowledge'} onClick={event => { event.preventDefault(); navigateAdmin(defaultPortalTabForRole(user.role)) }} aria-label={isAdmin ? 'Cổng quản trị Thư viện UTH' : 'Không gian thủ thư Thư viện UTH'}>
              <img src={uthLogo} width="364" height="69" alt="" />
              <span className="brand-stack">
                <span>Thư viện UTH</span>
                <small className="brand-role">{isAdmin ? 'Quản trị' : 'Không gian nghiệp vụ thủ thư'}</small>
              </span>
            </a>
            <nav className="admin-sidebar-nav" aria-label="Điều hướng quản trị">
              {visibleAdminGroups.map(group => (
                <div className="admin-nav-group" key={group.label}>
                  <span className="nav-label">{group.label}</span>
                  {group.items.map(item => {
                    const current = view === 'admin' && effectiveAdminTab === item.id
                    const href = item.id === 'status' ? '#admin' : `#admin/${item.id}`
                    const badgeCount = Number(adminBadges[item.id] || 0)
                    return (
                      <a
                        key={item.id}
                        href={href}
                        onClick={event => { event.preventDefault(); navigateAdmin(item.id) }}
                        onMouseEnter={() => { preloadView('admin'); void preloadAdminTab(item.id) }}
                        onFocus={() => { preloadView('admin'); void preloadAdminTab(item.id) }}
                        className="nav-link"
                        aria-current={current ? 'page' : undefined}
                      >
                        <Icon name={item.icon} size={18} />
                        <span className="nav-link-label">{item.title}</span>
                        {badgeCount > 0 && (
                          <span className="nav-badge" title={`${badgeCount} mục cần xử lý`}>
                            <span aria-hidden="true">{badgeCount > 99 ? '99+' : badgeCount}</span>
                            <span className="sr-only"> ({badgeCount} mục cần xử lý)</span>
                          </span>
                        )}
                      </a>
                    )
                  })}
                </div>
              ))}
            </nav>
          </>
        ) : (
          <>
            <a className="brand" href="#chat" onClick={event => { event.preventDefault(); navigate('chat') }} aria-label="Thư viện UTH, trang chủ">
              <img src={uthLogo} width="364" height="69" alt="" />
              <span>Thư viện UTH</span>
            </a>
            <button className="new-chat" onClick={() => openChat()}><Icon name="plus" size={18} />Cuộc trò chuyện mới</button>
            <nav aria-label="Điều hướng chính">
              {links.map(item => (
                <a
                  key={item.id}
                  href={`#${item.id}`}
                  onClick={() => navigate(item.id)}
                  onMouseEnter={() => preloadView(item.id)}
                  onFocus={() => preloadView(item.id)}
                  className="nav-link"
                  aria-current={view === item.id ? 'page' : undefined}
                >
                  <Icon name={item.icon} /><span>{item.title}</span>
                  {item.id === 'loans' && reminder?.owner === user?.id && reminder?.count > 0 && (
                    <span className="nav-badge" title="Đến hạn trong 3 ngày tới">{reminder.count} sắp hạn</span>
                  )}
                </a>
              ))}
            </nav>
            <div className="history-heading">
              <span className="nav-label">TRÒ CHUYỆN GẦN ĐÂY</span>
              {user && <button className="sidebar-icon" aria-label="Làm mới lịch sử" onClick={() => setHistoryVersion(current => current + 1)} disabled={historyLoading}><Icon name="refresh" size={14} /></button>}
            </div>
            {user && history.length > 0 && (
              <div className="history-search">
                <input
                  type="search"
                  aria-label="Tìm cuộc trò chuyện"
                  placeholder="Tìm tiêu đề và nội dung…"
                  maxLength={120}
                  value={historySearch}
                  onChange={event => setHistorySearch(event.target.value)}
                />
                {currentMatches?.failed && <small>Chỉ tìm được theo tiêu đề.</small>}
                {historySearch.trim() && !currentMatches && <small>Đang tìm trong nội dung…</small>}
              </div>
            )}
            <div className="history-list">
              {sessionLoading ? (
                <p className="sidebar-note">Đang kiểm tra phiên…</p>
              ) : !user ? (
                <p className="sidebar-note sidebar-empty-hint">Đăng nhập để lưu lịch sử trò chuyện.</p>
              ) : (
                <>
                  {historyError && <p className="sidebar-note" role="alert">{historyError}</p>}
                  {historyLoading && !history.length && <p className="sidebar-note">Đang tải lịch sử…</p>}
                  {!historyLoading && !history.length && <p className="sidebar-note">Các cuộc trò chuyện của bạn sẽ xuất hiện ở đây.</p>}
                  {!historyLoading && currentMatches && history.length > 0 && !filteredHistory.length && <p className="sidebar-note">Không tìm thấy hội thoại khớp từ khóa.</p>}
                  {historyGroups.map(group => (
                    <div className="history-group" key={group.label || 'all'}>
                      {group.label && <span className="history-group-label">{group.label}</span>}
                      {group.items.map(item => (
                        <div className={`history-item ${activeId === item.id ? 'selected' : ''}`} key={item.id}>
                          <button className="history-open" onClick={() => openChat(item.id)} title={item.title}>
                            <Icon name="chat" size={15} /><span>{item.title}</span>
                          </button>
                          <button
                            className="sidebar-icon history-delete"
                            aria-label={`Xóa cuộc trò chuyện ${item.title}`}
                            onClick={() => { setDrawer(false); setDeleteError(''); setDeleting(item) }}
                          >
                            <Icon name="trash" size={14} />
                          </button>
                        </div>
                      ))}
                    </div>
                  ))}
                </>
              )}
            </div>
          </>
        )}
        <div className="sidebar-bottom">
          {user ? (
            <button
              className="sidebar-account sidebar-account--user"
              aria-current={view === 'account' ? 'page' : undefined}
              onMouseEnter={() => preloadView('account')}
              onFocus={() => preloadView('account')}
              onClick={() => navigate('account')}
            >
              <span className="small-avatar">{firstInitial(user.name || user.email)}</span>
              <span className="sidebar-account-text"><strong>{user.name}</strong><small>{isAdmin ? 'Quản trị viên' : isLibrarian ? 'Thủ thư' : 'Tài khoản bạn đọc'}</small></span>
              <Icon className="sidebar-account-arrow" name="arrow" size={15} />
            </button>
          ) : (
            <button className="sidebar-account sidebar-account--guest" title="Đăng nhập / Đăng ký" disabled={sessionLoading} onMouseEnter={() => { void AuthModal.preload() }} onFocus={() => { void AuthModal.preload() }} onClick={() => { setDrawer(false); setAuth(true) }}>
              <span className="small-avatar"><Icon name="user" size={16} /></span>
              <span className="sidebar-account-text"><strong>Đăng nhập / Đăng ký</strong></span>
              <Icon className="sidebar-account-arrow" name="arrow" size={15} />
            </button>
          )}
        </div>
      </aside>
      <div className="main-shell" inert={isMobile && drawer}>
        <header className="topbar">
          <div className="inline-actions">
            <button ref={menuButton} className="icon-button mobile-menu" aria-label="Mở điều hướng" aria-expanded={drawer} aria-controls="app-navigation" onClick={() => setDrawer(!drawer)}><Icon name="menu" /></button>
            <strong className="topbar-title">
              {isMobile && isStaff && view === 'admin' ? (isAdmin ? 'Quản trị UTH' : 'Thủ thư UTH') : title}
            </strong>
          </div>
          {isStaff && <AdminFinder groups={visibleAdminGroups} navigate={navigateAdmin} preload={preloadAdminTab} />}
          <div className="inline-actions topbar-tools">
            {!user && !sessionLoading && <button type="button" className="mobile-auth" aria-label="Mở đăng nhập" onMouseEnter={() => { void AuthModal.preload() }} onFocus={() => { void AuthModal.preload() }} onClick={() => setAuth(true)}>
              <Icon name="user" size={16} />Đăng nhập
            </button>}
            {isStaff && (
              <button
                type="button"
                className="secondary topbar-logout"
                onClick={() => { logout().catch(() => {}) }}
              >
                Đăng xuất
              </button>
            )}
            <button
              type="button"
              className="icon-button theme-toggle"
              aria-label={`Chuyển giao diện (hiện tại: ${themeInfo.label})`}
              title={themeInfo.label}
              onClick={cycleTheme}
            >
              <Icon name={themeInfo.icon} size={18} />
            </button>
            <div className={`connection ${connected && !resting ? 'online' : ''}`} role="status" aria-label={connectionLabel} title={connectionLabel}>
              <span aria-hidden="true" />{resting ? connectionLabel : connected ? 'Đã kết nối' : 'Chưa kết nối'}
            </div>
          </div>
        </header>
        <main id="main-content" tabIndex={-1} className={`main-content ${!isStaff && view === 'chat' ? 'chat-page' : ''}`}>
          <Shortcuts staff={isStaff}/>
          <div className="global-error">
            {health?.capabilities?.defense_demo && <div className="demo-banner" role="status">Bản trình diễn trên laptop · Dữ liệu riêng. Chỉ dùng tài khoản thử.</div>}
            <ErrorNotice>{error}</ErrorNotice>
            {error && <button className="text-button" onClick={() => setError('')}>Đóng thông báo</button>}
          </div>
          {sessionLoading && ['chat', 'loans', 'account', 'admin'].includes(view) && <div className="loading-state" role="status">Đang kiểm tra phiên…</div>}
          {!isStaff && (
            <div hidden={view !== 'chat'} className="chat-host">
              {!sessionLoading && (
                <ChatWindow
                  key={`${user?.id || 'guest'}-${chatKey}`}
                  user={user}
                  conversationId={openedId}
                  persistGuest={import.meta.env.MODE !== 'test'}
                  circulationEnabled={circulationEnabled}
                  onLogin={openAuthModal}
                  pendingPrompt={pendingPrompt}
                  onConsumePrompt={consumePrompt}
                  onCreated={handleChatCreated}
                />
              )}
            </div>
          )}
          <ErrorBoundary resetKey={`${view}-${effectiveAdminTab}-${user?.id || 'guest'}`}>
            <Suspense fallback={<div className="loading-state" role="status">Đang tải trang…</div>}>
              {!isStaff && view === 'study' && !sessionLoading && <Study key={user?.id || 'guest'} user={user} history={history} resume={openChat} circulation={circulationEnabled} login={openAuthModal} />}
              {!isStaff && view === 'catalog' && <Catalog key={user?.id || 'guest'} persistHash user={user} circulationEnabled={circulationEnabled} onLogin={openAuthModal} onAskAssistant={handleAskAssistantFromBook} />}
              {!isStaff && view === 'loans' && !sessionLoading && <Loans key={user?.id || 'guest'} user={user} circulationEnabled={circulationEnabled} configured={Boolean(health?.capabilities?.library_loans_configured)} renewalConfigured={Boolean(health?.capabilities?.library_configured)} demoEnabled={demoEnabled} onLogin={openAuthModal} />}
              {!isStaff && view === demoLink.id && <DemoLibrary key={user?.id || 'guest'} enabled={health ? Boolean(demoEnabled) : undefined} user={user} sessionLoading={sessionLoading} onLogin={openAuthModal} />}
              {view === 'account' && user && <Account key={user.id} user={user} health={health} onLogout={() => logout().catch(() => {})} onDeleted={() => { resetSession(); navigate('chat') }} />}
              {view === 'admin' && isStaff && <Admin mobilePicker={mobileAdminPicker} key={user.id} user={user} activeTab={effectiveAdminTab} onTabChange={navigateAdmin} onStatusSummary={setAdminBadges} onBadgesDirty={refreshAdminBadges} circulationEnabled={circulationEnabled} />}
            </Suspense>
          </ErrorBoundary>
          {(!sessionLoading && ['account', 'admin'].includes(view) && (!user || (view === 'admin' && !isStaff))) && (
            <div className="content-page">
              <Empty icon="shield" title={user ? 'Chỉ dành cho quản trị viên' : 'Vui lòng đăng nhập'}>
                {user ? 'Tài khoản của bạn không có quyền truy cập trang này.' : 'Đăng nhập để mở không gian của bạn.'}
              </Empty>
              {!user && <button className="primary center-button" onMouseEnter={() => { void AuthModal.preload() }} onFocus={() => { void AuthModal.preload() }} onClick={() => setAuth(true)}>Đăng nhập</button>}
            </div>
          )}
        </main>
        {isMobile && !isStaff && <nav className="mobile-nav" aria-label="Truy cập nhanh">
          {activeTab >= 0 && <span aria-hidden="true" className="tab-marker" style={{ '--tab': activeTab }} />}
          {navigation.map(item => {
            const dueCount = item.id === 'loans' && reminder?.owner === user?.id ? Number(reminder?.count || 0) : 0
            return (
              <a key={item.id} href={`#${item.id}`}
                aria-current={view === item.id ? 'page' : undefined}
                onClick={event => { event.preventDefault(); navigate(item.id) }}>
                <span className="mobile-nav-icon">
                  <Icon name={item.icon} size={21} />
                  {dueCount > 0 && <span className="mobile-nav-badge" aria-label={`${dueCount} sách sắp đến hạn`}>{dueCount > 9 ? '9+' : dueCount}</span>}
                </span>
                {item.short}
              </a>
            )
          })}
        </nav>}
      </div>
      {auth && <AuthDialog onClose={() => setAuth(false)} onSuccess={resetSession} />}
      {!isStaff && deleting && (
        <Modal title="Xóa cuộc trò chuyện?" onClose={() => { if (!busy) { setDeleting(null); setDeleteError('') } }}>
          <p><strong>{deleting.title}</strong></p>
          <p>Cuộc trò chuyện này sẽ bị xóa vĩnh viễn khỏi lịch sử tài khoản.</p>
          <ErrorNotice>{deleteError}</ErrorNotice>
          <div className="form-actions">
            <button className="secondary" disabled={busy} onClick={() => { setDeleting(null); setDeleteError('') }}>Giữ lại</button>
            <button className="danger" disabled={busy} onClick={deleteConversation}>{busy ? 'Đang xóa…' : 'Xóa cuộc trò chuyện'}</button>
          </div>
        </Modal>
      )}
    </div>
  )
}
