export function safeFormula(value) {
  const text = String(value ?? '').replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/g, '')
  if (!text) return ''
  const trimmed = text.replace(/^[ \t\r\n]+/, '')
  if (/^[=+\-@\t\r\n]/.test(text) || /^[=+\-@]/.test(trimmed)) {
    return "'" + text
  }
  return text
}
