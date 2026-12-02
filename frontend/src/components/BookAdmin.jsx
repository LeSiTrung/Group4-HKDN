import { useEffect, useState } from 'react'
import { displayDate, Empty, ErrorNotice, ExternalLink, Field, Icon, Modal, Notice } from './UI.jsx'
import IndexingReview from './IndexingReview.jsx'

export default function BookAdmin({ rows, busy = false, error = '', modalError, clearModalError, query = { q: '', page: 1, published: 'all', kind: 'all' }, onQuery, onMutate }) {
  const [editing, setEditing] = useState(null)
  const [indexing, setIndexing] = useState(null)
  const [removing, setRemoving] = useState(null)
  const [importing, setImporting] = useState(false)
  const [importError, setImportError] = useState('')
  const [importResult, setImportResult] = useState(null)
  const [search, setSearch] = useState(query.q || '')
  const [localStatusFilter, setLocalStatusFilter] = useState('all')
  const [localKindFilter, setLocalKindFilter] = useState('all')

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
  const pages = rows ? Math.max(1, Math.ceil(rows.total / (rows.page_size || 20))) : 1
  const currentPage = rows?.page || query.page

  function setPublishedFilter(val) {
    if (onQuery) onQuery({ ...query, published: val, page: 1 })
    else setLocalStatusFilter(val)
  }

  function setKindFilterValue(val) {
    if (onQuery) onQuery({ ...query, kind: val, page: 1 })
    else setLocalKindFilter(val)
  }

  function openEdit(book) { clearModalError?.(); setEditing(book) }
  function openIndexing(book) { clearModalError?.(); setIndexing(book) }
  function openRemove(book) { clearModalError?.(); setRemoving(book) }
  function openImport() { clearModalError?.(); setImportError(''); setImporting(true) }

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

  return (
    <>
      {indexing && (
        <IndexingReview
          key={indexing.id}
          book={indexing}
          busy={busy}
          error={dialogError}
          onClearError={clearModalError}
          onMutate={onMutate}
          onClose={() => { clearModalError?.(); setIndexing(null) }}
        />
      )}
      <Notice>Danh mục lưu bản ghi đã đối chiếu và nguồn gốc. Không nhập số lượng hay tình trạng lưu thông phỏng đoán. Bản ghi mới mặc định chưa xuất bản.</Notice>
      <div className="catalog-admin-toolbar">
        <form className="admin-search-form" onSubmit={event => { event.preventDefault(); onQuery?.({ ...query, q: search, page: 1 }) }}>
          <div className="input-with-icon">
            <Icon name="search" />
            <input aria-label="Tìm trong danh mục quản trị" value={search} maxLength={500} onChange={event => setSearch(event.target.value)} placeholder="Tìm nhan đề, tác giả, chủ đề…" />
          </div>
          <div className="inline-actions admin-search-actions">
            {(search || query.q) && (
              <button type="button" className="secondary" disabled={busy} onClick={() => { setSearch(''); onQuery?.({ ...query, q: '', page: 1 }) }}>
                Xóa tìm
              </button>
            )}
            <button className="secondary" disabled={busy}>Tìm danh mục</button>
          </div>
        </form>
        <div className="inline-actions">
          <button className="secondary" disabled={busy} onClick={openImport}><Icon name="download" size={16} />Nhập JSON</button>
          <button className="primary" disabled={busy} onClick={() => openEdit({})}><Icon name="plus" size={16} />Thêm tài liệu</button>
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
      {importResult !== null && <p className="subtle" role="status">Đã nhập {importResult} biểu ghi.</p>}
      {rows && (
        <div className={`knowledge-list ${busy ? 'is-refreshing' : ''}`}>
          {books.length ? books.map(book => (
            <article className="panel knowledge-card" key={book.id}>
              <div>
                <div className="inline-actions">
                  <span className="badge">{book.kind === 'digital' ? 'Tài liệu số' : 'Sách / loại khác'}</span>
                  <span className={`badge ${book.published ? '' : 'warning'}`}>{book.published ? 'Đã xuất bản' : 'Bản nháp'}</span>
                </div>
                <h3>{book.title}</h3>
                <p>{book.author || 'Chưa có tác giả'}{book.year ? ` · ${book.year}` : ''}</p>
                {book.subjects && <p>Chủ đề: {book.subjects}</p>}
                <ExternalLink className="text-button" href={book.source_url || book.url}><Icon name="link" size={14} />Biểu ghi / nguồn gốc</ExternalLink>
                <small className="block subtle">Đối chiếu: {displayDate(book.checked_at)}</small>
              </div>
              <div className="inline-actions">
                <button className="secondary" aria-label={`Gợi ý biên mục ${book.title}`} onClick={() => openIndexing(book)} disabled={busy}>Gợi ý biên mục</button>
                <button className="icon-button" aria-label={`Sửa tài liệu ${book.title}`} onClick={() => openEdit(book)} disabled={busy}><Icon name="edit" size={18} /></button>
                <button className="icon-button destructive-text" aria-label={`Xóa tài liệu ${book.title}`} onClick={() => openRemove(book)} disabled={busy}><Icon name="trash" size={18} /></button>
              </div>
            </article>
          )) : <Empty title="Chưa có biểu ghi phù hợp">Thêm hoặc nhập tài liệu có nguồn đối chiếu để bạn đọc tra cứu.</Empty>}
        </div>
      )}
      {rows && (
        <nav className="inline-actions pagination" aria-label="Phân trang danh mục quản trị">
          <button className="secondary" disabled={busy || !onQuery || currentPage <= 1} onClick={() => onQuery?.({ ...query, page: currentPage - 1 })}>Trang trước</button>
          <span aria-live="polite">Trang {currentPage} / {pages}</span>
          <button className="secondary" disabled={busy || !onQuery || currentPage >= pages} onClick={() => onQuery?.({ ...query, page: currentPage + 1 })}>Trang sau</button>
          <small className="subtle">{rows.total} biểu ghi</small>
        </nav>
      )}
      {editing && (
        <Modal title={editing.id ? 'Sửa biểu ghi tài liệu' : 'Thêm tài liệu vào danh mục'} onClose={() => { if (!busy) { clearModalError?.(); setEditing(null) } }}>
          <form className="stack" key={editing.id ?? 'new'} onSubmit={save}>
            <Field label="Nhan đề"><input name="title" defaultValue={editing.title || ''} required maxLength={500} /></Field>
            <div className="form-grid">
              <Field label="Tác giả"><input name="author" defaultValue={editing.author || ''} maxLength={300} /></Field>
              <Field label="Năm xuất bản" hint="Để trống nếu nguồn chưa xác định; nếu có, dùng bốn chữ số."><input name="year" defaultValue={editing.year || ''} maxLength={4} pattern="[0-9]{4}" inputMode="numeric" /></Field>
              <Field label="Loại tài liệu"><select name="kind" defaultValue={editing.kind || 'books'}><option value="books">Sách / loại khác</option><option value="digital">Tài liệu số</option></select></Field>
              <Field label="Chủ đề"><input name="subjects" defaultValue={editing.subjects || ''} maxLength={1000} /></Field>
            </div>
            <Field label="Mô tả từ nguồn"><textarea name="description" rows={4} defaultValue={editing.description || ''} maxLength={8000} /></Field>
            <Field label="URL biểu ghi / nguồn"><input name="source_url" type="url" pattern="https://.*" defaultValue={editing.source_url || editing.url || ''} required maxLength={1000} /></Field>
            <Field label="Ngày đối chiếu"><input name="checked_at" type="date" defaultValue={editing.checked_at?.slice(0, 10) || ''} required /></Field>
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
              <textarea name="json" rows={12} maxLength={500000} spellCheck={false} required placeholder='[{"title":"…","source_url":"https://…","checked_at":"YYYY-MM-DD","published":false}]' />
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
    </>
  )
}
