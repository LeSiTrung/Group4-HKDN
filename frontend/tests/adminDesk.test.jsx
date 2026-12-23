// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import App from '../src/App.jsx'
import Admin from '../src/components/Admin.jsx'
import { splitWordings } from '../src/components/KnowledgeForm.jsx'

const json = (value, status = 200) => ({ ok: status < 400, status, headers: { get: () => '' }, json: async () => value })
const ADMIN = { id: 1, name: 'Quản trị', role: 'admin' }
const LIBRARIAN = { id: 2, name: 'Thủ thư', role: 'librarian' }
const entry = (id, more = {}) => ({
  id, title: `Mục ${id}`, question: `Câu hỏi ${id}?`, answer: `Trả lời ${id}`, aliases: [], keywords: [], category: 'general', status: 'reviewed_public',
  source_title: 'LIC', source_url: 'https://lic.ut.edu.vn/', checked_at: '2026-12-01', published: false, revision: `r${id}`, ...more,
})
let routes
const serve = held => { routes = { ...routes, ...held } }
const sent = (path, method = 'POST') => fetch.mock.calls.filter(([url, init]) => url === `/api/admin/${path}` && init?.method === method).map(([, init]) => JSON.parse(init.body))
const type = (scope, label, value) => fireEvent.change(scope.getByLabelText(label, { exact: true }), { target: { value } })

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
  routes = {}
  vi.stubGlobal('fetch', vi.fn(async (url, init) => {
    const found = routes[`${init?.method || 'GET'} ${url}`]
    return typeof found === 'function' ? found(init) : json(found ?? (init?.method === 'POST' || init?.method === 'PUT' ? { ok: true } : []))
  }))
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  window.location.hash = ''
})

async function openForm(user, rows = [], open = 'Thêm tri thức') {
  serve({ 'GET /api/admin/knowledge': rows })
  render(<Admin user={user} />)
  if (rows.length) await screen.findByText(rows[0].title)
  fireEvent.click(screen.getByRole('button', { name: open }))
  return within(await screen.findByRole('dialog'))
}

