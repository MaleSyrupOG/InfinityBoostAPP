import { Link } from 'react-router'
import { Menu } from 'lucide-react'
import { ROUTES } from '../constants/routes'
import NotificationBell from './NotificationBell'
import PersonMenu from './PersonMenu'

interface PanelHeaderProps {
  /** The first page of the panel, which its logo opens. */
  home: string
  onOpenMobile: () => void
  onStartGuide?: () => void
}

/** The header of the three panels. Each page says its own name, in its title. */
export default function PanelHeader({ home, onOpenMobile, onStartGuide }: PanelHeaderProps) {
  return (
    <header className="bg-wow-card/95 backdrop-blur-sm border-b border-midnight-purple/20 sticky top-0 z-40">
      <div className="relative flex items-center gap-4 lg:gap-6 h-14 px-4">
        <Link to={home} aria-label="Infinity Boost" className="flex items-center gap-2 shrink-0">
          <img src="/logo.webp" alt="" className="w-8 h-8" />
          {/* On a tablet the menu of the panel leaves no room for it next to the name of somebody */}
          <span className="hidden sm:flex md:hidden lg:flex items-center space-x-1 text-lg font-bold">
            <span className="text-wow-gold">Infinity</span>
            <span className="text-midnight-ethereal">Boost</span>
          </span>
        </Link>

        <Link to={ROUTES.home} className="shrink-0 whitespace-nowrap text-midnight-silver/80 hover:text-wow-gold transition-colors text-sm">
          View website
        </Link>

        {/* Their account. On a phone it is at the end of the menu */}
        <div className="flex items-center gap-3 ml-auto min-w-0" data-walkthrough="header-profile">
          <NotificationBell />
          <div className="hidden md:block min-w-0"><PersonMenu inPanel onStartGuide={onStartGuide} /></div>
          <button
            type="button"
            onClick={onOpenMobile}
            className="md:hidden p-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-wow-accent/50 transition-colors"
            aria-label="Open navigation"
            data-walkthrough="sidebar"
          >
            <Menu size={22} />
          </button>
        </div>
      </div>
    </header>
  )
}
