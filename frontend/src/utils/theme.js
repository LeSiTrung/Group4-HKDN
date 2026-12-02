const THEME_KEY = 'uth_library_theme_v1'
export const THEME_OPTIONS = ['system', 'light', 'dark']

export function getStoredTheme() {
  try {
    const value = window.localStorage.getItem(THEME_KEY)
    return THEME_OPTIONS.includes(value) ? value : 'system'
  } catch {
    return 'system'
  }
}

export function resolveTheme(preference) {
  if (preference === 'dark' || preference === 'light') return preference
  try {
    return window.matchMedia?.('(prefers-color-scheme: dark)')?.matches ? 'dark' : 'light'
  } catch {
    return 'light'
  }
}

export function applyTheme(preference) {
  const resolved = resolveTheme(preference)
  document.documentElement.dataset.theme = resolved
  const meta = document.querySelector('meta[name="theme-color"]')
  if (meta) meta.setAttribute('content', resolved === 'dark' ? '#0e191c' : '#f3f7f8')
  return resolved
}

export function setStoredTheme(preference) {
  const next = THEME_OPTIONS.includes(preference) ? preference : 'system'
  try {
    if (next === 'system') window.localStorage.removeItem(THEME_KEY)
    else window.localStorage.setItem(THEME_KEY, next)
  } catch {
    // Ignore storage failures.
  }
  return applyTheme(next)
}
