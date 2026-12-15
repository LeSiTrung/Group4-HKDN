import test from 'node:test'
import assert from 'node:assert/strict'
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
