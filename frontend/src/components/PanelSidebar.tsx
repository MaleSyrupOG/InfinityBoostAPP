import { NavLink } from 'react-router'
import { ChevronsLeft, ChevronsRight, X } from 'lucide-react'
import type { NavSection } from '../utils/panels'
import HelpTooltip from './admin/shared/HelpTooltip'
import PanelMenuEnd from './PanelMenuEnd'

/** What PanelLayout gives to the menu of each panel. */
export interface PanelMenuProps {
  collapsed: boolean
  onToggleCollapse: () => void
  mobileOpen: boolean
  onCloseMobile: () => void
  onStartGuide?: () => void
}

interface PanelSidebarProps extends PanelMenuProps {
  pages: NavSection[]
  /** How many things wait in a page, by its address. */
  badges: Record<string, number>
}

function Badge({ count, collapsed }: { count: number; collapsed: boolean }) {
  if (count <= 0) return null

  const label = count > 99 ? '99+' : String(count)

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
  pages,
  badges,
  collapsed,
  onItemClick,
}: Pick<PanelSidebarProps, 'pages' | 'badges'> & { collapsed: boolean; onItemClick?: () => void }) {
  return (
    <nav className="flex-1 overflow-y-auto py-2" data-lenis-prevent="true" data-walkthrough="sidebar">
      {pages.map((section) => (
        <div key={section.items[0].to}>
          {!collapsed && section.title && (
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
                    {collapsed && <Badge count={badges[item.to] ?? 0} collapsed />}
                  </span>
                  {!collapsed && <span>{item.label}</span>}
                  {!collapsed && <Badge count={badges[item.to] ?? 0} collapsed={false} />}
                </>
              )}
            </NavLink>
          ))}
        </div>
      ))}
    </nav>
  )
}

/** The menu of the three panels: at the side of a computer, and over the page of a phone. */
export default function PanelSidebar({ pages, badges, collapsed, onToggleCollapse, mobileOpen, onCloseMobile, onStartGuide }: PanelSidebarProps) {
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

        <NavContent pages={pages} badges={badges} collapsed={collapsed} />
      </aside>

      {/* Mobile backdrop */}
      {mobileOpen && (
        <div
          className="fixed inset-0 bg-black/50 z-40 md:hidden"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}

      {/* Mobile drawer. Closed, it is only out of sight: the keyboard must not go through it. It is over the pop-ups too: the one of an order
          that waits for a booster would cover the page where they answer */}
      <aside
        inert={!mobileOpen}
        className={[
          'fixed inset-y-0 left-0 z-[1000000000] w-64 bg-wow-card transform transition-transform duration-300 ease-in-out md:hidden flex flex-col',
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

        <NavContent pages={pages} badges={badges} collapsed={false} onItemClick={onCloseMobile} />
        <PanelMenuEnd onClose={onCloseMobile} onStartGuide={onStartGuide} />
      </aside>
    </>
  )
}
