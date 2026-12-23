import { lazyWithPreload } from './lazyViews.js'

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
export const KnowledgeForm = lazyWithPreload(() => import('./KnowledgeForm.jsx'))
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
