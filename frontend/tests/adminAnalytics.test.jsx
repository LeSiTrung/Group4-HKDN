// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import Admin from '../src/components/Admin.jsx'

const jsonResponse = (value, ok = true) => ({ ok, status: ok ? 200 : 503, json: async () => value })

const statusPayload = {
  ha: { node: 'laptop', revision: 20, nodes: [
    { name: 'laptop', online: true, revision: 20, age: 2 },
    { name: 'instabox', online: false, revision: 18, age: 60 },
  ] },
  counts: { books: 27969, knowledge: 34, users: 12, conversations: 45, messages: 90, feedback: 10 },
  drafts: 2,
  vectors: { configured: true, ready: true, model: 'local/uth-minilm-2026-11-26', quantization: 'int8', compact_book_chunks: true, namespaces: { knowledge: { sources: 34, chunks: 160, ready: true } } },
  llm: {
    provider: 'ollama',
    model: 'qwen3:1.7b',
    configured: true,
    degraded: true,
    degraded_reason: 'ReadTimeout',
    warmup: { enabled: true, status: 'warmed', elapsed_ms: 48800 },
  },
  speech: { configured: true },
  demo_reservations: true,
  library: { configured: false },
  channels: { messenger: false, zalo: false },
  audit: [],
  runtime: {
    uptime_seconds: 3600,
    requests_total: 120,
    errors_5xx: 0,
    avg_latency_ms: 14.5,
    p50_latency_ms: 11.2,
    p95_latency_ms: 38.4,
    max_latency_ms: 92.1,
    sample_window: 120,
    fts5_available: true,
    books_fts_rows: 27969,
    schema_version: 4,
  },
  overview: {
    catalog: { total: 27969, published: 27969, drafts: 0, print_books: 14912, digital_books: 13057, marc_enriched: 22334, latest_checked_at: '2026-12-03' },
    knowledge: { total: 34, published: 32, drafts: 2, verified: 4, reviewed_public: 28, needs_confirmation: 2 },
    chatbot: {
      assistant_messages: 40,
      messages_24h: 12,
      messages_7d: 40,
      resolved_messages: 34,
      unresolved_messages: 6,
      open_gaps: 4,
      fallback_messages: 2,
      resolution_rate_pct: 85.0,
      fallback_rate_pct: 5.0,
      daily_trend: [
        { date: '2026-11-30', total: 4, resolved: 3, unresolved: 1 },
        { date: '2026-12-01', total: 6, resolved: 5, unresolved: 1 },
        { date: '2026-12-02', total: 5, resolved: 5, unresolved: 0 },
        { date: '2026-12-03', total: 7, resolved: 6, unresolved: 1 },
        { date: '2026-12-04', total: 3, resolved: 3, unresolved: 0 },
        { date: '2026-12-05', total: 3, resolved: 2, unresolved: 1 },
        { date: '2026-12-06', total: 12, resolved: 10, unresolved: 2 },
      ],
      by_mode: { faq: 25, catalog: 10, rag: 3, fallback: 2 },
      by_status: { answered: 36, not_found: 2, needs_confirmation: 2 },
      feedback_positive: 9,
      feedback_negative: 1,
    },
    operations: { users_total: 12, users_active: 12, admins_count: 1, active_sessions: 3, jobs_total: 1, jobs_running: 0, jobs_failed: 0, schedules_count: 2, renewals_total: 0, renewals_pending: 0 },
  },
}

