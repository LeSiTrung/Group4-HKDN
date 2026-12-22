import { displayDate } from '../components/UI.jsx'

export const formatVnd = amount => `${Number(amount || 0).toLocaleString('vi-VN')}đ`

/** Calendar days from today in Vietnam to an ISO date; negative once it has passed. */
export function daysUntil(isoDate, now = new Date()) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(isoDate || '')) return null
  const today = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Ho_Chi_Minh' }).format(now)
  return Math.round((Date.parse(isoDate) - Date.parse(today)) / 86400000)
}

export function addDays(isoDate, days) {
  const date = new Date(`${isoDate}T00:00:00Z`)
  date.setUTCDate(date.getUTCDate() + days)
  return date.toISOString().slice(0, 10)
}

export function loanBadge(loan) {
  if (loan.overdue) return { tone: 'danger', label: `Quá hạn ${loan.days_overdue} ngày` }
  if (loan.status === 'reserved') return { tone: 'info', label: 'Đã đăng ký' }
  if (loan.status === 'checked_out') return { tone: 'success', label: 'Đang mượn' }
  if (loan.status === 'returned') return { tone: 'success', label: 'Đã trả' }
  if (loan.expired) return { tone: 'warning', label: 'Hết hạn nhận' }
  return { tone: '', label: 'Đã hủy' }
}

/** How long a reserved copy waits, for the status line of a slip. */
export const pickupText = loan => loan.pickup_by ? `nhận sách đến hết ngày ${displayDate(loan.pickup_by)}` : 'chờ nhận sách'

/** One plain sentence about the late fee of a loan, or null when there is none. */
export function feeText(fee) {
  if (!fee) return null
  const amount = formatVnd(fee.amount)
  if (fee.status === 'accruing') {
    const capped = fee.amount < fee.days * fee.rate
    return `Phí trễ hạn đến hôm nay: ${amount} (${capped ? 'mức tối đa' : `${fee.days} ngày × ${formatVnd(fee.rate)}`})`
  }
  if (fee.status === 'unpaid') return `Phí trễ hạn chưa đóng: ${amount} (trễ ${fee.days} ngày)`
  if (fee.status === 'paid') return `Đã đóng phí trễ hạn ${amount}${fee.settled_at ? ` ngày ${displayDate(fee.settled_at)}` : ''}`
  return `Đã được miễn phí trễ hạn ${amount}`
}

export const feeIsOwed = fee => fee?.status === 'accruing' || fee?.status === 'unpaid'

/** What the reader does next with a book that changes hands at the desk. */
export function deskHint(loan) {
  if (loan.status === 'reserved' && !loan.can_checkout) return 'Mang thẻ đến quầy và đọc mã phiếu để nhận sách.'
  if (loan.status === 'checked_out' && !loan.can_return) {
    return loan.overdue ? 'Mang sách đến quầy để trả và đóng phí.' : 'Trả sách tại quầy, đọc mã phiếu cho thủ thư.'
  }
  return null
}
