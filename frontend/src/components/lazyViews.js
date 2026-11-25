import { createElement, lazy } from 'react'

function lazyWithPreload(loader) {
  let loaded = null
  let pending = null
  const load = () => {
    if (!pending) pending = loader().then(mod => { loaded = mod.default; return mod })
    return pending
  }
  const Lazy = lazy(load)
  function Component(props) {
    return createElement(loaded || Lazy, props)
  }
  Component.preload = () => load().catch(() => {})
  return Component
}

export const Account = lazyWithPreload(() => import('./Account.jsx'))
export const Admin = lazyWithPreload(() => import('./Admin.jsx'))
export const Catalog = lazyWithPreload(() => import('./Catalog.jsx'))
export const Loans = lazyWithPreload(() => import('./Loans.jsx'))
export const DemoLibrary = lazyWithPreload(() => import('./DemoLibrary.jsx'))
