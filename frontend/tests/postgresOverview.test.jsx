// @vitest-environment jsdom
import React from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import AdminOverview from '../src/components/AdminOverview.jsx'
import AuditAdmin from '../src/components/AuditAdmin.jsx'
import { api, resetApiSession } from '../src/services/chatApi.js'

const jsonResponse = (value, ok = true, status = ok ? 200 : 500) => ({ ok, status, json: async () => value })

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.useRealTimers()
})

describe('AdminOverview PostgreSQL & Outbox telemetry', () => {
  const pgRows = {
    counts: { books: 27969, knowledge: 34, users: 10, conversations: 20, messages: 40, feedback: 5 },
    drafts: 0,
    database: {
      engine: 'postgresql',
      healthy: true,
      schema_version: '0004_outbox',
      indexed_books: 27969,
      node: 'laptop',
      pool: { min: 1, max: 12, size: 4, available: 2, in_use: 2, waiting: 1 },
      latency: { p50_ms: 8.4, p95_ms: 21.7, avg_ms: 10.1, queries_total: 120, errors_total: 0, sample_window: 120 },
      outbox: { total: 50, pending: 3, processing: 0, failed: 2, done: 45, oldest_pending_seconds: 12.0 },
      nodes: [
        { name: 'laptop', online: true, age: 4 },
        { name: 'instabox', online: false, age: 90 },
      ],
    },
    retrieval: {
      hybrid_enabled: true,
      knowledge: { total: 10, hybrid: 4, keyword: 6, semantic: 0, none: 0, degraded: 1 },
      catalog: { total: 20, hybrid: 8, lexical: 12, semantic: 0, synonym: 0, none: 0, degraded: 0 },
    },
    vectors: {
      configured: true,
      storage: 'server',
      ready: true,
      model: 'local/uth-e5small-2026-12-22',
      quantization: 'int8',
      compact_book_chunks: true,
      aliases: { books: 'books_v2', knowledge: 'knowledge_v2' },
      namespaces: {
        knowledge: { sources: 34, chunks: 68, ready: true },
        books: { sources: 27969, chunks: 27969, ready: true },
      },
    },
    llm: { provider: 'ollama', model: 'qwen3:1.7b', configured: true },
    library: { configured: false },
    channels: { messenger: false, zalo: false },
    runtime: {
      uptime_seconds: 600,
      requests_total: 50,
      errors_5xx: 0,
      avg_latency_ms: 12.0,
      p50_latency_ms: 9.0,
      p95_latency_ms: 25.0,
      fts5_available: false,
      books_fts_rows: 27969,
      schema_version: '0004_outbox',
    },
    overview: {
      catalog: { total: 27969, published: 27969, print_books: 14000, digital_books: 13969, marc_enriched: 22334 },
      knowledge: { total: 34, published: 34, drafts: 0, verified: 10, reviewed_public: 24, needs_confirmation: 0 },
      chatbot: {
        assistant_messages: 20,
        messages_24h: 10,
        messages_7d: 20,
        resolved_messages: 18,
        unresolved_messages: 2,
        open_gaps: 2,
        fallback_messages: 1,
        resolution_rate_pct: 90.0,
        citation_rate_pct: 95.0,
        by_mode: { faq: 15, catalog: 5 },
        by_status: { answered: 18, not_found: 2 },
        feedback_positive: 4,
        feedback_negative: 1,
      },
      operations: { users_total: 10, users_active: 10, active_sessions: 2 },
    },
    audit: [{ id: 1, action: 'outbox.reconcile', target: 'all', actor_id: 1, created_at: '2026-12-19T02:00:00Z' }],
  }

  it('displays PostgreSQL pool, latency, nodes, citation rate, hybrid metrics, outbox controls, and pg_dump note', async () => {
    const fetchMock = vi.fn(async (url, opts) => {
      if (url.includes('/admin/outbox/retry') && opts?.method === 'POST') {
        return jsonResponse({
          ok: true,
          requeued: 2,
          outbox: { total: 50, pending: 5, processing: 0, failed: 0, done: 45, oldest_pending_seconds: 12.0 },
        })
      }
      return jsonResponse({})
    })
    vi.stubGlobal('fetch', fetchMock)

    render(<AdminOverview rows={pgRows} busy={false} onReindex={vi.fn()} />)

    expect(screen.getByText('Tìm kiếm FTS & PostgreSQL')).toBeTruthy()
    expect(screen.getByText('GIN + pg_trgm')).toBeTruthy()
    expect(screen.getByText('0004_outbox')).toBeTruthy()
    expect(screen.getByText('2 / 4 (tối đa 12) · 1 chờ')).toBeTruthy()
    expect(screen.getByText('8.4 / 21.7 ms')).toBeTruthy()
    expect(screen.getByText('95.0%')).toBeTruthy()
    expect(screen.getByText('UTH E5-small (2026-12-22)')).toBeTruthy()
    expect(screen.getByText('Alias: books_v2 / knowledge_v2')).toBeTruthy()
    expect(screen.queryByText(/Laptop/)).toBeNull()
    expect(screen.getByText('Máy chủ', { selector: '.health-tile-head strong' })).toBeTruthy()
    expect(screen.getByText('Tìm kiếm ngữ nghĩa (Qdrant)')).toBeTruthy()
    expect(screen.getByText('4 / 10 · 1 dự phòng')).toBeTruthy()
    expect(screen.getByText('Độ trễ sự kiện chờ lâu nhất: 12 giây')).toBeTruthy()
    expect(screen.getByText('Sao lưu cơ sở dữ liệu (PostgreSQL)')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Tải bản sao lưu/ })).toBeNull()
    expect(screen.getByText('Đối soát PostgreSQL với Qdrant')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Thử lại lỗi' }))
    expect(await screen.findByText(/Đã đưa 2 sự kiện lỗi trở lại hàng đợi/)).toBeTruthy()
    expect(screen.getByText('5 chờ')).toBeTruthy()
  })

  it('reports outbox reconcile drift counts, surfaces errors, and refreshes from live runtime polling', async () => {
    vi.useFakeTimers()
    vi.spyOn(document, 'hidden', 'get').mockReturnValue(false)
    let reconcileCalls = 0
    const fetchMock = vi.fn(async (url, opts) => {
      if (url.includes('/admin/outbox/reconcile') && opts?.method === 'POST') {
        reconcileCalls++
        if (reconcileCalls === 1) {
          return jsonResponse({
            ok: true,
            report: {
              books: { expected: 100, indexed: 98, missing: 2, missing_enqueued: 2, orphans: 1, orphans_deleted: 1 },
              knowledge: { expected: 34, indexed: 34, missing: 0, missing_enqueued: 0, orphans: 0, orphans_deleted: 0 },
            },
            outbox: { total: 52, pending: 5, processing: 0, failed: 2, done: 45, oldest_pending_seconds: 15.0 },
          })
        }
        return jsonResponse({ detail: 'Chưa thể đối soát Qdrant lúc này.' }, false, 503)
      }
      if (url.includes('/admin/runtime')) {
        return jsonResponse({
          database: {
            engine: 'postgresql',
            healthy: true,
            outbox: { total: 52, pending: 0, processing: 0, failed: 0, done: 52, oldest_pending_seconds: 0 },
          },
        })
      }
      return jsonResponse({})
    })
    vi.stubGlobal('fetch', fetchMock)

    render(<AdminOverview rows={pgRows} busy={false} onReindex={vi.fn()} />)

    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Đối soát Qdrant' }))
    })
    expect(screen.getByText(/xếp hàng lại 2 mục thiếu, gỡ 1 điểm dư thừa/)).toBeTruthy()

    await act(async () => {
      await vi.advanceTimersByTimeAsync(15000)
    })
    expect(screen.getByText('Đã đồng bộ')).toBeTruthy()

    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Đối soát Qdrant' }))
    })
    expect(screen.getByRole('alert').textContent).toContain('Chưa thể đối soát Qdrant lúc này.')
  })

  it('maps outbox audit actions in AuditAdmin', () => {
    render(
      <AuditAdmin
        rows={{
          items: [
            { id: 9, actor_id: 1, actor_name: 'Admin', actor_role: 'admin', action: 'outbox.process', target: 'claimed=3,succeeded=3', created_at: '2026-12-19T01:58:00Z' },
            { id: 10, actor_id: 1, actor_name: 'Admin', actor_role: 'admin', action: 'outbox.retry', target: 'all:2', created_at: '2026-12-19T02:00:00Z' },
            { id: 11, actor_id: 1, actor_name: 'Admin', actor_role: 'admin', action: 'outbox.reconcile', target: 'all', created_at: '2026-12-19T02:05:00Z' },
          ],
          total: 3,
          page: 1,
          page_size: 25,
          actors: [{ id: 1, name: 'Admin', role: 'admin' }],
        }}
        query={{ q: '', category: 'all', actor_id: '', date_from: '', date_to: '', page: 1 }}
        onQuery={vi.fn()}
      />,
    )
    expect(screen.getByText('Xử lý hàng đợi Outbox')).toBeTruthy()
    expect(screen.getByText('Thử lại sự kiện Outbox lỗi')).toBeTruthy()
    expect(screen.getByText('Đối soát PostgreSQL với Qdrant')).toBeTruthy()
  })

  it('shows single-server label "Máy chủ · Đang phục vụ" with balanced 3-column grid and hides Laptop', () => {
    const singleServerRows = {
      ...pgRows,
      database: {
        ...pgRows.database,
        node: 'instabox',
        nodes: [{ name: 'instabox', online: true, age: 5 }],
      },
      speech: { configured: true },
      ocr: { configured: true, vietnamese_ready: true, engine: 'tesseract' },
      circulation: { enabled: true, checked_out: 1, reserved: 0, overdue: 0 },
      library: { configured: false },
      channels: { messenger: true, zalo: false, events: { total: 2, sent: 2, failed: 0, uncertain: 0 } },
    }
    const { container } = render(<AdminOverview rows={singleServerRows} busy={false} onReindex={vi.fn()} />)
    expect(screen.queryByText(/Laptop/)).toBeNull()
    expect(screen.queryByText(/Instabox/)).toBeNull()
    expect(screen.getByText('Máy chủ · Đang phục vụ', { selector: '.health-tile-head strong' })).toBeTruthy()
    expect(screen.getByText('Tìm kiếm ngữ nghĩa (Qdrant)', { selector: '.health-tile-head strong' })).toBeTruthy()
    expect(container.querySelector('#overview-services .health-grid-3')).toBeTruthy()
    expect(container.querySelectorAll('#overview-services .health-tile')).toHaveLength(9)
  })

  it('caches repeated GET /catalog/:id reads briefly and invalidates immediately on mutation or session reset', async () => {
    const fetchMock = vi.fn(async (url, opts) => {
      if (opts?.method === 'POST') return jsonResponse({ ok: true })
      return jsonResponse({ id: 42, title: `Sách mẫu #${fetchMock.mock.calls.length}` })
    })
    vi.stubGlobal('fetch', fetchMock)

    const first = await api('/catalog/42')
    const second = await api('/catalog/42')
    expect(second).toEqual(first)
    expect(fetchMock).toHaveBeenCalledTimes(1)

    await api('/circulation/books/42/reserve', { method: 'POST' })
    const third = await api('/catalog/42')
    expect(third.title).not.toBe(first.title)
    expect(fetchMock).toHaveBeenCalledTimes(3)

    resetApiSession()
    await api('/catalog/42')
    expect(fetchMock).toHaveBeenCalledTimes(4)
  })
})
