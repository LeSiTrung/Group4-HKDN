import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, resetApiSession } from './services/chatApi.js'
import { AuthModal } from './components/AuthModal.jsx'
import ChatWindow, { clearGuestSession } from './components/ChatWindow.jsx'
import { Empty, ErrorNotice, Icon, Modal } from './components/UI.jsx'
import { Account, Admin, Catalog, DemoLibrary, Loans } from '@views'
import { applyTheme, getStoredTheme, setStoredTheme } from './utils/theme.js'
import uthLogo from './assets/uth-logo.png'

const navigation = [
  { id: 'chat', title: 'Trợ lý thư viện', icon: 'chat' },
  { id: 'catalog', title: 'Tra cứu tài liệu', icon: 'search' },
  { id: 'loans', title: 'Sách đang mượn', icon: 'book' },
]
const demoLink = { id: 'demo-library', title: 'Thư viện mẫu', icon: 'book' }
const route = () => {
  const raw = location.hash.slice(1).split('?')[0]
  return ['chat', 'catalog', 'loans', 'account', 'admin', demoLink.id].includes(raw) ? raw : 'chat'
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

export default function App() {
  const [view, setView] = useState(route)
  const [user, setUser] = useState(null)
  const [sessionLoading, setSessionLoading] = useState(true)
  const [health, setHealth] = useState(null)
  const [connected, setConnected] = useState(false)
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
  const [themePref, setThemePref] = useState(getStoredTheme)
  const [isMobile, setIsMobile] = useState(() => window.matchMedia('(max-width: 700px)').matches)
  const sidebar = useRef(null)
  const menuButton = useRef(null)
  const sessionVersion = useRef(0)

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
    const media = window.matchMedia('(max-width: 700px)')
    const changed = () => { setIsMobile(media.matches); setDrawer(false) }
    media.addEventListener('change', changed)
    return () => media.removeEventListener('change', changed)
  }, [])

  useEffect(() => {
    const expired = () => {
      resetSession()
      navigate('chat')
      setError('Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại để mở lịch sử của bạn.')
    }
    window.addEventListener('library-session-expired', expired)
    return () => window.removeEventListener('library-session-expired', expired)
  }, [])

  useEffect(() => {
    let ignore = false
    api('/auth/me')
      .then(data => { if (!ignore) { resetApiSession(data.sessionMarker); setUser(data.user) } })
      .catch(err => { if (!ignore && err.status !== 401) setError(err.message) })
      .finally(() => { if (!ignore) setSessionLoading(false) })
    void checkHealth(() => !ignore)
    const hashChanged = () => { setView(route()); setDrawer(false) }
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

  useEffect(() => {
    if (!user) { setHistory([]); setHistorySearch(''); setHistoryError(''); setHistoryLoading(false); return }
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
        if (!controls.length) return
        const first = controls[0], last = controls.at(-1)
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus() }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus() }
      }
    }
    window.addEventListener('keydown', escape)
    return () => { window.removeEventListener('keydown', escape); menuButton.current?.focus() }
  }, [drawer])

  function navigate(next) {
    if (location.hash.slice(1).split('?')[0] !== next) location.hash = next
    setView(next)
    setDrawer(false)
  }

  function openChat(id = null) {
    if (id === null) clearGuestSession()
    setOpenedId(id)
    setActiveId(id)
    setChatKey(current => current + 1)
    navigate('chat')
  }

  function resetSession(nextUser = null, marker = null) {
    sessionVersion.current++
    clearGuestSession()
    resetApiSession(marker)
    setUser(nextUser)
    setOpenedId(null)
    setActiveId(null)
    setChatKey(current => current + 1)
    setAuth(false)
    setDeleting(null)
    setDeleteError('')
    setBusy(false)
    setError('')
    setHistory([])
    setHistorySearch('')
    setHistoryError('')
    setHistoryLoading(false)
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
      if (version === sessionVersion.current) setBusy(false)
    }
  }

  function cycleTheme() {
    const next = THEME_META[themePref]?.next || 'light'
    setThemePref(next)
    setStoredTheme(next)
  }

  function preloadView(id) {
    if (id === 'catalog') void Catalog.preload()
    else if (id === 'loans') void Loans.preload()
    else if (id === 'demo-library') void DemoLibrary.preload()
    else if (id === 'admin') void Admin.preload()
    else if (id === 'account') void Account.preload()
  }

  const demoEnabled = health?.capabilities?.demo_reservations
  const links = demoEnabled ? [...navigation, demoLink] : navigation
  const title = [...navigation, demoLink].find(item => item.id === view)?.title || (view === 'admin' ? 'Quản trị thư viện' : 'Tài khoản')
  const themeInfo = THEME_META[themePref] || THEME_META.system

  useEffect(() => {
    document.title = `Thư viện UTH · ${title}`
  }, [title])

  const filteredHistory = useMemo(() => {
    const needle = historySearch.trim().toLocaleLowerCase('vi')
    if (!needle) return history
    return history.filter(item => String(item.title || '').toLocaleLowerCase('vi').includes(needle))
  }, [history, historySearch])

  const historyGroups = useMemo(() => groupHistory(filteredHistory), [filteredHistory])

  const handleAskAssistantFromBook = useCallback(book => {
    setPendingPrompt({
      text: `Cho tôi biết thông tin và tóm tắt tài liệu "${book.title}"`,
      autoSend: true,
      id: Date.now(),
    })
    navigate('chat')
  }, [])

  const consumePrompt = useCallback(() => setPendingPrompt(null), [])
  const handleChatCreated = useCallback(id => {
    setActiveId(id)
    if (user) setHistoryVersion(current => current + 1)
  }, [user])

  return (
    <div className="app-shell">
      <a href="#main-content" className="skip-link" onClick={event => { event.preventDefault(); document.getElementById('main-content').focus() }}>Chuyển đến nội dung</a>
      {drawer && <button className="sidebar-backdrop" aria-label="Đóng điều hướng" onClick={() => setDrawer(false)} />}
      <aside ref={sidebar} id="app-navigation" className={`sidebar ${drawer ? 'is-open' : ''}`} inert={isMobile && !drawer} role={isMobile && drawer ? 'dialog' : undefined} aria-modal={isMobile && drawer ? 'true' : undefined} aria-label="Điều hướng thư viện">
        <button className="icon-button sidebar-close" aria-label="Đóng điều hướng" onClick={() => setDrawer(false)}><Icon name="close" /></button>
        <a className="brand" href="#chat" onClick={() => setDrawer(false)} aria-label="Thư viện UTH, trang chủ">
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
            </a>
          ))}
          {user?.role === 'admin' && (
            <a
              href="#admin"
              onClick={() => navigate('admin')}
              onMouseEnter={() => preloadView('admin')}
              onFocus={() => preloadView('admin')}
              className="nav-link"
              aria-current={view === 'admin' ? 'page' : undefined}
            >
              <Icon name="shield" /><span>Quản trị thư viện</span>
            </a>
          )}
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
              placeholder="Tìm hội thoại…"
              value={historySearch}
              onChange={event => setHistorySearch(event.target.value)}
            />
          </div>
        )}
        <div className="history-list">
          {sessionLoading ? (
            <p className="sidebar-note">Đang kiểm tra phiên…</p>
          ) : !user ? (
            <p className="sidebar-note">Đăng nhập để lưu lịch sử trò chuyện.</p>
          ) : (
            <>
              {historyError && <p className="sidebar-note" role="alert">{historyError}</p>}
              {historyLoading && !history.length && <p className="sidebar-note">Đang tải lịch sử…</p>}
              {!historyLoading && !history.length && <p className="sidebar-note">Các cuộc trò chuyện của bạn sẽ xuất hiện ở đây.</p>}
              {!historyLoading && history.length > 0 && !filteredHistory.length && <p className="sidebar-note">Không tìm thấy hội thoại khớp từ khóa.</p>}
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
        <div className="sidebar-bottom">
          {user ? (
            <button className="sidebar-account" onMouseEnter={() => preloadView('account')} onClick={() => navigate('account')}>
              <span className="small-avatar">{user.name.slice(0, 1).toUpperCase()}</span>
              <span><strong>{user.name}</strong><small>{user.role === 'admin' ? 'Quản trị viên' : 'Tài khoản bạn đọc'}</small></span>
              <Icon name="arrow" size={16} />
            </button>
          ) : (
            <button className="sidebar-account" disabled={sessionLoading} onClick={() => { setDrawer(false); setAuth(true) }}>
              <span className="small-avatar"><Icon name="user" size={17} /></span>
              <span><strong>Đăng nhập / Đăng ký</strong></span>
              <Icon name="arrow" size={16} />
            </button>
          )}
        </div>
      </aside>
      <div className="main-shell" inert={isMobile && drawer}>
        <header className="topbar">
          <div className="inline-actions">
            <button ref={menuButton} className="icon-button mobile-menu" aria-label="Mở điều hướng" aria-expanded={drawer} aria-controls="app-navigation" onClick={() => setDrawer(!drawer)}><Icon name="menu" /></button>
            <strong className="topbar-title">{title}</strong>
          </div>
          <div className="inline-actions topbar-tools">
            <button
              type="button"
              className="icon-button theme-toggle"
              aria-label={`Chuyển giao diện (hiện tại: ${themeInfo.label})`}
              title={themeInfo.label}
              onClick={cycleTheme}
            >
              <Icon name={themeInfo.icon} size={18} />
            </button>
            <div className={`connection ${connected ? 'online' : ''}`} role="status" title={connected ? 'Đã kết nối dịch vụ thư viện' : 'Chưa kết nối được dịch vụ thư viện'}>
              <span />{connected ? 'Đã kết nối' : 'Chưa kết nối'}
            </div>
          </div>
        </header>
        <main id="main-content" tabIndex={-1} className={`main-content ${view === 'chat' ? 'chat-page' : ''}`}>
          <div className="global-error">
            <ErrorNotice>{error}</ErrorNotice>
            {error && <button className="text-button" onClick={() => setError('')}>Đóng thông báo</button>}
          </div>
          {sessionLoading && ['chat', 'loans'].includes(view) && <div className="loading-state" role="status">Đang kiểm tra phiên…</div>}
          <div hidden={view !== 'chat'} className="chat-host">
            {!sessionLoading && (
              <ChatWindow
                key={`${user?.id || 'guest'}-${chatKey}`}
                user={user}
                conversationId={openedId}
                persistGuest={import.meta.env.MODE !== 'test'}
                pendingPrompt={pendingPrompt}
                onConsumePrompt={consumePrompt}
                onCreated={handleChatCreated}
              />
            )}
          </div>
          <Suspense fallback={<div className="loading-state" role="status">Đang tải trang…</div>}>
            {view === 'catalog' && <Catalog persistHash onAskAssistant={handleAskAssistantFromBook} />}
            {view === 'loans' && !sessionLoading && <Loans key={user?.id || 'guest'} user={user} configured={Boolean(health?.capabilities?.library_loans_configured)} renewalConfigured={Boolean(health?.capabilities?.library_configured)} demoEnabled={demoEnabled} onLogin={() => setAuth(true)} />}
            {view === demoLink.id && <DemoLibrary key={user?.id || 'guest'} enabled={health ? Boolean(demoEnabled) : undefined} user={user} sessionLoading={sessionLoading} onLogin={() => setAuth(true)} />}
            {view === 'account' && user && <Account user={user} health={health} onLogout={() => logout().catch(() => {})} onDeleted={() => { resetSession(); navigate('chat') }} />}
            {view === 'admin' && user?.role === 'admin' && <Admin user={user} />}
          </Suspense>
          {(['account', 'admin'].includes(view) && (!user || (view === 'admin' && user.role !== 'admin'))) && (
            <div className="content-page">
              <Empty icon="shield" title={sessionLoading ? 'Đang kiểm tra phiên…' : user ? 'Chỉ dành cho quản trị viên' : 'Vui lòng đăng nhập'}>
                {user ? 'Tài khoản của bạn không có quyền truy cập trang này.' : 'Đăng nhập để mở không gian của bạn.'}
              </Empty>
              {!user && !sessionLoading && <button className="primary center-button" onClick={() => setAuth(true)}>Đăng nhập</button>}
            </div>
          )}
        </main>
      </div>
      {auth && <AuthModal onClose={() => setAuth(false)} onSuccess={resetSession} />}
      {deleting && (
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
