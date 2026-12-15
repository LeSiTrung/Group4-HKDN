// Cloudflare Worker for the UTH library. The apex is a Custom Domain. A zone rule redirects www.
const site = 'junndung.tech'
const upstream = '8000-agqx3pnnxfdekjgj4vvdactl74.instabox.tech'

function unavailable(path) {
  const message = 'Máy chủ thư viện đang khởi động hoặc tạm thời gián đoạn. Vui lòng thử lại sau ít phút.'
  const headers = { 'Cache-Control': 'no-store', 'Retry-After': '30' }
  if (path.startsWith('/api/') || path === '/health' || path === '/ready') {
    return Response.json({ detail: message }, { status: 503, headers })
  }
  return new Response(message, {
    status: 503,
    headers: { ...headers, 'Content-Type': 'text/plain; charset=utf-8' }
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
