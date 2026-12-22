import { useEffect, useRef, useState } from 'react'
import { api } from '../services/chatApi.js'
import { formatVnd } from '../utils/loans.js'
import { Icon } from './UI.jsx'

const POLL_MS = 2000
const POLL_LIMIT = 15

function message(payment, waitedLong, canBorrow) {
  const amount = formatVnd(payment.amount)
  switch (payment.status) {
    case 'paid': return ['success', `Đã đóng ${amount} qua VNPAY`, canBorrow ? 'Bạn đăng ký mượn và gia hạn tiếp được rồi.' : 'Bạn vẫn còn sách quá hạn hoặc phí khác cần xử lý.']
    case 'failed': return ['error', 'Thanh toán chưa thành công', `${payment.reason} Phí trễ hạn vẫn giữ nguyên, bạn có thể thử lại.`]
    case 'expired': return ['error', 'Giao dịch đã hết hạn', 'VNPAY giữ giao dịch 15 phút. Nếu bạn đã thanh toán, phí sẽ tự cập nhật khi VNPAY xác nhận. Nếu chưa, bạn có thể thử lại.']
    case 'review': return ['error', 'Thư viện cần đối soát giao dịch này', `Mang thẻ đến quầy và đọc mã giao dịch ${payment.ref}. Bạn đừng thanh toán lại.`]
    default: return waitedLong
      ? ['pending', 'VNPAY chưa gửi xác nhận', 'Nếu bạn đã thanh toán, phí sẽ tự cập nhật trong vài phút. Bạn đừng thanh toán lại.']
      : ['pending', `Đang chờ VNPAY xác nhận ${amount}`, 'Thường chỉ mất vài giây.']
  }
}

/** Result of the payment the reader just came back from. The server decides; this only asks and shows. */
export default function PaymentResult({ reference, canBorrow, onLoaded, onSettled, onClose }) {
  const [payment, setPayment] = useState(null)
  const [error, setError] = useState('')
  const [waitedLong, setWaitedLong] = useState(false)
  const [round, setRound] = useState(0)
  const callbacks = useRef({})
  callbacks.current = { onLoaded, onSettled }

  useEffect(() => {
    const controller = new AbortController()
    let timer = 0
    let tries = 0
    setWaitedLong(false); setError('')
    const check = async () => {
      try {
        const next = await api(`/circulation/fees/payments/${reference}`, { signal: controller.signal, fresh: true })
        if (controller.signal.aborted) return
        setPayment(next)
        callbacks.current.onLoaded?.()
        if (next.status !== 'pending') return callbacks.current.onSettled?.()
        tries += 1
        if (tries < POLL_LIMIT) timer = window.setTimeout(check, POLL_MS)
        else setWaitedLong(true)
      } catch (err) {
        if (!controller.signal.aborted && !err.aborted) setError(err.message)
      }
    }
    void check()
    return () => { controller.abort(); window.clearTimeout(timer) }
  }, [reference, round])

  const [tone, title, detail] = error
    ? ['error', 'Chưa xem được kết quả thanh toán', error]
    : payment ? message(payment, waitedLong, canBorrow) : ['pending', 'Đang kiểm tra kết quả thanh toán…', '']
  return (
    <section className={`panel payment-result ${tone}`} aria-label="Kết quả thanh toán VNPAY">
      <span className="fee-alert-icon" aria-hidden="true"><Icon name={tone === 'success' ? 'check' : tone === 'error' ? 'info' : 'clock'} size={20} /></span>
      <div role="status">
        <strong>{title}</strong>
        {detail && <p>{detail}</p>}
        {payment && <small>Mã giao dịch {payment.ref} · Môi trường thử nghiệm, không trừ tiền thật</small>}
      </div>
      {(error || waitedLong) && <button type="button" className="secondary compact-action" onClick={() => setRound(v => v + 1)}>Kiểm tra lại</button>}
      <button type="button" className="icon-button" aria-label="Đóng kết quả thanh toán" onClick={onClose}><Icon name="close" size={16} /></button>
    </section>
  )
}
