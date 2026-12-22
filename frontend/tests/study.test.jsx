// @vitest-environment jsdom
import React from 'react'
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { unzipSync, strFromU8 } from 'fflate'
import { excerpts, pageText, readStudyFile } from '../src/utils/studyText.js'
import { invalidRows, safeFormula, workbook } from '../src/utils/report.js'
import { formatCitation } from '../src/utils/citations.js'
import { api } from '../src/services/chatApi.js'
import Study from '../src/components/Study.jsx'
import Tasks from '../src/components/Tasks.jsx'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('ranks excerpts by unaccented terms and keeps original locations', () => {
  const pages = [
    { text: 'Tài liệu về vận tải.', location: 'Trang 1' },
    { text: 'Quản trị chuỗi cung ứng.', location: 'Trang 2' },
  ]
  expect(excerpts(pages, 'chuoi cung ung')[0].location).toBe('Trang 2')
  expect(excerpts(pages, 'robot')).toEqual([])
})

it('keeps Vietnamese words whole when a PDF stores them in pieces', () => {
  const pieces = ['Mượn', ' ', 'liên thư vi', 'ệ', 'n là d', 'ị', 'ch v', 'ụ', ' ', ' ', 'chung'].map(str => ({ str, hasEOL: false }))
  const text = pageText([...pieces, { str: '', hasEOL: true }, { str: 'giữa các trường.', hasEOL: true }])
  expect(text.trim()).toBe('Mượn liên thư viện là dịch vụ chung giữa các trường.')
  expect(excerpts([{ text, location: 'Trang 1' }], 'dịch vụ thư viện')).toHaveLength(1)
})

it('rejects oversized files before loading them', async () => {
  await expect(readStudyFile({ size: 11 * 1024 * 1024 })).rejects.toThrow('10 MiB')
})

it('exports only invalid rows and keeps spreadsheet formulas literal', () => {
  const data = invalidRows([
    { valid: true },
    { valid: false, errors: ['title: Nhan đề không được để trống.'], data: { title: '=1+1', alt: ' =SUM(A1)', tab: '\t+CMD' } },
  ])
  expect(data).toHaveLength(2)
  const xml = strFromU8(unzipSync(workbook(data))['xl/worksheets/sheet1.xml'])
  expect(xml).toContain("'=1+1")
  expect(xml).toContain('>Nhan đề không được để trống.<')
  expect(xml).toContain("' =SUM(A1)")
  expect(xml).toContain("'\t+CMD")
  expect(xml).not.toContain('<f>')
})

it('creates one RIS record with separated authors', () => {
  const { text } = formatCitation({ author: 'A; B', title: 'A\nbook', year: '2023' }, 'ris')
  expect(text).toContain('TI  - A book\r\nAU  - A\r\nAU  - B')
  expect(text).toContain('ER  - ')
})

