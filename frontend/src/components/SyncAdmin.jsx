import { useEffect, useState } from 'react'
import { api } from '../services/chatApi.js'
import { displayDate, displayTime, Empty, ErrorNotice, ExternalLink, Field, Icon, Notice } from './UI.jsx'

const SYNC_AUDIT_LABELS = {
  'sync.dspace.apply': 'Áp dụng đối soát DSpace',
  'sync.dspace.collect': 'Thu thập cập nhật DSpace',
  'sync.opac.apply': 'Nhập gói danh mục OPAC',
  'sync.opac.cache_clear': 'Xóa bộ đệm tồn kho OPAC',
  'book.opac_import': 'Nhập danh mục OPAC (CLI)',
  'book.dspace_reconcile': 'Đối soát DSpace (CLI)',
}

const TASK_STATUS_META = {
  idle: { label: 'Chờ lệnh', tone: '' },
  running: { label: 'Đang thu thập nền…', tone: 'info' },
  done: { label: 'Hoàn tất', tone: 'success' },
  partial: { label: 'Hoàn tất một phần', tone: 'warning' },
  failed: { label: 'Thất bại', tone: 'warning' },
}

function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes < 1024) return `${bytes || 0} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function formatDateTime(value) {
  if (!value) return 'Chưa có'
  const datePart = displayDate(value)
  const timePart = displayTime(value)
  return `${datePart} ${timePart}`.trim() || value
}

export default function SyncAdmin({ rows, loading = false, onRefresh }) {
  const catalog = rows?.catalog || {}
  const opac = rows?.opac || {}
  const dspace = rows?.dspace || {}
  const activeTask = rows?.active_task || {}
  const history = Array.isArray(rows?.history) ? rows.history : []
  const packs = Array.isArray(opac.packs) ? opac.packs : []

  const [publishNewDspace, setPublishNewDspace] = useState(false)
  const [confirmWithdrawals, setConfirmWithdrawals] = useState(false)
  const [dspaceBusy, setDspaceBusy] = useState('')
  const [dspaceError, setDspaceError] = useState('')
  const [dspaceNotice, setDspaceNotice] = useState('')
  const [dspaceReport, setDspaceReport] = useState(null)

  const [selectedPack, setSelectedPack] = useState('')
  const [publishOpac, setPublishOpac] = useState(false)
  const [opacBusy, setOpacBusy] = useState('')
  const [opacError, setOpacError] = useState('')
  const [opacNotice, setOpacNotice] = useState('')
  const [opacReport, setOpacReport] = useState(null)

  const effectivePack = packs.some(pack => pack.name === selectedPack)
    ? selectedPack
    : (packs[0]?.name || '')

  useEffect(() => {
    if (!activeTask?.running || !onRefresh) return
    const timer = setInterval(() => onRefresh(), 4000)
    return () => clearInterval(timer)
  }, [activeTask?.running, onRefresh])

  async function runDspaceReconcile(apply) {
    setDspaceBusy(apply ? 'apply' : 'dry-run')
    setDspaceError('')
    setDspaceNotice('')
    try {
      const report = await api('/admin/sync/dspace/reconcile', {
        method: 'POST',
        body: {
          apply,
          publish_new: Boolean(publishNewDspace),
          confirm_withdrawals: Boolean(confirmWithdrawals),
        },
      })
      setDspaceReport(report)
      if (apply) {
        const s = report?.summary || {}
        setConfirmWithdrawals(false)
        setDspaceNotice(
          `Đã áp dụng đối soát DSpace: thêm ${s.applied_imported ?? 0}, cập nhật ${s.applied_updated ?? 0}, thu hồi ${s.applied_withdrawn ?? 0}, giữ nguyên chỉnh sửa thủ công ${s.applied_preserved_operator_edits ?? 0}.`,
        )
        onRefresh?.()
      } else {
        setDspaceNotice('Đã hoàn tất kiểm tra thử (dry-run). Chưa có thay đổi nào được ghi vào cơ sở dữ liệu.')
      }
    } catch (err) {
      setDspaceError(err.message)
    } finally {
      setDspaceBusy('')
    }
  }

  async function runDspaceCollect() {
    setDspaceBusy('collect')
    setDspaceError('')
    setDspaceNotice('')
    try {
      await api('/admin/sync/dspace/collect', {
        method: 'POST',
        body: { refresh: 'lastmod' },
      })
      setDspaceNotice('Đã khởi chạy thu thập cập nhật DSpace (theo ngày sửa đổi) ở chế độ nền. Tiến độ sẽ tự cập nhật mỗi 4 giây.')
      onRefresh?.()
    } catch (err) {
      setDspaceError(err.message)
    } finally {
      setDspaceBusy('')
    }
  }

  async function runOpacPack(apply) {
    if (!effectivePack) return
    setOpacBusy(apply ? 'apply' : 'dry-run')
    setOpacError('')
    setOpacNotice('')
    try {
      const report = await api('/admin/sync/opac/import', {
        method: 'POST',
        body: {
          pack: effectivePack,
          apply,
          publish: Boolean(publishOpac),
        },
      })
      setOpacReport(report)
      if (apply) {
        setOpacNotice(`Đã nhập gói OPAC "${effectivePack}": thêm ${report.imported ?? 0} biểu ghi mới, bỏ qua ${report.skipped_existing ?? 0} biểu ghi đã có.`)
        onRefresh?.()
      } else {
        setOpacNotice(`Đã kiểm tra gói OPAC "${effectivePack}": sẵn sàng thêm ${report.new_count ?? 0} biểu ghi mới (${report.existing_count ?? 0} đã tồn tại).`)
      }
    } catch (err) {
      setOpacError(err.message)
    } finally {
      setOpacBusy('')
    }
  }

  async function handleClearOpacCache() {
    setOpacBusy('cache')
    setOpacError('')
    setOpacNotice('')
    try {
      const res = await api('/admin/sync/opac/cache-clear', { method: 'POST' })
      setOpacNotice(`Đã xóa bộ đệm tồn kho OPAC trực tiếp (${res?.cleared ?? 0} mục đã lưu tạm).`)
      onRefresh?.()
    } catch (err) {
      setOpacError(err.message)
    } finally {
      setOpacBusy('')
    }
  }

  const taskMeta = TASK_STATUS_META[activeTask?.status] || TASK_STATUS_META.idle
  const showTaskBanner = Boolean(activeTask?.running || (activeTask?.status && activeTask.status !== 'idle'))
  const dspaceSummary = dspaceReport?.summary || null
  const withdrawnCount = Number(dspaceSummary?.withdrawn || 0)

  return (
    <div className={`stack ${loading ? 'is-refreshing' : ''}`}>
      <Notice>
        Mọi thao tác đồng bộ OPAC và DSpace đều hỗ trợ chạy thử (dry-run) trước khi ghi vào CSDL, bảo vệ các chỉnh sửa thủ công của thủ thư và mặc định lưu bản ghi mới ở trạng thái bản nháp.
      </Notice>

      <section className="kpi-grid users-kpi-grid" aria-label="Thống kê nguồn đồng bộ danh mục">
        <article className="panel kpi-card">
          <span className="kpi-label">Biểu ghi OPAC</span>
          <strong className="kpi-value">{Number(catalog.opac_total ?? 0).toLocaleString('vi-VN')}</strong>
          <small className="kpi-sub">
            Công bố: {Number(catalog.opac_published ?? 0).toLocaleString('vi-VN')} · MARC: {Number(catalog.opac_marc_enriched ?? 0).toLocaleString('vi-VN')}
          </small>
        </article>
        <article className="panel kpi-card">
          <span className="kpi-label">Tài liệu số DSpace</span>
          <strong className="kpi-value">{Number(catalog.dspace_total ?? 0).toLocaleString('vi-VN')}</strong>
          <small className="kpi-sub">
            Công bố: {Number(catalog.dspace_published ?? 0).toLocaleString('vi-VN')} · Đồng bộ: {Number(catalog.dspace_synced ?? 0).toLocaleString('vi-VN')}
          </small>
        </article>
        <article className="panel kpi-card">
          <span className="kpi-label">Nguồn thủ công / khác</span>
          <strong className="kpi-value">{Number(catalog.other_total ?? 0).toLocaleString('vi-VN')}</strong>
          <small className="kpi-sub">Tổng danh mục: {Number(catalog.total ?? 0).toLocaleString('vi-VN')} biểu ghi</small>
        </article>
        <article className="panel kpi-card">
          <span className="kpi-label">Kho cục bộ & OPAC trực tiếp</span>
          <strong className="kpi-value">{Number(catalog.local_stock_managed ?? 0).toLocaleString('vi-VN')}</strong>
          <small className="kpi-sub">
            OPAC live: {opac.live_sync_enabled ? 'Đang bật' : 'Đang tắt'} · Bộ đệm: {Number(opac.cache?.entries ?? 0)} mục (TTL {Number(opac.live_sync_ttl_seconds ?? 180)}s)
          </small>
        </article>
      </section>

      {showTaskBanner && (
        <section className="panel sync-task-banner" role="status" aria-live="polite">
          <div className="inline-actions space-between">
            <div className="inline-actions">
              <strong>Tác vụ thu thập nền DSpace</strong>
              <span className={`badge ${taskMeta.tone}`}>{taskMeta.label}</span>
            </div>
            <small className="subtle">
              Bắt đầu: {formatDateTime(activeTask.started_at)}
              {activeTask.finished_at ? ` · Kết thúc: ${formatDateTime(activeTask.finished_at)}` : ''}
            </small>
          </div>
          {activeTask.summary && (
            <small className="subtle">
              Chế độ: {activeTask.summary.refresh || 'lastmod'}
              {activeTask.summary.fetched !== undefined ? ` · Tải mới: ${activeTask.summary.fetched}` : ''}
              {activeTask.summary.reused !== undefined ? ` · Tái sử dụng: ${activeTask.summary.reused}` : ''}
              {activeTask.summary.failed !== undefined ? ` · Lỗi: ${activeTask.summary.failed}` : ''}
              {activeTask.summary.restricted !== undefined ? ` · Hạn chế: ${activeTask.summary.restricted}` : ''}
            </small>
          )}
          {activeTask.error && <p className="destructive-text">{activeTask.error}</p>}
        </section>
      )}

      <div className="sync-grid">
        <section className="panel stack" aria-label="Đồng bộ và đối soát DSpace">
          <div className="inline-actions space-between showcase-head">
            <h3>Kho tài liệu số DSpace</h3>
            <span className={`badge ${dspace.exists ? (dspace.manifest?.complete ? 'success' : 'warning') : ''}`}>
              {!dspace.exists
                ? 'Chưa có bản chụp'
                : dspace.manifest?.complete
                  ? 'Bản chụp hoàn chỉnh'
                  : 'Bản chụp chưa hoàn chỉnh'}
            </span>
          </div>
          <p className="subtle">
            Đối chiếu thư mục bản chụp <code>uth-dspace</code> với bảng danh mục trong SQLite để thêm tài liệu mới, cập nhật siêu dữ liệu và chuyển tài liệu không còn khả dụng về bản nháp.
          </p>

          <dl className="metric-pairs">
            <div>
              <dt>Tệp bản chụp (JSON)</dt>
              <dd>{Number(dspace.records_count ?? 0).toLocaleString('vi-VN')}</dd>
            </div>
            <div>
              <dt>Đối soát CSDL gần nhất</dt>
              <dd>{formatDateTime(catalog.dspace_last_reconciled_at)}</dd>
            </div>
            <div>
              <dt>Kiểm kê DSpace gần nhất</dt>
              <dd>{formatDateTime(dspace.inventory_checked_at)}</dd>
            </div>
            <div>
              <dt>Trạng thái mục đồng bộ</dt>
              <dd>{Number(catalog.dspace_active ?? 0)} khả dụng · {Number(catalog.dspace_unavailable ?? 0)} ngừng khả dụng</dd>
            </div>
          </dl>

          {dspace.last_report && (
            <small className="subtle">
              Báo cáo gần nhất ({formatDateTime(dspace.last_report.recorded_at)}): {dspace.last_report.applied ? 'Đã áp dụng' : 'Chạy thử'} · Mới: {dspace.last_report.summary?.new ?? 0} · Đổi: {dspace.last_report.summary?.changed ?? 0} · Thu hồi: {dspace.last_report.summary?.withdrawn ?? 0}.
            </small>
          )}

          <label className="checkbox-field">
            <input
              type="checkbox"
              checked={publishNewDspace}
              disabled={Boolean(dspaceBusy)}
              onChange={event => setPublishNewDspace(event.target.checked)}
            />
            <span>Xuất bản ngay các tài liệu DSpace mới nhập (khuyên tắt để duyệt thủ công trước)</span>
          </label>

          {withdrawnCount > 0 && (
            <label className="checkbox-field">
              <input
                type="checkbox"
                checked={confirmWithdrawals}
                disabled={Boolean(dspaceBusy)}
                onChange={event => setConfirmWithdrawals(event.target.checked)}
              />
              <span>Xác nhận thu hồi {withdrawnCount} biểu ghi DSpace không còn khả dụng về trạng thái bản nháp</span>
            </label>
          )}

          <div className="inline-actions">
            <button
              type="button"
              className="secondary"
              disabled={!dspace.exists || Boolean(dspaceBusy) || Boolean(activeTask?.running)}
              onClick={() => runDspaceReconcile(false)}
            >
              <Icon name="search" size={16} />
              {dspaceBusy === 'dry-run' ? 'Đang kiểm tra…' : 'Kiểm tra đối soát (Dry-run)'}
            </button>
            <button
              type="button"
              className="primary"
              disabled={!dspace.exists || Boolean(dspaceBusy) || Boolean(activeTask?.running)}
              onClick={() => runDspaceReconcile(true)}
            >
              <Icon name="check" size={16} />
              {dspaceBusy === 'apply' ? 'Đang áp dụng…' : 'Áp dụng đối soát vào CSDL'}
            </button>
            <button
              type="button"
              className="secondary"
              disabled={Boolean(dspaceBusy) || Boolean(activeTask?.running)}
              onClick={runDspaceCollect}
            >
              <Icon name="refresh" size={16} />
              {dspaceBusy === 'collect' ? 'Đang khởi chạy…' : 'Thu thập cập nhật mới (lastmod)'}
            </button>
          </div>

          <ErrorNotice>{dspaceError}</ErrorNotice>
          {dspaceNotice && <div className="notice success-notice" role="status"><Icon name="check" /><span>{dspaceNotice}</span></div>}

          {dspaceReport && dspaceSummary && (
            <div className="sync-report-box" aria-label="Kết quả đối soát DSpace">
              <div className="inline-actions space-between">
                <strong>{dspaceReport.applied ? 'Kết quả áp dụng đối soát DSpace' : 'Báo cáo kiểm tra thử DSpace (Dry-run)'}</strong>
                <span className={`badge ${dspaceReport.collection_complete ? 'success' : 'warning'}`}>
                  {dspaceReport.collection_complete ? 'Đủ dữ liệu để áp dụng' : 'Chưa hoàn chỉnh (chỉ xem thử)'}
                </span>
              </div>
              <div className="sync-stat-pills">
                <span className="badge info">Mới: {dspaceSummary.new ?? 0}</span>
                <span className="badge info">Cập nhật: {dspaceSummary.changed ?? 0}</span>
                <span className={`badge ${(dspaceSummary.withdrawn ?? 0) > 0 ? 'warning' : ''}`}>Thu hồi: {dspaceSummary.withdrawn ?? 0}</span>
                <span className="badge">Giữ chỉnh sửa thủ thư: {dspaceSummary.changed_operator_edited ?? 0}</span>
                <span className="badge">Không đổi: {dspaceSummary.unchanged ?? 0}</span>
                {(dspaceSummary.staged_rejected ?? 0) > 0 && (
                  <span className="badge warning">Từ chối: {dspaceSummary.staged_rejected}</span>
                )}
              </div>
              {Array.isArray(dspaceReport.warnings) && dspaceReport.warnings.length > 0 && (
                <small className="subtle">Cảnh báo: {dspaceReport.warnings.join(' · ')}</small>
              )}
              {Array.isArray(dspaceReport.new) && dspaceReport.new.length > 0 && (
                <details>
                  <summary>Tài liệu DSpace mới ({dspaceReport.new.length}{dspaceReport.new_truncated ? ` / +${dspaceReport.new_truncated} mục` : ''})</summary>
                  <ul className="sync-diff-list">
                    {dspaceReport.new.map((item, idx) => (
                      <li key={item.source_url || idx}>
                        <strong>{item.title || item.source_url}</strong>
                        {item.source_url && <ExternalLink className="text-button" href={item.source_url}>Xem nguồn</ExternalLink>}
                      </li>
                    ))}
                  </ul>
                </details>
              )}
              {Array.isArray(dspaceReport.changed) && dspaceReport.changed.length > 0 && (
                <details>
                  <summary>Tài liệu có thay đổi ({dspaceReport.changed.length}{dspaceReport.changed_truncated ? ` / +${dspaceReport.changed_truncated} mục` : ''})</summary>
                  <ul className="sync-diff-list">
                    {dspaceReport.changed.map((item, idx) => (
                      <li key={item.source_url || idx}>
                        <strong>{item.title || item.source_url}</strong>
                        <small className="subtle">
                          {item.decision || (item.operator_edited ? 'Giữ bản chỉnh sửa thủ công' : `Trường đổi: ${(item.changed_fields || []).join(', ') || 'hash'}`)}
                        </small>
                      </li>
                    ))}
                  </ul>
                </details>
              )}
              {Array.isArray(dspaceReport.withdrawn) && dspaceReport.withdrawn.length > 0 && (
                <details>
                  <summary>Tài liệu dự kiến thu hồi về bản nháp ({dspaceReport.withdrawn.length})</summary>
                  <ul className="sync-diff-list">
                    {dspaceReport.withdrawn.map((item, idx) => (
                      <li key={item.source_url || idx}>
                        <strong>{item.title || item.source_url}</strong>
                        <small className="subtle">Lý do: {item.reason || 'unavailable'}</small>
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </div>
          )}
        </section>

        <section className="panel stack" aria-label="Đồng bộ gói OPAC và bộ đệm tồn kho">
          <div className="inline-actions space-between showcase-head">
            <h3>Gói danh mục OPAC & Tồn kho trực tiếp</h3>
            <span className={`badge ${opac.live_sync_enabled ? 'success' : ''}`}>
              {opac.live_sync_enabled ? 'OPAC trực tiếp: Bật' : 'OPAC trực tiếp: Tắt'}
            </span>
          </div>
          <p className="subtle">
            Xác thực checksum SHA-256 và nhập gói bản chụp danh mục OPAC từ thư mục dữ liệu, hoặc làm mới bộ đệm tra cứu số bản rảnh trực tiếp.
          </p>

          <div className="sync-cache-row">
            <div>
              <strong>Bộ đệm tồn kho OPAC trực tiếp</strong>
              <small className="block subtle">
                Đang lưu {Number(opac.cache?.entries ?? 0)} mục còn hạn ({Number(opac.cache?.inflight ?? 0)} đang truy vấn) · Thời hạn đệm: {Number(opac.live_sync_ttl_seconds ?? 180)} giây.
              </small>
            </div>
            <button
              type="button"
              className="secondary compact-action"
              disabled={Boolean(opacBusy)}
              onClick={handleClearOpacCache}
            >
              <Icon name="refresh" size={14} />
              {opacBusy === 'cache' ? 'Đang xóa…' : 'Xóa bộ đệm tồn kho OPAC'}
            </button>
          </div>

          {packs.length > 0 ? (
            <>
              <Field label="Chọn gói bản chụp OPAC đã xác thực trong DATA_DIR">
                <select
                  aria-label="Chọn gói bản chụp OPAC"
                  value={effectivePack}
                  disabled={Boolean(opacBusy)}
                  onChange={event => {
                    setSelectedPack(event.target.value)
                    setOpacReport(null)
                    setOpacError('')
                    setOpacNotice('')
                  }}
                >
                  {packs.map(pack => (
                    <option key={pack.name} value={pack.name}>
                      {pack.name} ({Number(pack.records || 0).toLocaleString('vi-VN')} biểu ghi · {formatBytes(pack.bytes)} · #{pack.sha256_prefix})
                    </option>
                  ))}
                </select>
              </Field>
              <label className="checkbox-field">
                <input
                  type="checkbox"
                  checked={publishOpac}
                  disabled={Boolean(opacBusy)}
                  onChange={event => setPublishOpac(event.target.checked)}
                />
                <span>Xuất bản ngay các biểu ghi OPAC mới nhập (mặc định lưu bản nháp)</span>
              </label>
              <div className="inline-actions">
                <button
                  type="button"
                  className="secondary"
                  disabled={!effectivePack || Boolean(opacBusy)}
                  onClick={() => runOpacPack(false)}
                >
                  <Icon name="search" size={16} />
                  {opacBusy === 'dry-run' ? 'Đang kiểm tra…' : 'Kiểm tra gói (Dry-run)'}
                </button>
                <button
                  type="button"
                  className="primary"
                  disabled={!effectivePack || Boolean(opacBusy)}
                  onClick={() => runOpacPack(true)}
                >
                  <Icon name="upload" size={16} />
                  {opacBusy === 'apply' ? 'Đang nhập…' : 'Nhập bản ghi mới vào CSDL'}
                </button>
              </div>
            </>
          ) : (
            <Empty icon="book" title="Chưa phát hiện gói bản chụp OPAC">
              Đặt thư mục chứa <code>catalog-listings.jsonl</code> và <code>catalog-listings-manifest.json</code> vào trong thư mục dữ liệu (<code>DATA_DIR</code>) để kiểm tra và nhập trực tiếp tại đây.
            </Empty>
          )}

          <ErrorNotice>{opacError}</ErrorNotice>
          {opacNotice && <div className="notice success-notice" role="status"><Icon name="check" /><span>{opacNotice}</span></div>}

          {opacReport && (
            <div className="sync-report-box" aria-label="Kết quả kiểm tra gói OPAC">
              <div className="inline-actions space-between">
                <strong>{opacReport.applied ? `Đã nhập gói ${opacReport.pack}` : `Kiểm tra thử gói ${opacReport.pack}`}</strong>
                <span className="badge success">SHA-256 hợp lệ</span>
              </div>
              <div className="sync-stat-pills">
                <span className="badge info">Hợp lệ: {opacReport.accepted ?? 0}</span>
                <span className="badge success">
                  {opacReport.applied ? `Đã thêm: ${opacReport.imported ?? 0}` : `Sẽ thêm mới: ${opacReport.new_count ?? 0}`}
                </span>
                <span className="badge">
                  Đã có sẵn: {opacReport.applied ? (opacReport.skipped_existing ?? 0) : (opacReport.existing_count ?? 0)}
                </span>
                {(opacReport.rejected_count ?? 0) > 0 && (
                  <span className="badge warning">Từ chối: {opacReport.rejected_count}</span>
                )}
              </div>
              {Array.isArray(opacReport.sample_new) && opacReport.sample_new.length > 0 && (
                <details>
                  <summary>Xem mẫu biểu ghi mới ({opacReport.sample_new.length} mục đầu)</summary>
                  <ul className="sync-diff-list">
                    {opacReport.sample_new.map((item, idx) => (
                      <li key={item.source_url || idx}>
                        <strong>{item.title}</strong>
                        <small className="subtle">
                          {[item.author, item.year, item.kind].filter(Boolean).join(' · ')}
                        </small>
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </div>
          )}
        </section>
      </div>

      <section className="panel table-wrap">
        <h3>Lịch sử đồng bộ OPAC / DSpace gần đây</h3>
        {history.length > 0 ? (
          <table>
            <caption className="sr-only">Lịch sử thao tác đồng bộ OPAC và DSpace</caption>
            <thead>
              <tr>
                <th scope="col">Thời gian</th>
                <th scope="col">Cán bộ thực hiện</th>
                <th scope="col">Thao tác</th>
                <th scope="col">Chi tiết</th>
              </tr>
            </thead>
            <tbody>
              {history.map(entry => (
                <tr key={entry.id}>
                  <td>{formatDateTime(entry.created_at)}</td>
                  <td>{entry.actor_name || (entry.actor_id ? `#${entry.actor_id}` : 'Hệ thống / CLI')}</td>
                  <td>
                    {SYNC_AUDIT_LABELS[entry.action] && <span className="block">{SYNC_AUDIT_LABELS[entry.action]}</span>}
                    <code>{entry.action}</code>
                  </td>
                  <td className="break-all">{entry.target}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <Empty icon="refresh" title="Chưa có lịch sử đồng bộ">
            Các thao tác đối soát DSpace, thu thập nền, nhập gói OPAC hoặc xóa bộ đệm tồn kho sẽ được ghi nhận tại đây.
          </Empty>
        )}
      </section>
    </div>
  )
}
