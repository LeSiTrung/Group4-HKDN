export const BOOKMARKS_STORAGE_KEY = 'uth_library_bookmarks_v1'
export const BOOKMARKS_EVENT = 'uth-bookmarks-changed'

export function getBookmarks() {
  try {
    const raw = window.localStorage.getItem(BOOKMARKS_STORAGE_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed) ? parsed.filter(item => item && item.id && item.title) : []
  } catch {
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

export function isBookmarked(id) {
  if (!id) return false
  return getBookmarks().some(item => String(item.id) === String(id))
}

export function toggleBookmark(book) {
  if (!book?.id) return { saved: false, items: getBookmarks() }
  const current = getBookmarks()
  const exists = current.some(item => String(item.id) === String(book.id))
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
    url: book.url || book.source_url || '',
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
