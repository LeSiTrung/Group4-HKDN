import AccountView from '../src/components/Account.jsx'
import AdminView from '../src/components/Admin.jsx'
import CatalogView from '../src/components/Catalog.jsx'
import LoansView from '../src/components/Loans.jsx'
import DemoLibraryView from '../src/components/DemoLibrary.jsx'
import StudyView from '../src/components/Study.jsx'

function withPreload(Component) {
  Component.preload = () => Promise.resolve()
  return Component
}

export const Account = withPreload(AccountView)
export const Admin = withPreload(AdminView)
export const Catalog = withPreload(CatalogView)
export const Loans = withPreload(LoansView)
export const DemoLibrary = withPreload(DemoLibraryView)
export const Study = withPreload(StudyView)
