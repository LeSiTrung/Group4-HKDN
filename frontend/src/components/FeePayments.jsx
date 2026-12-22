import { useEffect, useState } from 'react'
import { api } from '../services/chatApi.js'
import { formatVnd } from '../utils/loans.js'
import { ErrorNotice, Icon } from './UI.jsx'

const STATUS = {
  pending: ['info', 'Đang chờ'],
  paid: ['success', 'Đã thu'],
  failed: ['', 'Không thành công'],
  expired: ['', 'Hết hạn'],
  review: ['danger', 'Cần đối soát'],
}
const when = iso => new Intl.DateTimeFormat('vi-VN', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh' }).format(new Date(iso))

/** VNPAY attempts for the desk. The list loads when it is opened, or at once if something needs a person. */
export default function FeePayments({ online, refreshVersion = 0 }) {
  const [open, setOpen] = useState(online.review > 0)
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [page, setPage] = useState(1)

  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    api(`/admin/circulation/payments?page=${page}&page_size=10`, { signal: controller.signal })
      .then(payload => { setData(payload); setError('') })
      .catch(err => { if (!err.aborted) setError(err.message) })
    return () => controller.abort()
  }, [open, page, refreshVersion])

  const review = online.review
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1
  return (
    <details className="panel loan-guide fee-payments" open={open} onToggle={event => setOpen(event.currentTarget.open)}>
      <summary><Icon name="shield" size={17} />Giao dịch VNPAY thử nghiệm
        <span className={`badge ${review ? 'danger' : ''}`}>{review ? `${review} cần đối soát` : `${online.total} giao dịch`}</span>
      </summary>
      <ErrorNotice>{error}</ErrorNotice>
      {!data && !error && <p className="subtle" role="status">Đang tải giao dịch…</p>}
      {data && <p className="subtle">
        Đã thu {formatVnd(data.counts.paid?.amount)} qua {data.counts.paid?.count || 0} giao dịch. Đây là môi trường thử nghiệm, thư viện không nhận tiền thật.
        {review > 0 && ' Giao dịch cần đối soát là khoản VNPAY báo đã nhận nhưng phiếu đã được xử lý tại quầy, hoặc bị nghi ngờ gian lận.'}
      </p>}
      {data && (data.items.length === 0 ? <p className="subtle">Chưa có giao dịch nào.</p> : <ul className="fee-payment-list">
        {data.items.map(item => {
          const [tone, label] = STATUS[item.status]
          return (
            <li key={item.ref}>
              <span className={`badge ${tone}`}>{label}</span>
              <div>
                <strong>{formatVnd(item.amount)}</strong> · {item.reader.name} ({item.reader.email})
                <small>
                  {when(item.settled_at || item.created_at)} · Phiếu {item.loans.map(id => `#${id}`).join(', ')} · Mã {item.ref}
                  {item.transaction_no && item.transaction_no !== '0' ? ` · VNPAY ${item.transaction_no}` : ''}
                  {item.reason ? ` · ${item.reason}` : ''}
                </small>
              </div>
            </li>
          )
        })}
      </ul>)}
      {pages > 1 && <nav className="pagination" aria-label="Phân trang giao dịch VNPAY">
        <button type="button" className="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Trang trước</button>
        <span aria-live="polite">Trang {page} / {pages}</span>
        <button type="button" className="secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>Trang sau</button>
      </nav>}
    </details>
  )
}
