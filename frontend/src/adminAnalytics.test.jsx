// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import Admin from './components/Admin.jsx'

const jsonResponse = (value, ok = true) => ({ ok, status: ok ? 200 : 503, json: async () => value })

const statusPayload = {
  counts: { books: 27969, knowledge: 34, users: 12, conversations: 45, messages: 90, feedback: 10 },
  drafts: 2,
  vectors: { configured: true, ready: true, model: 'local/uth-minilm-2026-11-26', quantization: 'int8', compact_book_chunks: true, namespaces: { knowledge: { sources: 34, chunks: 160, ready: true } } },
  llm: { provider: 'ollama', model: 'qwen3:1.7b', configured: true, degraded: false, degraded_reason: null },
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
    },
  ],
  total: 1,
  page: 1,
  page_size: 20,
  summary: { total: 6, not_found: 2, needs_confirmation: 2, clarify: 1, fallback: 1 },
  top_questions: [
    { question: 'Cách đặt phòng học nhóm?', count: 3, latest_status: 'not_found', latest_mode: 'faq', latest_at: '2026-12-06T01:00:00Z' },
  ],
}

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async url => {
    if (url.includes('/admin/status')) return jsonResponse(statusPayload)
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
  it('displays resolution rate, 7-day trend chart, p50/p95 latency, and quick jump to gaps', async () => {
    render(<Admin user={{ id: 1, role: 'admin' }} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Hệ thống' }))
    expect(await screen.findByText('85.0%')).toBeTruthy()
    expect(screen.getByText('11.2 / 38.4 ms')).toBeTruthy()
    expect(screen.getByText('92.1 ms')).toBeTruthy()
    expect(screen.getByRole('list', { name: 'Xu hướng câu hỏi 7 ngày gần nhất' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Xuất báo cáo hệ thống (JSON)' })).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Rà soát khoảng trống tri thức' }))
    expect(await screen.findByText('Câu hỏi lặp lại cần bổ sung tri thức')).toBeTruthy()
    expect(fetch.mock.calls.some(([url]) => url.includes('/admin/gaps?page=1&page_size=20&kind=all'))).toBe(true)
  })

  it('renders knowledge gaps safely, filters by kind, and opens knowledge draft modal', async () => {
    const { container } = render(<Admin user={{ id: 1, role: 'admin' }} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Khoảng trống tri thức' }))
    expect(await screen.findByText('<script>alert(1)</script> Cách đặt phòng học nhóm?')).toBeTruthy()
    expect(container.querySelector('script')).toBeNull()
    expect(screen.getByRole('link', { name: 'Safe LIC' }).getAttribute('href')).toBe('https://lic.ut.edu.vn/')
    expect(screen.queryByRole('link', { name: 'Bad URL' })).toBeNull()
    expect(screen.getByText('3 lượt')).toBeTruthy()

    fireEvent.change(screen.getByLabelText('Lọc loại khoảng trống'), { target: { value: 'fallback' } })
    await waitFor(() => expect(fetch.mock.calls.at(-1)[0]).toContain('kind=fallback'))

    fireEvent.click(screen.getByRole('button', { name: /Tạo tri thức từ câu hỏi/ }))
    expect(await screen.findByText('Thêm mục tri thức')).toBeTruthy()
    expect(screen.getByLabelText('Câu hỏi chính').value).toBe('<script>alert(1)</script> Cách đặt phòng học nhóm?')
  })
})
