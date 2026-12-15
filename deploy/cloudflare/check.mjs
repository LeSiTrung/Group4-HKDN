// Live smoke checks. Two guest questions, no account or saved conversations.
import assert from 'node:assert/strict'

const base = 'https://junndung.tech'
const headers = { Origin: base, 'X-Requested-With': 'LibraryAssistant', 'Content-Type': 'application/json' }
let failed = 0
async function check(label, run) {
  try {
    await run()
    console.log('PASS', label)
  } catch (err) {
    failed++
    console.error('FAIL', label, err.cause?.code || err.message)
  }
}
async function request(path, message) {
  const r = await fetch(base + path, {
    redirect: 'manual', signal: AbortSignal.timeout(60000),
    ...(message ? { method: 'POST', headers, body: JSON.stringify({ message }) } : {})
  })
  assert.equal(r.status, 200, 'HTTP ' + r.status)
  return r
}
for (const host of ['http://junndung.tech', 'https://www.junndung.tech', 'http://www.junndung.tech']) {
  await check(host, async () => {
    const path = '/ready?check=domain'
    const opts = { redirect: 'manual', signal: AbortSignal.timeout(10000) }
    let r = await fetch(host + path, opts)
    if (host === 'http://www.junndung.tech' && r.headers.get('location') === 'https://www.junndung.tech'+path) {
      assert.ok([301,308].includes(r.status))
      await r.body?.cancel()
      r = await fetch('https://www.junndung.tech'+path,opts)
    }
    await r.body?.cancel()
    assert.ok([301, 308].includes(r.status), 'expected permanent redirect, received HTTP ' + r.status)
    assert.equal(r.headers.get('location'), base + path)
  })
}
await check('frontend', async () => {
  const html = await (await request('/')).text()
  assert.match(html, /\/assets\/[^"]+\.js/)
})
await check('database + model readiness', async () => {
  const result = await (await request('/ready')).json()
  assert.equal(result.status, 'ready')
  assert.ok(result.checks.database && result.checks.model)
})
await check('catalog filters', async () => {
  const data = await (await request('/api/catalog?q=logistics&language=en&rerank=true')).json()
  assert.ok(data.filters_applied && data.items.length > 0)
})
await check('guest chat with sources', async () => {
  const reply = await (await request('/api/chat', 'Tôi tra cứu OPAC thế nào?')).json()
  assert.equal(reply.status, 'answered')
  assert.ok(reply.sources.length && reply.answer.includes('OPAC'))
})
await check('streaming chat', async () => {
  const r = await request('/api/chat/stream', 'Tìm 3 cuốn sách tiếng Anh về Logistics')
  assert.match(r.headers.get('content-type'), /^text\/event-stream/)
  const events = (await r.text()).split(/\r?\n\r?\n/)
  assert.ok(events.some(e => /^event: status/m.test(e)))
  const done = events.find(e => /^event: done/m.test(e))
  assert.ok(done, 'missing done event')
  const data = JSON.parse(done.match(/^data: (.+)$/m)[1])
  assert.equal(data.status, 'answered')
  assert.equal(data.books.length, 3)
})
process.exitCode = failed ? 1 : 0
