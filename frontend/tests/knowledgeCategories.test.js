import { readdirSync, readFileSync } from 'node:fs'
import path from 'node:path'
import { describe, expect, it } from 'vitest'
import { knowledgeCategoryLabel } from '../src/utils/text.js'

const FAQ_DIR = path.resolve(__dirname, '../../data/faq')

describe('knowledgeCategoryLabel', () => {
  it('names every category used by the published FAQ packs in Vietnamese', () => {
    const codes = new Set()
    for (const file of readdirSync(FAQ_DIR).filter(name => name.endsWith('.json'))) {
      const data = JSON.parse(readFileSync(path.join(FAQ_DIR, file), 'utf8'))
      const rows = Array.isArray(data) ? data : data.items || []
      rows.forEach(row => row?.category && codes.add(row.category))
    }
    expect(codes.size).toBeGreaterThan(10)
    expect([...codes].filter(code => knowledgeCategoryLabel(code) === code)).toEqual([])
  })

  it('keeps a category staff wrote themselves and names an empty one', () => {
    expect(knowledgeCategoryLabel('Tuyển sinh')).toBe('Tuyển sinh')
    expect(knowledgeCategoryLabel('constructor')).toBe('constructor')
    expect(knowledgeCategoryLabel('')).toBe('Thông tin chung')
  })
})
