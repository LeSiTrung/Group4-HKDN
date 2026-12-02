export async function copyText(text) {
  const value = String(text ?? '')
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(value)
      return
    } catch {
      // Fall back to execCommand when Clipboard API is blocked or unavailable in non-secure contexts.
    }
  }
  if (typeof document !== 'undefined' && typeof document.execCommand === 'function') {
    const previousFocus = document.activeElement
    const openDialogs = document.querySelectorAll('dialog[open]')
    const host = openDialogs[openDialogs.length - 1] || document.body
    if (!host) throw new Error('Clipboard unavailable')
    const textarea = document.createElement('textarea')
    textarea.value = value
    textarea.setAttribute('readonly', '')
    textarea.style.position = 'fixed'
    textarea.style.top = '-9999px'
    textarea.style.left = '-9999px'
    textarea.style.opacity = '0'
    host.appendChild(textarea)
    try {
      textarea.focus?.({ preventScroll: true })
      textarea.select()
      textarea.setSelectionRange?.(0, value.length)
      if (document.execCommand('copy')) return
    } finally {
      host.removeChild(textarea)
      if (previousFocus && previousFocus.isConnected && typeof previousFocus.focus === 'function') {
        previousFocus.focus({ preventScroll: true })
      }
    }
  }
  throw new Error('Clipboard unavailable')
}
