import { useState } from 'react'
import { downloadApiFile } from '../services/chatApi.js'
import { localTodayIso } from '../utils/download.js'
import { displayDate, displayTime, Empty, ErrorNotice, Field, Icon } from './UI.jsx'

const AUDIT_ACTION_LABELS = {
  'knowledge.submit': 'Gửi duyệt tri thức',
  'knowledge.approve': 'Duyệt và xuất bản tri thức',
  'knowledge.return': 'Trả lại bản nháp',
  'knowledge.restore': 'Khôi phục phiên bản tri thức',
  'knowledge.undo': 'Hoàn tác lô tri thức',
  'book.undo': 'Hoàn tác lô tài liệu',
  'knowledge.create': 'Tạo tri thức',
  'knowledge.update': 'Cập nhật tri thức',
  'knowledge.delete': 'Xóa tri thức',
  'knowledge.import': 'Nhập hàng loạt tri thức',
  'knowledge.bulk.publish': 'Xuất bản hàng loạt tri thức',
  'knowledge.bulk.unpublish': 'Gỡ xuất bản hàng loạt tri thức',
  'knowledge.bulk.delete': 'Xóa hàng loạt tri thức',
  'book.create': 'Tạo biểu ghi tài liệu',
  'book.update': 'Cập nhật tài liệu',
  'book.delete': 'Xóa tài liệu',
  'book.import': 'Nhập danh mục tài liệu',
  'book.bulk.publish': 'Xuất bản hàng loạt tài liệu',
  'book.bulk.unpublish': 'Gỡ xuất bản hàng loạt tài liệu',
  'book.bulk.delete': 'Xóa hàng loạt tài liệu',
  'book.indexing.approve': 'Duyệt gợi ý biên mục',
  'schedule.create': 'Thêm lịch phục vụ',
  'schedule.bulk.create': 'Thêm nhanh nhiều lịch phục vụ',
  'schedule.update': 'Sửa lịch phục vụ',
  'schedule.delete': 'Xóa lịch phục vụ',
  'crawl.start': 'Tạo tác vụ thu thập',
  'user.create': 'Tạo tài khoản mới',
  'user.active': 'Đổi trạng thái tài khoản',
  'user.role': 'Thay đổi vai trò phân quyền',
  'user.reset_code': 'Cấp mã đặt lại mật khẩu',
  'password.code.email': 'Gửi mã đặt lại mật khẩu qua email',
  'password.reset': 'Bạn đọc đặt lại mật khẩu',
  'task.create': 'Giao việc',
  'task.close': 'Hoàn tất công việc',
  'circulation.reserve': 'Đăng ký mượn',
  'circulation.cancel': 'Bạn đọc hủy đăng ký',
  'circulation.renew': 'Bạn đọc gia hạn',
  'circulation.hold.expired': 'Phiếu tự hủy vì quá hạn nhận',
  'circulation.admin.checkout': 'Giao sách tại quầy',
  'circulation.admin.return': 'Nhận sách trả tại quầy',
  'circulation.admin.renew': 'Thủ thư gia hạn',
  'circulation.admin.cancel': 'Thủ thư hủy đăng ký',
  'circulation.fee.paid': 'Thu phí trễ hạn',
  'circulation.fee.online': 'Đóng phí trễ hạn qua VNPAY',
  'circulation.fee.waived': 'Miễn phí trễ hạn',
  'circulation.stock.update': 'Chỉnh số bản sách',
  'renewal.reconcile': 'Đối soát gia hạn',
  'gap.resolved': 'Đã xử lý khoảng trống tri thức',
  'gap.dismissed': 'Bỏ qua khoảng trống tri thức',
  'gap.reopen': 'Mở lại khoảng trống tri thức',
  'system.backup': 'Tải bản sao lưu CSDL',
  'sync.dspace.apply': 'Áp dụng đối soát DSpace',
  'sync.dspace.collect': 'Thu thập cập nhật DSpace',
  'sync.opac.apply': 'Nhập gói danh mục OPAC',
  'sync.opac.cache_clear': 'Xóa bộ đệm tồn kho OPAC',
  'book.opac_import': 'Nhập danh mục OPAC (CLI)',
  'book.dspace_reconcile': 'Đối soát DSpace (CLI)',
  'book.dspace_import': 'Nhập danh mục DSpace (CLI)',
  'outbox.process': 'Xử lý hàng đợi Outbox',
  'outbox.retry': 'Thử lại sự kiện Outbox lỗi',
  'outbox.reconcile': 'Đối soát PostgreSQL với Qdrant',
}

