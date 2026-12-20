import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createHash, randomUUID } from 'node:crypto'
import worker from '../deploy/cloudflare/worker.mjs'

const run = JSON.parse(readFileSync(0, 'utf8'))
const env = { UTH_CLUSTER: run.cluster, UTH_ORIGIN: 'auto', UTH_INSTABOX_HOST: 'standby.invalid' }
const ports = new Map([['uth.junndung.tech', run.laptop], [env.UTH_INSTABOX_HOST, run.instabox]])
const send = globalThis.fetch
// Only route the Worker's two origins to the disposable loopback servers. Never follow redirects.
globalThis.fetch = (request, options) => {
  const url = new URL(request.url)
  const port = ports.get(url.hostname)
  assert.ok(Number.isInteger(port) && port > 0 && port <= 65535)
  return send(new Request('http://127.0.0.1:' + port + url.pathname + url.search, request),
    { ...options, redirect: 'manual' })
}

async function throughWorker(path, init, status) {
  const res = await worker.fetch(new Request('https://junndung.tech' + path, init), env)
  assert.equal(res.status, status)
  assert.equal(res.headers.get('X-UTH-Origin'), run.expected)
  return res
}

const catalog = await throughWorker('/api/catalog?q=Olympic', {}, 200)
const page = await catalog.json()
assert.ok(page.items.length > 0)
const digest = createHash('sha256').update(JSON.stringify(page)).digest('hex')
if (run.digest) assert.equal(digest, run.digest, 'catalog changed on failover')
let cookie = run.cookie
if (!cookie) {
  const registration = await throughWorker('/api/auth/register', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'LibraryAssistant' },
    body: JSON.stringify({ name: 'QA Reader', email: 'reader@example.test', password: randomUUID() }),
  }, 201)
  cookie = registration.headers.get('set-cookie').split(';')[0]
  assert.ok(cookie.startsWith('library_session='))
  await registration.arrayBuffer()
}
const me = await throughWorker('/api/auth/me', { headers: { cookie } }, 200)
assert.ok((await me.text()).includes('reader@example.test'))
process.stdout.write(JSON.stringify({ cookie, digest }))
