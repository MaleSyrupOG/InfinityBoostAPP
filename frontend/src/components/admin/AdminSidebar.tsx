import { NavLink } from 'react-router'
import {
  LayoutDashboard,
  BarChart3,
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
  Webhook,
  ScrollText,
  ChevronsLeft,
  ChevronsRight,
  X,
  type LucideIcon,
} from 'lucide-react'

interface AdminSidebarProps {
  collapsed: boolean
  onToggleCollapse: () => void
  mobileOpen: boolean
  onCloseMobile: () => void
}

interface NavItem {
  label: string
  to: string
  icon: LucideIcon
  end?: boolean
}

interface NavSection {
  title: string
  items: NavItem[]
}

const NAV_SECTIONS: NavSection[] = [
  {
    title: 'DASHBOARD',
    items: [
      { label: 'Command Center', to: '/admin', icon: LayoutDashboard, end: true },
      { label: 'Stats Overview', to: '/admin/stats', icon: BarChart3 },
    ],
  },
  {
    title: 'ORDERS',
    items: [
      { label: 'All Orders', to: '/admin/orders', icon: Package, end: true },
      { label: 'Bulk Import', to: '/admin/orders/import', icon: Upload },
    ],
  },
  {
    title: 'PAYMENTS',
    items: [
      { label: 'Booster Pays', to: '/admin/payments/booster', icon: Wallet },
      { label: 'Advertiser Pays', to: '/admin/payments/advertiser', icon: CreditCard },
      { label: 'Transactions', to: '/admin/payments/transactions', icon: ArrowLeftRight },
    ],
  },
  {
    title: 'PEOPLE',
    items: [
      { label: 'Users', to: '/admin/people/users', icon: Users },
      { label: 'Applications', to: '/admin/people/applications', icon: FileText },
      { label: 'Reviews', to: '/admin/people/reviews', icon: Star },
    ],
  },
  {
    title: 'ANALYTICS',
    items: [
      { label: 'Revenue & Trends', to: '/admin/analytics/revenue', icon: TrendingUp },
      { label: 'Operations & SLA', to: '/admin/analytics/operations', icon: Activity },
    ],
  },
  {
    title: 'SYSTEM',
    items: [
      { label: 'Services', to: '/admin/system/services', icon: Settings },
      { label: 'Webhooks', to: '/admin/system/webhooks', icon: Webhook },
      { label: 'Audit Log', to: '/admin/system/audit', icon: ScrollText },
    ],
  },
]

function NavContent({
  collapsed,
  onItemClick,
}: {
  collapsed: boolean
  onItemClick?: () => void
}) {
  return (
    <nav className="flex-1 overflow-y-auto py-2">
      {NAV_SECTIONS.map((section) => (
        <div key={section.title}>
          {!collapsed && (
            <div className="text-[10px] uppercase tracking-wider text-gray-500 font-semibold px-4 mt-4 mb-1">
              {section.title}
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
                  <span title={collapsed ? item.label : undefined}>
                    <item.icon size={18} />
                  </span>
                  {!collapsed && <span>{item.label}</span>}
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
}: AdminSidebarProps) {
  return (
    <>
      {/* Desktop sidebar */}
      <aside
        className={[
          'hidden md:flex flex-col bg-wow-card border-r border-wow-accent/30 transition-all duration-300 ease-in-out',
          collapsed ? 'w-16' : 'w-64',
        ].join(' ')}
      >
        {/* Logo area */}
        <div
          className={[
            'flex items-center border-b border-wow-accent/30 h-14 shrink-0',
            collapsed ? 'justify-center px-2' : 'justify-between px-4',
          ].join(' ')}
        >
          {!collapsed && (
            <span className="text-wow-gold font-bold text-lg tracking-tight">
              Infinity Boost
            </span>
          )}
          <button
            type="button"
            onClick={onToggleCollapse}
            className="p-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-wow-accent/50 transition-colors"
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            {collapsed ? <ChevronsRight size={18} /> : <ChevronsLeft size={18} />}
          </button>
        </div>

        <NavContent collapsed={collapsed} />
      </aside>

      {/* Mobile backdrop */}
      {mobileOpen && (
        <div
          className="fixed inset-0 bg-black/50 z-40 md:hidden"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}

      {/* Mobile drawer */}
      <aside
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

        <NavContent collapsed={false} onItemClick={onCloseMobile} />
      </aside>
    </>
  )
}

export default AdminSidebar
