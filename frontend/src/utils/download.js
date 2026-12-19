export function localTodayIso() {
  const now = new Date()
  const y = now.getFullYear()
  const m = String(now.getMonth() + 1).padStart(2, '0')
  const d = String(now.getDate()).padStart(2, '0')
  return `${y}-${m}-${d}`
}

export function downloadBlob(blob, filename) {
  if (!(blob instanceof Blob)) return
  const url = URL.createObjectURL(blob)
  if (typeof url !== 'string' || !url.startsWith('blob:')) return
  const rawName = String(filename || 'download').replace(/[\u0000-\u001f\u007f]/g, '').split(/[/\\]/).pop()?.trim() || 'download'
  const cleanName = rawName === '.' || rawName === '..' ? 'download' : rawName
  const link = document.createElement('a')
  link.href = url
  link.download = cleanName
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
