import { createElement } from 'react'
import AccountView from '../src/components/Account.jsx'
import AdminView from '../src/components/Admin.jsx'
import AdminFinderView from '../src/components/AdminFinder.jsx'
import CatalogView from '../src/components/Catalog.jsx'
import LoansView from '../src/components/Loans.jsx'
import DemoLibraryView from '../src/components/DemoLibrary.jsx'
import StudyView from '../src/components/Study.jsx'
import { AuthModal as AuthModalView } from '../src/components/AuthModal.jsx'
import BookDetailsView from '../src/components/BookDetails.jsx'
import PrivateStudyView from '../src/components/PrivateStudy.jsx'
import CirculationActionCardView from '../src/components/CirculationActionCard.jsx'
import GuideImageView from '../src/components/GuideImage.jsx'

function eagerView(getComponent) {
  function Component(props) {
    return createElement(getComponent(), props)
  }
  Component.preload = () => Promise.resolve()
  return Component
}

export const Account = eagerView(() => AccountView)
export const Admin = eagerView(() => AdminView)
export const AdminFinder = eagerView(() => AdminFinderView)
export const Catalog = eagerView(() => CatalogView)
export const Loans = eagerView(() => LoansView)
export const DemoLibrary = eagerView(() => DemoLibraryView)
export const Study = eagerView(() => StudyView)

export const AuthModal = eagerView(() => AuthModalView)
export const BookDetails = eagerView(() => BookDetailsView)
export const PrivateStudy = eagerView(() => PrivateStudyView)
export const CirculationActionCard = eagerView(() => CirculationActionCardView)
export const GuideImage = eagerView(() => GuideImageView)

export function preloadAdminTab() {
  return Promise.resolve()
}
