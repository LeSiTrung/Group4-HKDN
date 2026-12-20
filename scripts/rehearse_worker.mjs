import assert from 'node:assert/strict'
import { createInterface } from 'node:readline'
import { createHash, randomUUID } from 'node:crypto'
import worker from '../deploy/cloudflare/worker.mjs'

const ports = new Map()
const env = { UTH_ORIGIN: 'auto', UTH_INSTABOX_HOST: 'standby.invalid' }
let cookie
let digest
const send = globalThis.fetch
// Only route the Worker's two origins to the disposable loopback servers. Never follow redirects.
globalThis.fetch = (request, options) => {
  const url = new URL(request.url)
  const port = ports.get(url.hostname)
  assert.ok(Number.isInteger(port) && port > 0 && port <= 65535)
  return send(new Request('http://127.0.0.1:' + port + url.pathname + url.search, request),
    { ...options, redirect: 'manual' })
}

async function throughWorker(path, init, status, expected) {
  const res = await worker.fetch(new Request('https://junndung.tech' + path, init), env)
  assert.equal(res.status, status)
  assert.equal(res.headers.get('X-UTH-Origin'), expected)
  return res
}

// Keep the Worker, cookie and origin cooldown alive throughout the rehearsal.
for await (const line of createInterface({ input: process.stdin })) {
  const { laptop, instabox, cluster, expected } = JSON.parse(line)
  ports.set('uth.junndung.tech', laptop)
  ports.set(env.UTH_INSTABOX_HOST, instabox)
  env.UTH_CLUSTER = cluster
  if (!expected) {
    const res = await throughWorker('/api/catalog?q=Olympic', {}, 503, null)
    assert.equal((await res.json()).code, 'origin_unavailable')
    assert.equal(res.headers.get('Cache-Control'), 'no-store')
    assert.ok(Number(res.headers.get('Retry-After')) > 0)
  } else {
    const catalog = await throughWorker('/api/catalog?q=Olympic', {}, 200, expected)
    const page = await catalog.json()
    assert.ok(page.items.length > 0)
    const current = createHash('sha256').update(JSON.stringify(page)).digest('hex')
    digest ??= current
    assert.equal(current, digest, 'catalog changed on failover')
    if (!cookie) {
      const registration = await throughWorker('/api/auth/register', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'LibraryAssistant' },
        body: JSON.stringify({ name: 'QA Reader', email: 'reader@example.test', password: randomUUID() }),
      }, 201, expected)
      cookie = registration.headers.get('set-cookie').split(';')[0]
      assert.ok(cookie.startsWith('library_session='))
      await registration.arrayBuffer()
    }
    const me = await throughWorker('/api/auth/me', { headers: { cookie } }, 200, expected)
    assert.ok((await me.text()).includes('reader@example.test'))
  }
  console.log('PASS')
}
