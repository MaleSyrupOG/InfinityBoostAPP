import { Link, useLocation, useMatch } from 'react-router'
import { ROUTES } from '../../constants/routes'
import { useAuth } from '../../context/AuthContext'
import { useOpenOrder } from '../../hooks/useOpenOrder'
import { hasPermission } from '../../services/api/auth'
import { ADMIN_PAGES, pageName, pagePath } from '../../utils/panels'
import { runPageTitle } from '../../utils/raids'
import { pageNeeds } from './PageAccess'

/** Where a page of the admins is, and the way back: each part opens its page. */
function AdminBreadcrumb() {
  const { user } = useAuth()
  const path = pagePath(useLocation().pathname)
  const order = useOpenOrder()
  const openOrder = pageName(path) ? undefined : order  // the address of Disputes looks like the one of an order
  const run = useMatch('/admin/raids/:number')?.params.number

  // The page of an order or of a run is not in the menu: it is under its list
  const page = openOrder ? ROUTES.adminOrders : run ? ROUTES.adminRaids : path
  const own = openOrder ?? (run && runPageTitle(run))
  const section = ADMIN_PAGES.find(({ items }) => items.some(({ to }) => to === page))
  const canOpen = (to: string) => { const needs = pageNeeds(to); return !needs || hasPermission(user, needs.permission) }

  // Who cannot use a page reads its name, and it leads nowhere
  const parts: { name: string; to?: string }[] = [
    { name: 'Admin', to: ROUTES.admin },
    ...(section?.title ? [{ name: section.title, to: (section.to ? [section.to] : section.items.map(({ to }) => to)).find(canOpen) }] : []),
    ...(section && section.to !== page ? [{ name: pageName(page)!, to: canOpen(page) ? page : undefined }] : []),
    ...(own ? [{ name: own, to: canOpen(path) ? path : undefined }] : []),
  ]

  return (
    <nav aria-label="Breadcrumb" className="px-6 py-2 border-b border-wow-accent/30">
      <ol className="flex flex-wrap items-center gap-x-2 text-xs text-gray-400">
        {parts.map(({ name, to }, index) => (
          <li key={name} className="flex items-center gap-2">
            {index > 0 && <span className="text-gray-500">&gt;</span>}
            {to ? (
              <Link
                to={to}
                aria-current={index === parts.length - 1 ? 'page' : undefined}
                className={`hover:text-wow-gold transition-colors ${index === parts.length - 1 ? 'text-gray-300' : ''}`}
              >
                {name}
              </Link>
            ) : <span>{name}</span>}
          </li>
        ))}
      </ol>
    </nav>
  )
}

export default AdminBreadcrumb
