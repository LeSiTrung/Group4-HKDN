import { Suspense, useEffect, useRef, useState } from 'react'
import { api, downloadApiFile, pickSafeUrl } from '../services/chatApi.js'
import { localTodayIso } from '../utils/download.js'
import { displayDate, Empty, ErrorBoundary, ErrorNotice, ExternalLink, Field, Icon, Modal, Notice } from './UI.jsx'
import { ImportModal, IndexingReview } from '@adminViews'
import './adminOperations.css'

export default function BookAdmin({ rows, busy = false, error = '', modalError, clearModalError, query = { q: '', page: 1, published: 'all', kind: 'all' }, onQuery, onMutate, circulationEnabled = true }) {
  const [editing, setEditing] = useState(null)
  const [editDirty, setEditDirty] = useState(false)
  useEffect(() => { setEditDirty(false) }, [editing])
  const [indexing, setIndexing] = useState(null)
  const [removing, setRemoving] = useState(null)
  const [importing, setImporting] = useState(false)
  const [importingFiles, setImportingFiles] = useState(false)
  const [importError, setImportError] = useState('')
  const [importResult, setImportResult] = useState(null)
  const [bulkMode, setBulkMode] = useState(false)
  const [selectedIds, setSelectedIds] = useState([])
  const [bulkDeleting, setBulkDeleting] = useState(false)
  const [stockEdit, setStockEdit] = useState(null)
  const [stockValue, setStockValue] = useState('3')
  const [stockBusy, setStockBusy] = useState(false)
  const [stockError, setStockError] = useState('')
  const [stockNotice, setStockNotice] = useState('')
  const [exporting, setExporting] = useState(false)
  const [search, setSearch] = useState(query.q || '')
  const [localStatusFilter, setLocalStatusFilter] = useState('all')
  const [localKindFilter, setLocalKindFilter] = useState('all')
  const mounted = useRef(true)
  const stockPending = useRef(false)

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  useEffect(() => {
    setSearch(query.q || '')
  }, [query.q])

  const statusFilter = onQuery ? (query.published || 'all') : localStatusFilter
  const kindFilter = onQuery ? (query.kind || 'all') : localKindFilter
  const dialogError = modalError !== undefined ? modalError : error
  const allBooks = rows?.items || []
  const books = onQuery ? allBooks : allBooks.filter(book => {
    if (statusFilter === 'published' && !book.published) return false
    if (statusFilter === 'draft' && book.published) return false
    if (kindFilter !== 'all' && book.kind !== kindFilter) return false
    return true
  })
  const visibleIds = books.map(book => book.id)
  const activeSelected = selectedIds.filter(id => visibleIds.includes(id))
  const allSelected = visibleIds.length > 0 && activeSelected.length === visibleIds.length

  const pages = rows ? Math.max(1, Math.ceil((rows.total ?? books.length) / (rows.page_size || 20))) : 1
  const currentPage = rows?.page || query.page
  const resultsRef = useRef(null)
  const requestedPage = useRef(null)
  useEffect(() => {
    if (busy || requestedPage.current == null) return
    if (requestedPage.current === currentPage && !error) {
      resultsRef.current?.focus({ preventScroll: true })
      resultsRef.current?.scrollIntoView?.({ block: 'start' })
    }
    requestedPage.current = null
  }, [busy, currentPage, error])
  function turnPage(page) {
    requestedPage.current = page
    setSelectedIds([])
    onQuery?.({ ...query, page })
  }
  const filtered = query.q || statusFilter !== 'all' || kindFilter !== 'all'
  function resetFilters() {
    setSearch('')
    setSelectedIds([])
    setLocalStatusFilter('all')
    setLocalKindFilter('all')
    onQuery?.({ ...query, q: '', page: 1, published: 'all', kind: 'all' })
  }

  function goToPage(event) {
    event.preventDefault()
    const page = Number(new FormData(event.currentTarget).get('page'))
    if (!Number.isInteger(page) || page < 1 || page > pages || page === currentPage || busy) return
    turnPage(page)
  }

  function setPublishedFilter(val) {
    setSelectedIds([])
    if (onQuery) onQuery({ ...query, published: val, page: 1 })
    else setLocalStatusFilter(val)
  }

  function setKindFilterValue(val) {
    setSelectedIds([])
    if (onQuery) onQuery({ ...query, kind: val, page: 1 })
    else setLocalKindFilter(val)
  }

  function openEdit(book) { clearModalError?.(); setEditing(book) }
  function openIndexing(book) { clearModalError?.(); setIndexing(book) }
  function openRemove(book) { clearModalError?.(); setRemoving(book) }
  function openImport() { clearModalError?.(); setImportError(''); setImporting(true) }
  function openFileImport() { clearModalError?.(); setImportingFiles(true) }

  function toggleSelect(id) {
    setSelectedIds(current => (current.includes(id) ? current.filter(item => item !== id) : [...current, id]))
  }

  function toggleSelectAll() {
    setSelectedIds(allSelected ? [] : visibleIds)
  }

  async function save(event) {
    event.preventDefault()
    const body = Object.fromEntries(new FormData(event.currentTarget))
    body.published = body.published === 'on'
    if (editing.revision) body.revision = editing.revision
    const result = await onMutate(`books${editing.id ? `/${editing.id}` : ''}`, {
      method: editing.id ? 'PUT' : 'POST',
      body,
      message: 'Đã lưu biểu ghi tài liệu cùng nguồn đối chiếu.',
      inModal: true,
    })
    if (result) {
      clearModalError?.()
      setEditing(null)
    }
  }

  async function importBooks(event) {
    event.preventDefault(); setImportError('')
    let items
    try {
      items = JSON.parse(new FormData(event.currentTarget).get('json'))
      if (!Array.isArray(items) || !items.length || items.some(item => !item || typeof item !== 'object' || Array.isArray(item))) throw new Error()
    } catch {
      setImportError('Dữ liệu phải là mảng JSON không rỗng gồm các biểu ghi tài liệu hợp lệ. Chưa gửi dữ liệu lên máy chủ.')
      return
    }
    if (items.length > 200) {
      setImportError('Mỗi lần nhập tối đa 200 biểu ghi. Hãy chia dữ liệu thành các lô nhỏ hơn.')
      return
    }
    const result = await onMutate('books/import', {
      body: { items },
      message: 'Đã xử lý nhập danh mục. Các biểu ghi giữ nguyên trạng thái xuất bản đã khai báo.',
      inModal: true,
    })
    if (result) {
      clearModalError?.()
      setImportResult(result.imported)
      setImporting(false)
    }
  }

  async function runBulkAction(ids, action, { inModal = false } = {}) {
    if (!ids.length) return false
    const labels = {
      publish: `Đã xuất bản ${ids.length} biểu ghi tài liệu.`,
      unpublish: `Đã chuyển ${ids.length} biểu ghi sang bản nháp.`,
      delete: `Đã xóa ${ids.length} biểu ghi tài liệu.`,
    }
    const result = await onMutate('books/bulk', {
      body: { ids, action },
      message: labels[action],
      inModal,
    })
    if (result) {
      setSelectedIds(current => current.filter(id => !ids.includes(id)))
    }
    return result
  }

  async function saveStock(event) {
    event.preventDefault()
    if (stockPending.current || !stockEdit) return
    const parsed = Number(stockValue)
    if (!stockValue.trim() || !Number.isInteger(parsed) || parsed < 0 || parsed > 999) {
      setStockError('Số bản phải nằm trong khoảng từ 0 đến 999.')
      return
    }
    stockPending.current = true
    setStockBusy(true)
    setStockError('')
    try {
      await api(`/admin/circulation/books/${stockEdit.id}/stock`, {
        method: 'PUT',
        body: { total_copies: parsed },
      })
      if (!mounted.current) return
      setStockNotice(`Đã cập nhật “${stockEdit.title}” thành ${parsed} bản.`)
      setStockEdit(null)
      onQuery?.({ ...query })
    } catch (err) {
      if (mounted.current) setStockError(err.message)
    } finally {
      stockPending.current = false
      if (mounted.current) setStockBusy(false)
    }
  }

  return (
    <>
      {indexing && (
        <ErrorBoundary resetKey={`book-indexing-${indexing.id}`} onClose={() => { clearModalError?.(); setIndexing(null) }}>
          <Suspense fallback={<div className="loading-state" role="status">Đang tải công cụ…</div>}>
            <IndexingReview
              key={indexing.id}
              book={indexing}
              busy={busy}
              error={dialogError}
              onClearError={clearModalError}
              onMutate={onMutate}
              onClose={() => { clearModalError?.(); setIndexing(null) }}
            />
          </Suspense>
        </ErrorBoundary>
      )}
      {importingFiles && (
        <ErrorBoundary resetKey="book-import" onClose={() => setImportingFiles(false)}>
          <Suspense fallback={<div className="loading-state" role="status">Đang tải công cụ…</div>}>
            <ImportModal
              target="books"
              busy={busy}
              error={dialogError}
              onClearError={clearModalError}
              onMutate={onMutate}
              onClose={() => setImportingFiles(false)}
              onImported={res => setImportResult((res.imported || 0) + (res.updated || 0))}
            />
          </Suspense>
        </ErrorBoundary>
      )}
      <p className="subtle">Biểu ghi mới được lưu nháp. Đối chiếu nguồn và số bản thực tế trước khi công bố.</p>
      <div className="catalog-admin-toolbar">
        <form className="admin-search-form" onSubmit={event => { event.preventDefault(); setSelectedIds([]); setSearch(search.trim()); onQuery?.({ ...query, q: search.trim(), page: 1 }) }}>
          <div className="input-with-icon">
            <Icon name="search" />
            <input type="search" aria-label="Tìm trong danh mục quản trị" value={search} maxLength={500} onChange={event => setSearch(event.target.value)} enterKeyHint="search" placeholder="Nhan đề, tác giả, chủ đề…" />
          </div>
          <div className="inline-actions admin-search-actions">
            {(search || query.q) && (
              <button type="button" className="secondary" disabled={busy} onClick={() => { setSearch(''); setSelectedIds([]); onQuery?.({ ...query, q: '', page: 1 }) }}>
                Xóa tìm
              </button>
            )}
            <button className="secondary book-search-submit" aria-label="Tìm danh mục" disabled={busy}><Icon name="search" size={18} /><span>Tìm danh mục</span></button>
          </div>
        </form>
        <div className="inline-actions">
          {books.length > 0 && (
            <button
              type="button"
              className="secondary"
              aria-pressed={bulkMode}
              disabled={busy}
              onClick={() => { setBulkMode(cur => !cur); setSelectedIds([]) }}
            >
              {bulkMode ? 'Xong chọn nhiều' : 'Chọn nhiều'}
            </button>
          )}
          <button
            type="button"
            className="secondary extra-tool"
            disabled={busy || exporting}
            onClick={async () => {
              setExporting(true)
              setStockError('')
              try {
                const params = new URLSearchParams({
                  ...(query.q ? { q: query.q } : {}),
                  ...(kindFilter !== 'all' ? { kind: kindFilter } : {}),
                  ...(statusFilter !== 'all' ? { published: statusFilter } : {}),
                })
                await downloadApiFile(`/admin/books/export${params.toString() ? `?${params}` : ''}`, `uth-danh-muc-${localTodayIso()}.xlsx`)
                if (mounted.current) setStockNotice('Đã xuất danh mục tài liệu ra tệp Excel (.xlsx).')
              } catch (err) {
                if (mounted.current) setStockError(err.message)
              } finally {
                if (mounted.current) setExporting(false)
              }
            }}
          >
            <Icon name="download" size={16} />{exporting ? 'Đang xuất…' : 'Xuất Excel'}
          </button>
          <button type="button" className="secondary extra-tool" disabled={busy} onMouseEnter={() => { void ImportModal.preload() }} onFocus={() => { void ImportModal.preload() }} onClick={openFileImport}><Icon name="upload" size={16} />Nhập từ tệp</button>
          <button type="button" className="secondary extra-tool" disabled={busy} onClick={openImport}><Icon name="download" size={16} />Nhập JSON</button>
          <button type="button" className="primary" disabled={busy} onClick={() => openEdit({})}><Icon name="plus" size={16} />Thêm tài liệu</button>
        </div>
      </div>
      <div className="inline-actions admin-pills" role="group" aria-label="Lọc danh mục">
        {[
          ['all', 'Tất cả trạng thái'],
          ['published', 'Đang công bố'],
          ['draft', 'Chưa xuất bản'],
        ].map(([val, label]) => (
          <button key={val} type="button" className={`pill-button ${statusFilter === val ? 'active' : ''}`} aria-pressed={statusFilter === val} disabled={busy} onClick={() => setPublishedFilter(val)}>
            {label}
          </button>
        ))}
        <span className="pill-divider" aria-hidden="true" />
        {[
          ['all', 'Mọi loại'],
          ['books', 'Sách in'],
          ['digital', 'Chỉ tài liệu số'],
        ].map(([val, label]) => (
          <button key={val} type="button" className={`pill-button ${kindFilter === val ? 'active' : ''}`} aria-pressed={kindFilter === val} disabled={busy} onClick={() => setKindFilterValue(val)}>
            {label}
          </button>
        ))}
      </div>
      {rows && <div className="ops-summary" ref={resultsRef} tabIndex={-1}>
        <span aria-live="polite">{(rows.total ?? books.length).toLocaleString('vi')} tài liệu{query.q && ` khớp “${query.q}”`}</span>
        {filtered && <button type="button" className="text-button" disabled={busy} onClick={resetFilters}>Xóa tất cả bộ lọc</button>}
        {onQuery && pages > 3 && (
          <form key={currentPage} className="ops-jump" onSubmit={goToPage}>
            <label>Trang <input name="page" type="number" min={1} max={pages} defaultValue={currentPage} required aria-label="Số trang danh mục" /></label>
            <span>/ {pages}</span>
            <button className="secondary compact-action" disabled={busy}>Đến trang</button>
          </form>
        )}
      </div>}
      {stockNotice && <div role="status" className="notice success-notice">{stockNotice}<button type="button" aria-label="Đóng thông báo tồn kho" className="icon-button" onClick={() => setStockNotice('')}><Icon name="close" /></button></div>}
      {bulkMode && books.length > 0 && (
        <div className="panel bulk-toolbar">
          <label className="checkbox-field">
            <input type="checkbox" checked={allSelected} ref={input => { if (input) input.indeterminate = !allSelected && activeSelected.length > 0 }} disabled={busy} onChange={toggleSelectAll} />
            <span>{activeSelected.length ? `Đã chọn ${activeSelected.length} biểu ghi` : 'Chọn tất cả trên trang này'}</span>
          </label>
          {activeSelected.length > 0 && (
            <div className="inline-actions">
              <button type="button" className="secondary compact-action" disabled={busy} onClick={() => runBulkAction(activeSelected, 'publish')}>
                <Icon name="check" size={14} />Xuất bản ({activeSelected.length})
              </button>
              <button type="button" className="secondary compact-action" disabled={busy} onClick={() => runBulkAction(activeSelected, 'unpublish')}>
                Chuyển bản nháp
              </button>
              <button type="button" className="danger-outline compact-action" disabled={busy} onClick={() => { clearModalError?.(); setBulkDeleting(true) }}>
                <Icon name="trash" size={14} />Xóa đã chọn
              </button>
            </div>
          )}
        </div>
      )}
      {importResult !== null && <p className="subtle" role="status">Đã nhập {importResult} biểu ghi.</p>}
      {rows && (
        <div className={`knowledge-list ${busy ? 'is-refreshing' : ''}`}>
          {books.length ? books.map(book => (
            <article className="panel knowledge-card" key={book.id}>
              <div>
                <div className="inline-actions">
                  {bulkMode && (
                    <input
                      type="checkbox"
                      className="card-select-check"
                      aria-label={`Chọn tài liệu ${book.title}`}
                      checked={activeSelected.includes(book.id)}
                      disabled={busy}
                      onChange={() => toggleSelect(book.id)}
                    />
                  )}
                  <span className="badge">{book.kind === 'digital' ? 'Tài liệu số' : 'Sách / loại khác'}</span>
                  <span className={`badge ${book.published ? 'success' : 'warning'}`}>{book.published ? 'Đã xuất bản' : 'Bản nháp'}</span>
                  {circulationEnabled && book.kind === 'books' && book.stock_total_copies !== undefined && (
                    <span className="badge info">Kho: {book.stock_total_copies} bản</span>
                  )}
                </div>
                <h3>{book.title}</h3>
                <p>{book.author || 'Chưa có tác giả'}{book.year ? ` · ${book.year}` : ''}</p>
                {book.subjects && <p>Chủ đề: {book.subjects}</p>}
                <ExternalLink className="text-button" href={pickSafeUrl(book.source_url, book.url)} fallback={null}><Icon name="link" size={14} />Biểu ghi / nguồn gốc</ExternalLink>
                <small className="block subtle">Đối chiếu: {displayDate(book.checked_at)}</small>
              </div>
              <div className="inline-actions">
                <button
                  type="button"
                  className="secondary compact-action"
                  disabled={busy}
                  onClick={() => runBulkAction([book.id], book.published ? 'unpublish' : 'publish')}
                >
                  {book.published ? 'Gỡ xuất bản' : 'Xuất bản'}
                </button>
                {circulationEnabled && book.kind === 'books' && (
                  <button
                    type="button"
                    className="secondary compact-action"
                    disabled={busy}
                    onClick={() => {
                      setStockError('')
                      setStockValue(String(book.stock_total_copies ?? 3))
                      setStockEdit(book)
                    }}
                  >
                    Tồn kho
                  </button>
                )}
                <button className="secondary compact-action" aria-label={`Gợi ý biên mục ${book.title}`} onMouseEnter={() => { void IndexingReview.preload() }} onFocus={() => { void IndexingReview.preload() }} onClick={() => openIndexing(book)} disabled={busy}>Gợi ý biên mục</button>
                <span className="record-actions">
                  <button className="icon-button" aria-label={`Sửa tài liệu ${book.title}`} onClick={() => openEdit(book)} disabled={busy}><Icon name="edit" size={18} /></button>
                  <button className="icon-button destructive-text" aria-label={`Xóa tài liệu ${book.title}`} onClick={() => openRemove(book)} disabled={busy}><Icon name="trash" size={18} /></button>
                </span>
              </div>
            </article>
          )) : <Empty title="Chưa có biểu ghi phù hợp">{filtered ? 'Thử từ khóa khác hoặc xóa bộ lọc.' : 'Thêm hoặc nhập tài liệu có nguồn đối chiếu để bạn đọc tra cứu.'}</Empty>}
        </div>
      )}
      {rows && (
        <nav className="inline-actions pagination" aria-label="Phân trang danh mục quản trị">
          <button className="secondary" disabled={busy || !onQuery || currentPage <= 1} onClick={() => turnPage(currentPage - 1)}>Trang trước</button>
          <span aria-live="polite">Trang {currentPage} / {pages}</span>
          <button className="secondary" disabled={busy || !onQuery || currentPage >= pages} onClick={() => turnPage(currentPage + 1)}>Trang sau</button>
          <small className="subtle">{rows.total} biểu ghi</small>
        </nav>
      )}
      {editing && (
        <Modal title={editing.id ? 'Sửa biểu ghi tài liệu' : 'Thêm tài liệu vào danh mục'} unsavedChanges={editDirty} onClose={() => { if (!busy) { clearModalError?.(); setEditDirty(false); setEditing(null) } }}>
          <form className="stack" key={editing.id ?? 'new'} onInput={() => setEditDirty(true)} onChange={() => setEditDirty(true)} onSubmit={save}>
            <Field label="Nhan đề"><input name="title" defaultValue={editing.title || ''} required maxLength={500} /></Field>
            <div className="form-grid">
              <Field label="Tác giả"><input name="author" defaultValue={editing.author || ''} maxLength={300} /></Field>
              <Field label="Năm xuất bản" hint="Để trống nếu nguồn chưa xác định; nếu có, dùng bốn chữ số."><input name="year" defaultValue={editing.year || ''} maxLength={4} pattern="[0-9]{4}" inputMode="numeric" /></Field>
              <Field label="Loại tài liệu"><select name="kind" defaultValue={editing.kind || 'books'}><option value="books">Sách / loại khác</option><option value="digital">Tài liệu số</option></select></Field>
              <Field label="Chủ đề"><input name="subjects" defaultValue={editing.subjects || ''} maxLength={1000} /></Field>
            </div>
            <Field label="Mô tả từ nguồn"><textarea name="description" rows={4} defaultValue={editing.description || ''} maxLength={8000} /></Field>
            <Field label="URL biểu ghi / nguồn"><input name="source_url" type="url" pattern="https://.*" defaultValue={editing.source_url || editing.url || ''} required maxLength={1000} /></Field>
            <Field label="Ngày đối chiếu"><input name="checked_at" type="date" defaultValue={editing.checked_at?.slice(0, 10) || (editing.id ? '' : localTodayIso())} required /></Field>
            <label className="checkbox-field"><input name="published" type="checkbox" defaultChecked={Boolean(editing.published)} /><span>Xuất bản biểu ghi đã đối chiếu để bạn đọc tra cứu</span></label>
            <ErrorNotice>{dialogError}</ErrorNotice>
            <div className="form-actions">
              <button type="button" className="secondary" disabled={busy} onClick={() => { clearModalError?.(); setEditing(null) }}>Hủy</button>
              <button className="primary" disabled={busy}>{busy ? 'Đang lưu…' : 'Lưu tài liệu'}</button>
            </div>
          </form>
        </Modal>
      )}
      {importing && (
        <Modal title="Nhập danh mục từ JSON" onClose={() => { if (!busy) { clearModalError?.(); setImporting(false) } }}>
          <Notice>Mỗi mục cần nhan đề, URL nguồn HTTPS và ngày đối chiếu. Kiểm tra trường published trước khi nhập. Máy chủ kiểm tra toàn bộ lô trước khi lưu.</Notice>
          <form className="stack" onSubmit={importBooks}>
            <Field label="Dữ liệu JSON" hint="Mảng biểu ghi với các trường title, author, year, kind, subjects, description, source_url, checked_at, published.">
              <textarea name="json" rows={12} maxLength={262144} spellCheck={false} required placeholder='[{"title":"…","source_url":"https://…","checked_at":"YYYY-MM-DD","published":false}]' />
            </Field>
            <ErrorNotice>{importError || dialogError}</ErrorNotice>
            <div className="form-actions">
              <button type="button" className="secondary" disabled={busy} onClick={() => { clearModalError?.(); setImporting(false) }}>Hủy</button>
              <button className="primary" disabled={busy}>{busy ? 'Đang nhập…' : 'Nhập danh mục'}</button>
            </div>
          </form>
        </Modal>
      )}
      {removing && (
        <Modal title="Xóa biểu ghi tài liệu?" onClose={() => { if (!busy) { clearModalError?.(); setRemoving(null) } }}>
          <p><strong>{removing.title}</strong></p>
          <p>Biểu ghi sẽ ngừng xuất hiện trong danh mục và kết quả tra cứu.</p>
          <ErrorNotice>{dialogError}</ErrorNotice>
          <div className="form-actions">
            <button className="secondary" disabled={busy} onClick={() => { clearModalError?.(); setRemoving(null) }}>Giữ lại</button>
            <button className="danger" disabled={busy} onClick={async () => { if (await onMutate(`books/${removing.id}`, { method: 'DELETE', message: 'Đã xóa biểu ghi tài liệu.', inModal: true })) { clearModalError?.(); setRemoving(null) } }}>
              {busy ? 'Đang xóa…' : 'Xóa biểu ghi'}
            </button>
          </div>
        </Modal>
      )}
      {bulkDeleting && (
        <Modal title={`Xóa ${activeSelected.length} biểu ghi đã chọn?`} onClose={() => { if (!busy) { clearModalError?.(); setBulkDeleting(false) } }}>
          <p>Các biểu ghi này sẽ bị xóa vĩnh viễn khỏi danh mục và ngừng hiển thị trong kết quả tra cứu.</p>
          <ul className="ops-review" aria-label="Danh sách tài liệu sẽ xóa" tabIndex={0}>
            {books.filter(book => activeSelected.includes(book.id)).map(book => <li key={book.id}>#{book.id} · {book.title}</li>)}
          </ul>
          <ErrorNotice>{dialogError}</ErrorNotice>
          <div className="form-actions">
            <button type="button" className="secondary" disabled={busy} onClick={() => { clearModalError?.(); setBulkDeleting(false) }}>Giữ lại</button>
            <button
              type="button"
              className="danger"
              disabled={busy}
              onClick={async () => {
                if (await runBulkAction(activeSelected, 'delete', { inModal: true })) {
                  clearModalError?.()
                  setBulkDeleting(false)
                }
              }}
            >
              {busy ? 'Đang xóa…' : `Xóa ${activeSelected.length} biểu ghi`}
            </button>
          </div>
        </Modal>
      )}
      {circulationEnabled && stockEdit && (
        <Modal title="Cập nhật số bản tài liệu giấy" onClose={() => { if (!stockBusy) setStockEdit(null) }}>
          <form className="stack" onSubmit={saveStock}>
            <p><strong>{stockEdit.title}</strong></p>
            {Number(stockEdit.active_loans || 0) > 0 && (
              <Notice>Hiện có {stockEdit.active_loans} bản đang được mượn/đăng ký. Tổng số bản tối thiểu hợp lệ là {stockEdit.active_loans}.</Notice>
            )}
            <Field label="Tổng số bản giấy trong kho" hint="Nhập từ 0 đến 999 bản. Sau khi lưu, số bản sẽ do hệ thống cục bộ quản lý.">
              <input
                type="number"
                min={Number(stockEdit.active_loans || 0)}
                max={999}
                value={stockValue}
                onChange={event => setStockValue(event.target.value)}
                required
              />
            </Field>
            <ErrorNotice>{stockError}</ErrorNotice>
            <div className="form-actions">
              <button type="button" className="secondary" disabled={stockBusy} onClick={() => setStockEdit(null)}>Hủy</button>
              <button type="submit" className="primary" disabled={stockBusy}>{stockBusy ? 'Đang lưu…' : 'Lưu số bản'}</button>
            </div>
          </form>
        </Modal>
      )}
    </>
  )
}
