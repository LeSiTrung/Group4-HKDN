import { createElement } from 'react'
import AdminOverviewView from '../src/components/AdminOverview.jsx'
import ImportModalView from '../src/components/ImportModal.jsx'
import SyncAdminView from '../src/components/SyncAdmin.jsx'
import BookAdminView from '../src/components/BookAdmin.jsx'
import IndexingReviewView from '../src/components/IndexingReview.jsx'
import UsersAdminView from '../src/components/UsersAdmin.jsx'
import CirculationAdminView from '../src/components/CirculationAdmin.jsx'
import KnowledgeGapAdminView from '../src/components/KnowledgeGapAdmin.jsx'
import AuditAdminView from '../src/components/AuditAdmin.jsx'
import TasksView from '../src/components/Tasks.jsx'
import RenewalAdminView from '../src/components/RenewalAdmin.jsx'
import FeedbackAdminView from '../src/components/FeedbackAdmin.jsx'
import KnowledgeFormView from '../src/components/KnowledgeForm.jsx'
import EditorialView from '../src/components/Editorial.jsx'

function eagerView(getComponent) {
  function Component(props) {
    return createElement(getComponent(), props)
  }
  Component.preload = () => Promise.resolve()
  return Component
}

export const AdminOverview = eagerView(() => AdminOverviewView)
export const ImportModal = eagerView(() => ImportModalView)
export const SyncAdmin = eagerView(() => SyncAdminView)
export const BookAdmin = eagerView(() => BookAdminView)
export const IndexingReview = eagerView(() => IndexingReviewView)
export const UsersAdmin = eagerView(() => UsersAdminView)
export const CirculationAdmin = eagerView(() => CirculationAdminView)
export const KnowledgeGapAdmin = eagerView(() => KnowledgeGapAdminView)
export const AuditAdmin = eagerView(() => AuditAdminView)
export const Tasks = eagerView(() => TasksView)
export const RenewalAdmin = eagerView(() => RenewalAdminView)
export const FeedbackAdmin = eagerView(() => FeedbackAdminView)
export const KnowledgeForm = eagerView(() => KnowledgeFormView)
export const Editorial = eagerView(() => EditorialView)

export function preloadAdminTab() {
  return Promise.resolve()
}
