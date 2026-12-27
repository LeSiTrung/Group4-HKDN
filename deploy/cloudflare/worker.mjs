// Cloudflare Worker for the UTH library. The apex is a Custom Domain. A zone rule redirects www.
const site = 'junndung.tech'
const defaultInstabox = '8000-agqx3pnnxfdekjgj4vvdactl74.instabox.tech'
const RETRY_SCRIPT = "const label=document.getElementById('status');let end=Date.now()+Number(label.dataset.seconds||30)*1000;const timer=setInterval(async()=>{const left=Math.ceil((end-Date.now())/1000);if(left>0){label.textContent='Kiểm tra lại sau '+left+' giây.';return}clearInterval(timer);try{if((await fetch('/ready',{cache:'no-store'})).ok){location.replace(location.href);return}}catch{}label.textContent='Dịch vụ chưa sẵn sàng. Vui lòng thử lại sau.'},1000)"
const RETRY_SCRIPT_HASH = 'sha256-zSQwrzJ4S7nx7CJINEcRS7Trpue/5DEl+gXb7771nqo='
const EDGE_SECURITY_HEADERS = {
  'Strict-Transport-Security': 'max-age=31536000; includeSubDomains',
  'X-Content-Type-Options': 'nosniff',
  'X-Frame-Options': 'DENY',
  'Referrer-Policy': 'strict-origin-when-cross-origin',
}

function unavailable(path, seconds = 30, resting = false) {
  const safeSeconds = Number.isSafeInteger(seconds) && seconds > 0 && seconds <= 86400 ? seconds : 30
  const message = resting ? 'Máy chủ thư viện đang tạm nghỉ.' : 'Máy chủ thư viện đang khởi động hoặc tạm thời gián đoạn. Vui lòng thử lại sau ít phút.'
  const headers = { ...EDGE_SECURITY_HEADERS, 'Cache-Control': 'no-store', 'Retry-After': String(safeSeconds) }
  if (path.startsWith('/api/') || path === '/health' || path === '/ready') {
    return Response.json({ detail: message, code: resting ? 'machine_cooldown' : 'origin_unavailable', retryAfterSeconds: safeSeconds }, { status: 503, headers })
  }
  return new Response(`<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Thư viện UTH · Tạm nghỉ</title><style>body{max-width:38rem;margin:12vh auto;padding:24px;font:18px/1.6 system-ui;color:#14373c}a,strong{color:#006a71}</style>
    <strong>THƯ VIỆN UTH</strong><h1>${message}</h1><p id="status" data-seconds="${safeSeconds}" role="status">Thử lại sau ${safeSeconds} giây.</p>
    <a href="/">Thử lại</a> · <a href="https://lic.ut.edu.vn/">Thư viện UTH</a>
    <details><summary>Hướng dẫn tra cứu</summary>Ghi lại tên sách, tác giả hoặc ISBN để tìm trong danh mục. Nếu vừa gửi một yêu cầu mượn sách, hãy kiểm tra mục Sách đang mượn trước khi gửi lại.</details>
    <script>${RETRY_SCRIPT}</script></html>`, {
    status: 503,
    headers: {
      ...headers,
      'Content-Type': 'text/html; charset=utf-8',
      'Content-Security-Policy': `default-src 'none'; script-src '${RETRY_SCRIPT_HASH}'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'`,
    },
  })
}

function resolveHosts(env = {}) {
  return { laptop: 'uth.junndung.tech', instabox: env.UTH_INSTABOX_HOST || defaultInstabox }
}

// Per isolate, keep only a successful probe, never a request or response.
let lastReady
let cooldown = { cluster: '', node: '', until: 0, failures: 0 }
const COOLDOWN_STEPS_MS = [30000, 120000, 300000, 600000]

function boundedInt(value, fallback, min, max) {
  const num = Number(value)
  return Number.isFinite(num) ? Math.min(max, Math.max(min, Math.trunc(num))) : fallback
}

function nextCooldownMs(failures, env = {}) {
  const maxMs = boundedInt(env.UTH_OFFLINE_MAX_COOLDOWN_MS, 600000, 30000, 3600000)
  const index = Math.min(Math.max(0, failures - 1), COOLDOWN_STEPS_MS.length - 1)
  return Math.min(COOLDOWN_STEPS_MS[index], maxMs)
}

