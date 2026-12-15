// Publish only a new script version. Leave DNS, routes and environment untouched.
import { readFileSync } from 'node:fs'
import { execFileSync } from 'node:child_process'
import { setTimeout as delay } from 'node:timers/promises'
import assert from 'node:assert/strict'

const { CLOUDFLARE_ACCOUNT_ID: account, CLOUDFLARE_API_TOKEN: token } = process.env
assert.match(account || '', /^[a-f0-9]{32}$/)
assert.ok(token, 'Missing Workers Scripts token')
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
function check() {
  execFileSync(process.execPath, ['deploy/cloudflare/check.mjs'], { stdio: 'inherit', timeout: 180000 })
}
const previous = await current()
const settings = await cf('/settings')
assert.equal(settings.bindings?.length || 0, 0, 'Review existing bindings before updating')
console.log('Previous version', previous)
check()
const form = new FormData()
form.set(
  'metadata',
  JSON.stringify({
    main_module: 'worker.mjs',
    compatibility_date: settings.compatibility_date,
    compatibility_flags: settings.compatibility_flags,
    bindings: [],
    annotations: { 'workers/message': 'UTH ' + (process.env.GITHUB_SHA || 'local release') },
  }),
)
form.set(
  'worker.mjs',
  new Blob([readFileSync(new URL('worker.mjs', import.meta.url))], { type: 'application/javascript+module' }),
  'worker.mjs',
)
const version = (await cf('/versions', form)).id
async function deploy(id) {
  await cf('/deployments', { strategy: 'percentage', versions: [{ version_id: id, percentage: 100 }] })
  await delay(5000)
  assert.equal(await current(), id)
}
assert.equal(await current(), previous, 'Deployment changed during preflight')
try {
  await deploy(version)
  check()
  console.log('Active version', version)
} catch (err) {
  if ((await current()) === version) {
    await deploy(previous)
    console.error('Restored', previous)
  }
  throw err
}