const gapsPayload = {
  items: [
    {
      message_id: 91,
      question: '<script>alert(1)</script> Cách đặt phòng học nhóm?',
      answer: 'Chưa có hướng dẫn chính thức.',
      status: 'not_found',
      mode: 'faq',
      sources: [{ title: 'Safe LIC', url: 'https://lic.ut.edu.vn/' }, { title: 'Bad URL', url: 'javascript:alert(1)' }],
      created_at: '2026-12-06T01:00:00Z',
      resolution: null,
    },
  ],
  total: 1,
  page: 1,
  page_size: 20,
  summary: { total: 6, open: 4, resolved: 1, dismissed: 1, not_found: 2, needs_confirmation: 1, clarify: 1, fallback: 0 },
  top_questions: [
    { question: 'Cách đặt phòng học nhóm?', count: 3, latest_status: 'not_found', latest_mode: 'faq', latest_at: '2026-12-06T01:00:00Z' },
  ],
}

const resolvedGapsPayload = {
  ...gapsPayload,
  items: [
    {
      ...gapsPayload.items[0],
      resolution: { resolution: 'resolved', knowledge_id: 77, note: 'Đã tạo FAQ', resolved_at: '2026-12-06T02:00:00Z' },
    },
  ],
}

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async (url, options) => {
    if (url.includes('/admin/status')) return jsonResponse(statusPayload)
    if (url === '/api/admin/knowledge' && options?.method === 'POST') return jsonResponse({ id: 77 })
    if (url === '/api/admin/review/91/matches' && options.method === 'POST') return jsonResponse({
      matches: [{ id: 77, revision: 'a'.repeat(64), question: 'Đặt phòng', answer: 'Liên hệ quầy hỗ trợ', source_title: 'Hướng dẫn mới', source_url: 'https://lic.uth.edu.vn/', checked_at: '2026-12-06' }],
    })
    if (url.includes('/admin/gaps/91/resolve')) return jsonResponse({ ok: true, message_id: 91 })
    if (url.includes('/admin/gaps') && url.includes('state=resolved')) return jsonResponse(resolvedGapsPayload)
    if (url.includes('/admin/gaps')) return jsonResponse(gapsPayload)
    return jsonResponse([])
  }))
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('Admin Analytics & Knowledge Gaps Queue', () => {
  it('reports memory exhaustion separately from Qdrant connection failures', async () => {
    const vectors = { ...statusPayload.vectors, storage: 'server', ready: false, error: 'MemoryError' }
    vi.stubGlobal('fetch', vi.fn(async url => jsonResponse(url.includes('/admin/status') ? { ...statusPayload, vectors } : [])))
    render(<Admin user={{ id: 1, role: 'admin' }} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Hệ thống' }))
    expect(await screen.findByText(/Không đủ bộ nhớ/)).toBeTruthy()
    expect(screen.queryByText(/Kiểm tra kết nối Qdrant/)).toBeNull()
  })

  it('distinguishes an unavailable Qdrant server from an index still warming up', async () => {
    const vectors = { ...statusPayload.vectors, storage: 'server', ready: false, error: 'ConnectError',
      namespaces: { books: { ready: false, chunks: 0, sources: 0 } } }
    vi.stubGlobal('fetch', vi.fn(async url => jsonResponse(url.includes('/admin/status') ? { ...statusPayload, vectors } : [])))
    render(<Admin user={{ id: 1, role: 'admin' }} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Hệ thống' }))
    expect(await screen.findByText('Qdrant Server')).toBeTruthy()
    expect(screen.getByText('Lỗi chỉ mục')).toBeTruthy()
    expect(screen.getByText(/Kiểm tra kết nối Qdrant/)).toBeTruthy()
    expect(screen.queryByText('Đang nạp')).toBeNull()
  })

  it('shows host utilization and actionable FAQ review findings', async () => {
    const rows = {
      ...statusPayload,
      runtime: { ...statusPayload.runtime, resources: { cpus: 4, cpu_percent: 25 } },
      overview: { ...statusPayload.overview, knowledge: { ...statusPayload.overview.knowledge,
        review: { stale: 1, expired: 0, missing_source: 0, duplicate: 1, examples: [
          { id: 8, question: 'Mượn sách thế nào?', duplicate_of: 2, reasons: ['duplicate', 'stale'] },
        ] },
      } },
    }
    vi.stubGlobal('fetch', vi.fn(async url => jsonResponse(url.includes('/admin/status') ? rows : [])))
    render(<Admin user={{ id: 1, role: 'admin' }} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Hệ thống' }))
    expect(await screen.findByText('CPU đang dùng')).toBeTruthy()
    fireEvent.click(screen.getByText('Rà soát FAQ đã công bố'))
    expect(screen.getByText(/trùng với #2, cần đối chiếu lại/)).toBeTruthy()
  })

  it('displays degraded LLM banner, Piper TTS & Demo tiles, resolution rate, 7-day trend, p50/p95 latency, and export controls', async () => {
    render(<Admin user={{ id: 1, role: 'admin' }} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Hệ thống' }))
    expect(await screen.findByText('85.0%')).toBeTruthy()
    expect(screen.getByText(/Mô hình AI đang tạm chuyển sang chế độ dự phòng.*ReadTimeout/)).toBeTruthy()
    expect(screen.getByText('Đang dự phòng (ReadTimeout)')).toBeTruthy()
    expect(screen.getByText('Giọng đọc tiếng Việt (Piper TTS)')).toBeTruthy()
    expect(screen.queryByText(/Laptop/)).toBeNull()
    expect(screen.getByText('Máy chủ', { selector: '.health-tile-head strong' })).toBeTruthy()
    expect(screen.getByText('Tìm kiếm ngữ nghĩa (Qdrant)')).toBeTruthy()
    expect(screen.getByText(/Phiên bản dữ liệu 18\/20/)).toBeTruthy()
    expect(screen.getByText('Sẵn sàng trên máy chủ')).toBeTruthy()
    expect(screen.getByText('Thư viện mẫu')).toBeTruthy()
    expect(screen.getByText('11.2 / 38.4 ms')).toBeTruthy()
    expect(screen.getByText('92.1 ms')).toBeTruthy()
    expect(screen.getByRole('list', { name: 'Xu hướng câu hỏi 7 ngày gần nhất' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Xuất xu hướng (CSV)' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Xuất báo cáo hệ thống (JSON)' })).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Rà soát khoảng trống tri thức' }))
    expect(await screen.findByText('Câu hỏi lặp lại cần bổ sung tri thức')).toBeTruthy()
    expect(fetch.mock.calls.some(([url]) => url.includes('/admin/gaps?page=1&page_size=20&kind=all'))).toBe(true)
  })

  it('renders knowledge gaps safely, filters by state/kind/search, resolves/reopens, and requires explicit linking after FAQ creation', async () => {
    const { container } = render(<Admin user={{ id: 1, role: 'admin' }} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Khoảng trống tri thức' }))
    expect(await screen.findByText('<script>alert(1)</script> Cách đặt phòng học nhóm?')).toBeTruthy()
    expect(container.querySelector('script')).toBeNull()
    expect(screen.getByRole('link', { name: 'Safe LIC' }).getAttribute('href')).toBe('https://lic.ut.edu.vn/')
    expect(screen.queryByRole('link', { name: 'Bad URL' })).toBeNull()
    expect(screen.getByText('3 lượt')).toBeTruthy()

    // Search + kind filter
    fireEvent.change(screen.getByLabelText('Tìm câu hỏi trong khoảng trống tri thức'), { target: { value: 'phòng học' } })
    fireEvent.click(screen.getByRole('button', { name: 'Lọc' }))
    await waitFor(() => expect(fetch.mock.calls.at(-1)[0]).toContain('q=ph%C3%B2ng+h%E1%BB%8Dc'))

    // Dismiss gap directly
    fireEvent.click(screen.getByRole('button', { name: 'Bỏ qua' }))
    await waitFor(() => expect(fetch.mock.calls.some(([url, opts]) => url === '/api/admin/gaps/91/resolve' && opts?.method === 'POST' && JSON.parse(opts.body).resolution === 'dismissed')).toBe(true))

    // Saving a draft leaves the gap open until staff review the published FAQ.
    fireEvent.click(screen.getByRole('button', { name: /Tạo tri thức từ câu hỏi/ }))
    expect(await screen.findByText('Thêm mục tri thức')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Nội dung trả lời'), { target: { value: 'Đang kiểm tra' } })
    fireEvent.change(screen.getByLabelText('Ngày đối chiếu'), { target: { value: '2026-12-06' } })
    fireEvent.click(screen.getByRole('button', { name: 'Lưu mục tri thức' }))
    expect(await screen.findByText(/Câu hỏi vẫn mở/)).toBeTruthy()
    const linked = () => fetch.mock.calls.find(([url, opts]) => url === '/api/admin/gaps/91/resolve' && opts?.method === 'POST' && JSON.parse(opts.body).knowledge_id)
    expect(linked()).toBeUndefined()
    fireEvent.click(await screen.findByRole('button', { name: 'Đối chiếu kho tri thức' }))
    expect(await screen.findByText('Hướng dẫn mới')).toBeTruthy()
    expect(linked()).toBeUndefined()
    fireEvent.click(screen.getByRole('button', { name: 'Liên kết #77 và đánh dấu đã xử lý' }))
    await waitFor(() => expect(JSON.parse(linked()[1].body)).toEqual({ resolution: 'resolved', knowledge_id: 77, revision: 'a'.repeat(64) }))

    // Switch to resolved view and reopen gap
    fireEvent.change(screen.getByLabelText('Lọc trạng thái xử lý khoảng trống'), { target: { value: 'resolved' } })
    expect(await screen.findByText('Đã liên kết tri thức #77')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Mở lại' }))
    await waitFor(() => expect(fetch.mock.calls.some(([url, opts]) => url === '/api/admin/gaps/91/resolve' && opts?.method === 'DELETE')).toBe(true))
  })

  it('shows integrated circulation as active, hides disabled legacy demo tile, and flags partial channel config', async () => {
    const modernStatus = {
      ...statusPayload,
      llm: { provider: 'ollama', model: 'qwen3:1.7b', configured: true, degraded: false, degraded_reason: null, warmup: { enabled: false, status: 'disabled' } },
      circulation: { enabled: true, opac_sync: false, reserved: 2, checked_out: 3, overdue: 0 },
      demo_reservations: false,
      library: { configured: false },
      channels: {
        messenger: false,
        zalo: false,
        messenger_missing: ['MESSENGER_APP_SECRET', 'MESSENGER_VERIFY_TOKEN'],
        zalo_missing: ['ZALO_APP_ID', 'ZALO_OA_SECRET_KEY', 'ZALO_OA_ID', 'ZALO_ACCESS_TOKEN'],
        zalo_auto_refresh: false,
        events: { total: 0, sent: 0, failed: 0, uncertain: 0, processing: 0 },
      },
    }
    vi.stubGlobal('fetch', vi.fn().mockImplementation(async url => {
      if (url.includes('/admin/status')) return jsonResponse(modernStatus)
      return jsonResponse([])
    }))

    render(<Admin user={{ id: 1, role: 'admin' }} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Hệ thống' }))
    expect(await screen.findByText('Mượn trả tài liệu giấy')).toBeTruthy()
    expect(screen.getByText(/Kho trên website · 3 đang mượn · 2 chờ nhận/)).toBeTruthy()
    expect(screen.queryByText('Thư viện mẫu')).toBeNull()
    expect(screen.getByText('Cầu nối lưu thông LIC')).toBeTruthy()
    expect(screen.getByText('Chờ API trường')).toBeTruthy()
    expect(screen.getByText(/Đang dùng mượn trả tích hợp/)).toBeTruthy()
    expect(screen.getByText('Thiếu cấu hình')).toBeTruthy()
    expect(screen.getByText(/Thiếu biến: MESSENGER_APP_SECRET/)).toBeTruthy()
  })
})
