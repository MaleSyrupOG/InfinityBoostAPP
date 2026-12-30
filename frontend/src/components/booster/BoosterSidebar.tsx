import { NavLink } from 'react-router'
import {
  BarChart3,
  CalendarDays,
  Dice6,
  LayoutList,
  Package,
  Wallet,
  ClipboardCheck,
  ChevronsLeft,
  ChevronsRight,
  X,
  type LucideIcon,
} from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import { crewApi, ordersApi } from '../../services/api'
import { QUERY_KEYS } from '../../constants/queryKeys'
import { useAuth } from '../../context/AuthContext'
import { hasRole } from '../../services/api/auth'
import PanelMenuEnd from '../PanelMenuEnd'

interface BoosterSidebarProps {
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
  badge?: number
}

interface NavSection {
  title: string
  items: NavItem[]
}

const NAV_SECTIONS: NavSection[] = [
  {
    title: 'ORDERS',
    items: [
      { label: 'Available Queue', to: '/booster/queue', icon: LayoutList },
      { label: 'Rolling', to: '/booster/rolling', icon: Dice6 },
      { label: 'Assigned', to: '/booster/assigned', icon: ClipboardCheck },
      { label: 'My Orders', to: '/booster/orders', icon: Package },
      { label: 'Raid Runs', to: '/booster/raids', icon: CalendarDays },
    ],
  },
  {
    title: 'EARNINGS',
    items: [
      { label: 'Earnings', to: '/booster/earnings', icon: Wallet },
    ],
  },
  {
    title: 'STATS',
    items: [
      { label: 'Performance', to: '/booster/performance', icon: BarChart3 },
    ],
  },
]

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
    <nav className="flex-1 overflow-y-auto py-2" data-lenis-prevent="true">
      {sections.map((section) => (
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

function BoosterSidebar({
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onCloseMobile,
}: BoosterSidebarProps) {
  const { isAuthenticated, user } = useAuth()
  const enabled = isAuthenticated && (hasRole(user, 'booster') || hasRole(user, 'admin'))

  const { data: rollingData } = useQuery({
    queryKey: ['rolling-orders'],
    queryFn: () => ordersApi.getActiveRolls(),
    enabled,
  })

  const { data: queueData } = useQuery({
    queryKey: ['orders', 'queue'],
    queryFn: () => ordersApi.getQueue(),
    enabled,
  })

  const { data: assignedData } = useQuery({
    queryKey: ['orders', 'assigned'],
    queryFn: () => ordersApi.getAssigned(),
    enabled,
  })

  const { data: raidsData } = useQuery({
    queryKey: QUERY_KEYS.boosterRaids,
    queryFn: () => crewApi.list(),
    enabled,
    refetchInterval: 30_000,
  })

  // Who waits for their answer, in the runs that they lead
  const waitingCount = (Array.isArray(raidsData?.data) ? raidsData.data : [])
    .reduce((sum, { is_leader, waiting }) => sum + (is_leader ? waiting ?? 0 : 0), 0)
  const rollingCount = rollingData?.data?.length ?? 0
  const queueCount = queueData?.data?.length ?? 0
  const assignedCount = assignedData?.data?.length ?? 0

  const sections: NavSection[] = NAV_SECTIONS.map((section) => ({
    ...section,
    items: section.items.map((item) => {
      if (item.to === '/booster/rolling') {
        return { ...item, badge: rollingCount }
      }
      if (item.to === '/booster/queue') {
        return { ...item, badge: queueCount }
      }
      if (item.to === '/booster/assigned') {
        return { ...item, badge: assignedCount }
      }
      if (item.to === '/booster/raids') {
        return { ...item, badge: waitingCount }
      }
      return item
    }),
  }))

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
        <PanelMenuEnd onClose={onCloseMobile} />
      </aside>
    </>
  )
}

export default BoosterSidebar
