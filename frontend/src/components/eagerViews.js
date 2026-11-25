import AccountView from './Account.jsx'
import AdminView from './Admin.jsx'
import CatalogView from './Catalog.jsx'
import LoansView from './Loans.jsx'
import DemoLibraryView from './DemoLibrary.jsx'

function withPreload(Component) {
  Component.preload = () => Promise.resolve()
  return Component
}

export const Account = withPreload(AccountView)
export const Admin = withPreload(AdminView)
export const Catalog = withPreload(CatalogView)
export const Loans = withPreload(LoansView)
export const DemoLibrary = withPreload(DemoLibraryView)