function recordPrimaryFailure(cluster, primaryNode, now, env = {}) {
  const prevFailures = cooldown.cluster === cluster && cooldown.node === primaryNode ? cooldown.failures : 0
  const failures = prevFailures + 1
  cooldown = {
    cluster,
    node: primaryNode,
    failures,
    until: now + nextCooldownMs(failures, env),
  }
}

async function healthy(node, cluster, env = {}) {
  const hosts = resolveHosts(env)
  const controller = new AbortController()
  const timeoutMs = boundedInt(env.UTH_PROBE_TIMEOUT_MS, 2000, 500, 5000)
  const timer = setTimeout(() => controller.abort(), timeoutMs)
  const headers = { 'X-UTH-Cluster': cluster, 'X-UTH-Edge-Probe': '1' }
  if (env.UTH_ORIGIN_SECRET) headers['X-UTH-Origin-Secret'] = env.UTH_ORIGIN_SECRET
  try {
    const response = await fetch(new Request('https://' + hosts[node] + '/ready', {
      headers, signal: controller.signal,
    }), { redirect: 'manual', cache: 'no-store' })
    if (!response.ok) {
      await response.body?.cancel()
      return false
    }
    const data = await response.json()
    return data.status === 'ready' && data.checks?.database === true &&
      data.cluster === cluster && data.node === node
  } catch {
    return false
  } finally {
    clearTimeout(timer)
  }
}

const assetTypes = {
  js: ['application/javascript', 'text/javascript'],
  css: ['text/css'],
  woff2: ['font/woff2'],
  png: ['image/png'],
  svg: ['image/svg+xml'],
  webp: ['image/webp'],
}

function publicAsset(request, url) {
  if (request.method !== 'GET' || url.search || request.headers.has('Range') ||
      [...request.headers.keys()].some(name => name.toLowerCase().startsWith('if-'))) return false
  return url.pathname === '/uth-icon.png' ||
    /^\/assets\/[\w.-]+-[\w-]{8}\.(js|css|woff2|png|svg|webp)$/.test(url.pathname)
}

function cacheable(response, path) {
  const headers = response.headers
  const type = headers.get('Content-Type')?.split(';')[0].trim().toLowerCase()
  const policy = (headers.get('Cache-Control') || '').toLowerCase().split(',').map(s => s.trim())
  return response.status === 200 && !headers.has('Content-Range') &&
    !['Set-Cookie', 'Cookie', 'Authorization', 'X-Library-Session', 'X-UTH-Origin-Secret'].some(name => headers.has(name)) &&
    // FastAPI varies static responses on Origin too. Both the anonymous
    // fill and the cache lookup omit Origin and Accept-Encoding.
    (!headers.has('Vary') || headers.get('Vary').toLowerCase().split(',')
      .every(name => ['accept-encoding', 'origin'].includes(name.trim()))) &&
    assetTypes[path.split('.').pop()].includes(type) && policy.includes('public') &&
    policy.some(s => /^max-age=[1-9]\d*$/.test(s)) &&
    !policy.some(s => /^(private|no-store|no-cache)(=|$)/.test(s)) &&
    (path === '/uth-icon.png' || policy.includes('immutable'))
}

