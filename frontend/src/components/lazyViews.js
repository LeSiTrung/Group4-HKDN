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
export const Catalog = lazyWithPreload(() => import('./Catalog.jsx'))
export const Loans = lazyWithPreload(() => import('./Loans.jsx'))
export const DemoLibrary = lazyWithPreload(() => import('./DemoLibrary.jsx'))
export const Study = lazyWithPreload(() => import('./Study.jsx'))

export const AuthModal = lazyWithPreload(() => import('./AuthModal.jsx').then(mod => ({ default: mod.AuthModal })))
export const BookDetails = lazyWithPreload(() => import('./BookDetails.jsx'))
export const PrivateStudy = lazyWithPreload(() => import('./PrivateStudy.jsx'))
export const RagXRayPanel = lazyWithPreload(() => import('./RagXRayPanel.jsx'))

export const AdminOverview = lazyWithPreload(() => import('./AdminOverview.jsx'))
export const ImportModal = lazyWithPreload(() => import('./ImportModal.jsx'))
export const SyncAdmin = lazyWithPreload(() => import('./SyncAdmin.jsx'))
export const BookAdmin = lazyWithPreload(() => import('./BookAdmin.jsx'))
export const IndexingReview = lazyWithPreload(() => import('./IndexingReview.jsx'))
export const UsersAdmin = lazyWithPreload(() => import('./UsersAdmin.jsx'))
export const CirculationAdmin = lazyWithPreload(() => import('./CirculationAdmin.jsx'))
export const KnowledgeGapAdmin = lazyWithPreload(() => import('./KnowledgeGapAdmin.jsx'))
export const AuditAdmin = lazyWithPreload(() => import('./AuditAdmin.jsx'))
export const Tasks = lazyWithPreload(() => import('./Tasks.jsx'))
export const RenewalAdmin = lazyWithPreload(() => import('./RenewalAdmin.jsx'))
export const FeedbackAdmin = lazyWithPreload(() => import('./FeedbackAdmin.jsx'))
export const Editorial = lazyWithPreload(() => import('./Editorial.jsx'))

const adminTabViews = {
  status: AdminOverview,
  sync: SyncAdmin,
  books: BookAdmin,
  users: UsersAdmin,
  circulation: CirculationAdmin,
  gaps: KnowledgeGapAdmin,
  audit: AuditAdmin,
  tasks: Tasks,
  renewals: RenewalAdmin,
  feedback: FeedbackAdmin,
}

export function preloadAdminTab(tab) {
  return adminTabViews[tab]?.preload?.() || Promise.resolve()
}