describe('writing an answer', () => {
  it('lets a librarian save and submit in one step, without a title', async () => {
    const form = await openForm(LIBRARIAN)
    type(form, 'Câu hỏi chính', '  Phòng xem phim ở đâu?  ')
    type(form, 'Nội dung trả lời', 'Phòng 301.')
    type(form, 'Tên nguồn', 'Thông báo')
    type(form, 'URL nguồn', 'https://lic.ut.edu.vn/tb')
    expect(form.queryByRole('button', { name: 'Lưu và xuất bản' })).toBeNull()
    fireEvent.click(form.getByRole('button', { name: 'Lưu và gửi duyệt' }))
    await screen.findByText(/Đã lưu và gửi duyệt/)
    expect(sent('knowledge')).toEqual([expect.objectContaining({ title: 'Phòng xem phim ở đâu?', question: 'Phòng xem phim ở đâu?', submit: true, published: false })])
  })

  it('points at every field that is not right and sends nothing', async () => {
    const form = await openForm(ADMIN)
    type(form, 'Câu hỏi chính', 'Mức phạt trả trễ?')
    type(form, 'URL nguồn', 'http://lic.ut.edu.vn/')
    type(form, 'Danh mục', 'fees')
    type(form, 'Trạng thái kiểm duyệt', 'verified')
    fireEvent.click(form.getByRole('button', { name: 'Lưu và xuất bản' }))
    for (const words of ['Hãy viết câu trả lời.', 'Hãy ghi tên trang hoặc văn bản làm nguồn.', 'Địa chỉ nguồn bắt đầu bằng https://', 'Hãy ghi người hoặc đơn vị đã xác nhận.', 'Giờ mở cửa, mức phí và quy định cần ngày bắt đầu.', 'Giờ mở cửa, mức phí và quy định cần ngày kết thúc.']) {
      expect(form.getByText(words)).toBeTruthy()
    }
    expect(form.getByLabelText('Nội dung trả lời').getAttribute('aria-invalid')).toBe('true')
    expect(sent('knowledge')).toEqual([])
  })

  it('fills a source used before and warns when the question is already answered', async () => {
    serve({
      'GET /api/admin/knowledge/sources': [{ title: 'Nội quy 2026', url: 'https://lic.ut.edu.vn/noi-quy', used: 4 }],
      'POST /api/admin/knowledge/check': {
        similar: [{ id: 7, title: 'Mục 7', question: 'Câu hỏi 7?', answer: 'Trả lời 7', published: true, same: true }],
        asked: [{ question: 'cho hỏi phòng phim', count: 3 }],
      },
    })
    const form = await openForm(ADMIN, [entry(7, { published: true })])
    type(form, 'Câu hỏi chính', 'Câu hỏi 7?')
    fireEvent.blur(form.getByLabelText('Câu hỏi chính'))
    expect(await form.findByText('Kho đã có mục trả lời đúng câu này')).toBeTruthy()
    fireEvent.click(form.getByRole('button', { name: /cho hỏi phòng phim/ }))
    expect(form.getByLabelText('Câu hỏi tương đương').value).toBe('cho hỏi phòng phim')
    type(form, 'Chọn nguồn đã dùng', '0')
    expect(form.getByLabelText('Tên nguồn').value).toBe('Nội quy 2026')
    expect(form.getByLabelText('URL nguồn').value).toBe('https://lic.ut.edu.vn/noi-quy')
    fireEvent.click(form.getByRole('button', { name: 'Mở mục này để sửa' }))
    const opened = within(await screen.findByRole('dialog', { name: 'Chỉnh sửa tri thức' }))
    expect(opened.getByLabelText('Nội dung trả lời').value).toBe('Trả lời 7')
  })

  it('shows what the chatbot would say before anything is published', async () => {
    const reply = { answer: 'Mình chưa có thông tin.', status: 'needs_confirmation', uses_draft: false, instead: null, suggestions: [], in_force: true }
    serve({ 'POST /api/admin/knowledge/try': () => json(sent('knowledge/try').length > 1 ? { ...reply, answer: 'Phòng 301.', status: 'answered', uses_draft: true } : reply) })
    const form = await openForm(ADMIN)
    expect(form.getByRole('button', { name: 'Hỏi thử' }).disabled).toBe(true)
    type(form, 'Câu hỏi chính', 'Phòng xem phim ở đâu?')
    type(form, 'Nội dung trả lời', 'Phòng 301.')
    type(form, 'Câu muốn hỏi thử', 'xem phim chỗ nào')
    fireEvent.click(form.getByRole('button', { name: 'Hỏi thử' }))
    expect(await form.findByText('Chatbot chưa dùng mục này')).toBeTruthy()
    fireEvent.click(form.getByRole('button', { name: /Thêm câu này vào cách hỏi khác/ }))
    expect(form.getByLabelText('Câu hỏi tương đương').value).toBe('xem phim chỗ nào')
    fireEvent.click(form.getByRole('button', { name: 'Hỏi thử' }))
    expect(await form.findByText('Chatbot dùng mục này')).toBeTruthy()
    expect(sent('knowledge/try')[1]).toMatchObject({ ask: 'xem phim chỗ nào', draft: { aliases: ['xem phim chỗ nào'], answer: 'Phòng 301.' } })
    expect(sent('knowledge')).toEqual([])
  })

  it('keeps a wording with a comma in one piece when an entry is edited', async () => {
    expect(splitWordings('một, hai', true)).toEqual(['một', 'hai'])
    expect(splitWordings('em chưa có thẻ, vào được không\nvào không thẻ', true)).toEqual(['em chưa có thẻ, vào được không', 'vào không thẻ'])
    const form = await openForm(ADMIN, [entry(3, { aliases: ['em chưa có thẻ, vào được không'] })], 'Sửa Mục 3')
    type(form, 'Nội dung trả lời', 'Có.')
    fireEvent.click(form.getByRole('button', { name: 'Lưu bản nháp' }))
    await screen.findByText(/Đã lưu bản nháp/)
    expect(sent('knowledge/3', 'PUT')[0]).toMatchObject({ aliases: ['em chưa có thẻ, vào được không'], revision: 'r3', published: false })
    type(within(document.body), 'Tìm trong kho tri thức', '')
  })

  it('says how many reader questions a new answer closed', async () => {
    serve({ 'POST /api/admin/knowledge': { id: 9, closed_gaps: 2 } })
    const form = await openForm(ADMIN)
    for (const [label, value] of [['Câu hỏi chính', 'Q?'], ['Nội dung trả lời', 'A'], ['Tên nguồn', 'LIC'], ['URL nguồn', 'https://lic.ut.edu.vn/']]) type(form, label, value)
    fireEvent.click(form.getByRole('button', { name: 'Lưu và xuất bản' }))
    expect(await screen.findByText(/Đã tự đóng 2 câu hỏi của bạn đọc/)).toBeTruthy()
  })
})