it('neutralizes BibTeX injection in url, title, author and cite key', () => {
  const { text } = formatCitation(
    {
      id: '7}, evil={x',
      author: 'A & B #1; C_2',
      title: 'Title {100%}\n\\write18{id}',
      year: '2024',
      url: 'https://opac.ut.edu.vn/book?a=1&b={evil}\\cmd%20%zz',
    },
    'bibtex',
  )
  expect(text).toMatch(/^@book\{[a-z0-9_]+,\n/)
  expect(text.split('\n')[0]).not.toContain('}')
  expect(text).not.toContain('\\write18{id}')
  expect(text).not.toContain('{evil}')
  expect(text).toContain('%7B')
  expect(text).toContain('%7D')
  expect(text).toContain('%5C')
  expect(text).toContain('A \\& B \\#1 and C\\_2')
})

it('neutralizes CSV/Excel formula injection via safeFormula', () => {
  expect(safeFormula('=HYPERLINK("http://evil","x")')).toBe("'=HYPERLINK(\"http://evil\",\"x\")")
  expect(safeFormula(' =1+1')).toBe("' =1+1")
  expect(safeFormula('\t+cmd|\' /C calc\'!A0')).toBe("'\t+cmd|' /C calc'!A0")
  expect(safeFormula('\n@SUM(A1:A2)')).toBe("'\n@SUM(A1:A2)")
  expect(safeFormula('Normal book title')).toBe('Normal book title')
})

it('does not submit a second write when Instabox rests', async () => {
  const fetch = vi.fn(async () => ({
    ok: false,
    status: 503,
    json: async () => ({ detail: 'Tạm nghỉ.', code: 'machine_cooldown', retryAfterSeconds: 42 }),
  }))
  vi.stubGlobal('fetch', fetch)
  await expect(api('/chat', { method: 'POST', body: { message: 'test' } })).rejects.toThrow('42 giây')
  expect(fetch).toHaveBeenCalledTimes(1)
})

it('loads and updates private collections', async () => {
  const fetch = vi.fn(async (url) => ({
    ok: true,
    status: 200,
    json: async () =>
      url.endsWith('/study-updates')
        ? { topics: [], news: [], schedules: [] }
        : [{ id: 4, title: 'Python 101', collection: 'Đồ án', note: 'abc' }],
  }))
  vi.stubGlobal('fetch', fetch)
  render(<Study user={{ id: 1, name: 'Mai' }} />)
  fireEvent.click(screen.getByText('Tủ sách'))
  expect(await screen.findByText('Python 101')).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Ghi chú'), { target: { value: 'xyz' } })
  fireEvent.click(screen.getByText('Lưu thay đổi'))
  expect(fetch.mock.calls.at(-1)[1].body).toContain('xyz')
})

it('preserves review decisions and shows the two sources to staff', () => {
  const data = {
    items: [],
    staff: [{ id: 1, name: 'Mai' }],
    expiry: { summary: {}, knowledge_expired: [], knowledge_expiring: [] },
    conflicts: [
      [
        { id: 1, question: 'Hạn mượn?', answer: '10 ngày' },
        { id: 2, answer: '14 ngày' },
      ],
    ],
  }
  const mutate = vi.fn()
  render(<Tasks data={data} user={{ id: 1 }} mutate={mutate} />)
  fireEvent.click(screen.getByText('Nhận việc xác minh FAQ'))
  const { message } = mutate.mock.calls[0][1]
  expect(message({ created: 0 })).toContain('Không có FAQ mới')
  expect(message({ created: 12 })).toContain('12 việc')
  fireEvent.click(screen.getByText('Tạo việc đối chiếu'))
  expect(screen.getByLabelText('Công việc').value).toContain('#1 và #2')
})

it('keeps research on the website and preserves C++ in the query', async () => {
  const fetch = vi.fn(async (url) => ({
    ok: !url.includes('source=opac'),
    status: url.includes('source=opac') ? 502 : 200,
    json: async () => ({ items: [] }),
  }))
  vi.stubGlobal('fetch', fetch)
  render(<Study />)
  fireEvent.click(screen.getByText('Nghiên cứu'))
  fireEvent.change(screen.getByPlaceholderText('Ví dụ: Machine learning'), { target: { value: 'C++' } })
  expect(screen.queryByText('Tra trực tiếp OPAC UTH')).toBeNull()
  fireEvent.click(screen.getByText('Tìm trong thư viện'))
  expect(await screen.findByText('Danh mục đã lưu · C++')).toBeTruthy()
  expect(fetch.mock.calls.some(([url]) => url.includes('source=local&rerank=true&q=C%2B%2B'))).toBe(true)
  expect(fetch.mock.calls.some(([url]) => url.includes('source=opac'))).toBe(false)
})

it('asks for email confirmation before enabling the digest', async () => {
  const fetch = vi.fn(async (url) => ({
    ok: true,
    status: 200,
    json: async () =>
      url.endsWith('/study-updates')
        ? { topics: [], news: [], schedules: [], mail_ready: true }
        : url.endsWith('/study-mail')
          ? { enabled: false }
          : [],
  }))
  vi.stubGlobal('fetch', fetch)
  render(<Study user={{ id: 1, name: 'Mai', email: 'mai@example.test' }} />)
  fireEvent.click(await screen.findByText(/Gửi mã xác nhận/))
  expect(await screen.findByLabelText(/Mã 6 chữ số/)).toBeTruthy()
  expect(screen.queryByText('Tắt bản tin email')).toBeNull()
})

it('explains major recommendations and supports high contrast', async () => {
  const fetch = vi.fn(async (url) => ({
    ok: true,
    status: 200,
    json: async () =>
      url.endsWith('/study-updates')
        ? { topics: [], news: [], schedules: [], fields: ['Hàng hải'] }
        : url.includes('/study-recommendations?')
          ? [{ id: 42, title: 'Hàng hải cơ bản', reason: 'hàng hải', topic: true }]
          : url.endsWith('/shelf/42') ? [{ id: 42, title: 'Hàng hải cơ bản', collection: 'Đọc' }] : [],
  }))
  vi.stubGlobal('fetch', fetch)
  render(<Study user={{ id: 1, name: 'Mai' }} />)
  const toggle = screen.getByRole('button', { name: 'Tương phản cao' })
  fireEvent.click(toggle)
  expect(toggle.getAttribute('aria-pressed')).toBe('true')
  fireEvent.change(await screen.findByLabelText('Ngành học'), { target: { value: 'Hàng hải' } })
  fireEvent.click(screen.getByText('Gợi ý tài liệu'))
  expect(await screen.findByText('Hàng hải cơ bản')).toBeTruthy()
  expect(screen.getByText(/Có chủ đề đang theo dõi/)).toBeTruthy()
  fireEvent.click(screen.getByText('Thêm vào tủ'))
  expect(await screen.findByText('Chưa có thêm tài liệu phù hợp.')).toBeTruthy()
  expect(screen.queryByText(/Có chủ đề đang theo dõi/)).toBeNull()
})
