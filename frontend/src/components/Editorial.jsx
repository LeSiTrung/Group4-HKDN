import { useEffect, useState } from 'react'
import { api } from '../services/chatApi.js'
import { displayDate, ErrorNotice, ExternalLink, Modal, Status } from './UI.jsx'
import { knowledgeCategoryLabel } from '../utils/text.js'

const COMPARED = [
  ['question', 'Câu hỏi'], ['answer', 'Câu trả lời'], ['aliases', 'Câu hỏi tương đương'], ['keywords', 'Từ khóa'], ['title', 'Tiêu đề'],
  ['category', 'Danh mục'], ['source_title', 'Tên nguồn'], ['source_url', 'URL nguồn'], ['status', 'Trạng thái'], ['verified_by', 'Người xác minh'],
  ['checked_at', 'Ngày đối chiếu'], ['valid_from', 'Hiệu lực từ'], ['valid_until', 'Hiệu lực đến'],
]
const STATUS_NAMES = { needs_confirmation: 'Cần xác nhận', reviewed_public: 'Đã duyệt nguồn công khai', verified: 'Đã xác minh' }

function shown(key, value) {
  if (Array.isArray(value)) return value.join('\n')
  if (!value) return ''
  if (key === 'category') return knowledgeCategoryLabel(value)
  if (key === 'status') return STATUS_NAMES[value] || value
  return /^(checked_at|valid_)/.test(key) ? displayDate(value) : String(value)
}

// Only what the suggestion changes, old next to new.
function ProposalCompare({ row }) {
  const changes = COMPARED.map(([key, label]) => [key, label, shown(key, row[key]), shown(key, row.proposal[key])]).filter(([, , before, after]) => before !== after)
  if (!changes.length) return <p>Đề xuất không thay đổi nội dung nào.</p>
  return (
    <div className="proposal-compare">
      {[['Bạn đọc đang thấy', 2], ['Đề xuất sửa thành', 3]].map(([heading, side]) => (
        <section key={heading} aria-label={heading}>
          <h3>{heading}</h3>
          <dl>{changes.map(change => <div key={change[0]}><dt>{change[1]}</dt><dd>{change[side] || '(để trống)'}</dd></div>)}</dl>
        </section>
      ))}
    </div>
  )
}

