import test from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import worker from './worker.mjs'

const site = 'https://junndung.tech'
const upstream = 'https://8000-agqx3pnnxfdekjgj4vvdactl74.instabox.tech'

test('HTTP, www and worker addresses use the canonical HTTPS origin in one hop', async t => {
  const spy = t.mock.method(globalThis, 'fetch', () => assert.fail('unexpected upstream request'))
  for (const host of ['http://junndung.tech', 'http://www.junndung.tech', 'https://www.junndung.tech', 'https://demo.workers.dev']) {
    const res = await worker.fetch(new Request(host + '//catalog?q=thu%20vien&page=2'))
    assert.equal(res.status, 308)
    assert.equal(res.headers.get('location'), site + '//catalog?q=thu%20vien&page=2')
  }
  assert.equal(spy.mock.callCount(), 0)
})

test('one POST preserves form data, origin, query, cookie flags and streaming response', async t => {
  const form = new FormData()
  form.append('files', new Blob(['sample']), 'sample.pdf')
  const stream = new ReadableStream({ start(c) { c.enqueue(new TextEncoder().encode('event: done\n\n')); c.close() } })
  const spy = t.mock.method(globalThis, 'fetch', async (req, options) => {
    assert.equal(req.url, upstream + '/api/example?q=1')
    assert.equal(req.method, 'POST')
    assert.equal(req.headers.get('origin'), site)
    assert.equal((await req.formData()).get('files').name, 'sample.pdf')
    assert.equal(options.redirect, 'manual')
    assert.equal(options.cache, 'no-store')
    return new Response(stream, { headers: { 'Content-Type': 'text/event-stream', 'Set-Cookie': 'sample=1; Secure; HttpOnly' } })
  })
  const res = await worker.fetch(new Request(site + '/api/example?q=1', { method: 'POST', body: form, headers: { Origin: site } }))
  assert.equal(res.body, stream)
  assert.equal(await res.text(), 'event: done\n\n')
  assert.match(res.headers.get('cache-control'), /no-store/)
  assert.match(res.headers.get('set-cookie'), /Secure; HttpOnly/)
  assert.equal(spy.mock.callCount(), 1)
})

test('unavailable origin returns a readable error without retrying a write', async t => {
  const spy = t.mock.method(globalThis, 'fetch', async () => { throw Error('offline') })
  const res = await worker.fetch(new Request(site + '/api/chat', { method: 'POST' }))
  assert.equal(res.status, 503)
  assert.match((await res.json()).detail, /thử lại/)
  assert.equal(spy.mock.callCount(), 1)
})

test('preserves application errors and rewrites origin redirects', async t => {
  const spy = t.mock.method(globalThis, 'fetch', async () => Response.json({ detail: 'busy' }, { status: 503 }))
  const req = new Request(site + '/api/chat')
  const res = await worker.fetch(req)
  assert.equal(res.status, 503)
  assert.equal((await res.json()).detail, 'busy')
  spy.mock.mockImplementation(async () => Response.redirect(upstream + '/catalog?q=1', 307))
  assert.equal((await worker.fetch(req)).headers.get('location'), site + '/catalog?q=1')
})

test('only machine cooldown becomes a temporary outage, no replay', async t => {
  const spy = t.mock.method(globalThis, 'fetch', async () => Response.json(
    {error:{code:'machine_cooldown',retryAfterSeconds:22}}, {status:409}))
  const r = await worker.fetch(new Request(site+'/api/chat',{method:'POST'}))
  assert.equal(spy.mock.callCount(),1)
  assert.equal(r.status,503)
  assert.equal(r.headers.get('Retry-After'),'22')
  assert.equal((await r.json()).code,'machine_cooldown')
  assert.match(await (await worker.fetch(new Request(site))).text(),/tạm nghỉ/)
  spy.mock.mockImplementation(async () => Response.json({detail:'conflict'},{status:409}))
  assert.equal((await worker.fetch(new Request(site+'/api/books'))).status,409)
})

