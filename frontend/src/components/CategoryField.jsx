import { useState } from 'react'
import { KNOWLEDGE_CATEGORY_CODES, knowledgeCategoryLabel } from '../utils/text.js'
import { Field } from './UI.jsx'

const OTHER = '__other__'
const COMMON_CATEGORIES = ['general', 'borrowing_guide', 'renewal', 'desk_rules', 'facilities', 'web_resources', 'support']

export default function CategoryField({ label = 'Danh mục', value, error, onChange }) {
  const known = KNOWLEDGE_CATEGORY_CODES.includes(value)
  const [custom, setCustom] = useState(!known)
  const rest = KNOWLEDGE_CATEGORY_CODES.filter(code => !COMMON_CATEGORIES.includes(code))
    .sort((a, b) => knowledgeCategoryLabel(a).localeCompare(knowledgeCategoryLabel(b), 'vi'))
  return (
    <>
      <Field label={label} error={custom ? '' : error}>
        <select value={custom ? OTHER : value} onChange={event => {
          const next = event.target.value
          setCustom(next === OTHER)
          onChange(next === OTHER ? '' : next)
        }}>
          <optgroup label="Hay dùng">
            {COMMON_CATEGORIES.map(code => <option key={code} value={code}>{knowledgeCategoryLabel(code)}</option>)}
          </optgroup>
          <optgroup label="Danh mục khác">
            {rest.map(code => <option key={code} value={code}>{knowledgeCategoryLabel(code)}</option>)}
            <option value={OTHER}>Tự đặt tên…</option>
          </optgroup>
        </select>
      </Field>
      {custom && <Field label="Tên danh mục mới" error={error}><input value={value} maxLength={50} onChange={event => onChange(event.target.value)} /></Field>}
    </>
  )
}