async function automatic(request, url, cluster, env, ctx, direct) {
  const hosts = resolveHosts(env)
  const primary = env.UTH_PRIMARY_ORIGIN === 'instabox' ? 'instabox' : 'laptop'
  const secondary = primary === 'instabox' ? 'laptop' : 'instabox'
  const now = Date.now()
  const resting = cooldown.cluster === cluster && cooldown.node === primary && cooldown.until > now
  const order = resting ? [secondary, primary] : [primary, secondary]
  const started = now
  const cacheMs = boundedInt(env.UTH_READY_CACHE_MS, 10000, 0, 30000)
  const isRead = ['GET', 'HEAD'].includes(request.method)
  const reusable = cacheMs > 0 && isRead && url.pathname !== '/ready'
  for (const node of order) {
    const cached = reusable && lastReady?.cluster === cluster && lastReady.node === node &&
      lastReady.host === hosts[node] && lastReady.until > Date.now()
    // Warm the next API read in parallel with the uncached document. A static
    // response alone never certifies database readiness or clears backoff.
    if (direct && url.pathname === '/' && ctx && cacheMs && !cached) {
      ctx.waitUntil(healthy(node, cluster, env).then(ok => {
        if (ok && (!lastReady || lastReady.until <= started) && Date.now() < started + cacheMs) {
          lastReady = { cluster, node, host: hosts[node], until: started + cacheMs }
        }
      }))
    }
    if (direct || cached || await healthy(node, cluster, env)) {
      const checked = Date.now()
      if (!direct && !cached && cacheMs > 0) lastReady = { cluster, node, host: hosts[node], until: checked + cacheMs }
      if (!direct && node === primary && cooldown.cluster === cluster && cooldown.node === primary && cooldown.failures > 0) {
        cooldown = { cluster: '', node: '', until: 0, failures: 0 }
      }
      const { response, originFailed } = await proxyWithStatus(request, new URL(url), false, hosts[node], cluster, env)
      if (originFailed || response.status >= 500) lastReady = undefined
      const failed = originFailed || (direct && response.status >= 500)
      if (!failed || !isRead) {
        if (node === primary && originFailed) recordPrimaryFailure(cluster, primary, Date.now(), env)
        response.headers.set('X-UTH-Origin', node)
        response.headers.append('Server-Timing', 'ready;dur=' + (checked - started) +
          ', upstream;dur=' + (Date.now() - checked))
        return response
      }
      await response.body?.cancel()
    }
    lastReady = undefined
    if (node === primary) recordPrimaryFailure(cluster, primary, Date.now(), env)
  }
  return unavailable(url.pathname)
}

export default {
  async fetch(request, env = {}, ctx) {
    const url = new URL(request.url)
    if (url.protocol !== 'https:' || url.host !== site) {
      url.protocol = 'https:'
      url.hostname = site
      url.port = ''
      return Response.redirect(url.href, 308)
    }

    const preflightToken = env.UTH_PREFLIGHT_SECRET || env.UTH_CLUSTER
    if (env.UTH_ORIGIN === 'preflight' && request.method === 'GET' && url.pathname === '/ready' &&
        preflightToken && request.headers.get('X-UTH-Preflight') === preflightToken) {
      const [laptop, instabox] = await Promise.all([
        healthy('laptop', env.UTH_CLUSTER, env), healthy('instabox', env.UTH_CLUSTER, env),
      ])
      return Response.json({ laptop, instabox }, { headers: { ...EDGE_SECURITY_HEADERS, 'Cache-Control': 'no-store' } })
    }
    if (env.UTH_ORIGIN === 'auto' && !/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/.test(env.UTH_CLUSTER)) {
      return unavailable(url.pathname)
    }
    const demo = env.UTH_ORIGIN === 'laptop'
    const asset = !demo && publicAsset(request, url)
    const document = url.pathname === '/' && request.method === 'GET'
    // /health performs its own database query. Keep session-bearing API
    // requests on verified hosts, and always probe before a write.
    const health = url.pathname === '/health' && request.method === 'GET' &&
      !['Cookie', 'Authorization', 'X-Library-Session'].some(name => request.headers.has(name))
    // Only the canonical public URL is used for both the key and the fill.
    const key = asset ? new Request(url.href) : null
    const cache = asset && ctx && globalThis.caches?.default
    if (cache) {
      const hit = await cache.match(key).catch(() => undefined)
      if (hit && cacheable(hit, url.pathname)) return hit
    }
    const hosts = resolveHosts(env)
    const upstream = demo ? hosts.laptop : hosts.instabox
    const response = env.UTH_ORIGIN === 'auto'
      ? await automatic(key || request, url, env.UTH_CLUSTER, env, ctx, asset || document || health)
      : (await proxyWithStatus(key || request, url, demo, upstream, '', env)).response
    if (document && response.ok) response.headers.set('Cache-Control', 'no-store, no-transform')
    if (cache && cacheable(response, url.pathname)) {
      const copy = response.clone()
      for (const name of ['X-Request-Id', 'Server-Timing', 'X-UTH-Origin']) copy.headers.delete(name)
      ctx.waitUntil(cache.put(key, copy).catch(() => {}))
    }
    return response
  },
}

