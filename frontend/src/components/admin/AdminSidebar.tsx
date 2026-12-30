import { NavLink } from 'react-router'
import {
  LayoutDashboard,
  Package,
  Upload,
  Wallet,
  CreditCard,
  ArrowLeftRight,
  Users,
  FileText,
  Star,
  TrendingUp,
  Activity,
  Settings,
  ScrollText,
  ChevronsLeft,
  ChevronsRight,
  X,
  Gamepad2,
  KeyRound,
  Percent,
  HandCoins,
  CalendarDays,
  Scale,
  type LucideIcon,
} from 'lucide-react'
import { useActionableCounts } from '../../hooks/useActionableCounts'
import { useAuth } from '../../context/AuthContext'
import { hasPermission } from '../../services/api/auth'
import { pageNeeds } from './PageAccess'
import HelpTooltip from './shared/HelpTooltip'
import PanelMenuEnd from '../PanelMenuEnd'

interface AdminSidebarProps {
  collapsed: boolean
  onToggleCollapse: () => void
  mobileOpen: boolean
  onCloseMobile: () => void
  onStartWalkthrough: () => void
}

interface NavItem {
  label: string
  to: string
  icon: LucideIcon
  end?: boolean
  badge?: number
}

interface NavSection {
  title: string
  items: NavItem[]
  helpText?: string
}

const NAV_SECTIONS: NavSection[] = [
  {
    title: 'DASHBOARD',
    helpText: 'Overview and key metrics at a glance.',
    items: [
      { label: 'Command Center', to: '/admin', icon: LayoutDashboard, end: true },
    ],
  },
  {
    title: 'ORDERS',
    helpText: 'View, assign, and manage all customer orders, settle their disputes, and schedule the raid runs.',
    items: [
      { label: 'All Orders', to: '/admin/orders', icon: Package, end: true },
      { label: 'Disputes', to: '/admin/orders/disputes', icon: Scale },
      { label: 'Bulk Import', to: '/admin/orders/import', icon: Upload },
      { label: 'Raid Runs', to: '/admin/raids', icon: CalendarDays },
    ],
  },
  {
    title: 'PAYMENTS',
    helpText: 'Process booster payouts and advertiser commissions, and set who receives the gold, the rates and the rewards.',
    items: [
      { label: 'Booster Payouts', to: '/admin/payments/booster', icon: Wallet },
      { label: 'Advertiser Payouts', to: '/admin/payments/advertiser', icon: CreditCard },
      { label: 'Transactions', to: '/admin/payments/transactions', icon: ArrowLeftRight },
      { label: 'Gold Receivers', to: '/admin/payments/receivers', icon: HandCoins },
      { label: 'Rates & Rewards', to: '/admin/payments/rates', icon: Percent },
    ],
  },
  {
    title: 'PEOPLE',
    helpText: 'Manage users, review applications, and moderate reviews.',
    items: [
      { label: 'Users', to: '/admin/people/users', icon: Users },
      { label: 'Applications', to: '/admin/people/applications', icon: FileText },
      { label: 'Reviews', to: '/admin/people/reviews', icon: Star },
    ],
  },
  {
    title: 'ANALYTICS',
    helpText: 'Revenue trends, SLA monitoring, and operational metrics.',
    items: [
      { label: 'Revenue & Trends', to: '/admin/analytics/revenue', icon: TrendingUp },
      { label: 'Operations & SLA', to: '/admin/analytics/operations', icon: Activity },
    ],
  },
  {
    title: 'CATALOG',
    helpText: 'Manage games, services, bundles, and flash sales.',
    items: [
      { label: 'Games', to: '/admin/catalog/games', icon: Gamepad2 },
      { label: 'Services', to: '/admin/catalog/services', icon: Settings },
    ],
  },
  {
    title: 'SYSTEM',
    helpText: 'Partners and audit logs.',
    items: [
      { label: 'Partners', to: '/admin/system/partners', icon: KeyRound },
      { label: 'Audit Log', to: '/admin/system/audit', icon: ScrollText },
    ],
  },
]

const BADGE_ROUTE_MAP: Record<string, keyof ReturnType<typeof useActionableCounts>> = {
  '/admin/orders': 'pendingOrders',
  '/admin/orders/disputes': 'openDisputes',
  '/admin/people/applications': 'openApplications',
  '/admin/payments/booster': 'unpaidBoosters',
  '/admin/payments/receivers': 'ordersWithoutReceiver',
}

function formatBadge(count: number): string {
  return count > 99 ? '99+' : String(count)
}

function Badge({ count, collapsed }: { count: number; collapsed: boolean }) {
  if (count <= 0) return null

  const label = formatBadge(count)

  if (collapsed) {
    return (
      <span className="absolute -top-1 -right-1 min-w-[18px] h-[18px] flex items-center justify-center rounded-full bg-red-500 text-white text-[10px] font-bold leading-none px-1">
        {label}
      </span>
    )
  }

  return (
    <span className="ml-auto min-w-[20px] h-5 flex items-center justify-center rounded-full bg-red-500 text-white text-[11px] font-bold leading-none px-1.5">
      {label}
    </span>
  )
}