test('laptop isolates credentials and redirects and never replays failed writes', async t => {
  const env = { UTH_ORIGIN: 'laptop' }
  const spy = t.mock.method(globalThis, 'fetch', async req => {
    assert.equal(req.url, 'https://uth.junndung.tech/api/login')
    assert.equal(req.headers.get('cookie'), 'library_session=test')
    assert.equal(req.headers.has('authorization'), false)
    return new Response(null, { status: 303, headers: {
      location: 'https://uth.junndung.tech/ok',
      'set-cookie': 'library_session=sample; Secure; HttpOnly; Path=/',
    } })
  })
  const response = await worker.fetch(new Request(site + '/api/login', {
    method: 'POST', headers: { cookie: 'library_session=production; uth_demo_session=test', authorization: 'sample' },
  }), env)
  assert.equal(response.headers.get('location'), site + '/ok')
  assert.equal(response.headers.get('set-cookie'), 'uth_demo_session=sample; Secure; HttpOnly; Path=/')
  spy.mock.mockImplementation(async () => { throw Error('offline') })
  assert.equal((await worker.fetch(new Request(site + '/api/save', { method: 'POST' }), env)).status, 503)
  assert.equal(spy.mock.callCount(), 2)
})

test('Instabox does not receive the laptop session on return', async t => {
  const spy = t.mock.method(globalThis, 'fetch', async req => {
    assert.equal(req.url, upstream + '/health')
    assert.equal(req.headers.get('cookie'), 'library_session=original')
    return Response.json({ ok: true })
  })
  await worker.fetch(new Request(site + '/health', { headers: {
    cookie: 'uth_demo_session=separate; library_session=original',
  } }))
  assert.equal(spy.mock.callCount(), 1)
})

const auto = { UTH_ORIGIN: 'auto', UTH_CLUSTER: '4d5c8b73-e354-41c4-8041-0f4aeef53df1' }
test('preflight checks both nodes while normal traffic stays on Instabox', async t => {
  const env = { ...auto, UTH_ORIGIN: 'preflight' }
  t.mock.method(globalThis, 'fetch', async (req, options) => {
    assert.equal(options.redirect, 'manual')
    if (req.url.endsWith('/ready')) return readiness(req.url.startsWith(upstream) ? 'instabox' : 'laptop')
    assert.equal(req.url, upstream + '/')
    return new Response('normal traffic')
  })
  const probe = await worker.fetch(new Request(site + '/ready', {
    headers: { 'X-UTH-Preflight': env.UTH_CLUSTER },
  }), env)
  assert.deepEqual(await probe.json(), { laptop: true, instabox: true })
  assert.equal(await (await worker.fetch(new Request(site), env)).text(), 'normal traffic')
})
function readiness(node, cluster = auto.UTH_CLUSTER) {
  return Response.json({ node, cluster, status: 'ready', checks: { database: true } })
}

test('automatic routing preserves production sessions and strips forged selection', async t => {
  t.mock.method(globalThis, 'fetch', async req => {
    assert.equal(req.headers.get('X-UTH-Cluster'), auto.UTH_CLUSTER)
    assert.equal(new URL(req.url).hostname, 'uth.junndung.tech')
    if (req.url.endsWith('/ready')) {
      assert.equal(req.headers.get('cookie'), null)
      assert.equal(req.headers.get('authorization'), null)
      return readiness('laptop')
    }
    assert.equal(req.headers.get('cookie'), 'library_session=prod')
    return new Response('ok')
  })
  const response = await worker.fetch(new Request(site + '/api/auth/me', {
    headers: { cookie: 'library_session=prod; uth_demo_session=demo', 'X-UTH-Cluster': 'other' },
  }), auto)
  assert.equal(response.headers.get('X-UTH-Origin'), 'laptop')
})

test('a lost POST response is never replayed and subsequent reads use standby until recovery', async t => {
  let now = 1000
  t.mock.method(Date, 'now', () => now)
  let writes = 0
  t.mock.method(globalThis, 'fetch', async req => {
    if (req.url.endsWith('/ready')) return readiness(req.url.startsWith(upstream) ? 'instabox' : 'laptop')
    if (req.method === 'POST') {
      writes++
      throw Error('lost reply')
    }
    return new Response('ok')
  })
  const result = await worker.fetch(new Request(site + '/api/chat', { method: 'POST', body: 'hello' }), auto)
  assert.equal(result.status, 503)
  assert.equal(writes, 1)
  assert.equal((await worker.fetch(new Request(site), auto)).headers.get('X-UTH-Origin'), 'instabox')
  now += 31000
  assert.equal((await worker.fetch(new Request(site), auto)).headers.get('X-UTH-Origin'), 'laptop')
})

