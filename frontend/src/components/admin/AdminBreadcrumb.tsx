import { useLocation } from 'react-router'
import { useOpenOrder } from '../../hooks/useOpenOrder'
import { runPageTitle } from '../../utils/raids'

interface RouteInfo {
  title: string
  breadcrumb: string[]
}

const ROUTE_MAP: Record<string, RouteInfo> = {
  '/admin': { title: 'Command Center', breadcrumb: ['Dashboard'] },
  '/admin/orders': { title: 'All Orders', breadcrumb: ['Orders'] },
  '/admin/orders/import': { title: 'Bulk Import', breadcrumb: ['Orders', 'Bulk Import'] },
  '/admin/orders/disputes': { title: 'Disputes', breadcrumb: ['Orders', 'Disputes'] },
  '/admin/raids': { title: 'Raid Runs', breadcrumb: ['Orders', 'Raid Runs'] },
  '/admin/payments/booster': { title: 'Booster Payouts', breadcrumb: ['Payments', 'Booster Payouts'] },
  '/admin/payments/advertiser': { title: 'Advertiser Payouts', breadcrumb: ['Payments', 'Advertiser Payouts'] },
  '/admin/payments/transactions': { title: 'Transactions', breadcrumb: ['Payments', 'Transactions'] },
  '/admin/payments/receivers': { title: 'Gold Receivers', breadcrumb: ['Payments', 'Gold Receivers'] },
  '/admin/payments/rates': { title: 'Rates & Rewards', breadcrumb: ['Payments', 'Rates & Rewards'] },
  '/admin/people/users': { title: 'Users', breadcrumb: ['People', 'Users'] },
  '/admin/people/applications': { title: 'Applications', breadcrumb: ['People', 'Applications'] },
  '/admin/people/reviews': { title: 'Reviews', breadcrumb: ['People', 'Reviews'] },
  '/admin/analytics/revenue': { title: 'Revenue & Trends', breadcrumb: ['Analytics', 'Revenue & Trends'] },
  '/admin/analytics/operations': { title: 'Operations & SLA', breadcrumb: ['Analytics', 'Operations & SLA'] },
  '/admin/system/services': { title: 'Services', breadcrumb: ['System', 'Services'] },
  '/admin/system/audit': { title: 'Audit Log', breadcrumb: ['System', 'Audit Log'] },
}

function deriveFromPathname(pathname: string): RouteInfo {
  const segments = pathname.replace(/^\/admin\/?/, '').split('/').filter(Boolean)
  if (segments.length === 0) {
    return { title: 'Dashboard', breadcrumb: ['Dashboard'] }
  }
  if (segments[0] === 'raids') {
    if (!segments[1]) return ROUTE_MAP['/admin/raids']
    const title = runPageTitle(segments[1])
    return { title, breadcrumb: ['Orders', 'Raid Runs', title] }
  }
  const title = segments[segments.length - 1]
    .split('-')
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(' ')
  const breadcrumb = segments.map((segment) =>
    segment
      .split('-')
      .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
      .join(' ')
  )
  return { title, breadcrumb }
}

function AdminBreadcrumb() {
  const { pathname } = useLocation()
  const openOrder = useOpenOrder()
  const routeInfo = ROUTE_MAP[pathname]
    ?? (openOrder ? { title: openOrder, breadcrumb: ['Orders', openOrder] } : deriveFromPathname(pathname))

  return (
    <div className="px-6 py-2 border-b border-wow-accent/30">
      <div className="flex items-center gap-2 text-xs text-gray-400">
        <span>Admin</span>
        {routeInfo.breadcrumb.map((segment, index) => (
          <span key={segment} className="flex items-center gap-2">
            <span className="text-gray-500">&gt;</span>
            <span
              className={
                index === routeInfo.breadcrumb.length - 1
                  ? 'text-gray-300'
                  : ''
              }
            >
              {segment}
            </span>
          </span>
        ))}
      </div>
    </div>
  )
}

export default AdminBreadcrumb