describe('reviewing', () => {
  it('lets a librarian suggest a change to a published entry', async () => {
    const form = await openForm(LIBRARIAN, [entry(4, { published: true })], 'Đề xuất sửa')
    expect(screen.queryByRole('button', { name: 'Sửa Mục 4' })).toBeNull()
    type(form, 'Nội dung trả lời', 'Trả lời mới')
    fireEvent.click(form.getByRole('button', { name: 'Gửi đề xuất sửa' }))
    await screen.findByText(/Bạn đọc vẫn thấy nội dung cũ/)
    expect(sent('knowledge/4/propose')[0]).toMatchObject({ answer: 'Trả lời mới', revision: 'r4' })
  })

  it('shows an administrator only what the suggestion changes', async () => {
    const proposal = { ...entry(4), answer: 'Trả lời mới', category: 'renewal' }
    serve({ 'GET /api/admin/knowledge': [entry(4, { published: true, review_state: 'pending', submitter: 2, proposal })] })
    render(<Admin user={ADMIN} />)
    expect(await screen.findByText('Có đề xuất sửa chờ duyệt')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Kiểm duyệt' }))
    const dialog = within(await screen.findByRole('dialog'))
    expect(within(dialog.getByRole('region', { name: 'Bạn đọc đang thấy' })).getByText('Trả lời 4')).toBeTruthy()
    const after = within(dialog.getByRole('region', { name: 'Đề xuất sửa thành' }))
    expect(after.getByText('Trả lời mới')).toBeTruthy()
    expect(after.queryByText('Câu hỏi')).toBeNull()
    fireEvent.click(dialog.getByRole('button', { name: 'Duyệt và xuất bản' }))
    await screen.findByText(/Bạn đọc thấy nội dung mới từ bây giờ/)
    expect(sent('knowledge/4/review')).toEqual([{ action: 'approve', note: '' }])
  })

  it('lets the author take a submission back', async () => {
    serve({ 'GET /api/admin/knowledge': [entry(5, { review_state: 'pending', submitter: 2 })] })
    render(<Admin user={LIBRARIAN} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Xem bản gửi' }))
    const dialog = within(await screen.findByRole('dialog'))
    expect(dialog.queryByRole('button', { name: 'Duyệt và xuất bản' })).toBeNull()
    fireEvent.click(dialog.getByRole('button', { name: 'Rút lại để sửa' }))
    await screen.findByText(/Mục trở về bản nháp/)
    expect(sent('knowledge/5/review')).toEqual([{ action: 'withdraw', note: '' }])
  })

  it('submits drafts and approves submissions in batches, and names what was left', async () => {
    serve({
      'GET /api/admin/knowledge': [entry(1), entry(2, { review_state: 'pending', submitter: 2 }), entry(3, { review_state: 'pending', submitter: 1 })],
      'POST /api/admin/knowledge/bulk': { ok: true, affected: 0, skipped: [{ id: 2, title: 'Mục 2', reason: 'Đã hết hiệu lực.' }], closed_gaps: 0 },
    })
    const first = render(<Admin user={ADMIN} />)
    await screen.findByText('Mục 1')
    fireEvent.click(screen.getByRole('button', { name: 'Chọn nhiều' }))
    fireEvent.click(screen.getByRole('checkbox', { name: /Chọn tất cả/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Duyệt và xuất bản (1)' }))
    expect(await screen.findByText(/Còn 1 mục giữ nguyên: “Mục 2” \(Đã hết hiệu lực\.\)/)).toBeTruthy()
    expect(sent('knowledge/bulk')).toEqual([{ ids: [2], action: 'approve' }])
    first.unmount()
    render(<Admin user={LIBRARIAN} />)
    await screen.findByText('Mục 1')
    fireEvent.click(screen.getByRole('button', { name: 'Chọn nhiều' }))
    fireEvent.click(screen.getByRole('checkbox', { name: /Chọn tất cả/ }))
    expect(screen.queryByRole('button', { name: /Xuất bản/ })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Gửi duyệt (1)' }))
    await waitFor(() => expect(sent('knowledge/bulk')[1]).toEqual({ ids: [1], action: 'submit' }))
  })
})

describe('importing', () => {
  const parsed = more => ({ files: [], warnings: [], items: [1, 2].map(n => ({
    index: n, source_file: 'dan.txt', origin: `Mục ${n}`, valid: false, duplicate: false, errors: ['source_url: Cần nguồn.'],
    data: { ...entry(n), id: undefined, source_url: '', source_title: 'dan.txt', ...more },
  })) })

  it('reads pasted text, fills one source for every row and offers to submit them all', async () => {
    serve({ 'POST /api/admin/knowledge/import/parse': () => json(parsed()), 'POST /api/admin/knowledge/import': { imported: 2, skipped: 0, ids: [21, 22] } })
    render(<Admin user={LIBRARIAN} />)
    await screen.findByText('Không có mục phù hợp')
    fireEvent.click(screen.getByRole('button', { name: 'Nhập từ tệp' }))
    const dialog = within(await screen.findByRole('dialog'))
    fireEvent.click(dialog.getByText('Hoặc dán nội dung có sẵn'))
    type(dialog, 'Nội dung dán vào', 'Hỏi: A?\nĐáp: B')
    fireEvent.click(dialog.getByRole('button', { name: 'Thêm nội dung này' }))
    expect(dialog.getByText('noi-dung-dan-1.txt')).toBeTruthy()
    fireEvent.click(dialog.getByRole('button', { name: 'Phân tích & Xem trước' }))
    expect(await dialog.findByText(/2 mục chưa có nguồn/)).toBeTruthy()
    type(dialog, 'Tên nguồn chung', 'Nội quy 2026')
    type(dialog, 'Địa chỉ nguồn chung', 'https://lic.ut.edu.vn/noi-quy')
    fireEvent.click(dialog.getByRole('button', { name: 'Điền cho 2 mục' }))
    expect(dialog.queryByText(/mục chưa có nguồn/)).toBeNull()
    serve({ 'GET /api/admin/knowledge': [entry(21), entry(22), entry(23)] })
    fireEvent.click(dialog.getByRole('button', { name: 'Xác nhận nhập (2 mục)' }))
    expect(await screen.findByText('2 mục vừa nhập đang là bản nháp')).toBeTruthy()
    expect(sent('knowledge/import')[0].items.map(item => [item.source_title, item.source_url])).toEqual(Array(2).fill(['Nội quy 2026', 'https://lic.ut.edu.vn/noi-quy']))
    fireEvent.click(screen.getByRole('button', { name: 'Xem các mục này' }))
    await waitFor(() => expect(screen.queryByText('Mục 23')).toBeNull())
    fireEvent.click(screen.getByRole('button', { name: 'Gửi duyệt cả 2 mục' }))
    await waitFor(() => expect(sent('knowledge/bulk')).toEqual([{ ids: [21, 22], action: 'submit' }]))
  })
})

describe('the start page', () => {
  const tasks = {
    items: [], staff: [{ id: 2, name: 'Thủ thư' }], conflicts: [], similar: [], pending: 1,
    today: { gaps: 5, drafts: 2, pending: 1, returned: 1, renewals: 0, reserved: 3, overdue: 0, tasks: 0 },
    expiry: { summary: { expired_total: 0, expiring_total: 0 }, knowledge_expired: [], knowledge_expiring: [] },
  }
  const open = async (user, rows = []) => {
    serve({
      'GET /api/auth/me': { user: { email: 'x@ut.edu.vn', ...user } }, 'GET /health': { status: 'ok', capabilities: { circulation: true } },
      'GET /api/admin/tasks': tasks, 'GET /api/admin/knowledge': rows, 'GET /api/admin/badges': {},
    })
    window.location.hash = '#admin/tasks'
    render(<App />)
    return within(await screen.findByRole('region', { name: 'Việc đang chờ' }))
  }

  it('lists only what waits and opens the matching list', async () => {
    const today = await open(LIBRARIAN, [entry(1), entry(2, { review_state: 'returned', review_note: 'Thiếu nguồn' }), entry(3, { review_state: 'pending' })])
    expect(today.queryByText('Yêu cầu gia hạn')).toBeNull()
    expect(today.queryByText('Sách quá hạn')).toBeNull()
    expect(today.getByRole('button', { name: /3\s*Phiếu chờ giao sách/ })).toBeTruthy()
    fireEvent.click(today.getByRole('button', { name: /Mục bị trả lại/ }))
    expect(await screen.findByText('Mục 2')).toBeTruthy()
    expect(screen.queryByText('Mục 1')).toBeNull()
    expect(screen.getByLabelText('Lọc trạng thái tri thức').value).toBe('returned')
  })

  it('opens the form or the import dialog straight away', async () => {
    const today = await open(LIBRARIAN)
    fireEvent.click(today.getByRole('button', { name: 'Viết câu trả lời mới' }))
    expect(await screen.findByRole('dialog', { name: 'Thêm mục tri thức' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Hủy' }))
    fireEvent.click(screen.getByRole('link', { name: /Công việc hôm nay/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Đăng nội dung từ tệp' }))
    expect(await screen.findByRole('dialog', { name: /Nhập tri thức từ tệp/ })).toBeTruthy()
  })
})
