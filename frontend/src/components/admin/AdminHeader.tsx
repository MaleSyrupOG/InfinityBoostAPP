import { useState, useRef, useEffect } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import { Menu, BookOpen } from 'lucide-react'
import { useAuth } from '../../context/AuthContext'
import NotificationBell from '../NotificationBell'
import { useOpenOrder } from '../../hooks/useOpenOrder'
import { runPageTitle } from '../../utils/raids'

const ROUTE_TITLES: Record<string, string> = {
  '/admin': 'Command Center',
  '/admin/orders': 'All Orders',
  '/admin/orders/import': 'Bulk Import',
  '/admin/orders/disputes': 'Disputes',
  '/admin/raids': 'Raid Runs',
  '/admin/payments/booster': 'Booster Payouts',
  '/admin/payments/advertiser': 'Advertiser Payouts',
  '/admin/payments/transactions': 'Transactions',
  '/admin/payments/receivers': 'Gold Receivers',
  '/admin/payments/rates': 'Rates & Rewards',
  '/admin/people/users': 'Users',
  '/admin/people/applications': 'Applications',
  '/admin/people/reviews': 'Reviews',
  '/admin/analytics/revenue': 'Revenue & Trends',
  '/admin/analytics/operations': 'Operations & SLA',
  '/admin/system/services': 'Services',
  '/admin/system/audit': 'Audit Log',
}

function deriveTitle(pathname: string): string {
  const segments = pathname.replace(/^\/admin\/?/, '').split('/').filter(Boolean)
  if (segments.length === 0) return 'Dashboard'
  if (segments[0] === 'raids') return runPageTitle(segments[1])
  return segments[segments.length - 1]
    .split('-')
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(' ')
}

interface AdminHeaderProps {
  onOpenMobile: () => void
  onStartWalkthrough?: () => void
}

function AdminHeader({ onOpenMobile, onStartWalkthrough }: AdminHeaderProps) {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const [isProfileOpen, setIsProfileOpen] = useState(false)
  const profileDropdownRef = useRef<HTMLDivElement>(null)
  const openOrder = useOpenOrder()

  const pageTitle = ROUTE_TITLES[pathname] ?? openOrder ?? deriveTitle(pathname)

  const handleLogout = () => {
    logout()
    navigate('/')
    setIsProfileOpen(false)
  }

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (profileDropdownRef.current && !profileDropdownRef.current.contains(event.target as Node)) {
        setIsProfileOpen(false)
      }
    }
    document.addEventListener('mousedown', handleClickOutside)
    return () => document.removeEventListener('mousedown', handleClickOutside)
  }, [])

  return (
    <header className="bg-wow-card/95 backdrop-blur-sm border-b border-midnight-purple/20 sticky top-0 z-40">
      <div className="relative flex items-center justify-between h-14 px-4">
        {/* Left: Logo */}
        <div className="flex items-center gap-3">
          <Link to="/" className="flex items-center gap-2">
            <img
              src="/logo.webp"
              alt="Infinity Boost"
              className="w-8 h-8"
            />
            <div className="hidden sm:flex items-center space-x-1">
              <span className="text-wow-gold text-lg font-bold">Infinity</span>
              <span className="text-midnight-ethereal text-lg font-bold">Boost</span>
            </div>
          </Link>
        </div>

        {/* Center: Nav links (desktop only) */}
        <nav className="hidden md:flex items-center space-x-6">
          <Link to="/" className="text-midnight-silver/80 hover:text-wow-gold transition-colors text-sm">
            Home
          </Link>
          <Link to="/services" className="text-midnight-silver/80 hover:text-wow-gold transition-colors text-sm">
            Services
          </Link>
          <span className="text-wow-gold text-sm font-medium">{pageTitle}</span>
        </nav>

        {/* Right: Profile dropdown (desktop) / Hamburger (mobile) */}
        <div className="flex items-center gap-3" data-walkthrough="header-profile">
          <NotificationBell />
          {/* Desktop profile section */}
          <div className="hidden md:flex items-center">
            <div className="relative" ref={profileDropdownRef}>
              <button
                onClick={() => setIsProfileOpen(!isProfileOpen)}
                className="flex items-center space-x-2 hover:opacity-80 transition-opacity"
              >
                {user?.discord_avatar && (
                  <img
                    src={user.discord_avatar}
                    alt={user.discord_username}
                    className="w-8 h-8 rounded-full ring-2 ring-midnight-purple/50"
                  />
                )}
                <span className="text-sm">{user?.discord_username}</span>
                <svg className={`w-4 h-4 transition-transform ${isProfileOpen ? 'rotate-180' : ''}`} fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
                </svg>
              </button>

              {isProfileOpen && (
                <div className="absolute right-0 mt-2 w-48 bg-wow-card border border-midnight-purple/30 rounded-lg shadow-xl py-2 z-50">
                  <Link
                    to="/dashboard"
                    onClick={() => setIsProfileOpen(false)}
                    className="flex items-center px-4 py-2 text-sm text-midnight-silver/80 hover:bg-midnight-purple/20 hover:text-wow-gold"
                  >
                    <span className="mr-2">📦</span> My Orders
                  </Link>
                  <Link
                    to="/lookup"
                    onClick={() => setIsProfileOpen(false)}
                    className="flex items-center px-4 py-2 text-sm text-midnight-silver/80 hover:bg-midnight-purple/20 hover:text-wow-gold"
                  >
                    <span className="mr-2">🔍</span> Order Lookup
                  </Link>
                  <Link
                    to="/disputes"
                    onClick={() => setIsProfileOpen(false)}
                    className="flex items-center px-4 py-2 text-sm text-midnight-silver/80 hover:bg-midnight-purple/20 hover:text-wow-gold"
                  >
                    <span className="mr-2">🎫</span> Disputes
                  </Link>
                  <Link
                    to="/settings"
                    onClick={() => setIsProfileOpen(false)}
                    className="flex items-center px-4 py-2 text-sm text-midnight-silver/80 hover:bg-midnight-purple/20 hover:text-wow-gold"
                  >
                    <span className="mr-2">⚙️</span> Settings
                  </Link>
                  <button
                    onClick={() => {
                      setIsProfileOpen(false)
                      onStartWalkthrough?.()
                    }}
                    className="flex items-center w-full px-4 py-2 text-sm text-midnight-silver/80 hover:bg-midnight-purple/20 hover:text-wow-gold"
                  >
                    <BookOpen size={14} className="mr-2" /> Help & Guide
                  </button>
                  <div className="border-t border-midnight-purple/30 my-2" />
                  <button
                    onClick={handleLogout}
                    className="flex items-center w-full px-4 py-2 text-sm text-red-400 hover:bg-red-500/10"
                  >
                    <span className="mr-2">🚪</span> Logout
                  </button>
                </div>
              )}
            </div>
          </div>

          {/* Mobile hamburger */}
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

export default AdminHeader