test('unhealthy laptop is skipped before POST, wrong database and demo fail closed', async t => {
  let writes = 0
  let online = true
  t.mock.method(globalThis, 'fetch', async req => {
    if (req.url.endsWith('/ready')) {
      if (!req.url.startsWith(upstream)) return Response.json({ status: 'ready' })
      return readiness('instabox', online ? auto.UTH_CLUSTER : 'different')
    }
    assert.ok(req.url.startsWith(upstream))
    writes++
    return new Response('ok')
  })
  const post = () => worker.fetch(new Request(site + '/api/chat', { method: 'POST', body: 'hello' }), auto)
  assert.equal((await post()).headers.get('X-UTH-Origin'), 'instabox')
  online = false
  assert.equal((await post()).status, 503)
  assert.equal(writes, 1)
})

test('GET fails over on origin failure after readiness check', async t => {
  const cluster = '22222222-e354-41c4-8041-0f4aeef53df1'
  t.mock.method(globalThis, 'fetch', async req => {
    const backup = req.url.startsWith(upstream)
    if (req.url.endsWith('/ready')) return readiness(backup ? 'instabox' : 'laptop', cluster)
    return new Response('result', { status: backup ? 200 : 502 })
  })
  const response = await worker.fetch(new Request(site + '/api/catalog'), { ...auto, UTH_CLUSTER: cluster })
  assert.equal(response.headers.get('X-UTH-Origin'), 'instabox')
  assert.equal(await response.text(), 'result')
})

test('application JSON 503 does not trigger failover cooldown in auto mode', async t => {
  const cluster = '33333333-e354-41c4-8041-0f4aeef53df1'
  let now = 100000
  t.mock.method(Date, 'now', () => now)
  const originsHit = []
  t.mock.method(globalThis, 'fetch', async req => {
    if (req.url.endsWith('/ready')) return readiness(req.url.startsWith(upstream) ? 'instabox' : 'laptop', cluster)
    originsHit.push(req.url.startsWith(upstream) ? 'instabox' : 'laptop')
    if (req.url.endsWith('/api/webhooks/messenger')) {
      return Response.json({ detail: 'Messenger webhook chưa cấu hình.' }, { status: 503 })
    }
    return new Response('ok')
  })
  const env = { ...auto, UTH_CLUSTER: cluster }
  const webhook = await worker.fetch(new Request(site + '/api/webhooks/messenger', { method: 'POST', body: '{}' }), env)
  assert.equal(webhook.status, 503)
  assert.equal(webhook.headers.get('X-UTH-Origin'), 'laptop')
  // Next request still goes to laptop (no 30s failover cooldown tripped).
  const next = await worker.fetch(new Request(site + '/api/books'), env)
  assert.equal(next.status, 200)
  assert.equal(next.headers.get('X-UTH-Origin'), 'laptop')
  assert.deepEqual(originsHit, ['laptop', 'laptop'])
})

