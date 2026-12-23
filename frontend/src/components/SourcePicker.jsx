import { Field } from './UI.jsx'

// Two pages can share a name, so the address tells them apart.
function labels(sources) {
  const repeated = new Set(sources.map(row => row.title).filter((title, index, all) => all.indexOf(title) !== index))
  return sources.map(row => {
    if (!repeated.has(row.title)) return row.title
    try {
      const { hostname, pathname } = new URL(row.url)
      return `${row.title} · ${decodeURIComponent(pathname).replace(/^\/|\/$/g, '') || hostname}`
    } catch {
      return `${row.title} · ${row.url}`
    }
  })
}

export default function SourcePicker({ sources, title, url, onPick }) {
  if (!sources.length) return null
  const names = labels(sources)
  return (
    <Field label="Chọn nguồn đã dùng">
      <select value={sources.findIndex(row => row.url === url && row.title === title)} onChange={event => {
        const row = sources[Number(event.target.value)]
        if (row) onPick(row)
      }}>
        <option value={-1}>Nhập nguồn khác bên dưới</option>
        {sources.map((row, index) => <option key={`${row.title}|${row.url}`} value={index}>{names[index]}</option>)}
      </select>
    </Field>
  )
}