export default function Editorial({ panel, onClose, mutate, busy, error, isAdmin, userId, inspect }) {
  const { kind, row } = panel || {}
  const [data, setData] = useState(null)
  const [failure, setFailure] = useState('')
  const [offset, setOffset] = useState(0)
  const [confirm, setConfirm] = useState(null)
  const [note, setNote] = useState('')
  const titles = { imports: 'Lịch sử nhập liệu', versions: 'Lịch sử phiên bản', similar: 'Câu hỏi có thể trùng', review: 'Kiểm duyệt tri thức' }
  const path = kind === 'imports' ? '/admin/imports?offset=' + offset
    : kind === 'versions' && row?.id != null ? '/admin/knowledge/' + row.id + '/versions?offset=' + offset
    : kind === 'similar' ? '/admin/knowledge/similar' : ''
  useEffect(() => {
    if (!path) return
    const controller = new AbortController()
    setData(null)
    setFailure('')
    api(path, { signal: controller.signal }).then(result => {
      if (!controller.signal.aborted) setData(result)
    }).catch(err => { if (!controller.signal.aborted) setFailure(err.message) })
    return () => controller.abort()
  }, [path])
  async function run(url, body, message) {
    if (await mutate(url, { body, message, inModal: true })) onClose()
  }
  function review(action, message) {
    if (!row) return
    return run('knowledge/' + row.id + '/review', { action, note }, result => message
      + (result?.closed_gaps ? ` Đã tự đóng ${result.closed_gaps} câu hỏi của bạn đọc mà mục này trả lời.` : ''))
  }
  return <Modal title={titles[kind]} onClose={() => { if (!busy) onClose() }}>
    <div className="stack editorial-panel">
      {kind === 'review' && row?.proposal && <ProposalCompare row={row} />}
      {row && !(kind === 'review' && row.proposal) && <article className="panel">
        <strong>{row.question}</strong>
        <p className="editorial-answer">{row.answer}</p>
        <ExternalLink href={row.source_url}>{row.source_title}</ExternalLink>
        <p className="subtle">{knowledgeCategoryLabel(row.category)} · <Status value={row.status} /> · Đối chiếu {displayDate(row.checked_at)}</p>
        {row.review_note && <p>Lý do trả lại · {row.review_note}</p>}
        {row.ai_instruction && <p className="destructive-text">Có câu giống chỉ dẫn gửi cho AI: “{row.ai_instruction}”. Hãy trả lại để sửa trước khi xuất bản.</p>}
      </article>}
      {kind === 'review' && row && (row.review_state !== 'pending'
        ? <button className="primary" disabled={busy} onClick={() => review('submit', 'Đã gửi duyệt.')}>Xác nhận gửi duyệt</button>
        : row.submitter === userId
          ? <>
            <p className="subtle">{isAdmin ? 'Người gửi duyệt không thể tự phê duyệt mục của mình. Cần một quản trị viên khác duyệt. ' : 'Mục đang chờ quản trị viên duyệt. '}Muốn sửa thêm thì rút lại, sửa rồi gửi lại.</p>
            <button type="button" className="secondary fit" disabled={busy} onClick={() => review('withdraw', row.proposal ? 'Đã rút lại đề xuất sửa.' : 'Đã rút lại. Mục trở về bản nháp để bạn sửa tiếp.')}>Rút lại để sửa</button>
          </>
          : isAdmin ? <>
            <label>Lý do trả lại<textarea maxLength={500} value={note} onChange={e => setNote(e.target.value)} placeholder="Ghi rõ chỗ cần sửa để người gửi làm lại được." /></label>
            <div className="inline-actions">
              <button type="button" className="secondary" disabled={busy || !note.trim()} onClick={() => review('return', row.proposal ? 'Đã trả lại đề xuất sửa.' : 'Đã trả lại bản nháp.')}>Trả lại để sửa</button>
              <button type="button" className="primary" disabled={busy} onClick={() => review('approve', row.proposal ? 'Đã duyệt. Bạn đọc thấy nội dung mới từ bây giờ.' : 'Đã duyệt và xuất bản.')}>Duyệt và xuất bản</button>
            </div>
          </> : <p className="subtle">Mục đang chờ quản trị viên duyệt.</p>)}
      {path && !data && !failure && <p role="status">Đang tải…</p>}
      {kind === 'similar' && data && <>
        <p>{data.semantic ? 'So sánh bằng mô hình ngữ nghĩa' : 'Chưa có mô hình sẵn sàng. Đang so khớp từ và ký tự.'} Đã so sánh {data.scanned} mục trong toàn kho. Hiển thị tối đa 50 cặp. Điểm tương đồng chỉ dùng để đối chiếu.</p>
        {!data.pairs.length && <p>Chưa phát hiện câu hỏi trùng.</p>}
        {data.pairs.map(pair => <div className="panel stack" key={pair.left.id + '-' + pair.right.id}>
          <strong>Tương đồng {pair.score}%</strong>
          {[pair.left, pair.right].map(item => <button className="text-button" key={item.id} onClick={() => inspect(item.id)}>#{item.id} · {item.question}</button>)}
        </div>)}
      </>}
      {Array.isArray(data) && <>
        {!data.length && <p>Chưa có dữ liệu ở trang này.</p>}
        {data.map(item => <article className="panel stack" key={item.id}>
          <strong>#{item.id} · {item.actor || 'Cán bộ'} · {new Date(item.created_at).toLocaleString('vi-VN')}</strong>
          {item.snapshot ? <details><summary>{item.snapshot.question}</summary>
            <p className="editorial-answer">{item.snapshot.answer}</p>
            <p>{item.snapshot.source_url}</p>
          </details> : <span>{item.target === 'books' ? 'Danh mục' : 'Kho tri thức'} · {item.count} mục</span>}
          {item.undone ? <span>Đã hoàn tác</span> : confirm === item.id
            ? <div className="stack">
              <p>{item.snapshot ? 'Thay nội dung hiện tại bằng bản nháp này và ngừng xuất bản?' : 'Xóa các mục vừa thêm và khôi phục dữ liệu trước khi nhập? Nếu có xung đột, toàn bộ lô được giữ nguyên.'}</p>
              <div className="inline-actions"><button className="secondary" onClick={() => setConfirm(null)}>Hủy</button>
                <button className="danger-outline" disabled={busy} onClick={() => item.snapshot
                  ? (row && run('knowledge/' + row.id + '/versions/' + item.id + '/restore', undefined, 'Đã khôi phục bản nháp.'))
                  : run('imports/' + item.id + '/undo', undefined, 'Đã hoàn tác lô nhập.')}>Xác nhận</button></div>
            </div>
            : (!row || (row.review_state !== 'pending' && (isAdmin || !row.published))) && <button className="secondary" onClick={() => setConfirm(item.id)}>{item.snapshot ? 'Khôi phục bản nháp' : 'Hoàn tác lô'}</button>}
        </article>)}
        {(offset > 0 || data.length === 20) && <div className="inline-actions">
          <button type="button" className="secondary" disabled={!offset} onClick={() => setOffset(offset - 20)}>Trang trước</button>
          <button type="button" className="secondary" disabled={data.length < 20} onClick={() => setOffset(offset + 20)}>Trang sau</button>
        </div>}
      </>}
      <ErrorNotice>{failure || error}</ErrorNotice>
    </div>
  </Modal>
}