test('unavailable HTML error sets strict security headers and hash-locked CSP', async t => {
  t.mock.method(globalThis, 'fetch', async () => { throw Error('offline') })
  const res = await worker.fetch(new Request(site + '/'))
  assert.equal(res.status, 503)
  assert.equal(res.headers.get('X-Frame-Options'), 'DENY')
  assert.equal(res.headers.get('X-Content-Type-Options'), 'nosniff')
  assert.match(res.headers.get('Strict-Transport-Security') || '', /max-age=/)
  const csp = res.headers.get('Content-Security-Policy') || ''
  assert.match(csp, /script-src 'sha256-/)
  const scriptSrc = csp.split(';').find(part => part.trim().startsWith('script-src')) || ''
  assert.doesNotMatch(scriptSrc, /unsafe-inline/)
})

test('edge strips client-forged origin secret and forwards configured secret', async t => {
  let seenSecret = null
  t.mock.method(globalThis, 'fetch', async req => {
    seenSecret = req.headers.get('X-UTH-Origin-Secret')
    return new Response('ok')
  })
  await worker.fetch(new Request(site + '/api/books', { headers: { 'X-UTH-Origin-Secret': 'forged' } }), {})
  assert.equal(seenSecret, null)

  await worker.fetch(
    new Request(site + '/api/books', { headers: { 'X-UTH-Origin-Secret': 'forged' } }),
    { UTH_ORIGIN_SECRET: 'real-edge-secret' },
  )
  assert.equal(seenSecret, 'real-edge-secret')
})

test('healthy sends X-UTH-Edge-Probe and proxy strips client-supplied probe header', async t => {
  const cluster = '44444444-e354-41c4-8041-0f4aeef53df1'
  const seen = []
  t.mock.method(globalThis, 'fetch', async req => {
    seen.push({ url: req.url, probe: req.headers.get('X-UTH-Edge-Probe'), secret: req.headers.get('X-UTH-Origin-Secret') })
    if (req.url.endsWith('/ready')) return readiness(req.url.startsWith(upstream) ? 'instabox' : 'laptop', cluster)
    return new Response('ok')
  })
  await worker.fetch(
    new Request(site + '/api/books', { headers: { 'X-UTH-Edge-Probe': '1' } }),
    { ...auto, UTH_CLUSTER: cluster, UTH_ORIGIN_SECRET: 'edge-sec' },
  )
  const probeCall = seen.find(call => call.url.endsWith('/ready'))
  const proxyCall = seen.find(call => call.url.endsWith('/api/books'))
  assert.equal(probeCall?.probe, '1')
  assert.equal(probeCall?.secret, 'edge-sec')
  assert.equal(proxyCall?.probe, null)

  seen.length = 0
  await worker.fetch(new Request(site + '/ready', { headers: { 'X-UTH-Edge-Probe': 'forged' } }), {})
  assert.equal(seen[0]?.probe, null)
})

test('unavailable page RETRY_SCRIPT_HASH matches SHA-256 of rendered RETRY_SCRIPT', async t => {
  t.mock.method(globalThis, 'fetch', async () => { throw Error('offline') })
  const res = await worker.fetch(new Request(site + '/'))
  const html = await res.text()
  const scriptMatch = html.match(/<script>([\s\S]*?)<\/script>/)
  assert.ok(scriptMatch, 'missing inline retry script')
  const expectedHash = 'sha256-' + createHash('sha256').update(scriptMatch[1], 'utf8').digest('base64')
  const csp = res.headers.get('Content-Security-Policy') || ''
  assert.ok(csp.includes(`script-src '${expectedHash}'`), `expected ${expectedHash} in ${csp}`)
})

test('upstream body is cancelled on 409 cooldown and non-JSON 5xx', async t => {
  const cancelSpy = t.mock.method(ReadableStream.prototype, 'cancel')
  let upstream409
  const spy = t.mock.method(globalThis, 'fetch', async () => {
    const payload = new TextEncoder().encode(JSON.stringify({ error: { code: 'machine_cooldown', retryAfterSeconds: 15 } }))
    const stream = new ReadableStream({
      start(c) { c.enqueue(payload); c.close() },
    })
    upstream409 = new Response(stream, { status: 409, headers: { 'Content-Type': 'application/json' } })
    return upstream409
  })
  const r409 = await worker.fetch(new Request(site + '/api/chat', { method: 'POST' }))
  assert.equal(r409.status, 503)
  assert.ok(cancelSpy.mock.calls.some(call => call.this === upstream409.body))

  let errorCancelled = false
  spy.mock.mockImplementation(async () => {
    const stream = new ReadableStream({
      start(c) { c.enqueue(new TextEncoder().encode('<html>Bad Gateway</html>')) },
      cancel() { errorCancelled = true },
    })
    return new Response(stream, { status: 502, headers: { 'Content-Type': 'text/html' } })
  })
  const r502 = await worker.fetch(new Request(site + '/api/books'))
  assert.equal(r502.status, 503)
  assert.equal(errorCancelled, true)
})

test('malformed redirect Location passes through without throwing', async t => {
  const malformed = 'http://[invalid'
  t.mock.method(globalThis, 'fetch', async () => new Response(null, { status: 302, headers: { location: malformed } }))
  const res = await worker.fetch(new Request(site + '/old'))
  assert.equal(res.status, 302)
  assert.equal(res.headers.get('location'), malformed)
})

test('laptop demo mode rewrites library_session among multiple Set-Cookie headers', async t => {
  const headers = new Headers()
  headers.append('set-cookie', 'other=1; Path=/')
  headers.append('set-cookie', 'library_session=abc; Secure; HttpOnly; Path=/')
  t.mock.method(globalThis, 'fetch', async () => new Response('ok', { headers }))
  const res = await worker.fetch(new Request(site + '/api/login', { method: 'POST' }), { UTH_ORIGIN: 'laptop' })
  assert.deepEqual(res.headers.getSetCookie(), ['uth_demo_session=abc; Secure; HttpOnly; Path=/'])
})

test('reuse a healthy origin briefly for idempotent reads while writes and /ready always probe fresh', async t => {
  let now = 1000
  t.mock.method(Date, 'now', () => now)
  let probes = 0
  const cluster = '71111111-e354-41c4-8041-0f4aeef53df1'
  t.mock.method(globalThis, 'fetch', async req => {
    if (req.url.endsWith('/ready') && req.headers.get('X-UTH-Edge-Probe') === '1') {
      probes++
      return readiness('laptop', cluster)
    }
    assert.equal(req.headers.get('X-UTH-Cluster'), cluster)
    return new Response('ok')
  })
  const run = (path, method = 'GET') => worker.fetch(new Request(site + path, { method }), { ...auto, UTH_CLUSTER: cluster })
  await run('/')
  const asset = await run('/assets/app.js')
  assert.match(asset.headers.get('Server-Timing'), /ready;dur=.*upstream;dur=/)
  await run('/api/admin/status')
  await run('/api/auth/me')
  assert.equal(probes, 1)
  now += 10100
  await run('/api/catalog')
  assert.equal(probes, 2)
  await run('/api/chat', 'POST')
  assert.equal(probes, 3)
  await run('/ready')
  assert.equal(probes, 4)
})

test('adaptive backoff slows repeated offline laptop probes and UTH_PRIMARY_ORIGIN prefers instabox', async t => {
  let now = 500000
  t.mock.method(Date, 'now', () => now)
  const cluster = '81111111-e354-41c4-8041-0f4aeef53df1'
  let laptopProbes = 0
  let laptopOnline = false
  t.mock.method(globalThis, 'fetch', async req => {
    const isInstabox = req.url.startsWith(upstream)
    if (req.url.endsWith('/ready')) {
      if (!isInstabox) {
        laptopProbes++
        if (!laptopOnline) throw Error('offline')
      }
      return readiness(isInstabox ? 'instabox' : 'laptop', req.headers.get('X-UTH-Cluster') || cluster)
    }
    return new Response('ok')
  })
  const env = { ...auto, UTH_CLUSTER: cluster }
  // 1st failure -> 30s cooldown
  assert.equal((await worker.fetch(new Request(site + '/api/catalog'), env)).headers.get('X-UTH-Origin'), 'instabox')
  assert.equal(laptopProbes, 1)
  now += 31000
  // 2nd consecutive failure -> 120s cooldown
  assert.equal((await worker.fetch(new Request(site + '/api/catalog'), env)).headers.get('X-UTH-Origin'), 'instabox')
  assert.equal(laptopProbes, 2)
  now += 60000
  // Still inside 120s cooldown -> skips laptop probe completely
  assert.equal((await worker.fetch(new Request(site + '/api/catalog'), env)).headers.get('X-UTH-Origin'), 'instabox')
  assert.equal(laptopProbes, 2)
  // Once laptop recovers after cooldown, consecutive failure counter resets
  now += 61000
  laptopOnline = true
  assert.equal((await worker.fetch(new Request(site + '/api/catalog'), env)).headers.get('X-UTH-Origin'), 'laptop')
  assert.equal(laptopProbes, 3)

  // Explicit UTH_PRIMARY_ORIGIN=instabox serves from instabox with zero laptop probes
  const instaboxFirst = { ...auto, UTH_CLUSTER: '91111111-e354-41c4-8041-0f4aeef53df1', UTH_PRIMARY_ORIGIN: 'instabox' }
  laptopProbes = 0
  laptopOnline = false
  assert.equal((await worker.fetch(new Request(site + '/api/catalog'), instaboxFirst)).headers.get('X-UTH-Origin'), 'instabox')
  assert.equal(laptopProbes, 0)
})