const ROLE_LABELS = {
  admin: 'Quản trị viên',
  librarian: 'Thủ thư',
  reader: 'Bạn đọc',
}

export default function AuditAdmin({ rows, loading = false, query, onQuery }) {
  const [searchInput, setSearchInput] = useState(query.q || '')
  const [exporting, setExporting] = useState(false)
  const [exportError, setExportError] = useState('')

  const items = rows?.items || []
  const actors = rows?.actors || []
  const total = rows?.total || 0
  const pageSize = rows?.page_size || 25
  const pages = Math.max(1, Math.ceil(total / pageSize))
  const currentPage = rows?.page || query.page
  const pendingSearch = searchInput.trim() !== (query.q || '')
  const applyFilters = changes => onQuery({ ...query, q: searchInput.trim(), page: 1, ...changes })

  function buildParams(extra = {}) {
    return new URLSearchParams({
      ...(query.q ? { q: query.q } : {}),
      ...(query.category && query.category !== 'all' ? { category: query.category } : {}),
      ...(query.actor_id ? { actor_id: String(query.actor_id) } : {}),
      ...(query.date_from ? { date_from: query.date_from } : {}),
      ...(query.date_to ? { date_to: query.date_to } : {}),
      ...extra,
    })
  }

  async function handleExportCsv() {
    setExporting(true)
    setExportError('')
    try {
      const qs = buildParams().toString()
      await downloadApiFile(
        `/admin/audit/export${qs ? `?${qs}` : ''}`,
        `uth-nhat-ky-kiem-duyet-${localTodayIso()}.csv`,
      )
    } catch (err) {
      setExportError(err.message)
    } finally {
      setExporting(false)
    }
  }

  return (
    <div className="stack">
      <form
        className="panel stack"
        onSubmit={event => {
          event.preventDefault()
          applyFilters({})
        }}
      >
        <div className="audit-filter-grid">
          <Field label="Tìm kiếm nhật ký">
            <input
              type="search"
              aria-label="Tìm trong nhật ký kiểm duyệt"
              placeholder="Tìm mã thao tác, đối tượng, tên cán bộ…"
              value={searchInput}
              maxLength={200}
              onChange={event => setSearchInput(event.target.value)}
            />
          </Field>
          <Field label="Phân hệ">
            <select
              aria-label="Lọc phân hệ nhật ký"
              value={query.category || 'all'}
              onChange={event => applyFilters({ category: event.target.value })}
            >
              <option value="all">Tất cả phân hệ</option>
              <option value="knowledge">Kho tri thức</option>
              <option value="book">Danh mục tài liệu</option>
              <option value="schedule">Lịch phục vụ</option>
              <option value="user">Tài khoản & Phân quyền</option>
              <option value="circulation">Mượn trả & Tồn kho</option>
              <option value="gap">Khoảng trống tri thức</option>
              <option value="crawl">Thu thập dữ liệu</option>
              <option value="sync">Đồng bộ OPAC / DSpace</option>
              <option value="renewal">Gia hạn</option>
              <option value="system">Hệ thống & Sao lưu</option>
            </select>
          </Field>
          <Field label="Cán bộ thực hiện">
            <select
              aria-label="Lọc theo cán bộ thực hiện"
              value={query.actor_id || ''}
              onChange={event => applyFilters({ actor_id: event.target.value })}
            >
              <option value="">Tất cả cán bộ</option>
              {actors.map(actor => (
                <option key={actor.id} value={actor.id}>
                  {actor.name} ({ROLE_LABELS[actor.role] || actor.role})
                </option>
              ))}
            </select>
          </Field>
          <Field label="Từ ngày">
            <input
              type="date"
              value={query.date_from || ''}
              max={query.date_to || undefined}
              onChange={event => {
                if (event.target.validity.valid) applyFilters({ date_from: event.target.value })
              }}
            />
          </Field>
          <Field label="Đến ngày">
            <input
              type="date"
              value={query.date_to || ''}
              min={query.date_from || undefined}
              onChange={event => {
                if (event.target.validity.valid) applyFilters({ date_to: event.target.value })
              }}
            />
          </Field>
        </div>
        <div className="inline-actions space-between">
          <div className="inline-actions">
            <button type="submit" className="primary" disabled={loading}>Lọc nhật ký</button>
            <button type="button" className="secondary" disabled={loading} onClick={() => {
              const today = localTodayIso()
              applyFilters({ date_from: today, date_to: today })
            }}>Hôm nay</button>
            {(pendingSearch || query.q || query.category !== 'all' || query.actor_id || query.date_from || query.date_to) && (
              <button
                type="button"
                className="secondary"
                onClick={() => {
                  setSearchInput('')
                  onQuery({ q: '', category: 'all', actor_id: '', date_from: '', date_to: '', page: 1 })
                }}
              >
                Đặt lại bộ lọc
              </button>
            )}
          </div>
          <button type="button" className="secondary" disabled={loading || exporting || pendingSearch || !total} onClick={handleExportCsv}>
            <Icon name="download" size={16} />{exporting ? 'Đang xuất…' : 'Xuất nhật ký (CSV)'}
          </button>
        </div>
        {pendingSearch && <small role="status">Chọn “Lọc nhật ký” để áp dụng từ khóa trước khi xuất CSV.</small>}
      </form>

      <ErrorNotice>{exportError}</ErrorNotice>

      {rows && (
        <div className={`panel table-wrap mobile-records ${loading ? 'is-refreshing' : ''}`} role="region" aria-label="Bảng nhật ký kiểm duyệt hệ thống" tabIndex={0}>
          <table>
            <caption className="sr-only">Toàn bộ nhật ký kiểm duyệt hệ thống</caption>
            <thead>
              <tr>
                <th scope="col">Thời gian</th>
                <th scope="col">Cán bộ thực hiện</th>
                <th scope="col">Thao tác</th>
                <th scope="col">Chi tiết / Đối tượng</th>
              </tr>
            </thead>
            <tbody>
              {items.map(entry => (
                <tr key={entry.id}>
                  <td>{entry.created_at ? `${displayDate(entry.created_at)} ${displayTime(entry.created_at)}`.trim() : '—'}</td>
                  <td>
                    <strong>{entry.actor_name || `#${entry.actor_id ?? 'Hệ thống'}`}</strong>
                    {entry.actor_role && (
                      <span className={`badge block-badge ${entry.actor_role === 'admin' ? 'info' : entry.actor_role === 'librarian' ? 'success' : ''}`}>
                        {ROLE_LABELS[entry.actor_role] || entry.actor_role}
                      </span>
                    )}
                  </td>
                  <td>
                    {AUDIT_ACTION_LABELS[entry.action] && <span className="block">{AUDIT_ACTION_LABELS[entry.action]}</span>}
                    <code>{entry.action}</code>
                  </td>
                  <td className="break-all">{entry.target}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!items.length && <Empty icon="shield" title="Chưa có bản ghi nhật ký phù hợp">Thay đổi bộ lọc hoặc khoảng thời gian để tra cứu lại.</Empty>}
        </div>
      )}

      {rows && (
        <nav className="inline-actions pagination" aria-label="Phân trang nhật ký kiểm duyệt">
          <button type="button" className="secondary" disabled={loading || currentPage <= 1} onClick={() => onQuery({ ...query, page: currentPage - 1 })}>Trang trước</button>
          <span aria-live="polite">Trang {currentPage} / {pages}</span>
          <button type="button" className="secondary" disabled={loading || currentPage >= pages} onClick={() => onQuery({ ...query, page: currentPage + 1 })}>Trang sau</button>
          <small className="subtle">{total.toLocaleString('vi-VN')} bản ghi</small>
        </nav>
      )}
    </div>
  )
}
