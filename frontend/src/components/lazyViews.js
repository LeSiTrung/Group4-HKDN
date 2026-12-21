import { createElement, lazy } from 'react'

const resetters = new Set()

export function resetLazyViews() {
  for (const reset of resetters) reset()
  resetters.clear()
}

export function lazyWithPreload(loader) {
  let loaded = null
  let pending = null
  let Lazy = null
  const reset = () => {
    pending = null
    Lazy = null
  }
  const load = () => {
    if (!pending) {
      let attempt
      try { attempt = Promise.resolve(loader()) } catch (err) { return Promise.reject(err) }
      pending = attempt.then(
        mod => { loaded = mod.default; resetters.delete(reset); return mod },
        err => {
          pending = null
          if (Lazy) resetters.add(reset)
          throw err
        },
      )
    }
    return pending
  }
  function Component(props) {
    if (!loaded && !Lazy) Lazy = lazy(load)
    return createElement(loaded || Lazy, props)
  }
  Component.preload = () => load().catch(() => {})
  Component.reset = reset
  return Component
}

export const Account = lazyWithPreload(() => import('./Account.jsx'))
export const Admin = lazyWithPreload(() => import('./Admin.jsx'))
export const AdminFinder = lazyWithPreload(() => import('./AdminFinder.jsx'))
export const Catalog = lazyWithPreload(() => import('./Catalog.jsx'))
export const Loans = lazyWithPreload(() => import('./Loans.jsx'))
export const DemoLibrary = lazyWithPreload(() => import('./DemoLibrary.jsx'))
export const Study = lazyWithPreload(() => import('./Study.jsx'))

export const AuthModal = lazyWithPreload(() => import('./AuthModal.jsx').then(mod => ({ default: mod.AuthModal })))
export const BookDetails = lazyWithPreload(() => import('./BookDetails.jsx'))
export const PrivateStudy = lazyWithPreload(() => import('./PrivateStudy.jsx'))
export const CirculationActionCard = lazyWithPreload(() => import('./CirculationActionCard.jsx'))
export const GuideImage = lazyWithPreload(() => import('./GuideImage.jsx'))

export function preloadAdminTab(tab) {
  return import('./lazyAdminViews.js').then(mod => mod.preloadAdminTab(tab)).catch(() => {})
}
