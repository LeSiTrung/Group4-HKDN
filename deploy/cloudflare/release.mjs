// Publish a new script version with an explicit origin selection. Leave DNS and routes untouched.
import { readFileSync } from 'node:fs'
import { execFileSync } from 'node:child_process'
import { setTimeout as delay } from 'node:timers/promises'
import assert from 'node:assert/strict'

const { CLOUDFLARE_ACCOUNT_ID: account, CLOUDFLARE_API_TOKEN: token } = process.env
assert.match(account || '', /^[a-f0-9]{32}$/)
assert.ok(token, 'Missing Workers Scripts token')
const instaboxHost = process.env.UTH_INSTABOX_HOST || '8000-agqx3pnnxfdekjgj4vvdactl74.instabox.tech'
const originHeaders = process.env.UTH_ORIGIN_SECRET ? { 'X-UTH-Origin-Secret': process.env.UTH_ORIGIN_SECRET } : {}
const url = 'https://api.cloudflare.com/client/v4/accounts/' + account + '/workers/scripts/junndung-library'
async function cf(path, body) {
  const headers = { Authorization: 'Bearer ' + token }
  const options = { headers, redirect: 'error', signal: AbortSignal.timeout(30000) }
  if (body) {
    options.method = 'POST'
    if (body instanceof FormData) options.body = body
    else {
      headers['Content-Type'] = 'application/json'
      options.body = JSON.stringify(body)
    }
  }
  const res = await fetch(url + path, options)
  const payload = await res.json()
  if (!res.ok || !payload.success) throw Error('Cloudflare ' + path + ' failed: HTTP ' + res.status)
  return payload.result
}
async function current() {
  const versions = (await cf('/deployments')).deployments[0].versions
  assert.equal(versions.length, 1, 'A gradual deployment is active')
  assert.equal(versions[0].percentage, 100)
  return versions[0].version_id
}
function check(...args) {
  execFileSync(process.execPath, ['deploy/cloudflare/check.mjs', ...args], {
    stdio: 'inherit', timeout: 180000, env: { ...process.env, UTH_CHECK_ORIGIN: target || '' },
  })
}
const target = process.argv[2]
assert.ok(!target || ['--laptop', '--instabox', '--auto'].includes(target), 'Unknown origin')
const previous = await current()
const settings = await cf('/settings')
const bindings = settings.bindings || []
const allowedPlainTextBindings = ['UTH_ORIGIN', 'UTH_CLUSTER', 'UTH_INSTABOX_HOST', 'UTH_PRIMARY_ORIGIN', 'UTH_READY_CACHE_MS', 'UTH_PROBE_TIMEOUT_MS']
assert.ok(bindings.every(b =>
  (b.type === 'plain_text' && allowedPlainTextBindings.includes(b.name)) ||
  (b.type === 'secret_text' && ['UTH_ORIGIN_SECRET', 'UTH_PREFLIGHT_SECRET'].includes(b.name))
), 'Review existing bindings before updating')
const hasOriginSelection = bindings.some(b => ['UTH_ORIGIN', 'UTH_CLUSTER'].includes(b.name))
assert.ok(target || !hasOriginSelection, 'Choose --auto, --laptop or --instabox explicitly.')
console.log('Previous version', previous)
// A failed old origin must not prevent recovery through a healthy new one.
if (target === '--auto') {
  assert.match(process.env.UTH_CLUSTER || '', /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/)
  check('--laptop')
  check('--instabox')
} else if (target === '--instabox' && bindings.some(b => b.name === 'UTH_ORIGIN' && b.text === 'auto')) {
  const expected = bindings.find(b => b.name === 'UTH_CLUSTER')?.text
  assert.ok(expected, 'Missing current cluster')
  const response = await fetch('https://' + instaboxHost + '/ready', {
    headers: originHeaders,
    redirect: 'error', cache: 'no-store', signal: AbortSignal.timeout(10000),
  })
  assert.ok(response.ok)
  const data = await response.json()
  assert.equal(data.cluster, expected, 'Standby no longer shares the active database')
  assert.equal(data.node, 'instabox')
  check(target)
} else if (target) check(target)
else check()
const preservedSecrets = bindings
  .filter(b => b.type === 'secret_text' && ['UTH_ORIGIN_SECRET', 'UTH_PREFLIGHT_SECRET'].includes(b.name))
  .map(b => ({ type: 'inherit', name: b.name }))
const preservedPlain = ['UTH_INSTABOX_HOST', 'UTH_PRIMARY_ORIGIN', 'UTH_READY_CACHE_MS', 'UTH_PROBE_TIMEOUT_MS'].flatMap(name => {
  if (process.env[name]) return [{ type: 'plain_text', name, text: process.env[name] }]
  return bindings
    .filter(b => b.type === 'plain_text' && b.name === name)
    .map(b => ({ type: 'plain_text', name: b.name, text: b.text }))
})
async function upload(origin) {
const form = new FormData()
const originBindings = target === '--auto' ? [
  { type: 'plain_text', name: 'UTH_ORIGIN', text: origin },
  { type: 'plain_text', name: 'UTH_CLUSTER', text: process.env.UTH_CLUSTER },
] : target === '--laptop' ? [{ type: 'plain_text', name: 'UTH_ORIGIN', text: 'laptop' }] : []
form.set(
  'metadata',
  JSON.stringify({
    main_module: 'worker.mjs',
    compatibility_date: settings.compatibility_date,
    compatibility_flags: settings.compatibility_flags,
    bindings: [...originBindings, ...preservedPlain, ...preservedSecrets],
    annotations: { 'workers/message': 'UTH ' + (process.env.GITHUB_SHA || 'local release') },
  }),
)
form.set(
  'worker.mjs',
  new Blob([readFileSync(new URL('worker.mjs', import.meta.url))], { type: 'application/javascript+module' }),
  'worker.mjs',
)
return (await cf('/versions', form)).id
}
const version = await upload('auto')
const stage = target === '--auto' && !hasOriginSelection ? await upload('preflight') : null
async function deploy(id) {
  await cf('/deployments', { strategy: 'percentage', versions: [{ version_id: id, percentage: 100 }] })
  await delay(5000)
  assert.equal(await current(), id)
}
assert.equal(await current(), previous, 'Deployment changed during preflight')
try {
  if (stage) {
    await deploy(stage)
    let verified = false
    for (let attempt = 0; attempt < 4; attempt++) {
      const response = await fetch('https://junndung.tech/ready?probe=' + crypto.randomUUID(), {
        headers: { 'X-UTH-Preflight': process.env.UTH_PREFLIGHT_SECRET || process.env.UTH_CLUSTER },
        redirect: 'error', cache: 'no-store', signal: AbortSignal.timeout(10000),
      })
      if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) {
        await response.body?.cancel()
        console.log('Edge probe transient HTTP', response.status)
        await delay(2500)
        continue
      }
      const result = await response.json()
      console.log('Edge probes', result.laptop, result.instabox)
      if (result.laptop && result.instabox) {
        verified = true
        break
      }
      await delay(2500)
    }
    assert.ok(verified, 'Edge cannot reach both nodes')
    assert.equal(await current(), stage)
  }
  await deploy(version)
  check()
  console.log('Active version', version)
} catch (err) {
  if ([version, stage].includes(await current())) {
    await deploy(previous)
    console.error('Restored', previous)
  }
  throw err
}