async function proxyWithStatus(request, url, demo, upstream, cluster, env = {}) {
    url.hostname = upstream
    const outbound = new Request(url.href, request)
    outbound.headers.delete('Host')
    outbound.headers.delete('X-UTH-Cluster')
    outbound.headers.delete('X-UTH-Origin-Secret')
    outbound.headers.delete('x-uth-edge-probe')
    if (cluster) outbound.headers.set('X-UTH-Cluster', cluster)
    outbound.headers.delete('X-UTH-Client-IP')
    if (env.UTH_ORIGIN_SECRET) {
      outbound.headers.set('X-UTH-Origin-Secret', env.UTH_ORIGIN_SECRET)
      // Cloudflare rewrites CF-Connecting-IP on a request to another zone. The origin limits each visitor by this one.
      const visitor = request.headers.get('CF-Connecting-IP')
      if (visitor) outbound.headers.set('X-UTH-Client-IP', visitor)
    }
    if (demo) {
      const session = outbound.headers.get('cookie')?.match(/(?:^|;\s*)uth_demo_session=([^;]+)/)
      outbound.headers.delete('cookie')
      outbound.headers.delete('authorization')
      if (session) outbound.headers.set('cookie', 'library_session=' + session[1])
      else outbound.headers.delete('X-Library-Session')
    } else if (outbound.headers.has('cookie')) {
      const cookies = outbound.headers.get('cookie').split(/;\s*/).filter(c => !c.startsWith('uth_demo_session='))
      if (cookies.length) outbound.headers.set('cookie', cookies.join('; '))
      else outbound.headers.delete('cookie')
    }
    let response
    try {
      response = await fetch(outbound, { redirect: 'manual', cache: 'no-store' })
    } catch {
      return { response: unavailable(url.pathname), originFailed: true }
    }

    const api = url.pathname.startsWith('/api/')
    if (response.status === 409 && response.headers.get('content-type')?.includes('application/json')) {
      const payload = await response.clone().json().catch(() => null)
      if (payload?.error?.code === 'machine_cooldown') {
        await response.body?.cancel()
        const wait = Number(response.headers.get('Retry-After') || payload.error.retryAfterSeconds)
        return {
          response: unavailable(url.pathname, Number.isSafeInteger(wait) && wait > 0 && wait <= 86400 ? wait : 30, true),
          originFailed: true,
        }
      }
    }
    if ([502, 503, 504, 520, 521, 522, 523, 524].includes(response.status) &&
        !response.headers.get('content-type')?.includes('application/json')) {
      await response.body?.cancel()
      return { response: unavailable(url.pathname), originFailed: true }
    }

    // Pass through the original stream, including chat events and downloads.
    const result = new Response(response.body, response)
    if (demo) {
      const cookies = result.headers.getSetCookie?.() || (result.headers.get('set-cookie') ? [result.headers.get('set-cookie')] : [])
      result.headers.delete('set-cookie')
      for (const cookie of cookies) {
        if (cookie.startsWith('library_session=')) {
          result.headers.append('set-cookie', cookie.replace(/^library_session=/, 'uth_demo_session='))
        }
      }
      result.headers.set('X-UTH-Origin', 'laptop')
      result.headers.set('Cache-Control', 'private, no-store')
    }
    if (api || url.pathname === '/health' || url.pathname === '/ready' || result.headers.has('set-cookie')) {
      result.headers.set('Cache-Control', 'private, no-store')
    }
    const location = result.headers.get('location')
    if (location && response.status >= 300 && response.status < 400) {
      try {
        const target = new URL(location, url)
        if (target.hostname === upstream) {
          target.protocol = 'https:'
          target.hostname = site
          target.port = ''
          result.headers.set('location', target.href)
        }
      } catch (err) {
        if (!(err instanceof TypeError)) throw err
      }
    }
    return { response: result, originFailed: false }
}
