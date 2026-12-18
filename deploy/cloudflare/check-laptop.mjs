// Simulate only the tunnel transport; use the real Worker and demo application.
import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import worker from './worker.mjs'

const origin = 'https://junndung.tech'
const loopback = 'http://127.0.0.1:18092'
const originSecret = process.env.UTH_ORIGIN_SECRET ? { 'X-UTH-Origin-Secret': process.env.UTH_ORIGIN_SECRET } : {}
const workerEnv = {
  UTH_ORIGIN: 'laptop',
  ...(process.env.UTH_INSTABOX_HOST ? { UTH_INSTABOX_HOST: process.env.UTH_INSTABOX_HOST } : {}),
  ...(process.env.UTH_ORIGIN_SECRET ? { UTH_ORIGIN_SECRET: process.env.UTH_ORIGIN_SECRET } : {}),
}
const send = globalThis.fetch
assert.equal((await (await send(loopback + '/health', { headers: originSecret })).json()).capabilities.defense_demo, true)
const password = randomUUID()
let session
globalThis.fetch = async (req, options) => {
  const url = new URL(req.url)
  assert.equal(url.origin, 'https://uth.junndung.tech')
  assert.ok(!req.headers.get('cookie')?.includes('production-test'))
  return send(new Request(loopback + url.pathname + url.search, req), options)
}
async function call(path, method = 'GET', data) {
  const request = new Request(origin + path, {
    method, body: data && JSON.stringify(data),
    headers: { Origin: origin, 'Content-Type': 'application/json', 'X-Requested-With': 'LibraryAssistant',
      Cookie: 'library_session=production-test' + (session ? '; ' + session : '') },
  })
  const response = await worker.fetch(request, workerEnv)
  assert.ok(response.ok, path + ' HTTP ' + response.status)
  assert.equal(response.headers.get('X-UTH-Origin'), 'laptop')
  return response
}
try {
  const stream = await call('/api/chat/stream', 'POST', { message: 'Tìm 3 cuốn sách tiếng Anh về Logistics' })
  assert.match(await stream.text(), /^event: done/m)
  const response = await call('/api/auth/register', 'POST', { name: 'Demo test', email: randomUUID() + '@example.org', password })
  const cookie = response.headers.get('set-cookie')
  session = cookie.split(';')[0]
  assert.ok(session.startsWith('uth_demo_session=') && cookie.includes('HttpOnly') && cookie.includes('Secure'))
  await call('/api/auth/me')
  const path = '/api/study-recommendations?field=Logistics'
  const items = await (await call(path)).json()
  assert.equal(items.length, 6)
  await call('/api/shelf/' + items[0].id, 'PUT', { collection: 'Đang đọc', note: 'Test' })
  assert.ok(!(await (await call(path)).json()).some(item => item.id === items[0].id))
  console.log('PASS Worker + loopback: SSE, isolated HTTPS session, recommendations, shelf')
} finally {
  try {
    if (session) await call('/api/auth/me', 'DELETE', { password })
  } finally { globalThis.fetch = send }
}
