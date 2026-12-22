/** Reference VNPAY's return page put in the address, or '' when the reader came here another way. */
export function returnedPayment() {
  const reference = new URLSearchParams(window.location.search).get('vnpay') || ''
  return /^[A-Z0-9]{10,40}$/.test(reference) ? reference : ''
}

/** Drop the reference so a reload or a shared link does not show an old result again. */
export function clearReturnedPayment() {
  const url = new URL(window.location.href)
  if (!url.searchParams.has('vnpay')) return
  url.searchParams.delete('vnpay')
  window.history.replaceState(window.history.state, '', url)
}

export const openGateway = url => window.location.assign(url)
