import { memo, useEffect, useMemo, useState } from 'react'
import { api } from '../services/chatApi.js'
import { Icon } from './UI.jsx'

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

const SidebarHistory = memo(function SidebarHistory({
  user,
  sessionLoading,
  history,
  historyLoading,
  historyError,
  historyVersion,
  activeId,
  onRefresh,
  onOpenChat,
  onRequestDelete,
}) {
  const [historySearch, setHistorySearch] = useState('')
  const [matches, setMatches] = useState(null)

  useEffect(() => {
    setHistorySearch('')
    setMatches(null)
  }, [user?.id])

  useEffect(() => {
    const q = historySearch.trim()
    if (!q || !user) return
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

  return (
    <>
      <div className="history-heading">
        <span className="nav-label">TRÒ CHUYỆN GẦN ĐÂY</span>
        {user && <button type="button" className="sidebar-icon" aria-label="Làm mới lịch sử" onClick={onRefresh} disabled={historyLoading}><Icon name="refresh" size={14} /></button>}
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
                    <button type="button" className="history-open" onClick={() => onOpenChat(item.id)} title={item.title}>
                      <Icon name="chat" size={15} /><span>{item.title}</span>
                    </button>
                    <button
                      type="button"
                      className="sidebar-icon history-delete"
                      aria-label={`Xóa cuộc trò chuyện ${item.title}`}
                      onClick={() => onRequestDelete(item)}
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
  )
})

export default SidebarHistory
