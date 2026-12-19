import { lazyWithPreload } from './lazyViews.js'

export const Tasks = lazyWithPreload(() => import('./Tasks.jsx'))
export const AuditAdmin = lazyWithPreload(() => import('./AuditAdmin.jsx'))
export const BookAdmin = lazyWithPreload(() => import('./BookAdmin.jsx'))
export const CirculationAdmin = lazyWithPreload(() => import('./CirculationAdmin.jsx'))
export const RenewalAdmin = lazyWithPreload(() => import('./RenewalAdmin.jsx'))
export const FeedbackAdmin = lazyWithPreload(() => import('./FeedbackAdmin.jsx'))
export const KnowledgeGapAdmin = lazyWithPreload(() => import('./KnowledgeGapAdmin.jsx'))
export const Editorial = lazyWithPreload(() => import('./Editorial.jsx'))
export const ImportModal = lazyWithPreload(() => import('./ImportModal.jsx'))
export const SyncAdmin = lazyWithPreload(() => import('./SyncAdmin.jsx'))
export const UsersAdmin = lazyWithPreload(() => import('./UsersAdmin.jsx'))
