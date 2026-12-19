import { pickSafeUrl, safeUrl } from '../services/chatApi.js'

export const BOOKMARKS_STORAGE_KEY = 'uth_library_bookmarks_v1'
const BOOKMARKS_EVENT = 'uth-bookmarks-changed'

// Same-tab updates use a custom event. Other tabs notify us through storage.
export function subscribeBookmarks(sync) {
  const onStorage = event => {
    if (event.key === BOOKMARKS_STORAGE_KEY || event.key === null) sync()
  }
  window.addEventListener(BOOKMARKS_EVENT, sync)
  window.addEventListener('storage', onStorage)
  return () => {
    window.removeEventListener(BOOKMARKS_EVENT, sync)
    window.removeEventListener('storage', onStorage)
  }
}

export function getBookmarks() {
  try {
    const raw = window.localStorage.getItem(BOOKMARKS_STORAGE_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    if (!Array.isArray(parsed)) {
      try { window.localStorage.removeItem(BOOKMARKS_STORAGE_KEY) } catch { /* ignore */ }
      return []
    }
    return parsed
      .filter(item => (
        item
        && typeof item === 'object'
        && (typeof item.id === 'string' || typeof item.id === 'number')
        && String(item.id).trim() !== ''
        && typeof item.title === 'string'
        && item.title.trim() !== ''
      ))
      .map(item => ({
        id: item.id,
        title: item.title,
        author: typeof item.author === 'string' ? item.author : '',
        year: typeof item.year === 'string' || typeof item.year === 'number' ? String(item.year) : '',
        kind: typeof item.kind === 'string' ? item.kind : 'books',
        url: safeUrl(item.url) || '',
        checked_at: typeof item.checked_at === 'string' ? item.checked_at : '',
        savedAt: typeof item.savedAt === 'string' ? item.savedAt : '',
      }))
  } catch {
    try { window.localStorage.removeItem(BOOKMARKS_STORAGE_KEY) } catch { /* ignore */ }
    return []
  }
}

function saveBookmarks(items) {
  const bounded = items.slice(0, 100)
  try {
    if (bounded.length === 0) window.localStorage.removeItem(BOOKMARKS_STORAGE_KEY)
    else window.localStorage.setItem(BOOKMARKS_STORAGE_KEY, JSON.stringify(bounded))
    window.dispatchEvent(new Event(BOOKMARKS_EVENT))
  } catch {
    // Ignore storage quota/privacy mode failures.
  }
  return bounded
}

export function isBookmarked(id, items = getBookmarks()) {
  if (!id) return false
  return items.some(item => String(item.id) === String(id))
}

export function toggleBookmark(book) {
  if (!book?.id) return { saved: false, items: getBookmarks() }
  const current = getBookmarks()
  const exists = isBookmarked(book.id, current)
  if (exists) {
    const items = saveBookmarks(current.filter(item => String(item.id) !== String(book.id)))
    return { saved: false, items }
  }
  const entry = {
    id: book.id,
    title: book.title || 'Tài liệu thư viện',
    author: book.author || '',
    year: book.year || '',
    kind: book.kind || 'books',
    url: pickSafeUrl(book.url, book.source_url) || '',
    checked_at: book.checked_at || '',
    savedAt: new Date().toISOString(),
  }
  const items = saveBookmarks([entry, ...current])
  return { saved: true, items }
}

export function removeBookmark(id) {
  return saveBookmarks(getBookmarks().filter(item => String(item.id) !== String(id)))
}

export function clearBookmarks() {
  return saveBookmarks([])
}
