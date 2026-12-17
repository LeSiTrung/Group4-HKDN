const THEME_KEY = 'uth_library_theme_v1'
const THEME_OPTIONS = ['system', 'light', 'dark']

export function getStoredTheme() {
  try {
    const value = window.localStorage.getItem(THEME_KEY)
    return THEME_OPTIONS.includes(value) ? value : 'system'
  } catch {
    return 'system'
  }
}

function resolveTheme(preference) {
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

let activeReveal

function clearReveal() {
  activeReveal = null
  const root = document.documentElement
  root.classList.remove('theme-reveal')
  root.style.removeProperty('--reveal-origin')
}

export function revealTheme(preference, trigger, onChange) {
  const root = document.documentElement
  const update = () => {
    setStoredTheme(preference)
    onChange(preference)
  }
  if (activeReveal) {
    activeReveal.skipTransition()
    clearReveal()
  }
  if (!document.startViewTransition || resolveTheme(preference) === root.dataset.theme ||
      window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches) {
    update()
    return
  }

  const { left, top, width, height } = trigger.getBoundingClientRect()
  root.style.setProperty('--reveal-origin', `${left + width / 2}px ${top + height / 2}px`)
  root.classList.add('theme-reveal')
  const reveal = document.startViewTransition(() => {
    if (activeReveal === reveal) update()
  })
  activeReveal = reveal
  // A second click can skip the snapshot before it is ready.
  reveal.ready.catch(() => {})
  const cleanup = () => {
    if (activeReveal === reveal) clearReveal()
  }
  reveal.finished.then(cleanup, cleanup)
}
