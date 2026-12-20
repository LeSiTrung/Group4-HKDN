import { useSyncExternalStore } from 'react'

let retryUntil = 0
let expiryTimer = null
const listeners = new Set()

export function getServerRetryUntil() {
  return retryUntil > Date.now() ? retryUntil : 0
}

function scheduleExpiry() {
  clearTimeout(expiryTimer)
  const remaining = getServerRetryUntil() - Date.now()
  expiryTimer = listeners.size && remaining > 0 ? setTimeout(publish, remaining) : null
}

function publish() {
  if (retryUntil <= Date.now()) retryUntil = 0
  scheduleExpiry()
  listeners.forEach(update => update())
}

function subscribe(update) {
  listeners.add(update)
  scheduleExpiry()
  return () => {
    listeners.delete(update)
    scheduleExpiry()
  }
}

export function useServerRetryUntil() {
  return useSyncExternalStore(subscribe, getServerRetryUntil, () => 0)
}

export function recordServerRetry(seconds) {
  const next = Date.now() + seconds * 1000
  if (next > retryUntil) {
    retryUntil = next
    publish()
  }
  return retryUntil
}
