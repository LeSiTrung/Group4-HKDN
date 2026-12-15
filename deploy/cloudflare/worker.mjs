// Cloudflare Worker for the UTH library. The apex is a Custom Domain. A zone rule redirects www.
const site = 'junndung.tech'
const upstream = '8000-agqx3pnnxfdekjgj4vvdactl74.instabox.tech'

function unavailable(path, seconds = 30, resting = false) {
  const message = resting ? 'Máy chủ thư viện đang tạm nghỉ.' : 'Máy chủ thư viện đang khởi động hoặc tạm thời gián đoạn. Vui lòng thử lại sau ít phút.'
  const headers = { 'Cache-Control': 'no-store', 'Retry-After': String(seconds) }
  if (path.startsWith('/api/') || path === '/health' || path === '/ready') {
    return Response.json({ detail: message, code: resting ? 'machine_cooldown' : 'origin_unavailable', retryAfterSeconds: seconds }, { status: 503, headers })
  }
  return new Response(`<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Thư viện UTH · Tạm nghỉ</title><style>body{max-width:38rem;margin:12vh auto;padding:24px;font:18px/1.6 system-ui;color:#14373c}a,strong{color:#006a71}</style>
    <strong>THƯ VIỆN UTH</strong><h1>${message}</h1><p id="status" role="status">Thử lại sau ${seconds} giây.</p>
    <a href="/">Thử lại</a> · <a href="https://lic.ut.edu.vn/">Thư viện UTH</a>
    <details><summary>Hướng dẫn tra cứu</summary>Ghi lại tên sách, tác giả hoặc ISBN để tìm trong danh mục. Nếu vừa gửi một yêu cầu mượn sách, hãy kiểm tra mục Sách đang mượn trước khi gửi lại.</details>
    <script>let end=Date.now()+${seconds}*1000;const label=document.getElementById('status')
    const timer=setInterval(async()=>{const left=Math.ceil((end-Date.now())/1000)
      if(left>0){label.textContent='Kiểm tra lại sau '+left+' giây.';return}
      clearInterval(timer)
      try{if((await fetch('/ready',{cache:'no-store'})).ok){location.replace(location.href);return}}catch{}
      label.textContent='Dịch vụ chưa sẵn sàng. Vui lòng thử lại sau.'
    },1000)</script></html>`, {
    status: 503,
    headers: { ...headers, 'Content-Type': 'text/html; charset=utf-8' }
  })
}

export default {
  async fetch(request) {
    const url = new URL(request.url)
    if (url.protocol !== 'https:' || url.host !== site) {
      url.protocol = 'https:'
      url.hostname = site
      url.port = ''
      return Response.redirect(url.href, 308)
    }

    url.hostname = upstream
    const outbound = new Request(url.href, request)
    outbound.headers.delete('Host')
    let response
    try {
      response = await fetch(outbound, { redirect: 'manual', cache: 'no-store' })
    } catch {
      return unavailable(url.pathname)
    }

    const api = url.pathname.startsWith('/api/')
    if (response.status === 409 && response.headers.get('content-type')?.includes('application/json')) {
      const payload = await response.clone().json().catch(() => null)
      if (payload?.error?.code === 'machine_cooldown') {
        const wait = Number(response.headers.get('Retry-After') || payload.error.retryAfterSeconds)
        return unavailable(url.pathname, Number.isSafeInteger(wait) && wait > 0 && wait <= 86400 ? wait : 30, true)
      }
    }
    if ([502, 503, 504, 520, 521, 522, 523, 524].includes(response.status) &&
        !response.headers.get('content-type')?.includes('application/json')) {
      return unavailable(url.pathname)
    }

    // Pass through the original stream, including chat events and downloads.
    const result = new Response(response.body, response)
    if (api || url.pathname === '/health' || url.pathname === '/ready' || result.headers.has('set-cookie')) {
      result.headers.set('Cache-Control', 'private, no-store')
    }
    const location = result.headers.get('location')
    if (location && response.status >= 300 && response.status < 400) {
      const target = new URL(location, url)
      if (target.hostname === upstream) {
        target.protocol = 'https:'
        target.hostname = site
        target.port = ''
        result.headers.set('location', target.href)
      }
    }
    return result
  }
}