function NavContent({
  collapsed,
  onItemClick,
  sections,
}: {
  collapsed: boolean
  onItemClick?: () => void
  sections: NavSection[]
}) {
  return (
    <nav className="flex-1 overflow-y-auto py-2" data-lenis-prevent="true" data-walkthrough="sidebar">
      {sections.map((section) => (
        <div key={section.title}>
          {!collapsed && (
            <div className="text-[10px] uppercase tracking-wider text-gray-500 font-semibold px-4 mt-4 mb-1 flex items-center gap-1">
              {section.title}
              {section.helpText && <HelpTooltip content={section.helpText} size={11} position="right" />}
            </div>
          )}
          {collapsed && <div className="mt-3" />}
          {section.items.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              onClick={onItemClick}
              className={({ isActive }) =>
                [
                  'relative flex items-center gap-3 text-sm transition-colors rounded-r-lg mx-1',
                  collapsed ? 'justify-center px-2 py-2.5' : 'px-4 py-2.5',
                  isActive
                    ? 'bg-wow-gold/10 text-wow-gold'
                    : 'text-gray-400 hover:text-white hover:bg-wow-accent/50',
                ].join(' ')
              }
            >
              {({ isActive }) => (
                <>
                  {isActive && (
                    <span className="absolute left-0 top-0 bottom-0 w-0.5 bg-wow-gold rounded-r" />
                  )}
                  <span className="relative" title={collapsed ? item.label : undefined}>
                    <item.icon size={18} />
                    {collapsed && item.badge !== undefined && (
                      <Badge count={item.badge} collapsed={true} />
                    )}
                  </span>
                  {!collapsed && <span>{item.label}</span>}
                  {!collapsed && item.badge !== undefined && (
                    <Badge count={item.badge} collapsed={false} />
                  )}
                </>
              )}
            </NavLink>
          ))}
        </div>
      ))}
    </nav>
  )
}

function AdminSidebar({
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onCloseMobile,
  onStartWalkthrough,
}: AdminSidebarProps) {
  const counts = useActionableCounts()
  const { user } = useAuth()

  const sections: NavSection[] = NAV_SECTIONS
    .map((section) => ({
      ...section,
      items: section.items.filter((item) => {
        const needs = pageNeeds(item.to)
        return !needs || hasPermission(user, needs.permission)
      }).map((item) => {
        const countKey = BADGE_ROUTE_MAP[item.to]
        return countKey ? { ...item, badge: counts[countKey] } : item
      }),
    }))
    .filter((section) => section.items.length > 0)

  return (
    <>
      {/* Desktop sidebar */}
      <aside
        className={[
          'hidden md:flex flex-col bg-wow-card border-r border-wow-accent/30 transition-all duration-300 ease-in-out',
          collapsed ? 'w-16' : 'w-64',
        ].join(' ')}
      >
        {/* Collapse toggle */}
        <div className="flex items-center justify-center border-b border-wow-accent/30 h-14 shrink-0 px-2">
          <button
            type="button"
            onClick={onToggleCollapse}
            className="p-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-wow-accent/50 transition-colors"
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            {collapsed ? <ChevronsRight size={18} /> : <ChevronsLeft size={18} />}
          </button>
        </div>

        <NavContent collapsed={collapsed} sections={sections} />
      </aside>

      {/* Mobile backdrop */}
      {mobileOpen && (
        <div
          className="fixed inset-0 bg-black/50 z-40 md:hidden"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}

      {/* Mobile drawer. Closed, it is only out of sight: the keyboard must not go through it */}
      <aside
        inert={!mobileOpen}
        className={[
          'fixed inset-y-0 left-0 z-50 w-64 bg-wow-card transform transition-transform duration-300 ease-in-out md:hidden flex flex-col',
          mobileOpen ? 'translate-x-0' : '-translate-x-full',
        ].join(' ')}
      >
        {/* Drawer header */}
        <div className="flex items-center justify-between px-4 h-14 shrink-0 border-b border-wow-accent/30">
          <span className="text-wow-gold font-bold text-lg tracking-tight">
            Infinity Boost
          </span>
          <button
            type="button"
            onClick={onCloseMobile}
            className="p-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-wow-accent/50 transition-colors"
            aria-label="Close navigation"
          >
            <X size={18} />
          </button>
        </div>

        <NavContent collapsed={false} onItemClick={onCloseMobile} sections={sections} />
        <PanelMenuEnd onClose={onCloseMobile} onStartGuide={onStartWalkthrough} />
      </aside>
    </>
  )
}

export default AdminSidebar
