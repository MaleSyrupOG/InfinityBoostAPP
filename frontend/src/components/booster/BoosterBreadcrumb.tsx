import { useLocation } from 'react-router'
import { runPageTitle } from '../../utils/raids'

interface RouteInfo {
  title: string
  breadcrumb: string[]
}

const ROUTE_MAP: Record<string, RouteInfo> = {
  '/booster/rolling': { title: 'Rolling', breadcrumb: ['Rolling'] },
  '/booster/orders': { title: 'My Orders', breadcrumb: ['My Orders'] },
  '/booster/earnings': { title: 'Earnings', breadcrumb: ['Earnings'] },
  '/booster/raids': { title: 'Raid Runs', breadcrumb: ['Raid Runs'] },
}

function deriveFromPathname(pathname: string): RouteInfo {
  const segments = pathname.replace(/^\/booster\/?/, '').split('/').filter(Boolean)
  if (segments.length === 0) {
    return { title: 'Booster', breadcrumb: ['Dashboard'] }
  }
  if (segments[0] === 'raids') {
    if (!segments[1]) return ROUTE_MAP['/booster/raids']
    const title = runPageTitle(segments[1])
    return { title, breadcrumb: ['Raid Runs', title] }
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

function BoosterBreadcrumb() {
  const { pathname } = useLocation()
  const routeInfo = ROUTE_MAP[pathname] ?? deriveFromPathname(pathname)

  return (
    <div className="px-6 py-2 border-b border-wow-accent/30">
      <div className="flex items-center gap-2 text-xs text-gray-400">
        <span>Booster</span>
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

export default BoosterBreadcrumb
