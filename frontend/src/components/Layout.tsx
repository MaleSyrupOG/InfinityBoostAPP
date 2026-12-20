import { useState, useRef, useEffect } from 'react'
import { Link, Outlet, useNavigate, useSearchParams } from 'react-router'
import { toast } from 'sonner'
import { useAuth } from '../context/AuthContext'
import { WebSocketProvider } from '../context/WebSocketContext'
import NotificationBell from './NotificationBell'
import { InstallPrompt } from './InstallPrompt'
import { NotificationPrompt } from './NotificationPrompt'
import { useReferralCapture } from '../hooks/useReferral'
import { parseDiscordRoles } from '../utils/discord'
import { DISCORD_INVITE_URL } from '../constants'
import { buildOAuthState } from '../utils/security'
import { hasRole } from '../services/api/auth'

const DISCORD_CLIENT_ID = import.meta.env.VITE_DISCORD_CLIENT_ID || ''
const localDemo = import.meta.env.VITE_LOCAL_DEMO === 'true'
const isLoginConfigured = localDemo || Boolean(DISCORD_CLIENT_ID)
if (!isLoginConfigured && !import.meta.env.DEV) {
  // Fail loud in browser console rather than silently sending an empty
  // client_id to Discord (which produced "invalid OAuth2 redirect" 400s).
  // eslint-disable-next-line no-console
  console.error(
    '[config] VITE_DISCORD_CLIENT_ID is not set — login button will be disabled. ' +
    'Set it in the build env to enable Discord OAuth.'
  )
}
const getDiscordRedirectUri = () => {
  if (import.meta.env.VITE_DISCORD_REDIRECT_URI) {
    return import.meta.env.VITE_DISCORD_REDIRECT_URI
  }
  return `${window.location.origin}/auth/callback`
}

function Layout() {
  const { user, isAuthenticated, logout } = useAuth()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false)
  const [isProfileOpen, setIsProfileOpen] = useState(false)
  const profileDropdownRef = useRef<HTMLDivElement>(null)

  // Capture referral codes from URL (?ref=CODE)
  useReferralCapture()

  // Admin preview mode for restricted page
  const isPreviewingRestricted = searchParams.get('preview') === 'restricted' && hasRole(user, 'admin')

  const handleLogin = async () => {
    if (localDemo) {
      window.location.assign('/local/')
      return
    }
    if (!isLoginConfigured) {
      toast.error('Login is not configured for this build. Please contact an admin.')
      return
    }
    try {
      const state = await buildOAuthState('/dashboard')
      const params = new URLSearchParams({
        client_id: DISCORD_CLIENT_ID,
        redirect_uri: getDiscordRedirectUri(),
        response_type: 'code',
        scope: 'identify',
        state,
      })
      window.location.href = `https://discord.com/api/oauth2/authorize?${params}`
    } catch {
      toast.error('Unable to connect to authentication service. Please try again.')
    }
  }

  const handleLogout = () => {
    logout()
    navigate('/')
    setIsProfileOpen(false)
  }

  const closeMobileMenu = () => setIsMobileMenuOpen(false)

  // Close profile dropdown when clicking outside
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
    <WebSocketProvider>
    <div className="min-h-screen flex flex-col">
      {/* Header */}
      <header className="bg-black/50 backdrop-blur-md border-b border-midnight-purple/20 sticky top-0 z-40 shadow-lg shadow-midnight-purple/5">
        <div className="container mx-auto px-4">
          <div className="flex items-center justify-between h-16">
            {/* Logo */}
            <div className="flex items-center gap-3">
              <Link to="/" className="flex items-center gap-2">
                <img
                  src="/logo.webp"
                  alt="Infinity Boost"
                  className="w-8 h-8 sm:w-10 sm:h-10 transition-transform duration-500 hover:rotate-[360deg]"
                />
                <div className="flex items-center space-x-1">
                  <span className="text-wow-gold text-xl sm:text-2xl font-bold">Infinity</span>
                  <span className="text-midnight-ethereal text-xl sm:text-2xl font-bold">Boost</span>
                </div>
              </Link>
            </div>

            {/* Desktop Navigation - Compact */}
            <nav className="hidden md:flex items-center space-x-6">
              <Link to="/" className="text-midnight-silver/80 hover:text-wow-gold transition-colors">
                Home
              </Link>
              <Link to="/services" className="text-midnight-silver/80 hover:text-wow-gold transition-colors">
                Services
              </Link>
              <Link to="/affiliate" className="text-midnight-silver/80 hover:text-wow-gold transition-colors">
                Affiliate
              </Link>
              <Link to="/join-team" className="text-midnight-silver/80 hover:text-wow-gold transition-colors">
                Join Team
              </Link>
              {(hasRole(user, 'booster') || hasRole(user, 'admin') || parseDiscordRoles(user?.discord_roles).includes(import.meta.env.VITE_BOOSTER_ROLE_ID)) && (
                <Link to="/booster" className="text-midnight-silver/80 hover:text-wow-gold transition-colors">
                  Booster
                </Link>
              )}
              {(hasRole(user, 'advertiser') || hasRole(user, 'admin') || parseDiscordRoles(user?.discord_roles).includes(import.meta.env.VITE_ADVERTISER_ROLE_ID)) && (
                <Link to="/advertiser" className="text-midnight-silver/80 hover:text-wow-gold transition-colors">
                  Advertiser
                </Link>
              )}
              {hasRole(user, 'admin') && (
                <Link to="/admin" className="text-midnight-silver/80 hover:text-wow-gold transition-colors">
                  Admin
                </Link>
              )}
            </nav>

            {/* Desktop Auth & Profile */}
            <div className="hidden md:flex items-center space-x-4">
              {isAuthenticated ? (
                <div className="flex items-center space-x-3">
                  <NotificationBell />
                  {/* Profile Dropdown */}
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

                    {/* Dropdown Menu */}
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
              ) : (
                <button onClick={handleLogin} className="btn-primary flex items-center space-x-2">
                  <svg className="w-5 h-5" viewBox="0 0 24 24" fill="currentColor">
                    <path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028c.462-.63.874-1.295 1.226-1.994a.076.076 0 0 0-.041-.106 13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.928 1.793 8.18 1.793 12.062 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.892.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.03z" />
                  </svg>
                  <span>Login with Discord</span>
                </button>
              )}
            </div>

            {/* Mobile Menu Button */}
            <button
              onClick={() => setIsMobileMenuOpen(!isMobileMenuOpen)}
              className="md:hidden p-2 text-gray-400 hover:text-white"
              aria-label="Toggle menu"
            >
              {isMobileMenuOpen ? (
                <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                </svg>
              ) : (
                <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 6h16M4 12h16M4 18h16" />
                </svg>
              )}
            </button>
          </div>
        </div>

        {/* Mobile Menu */}
        {isMobileMenuOpen && (
          <div className="md:hidden bg-wow-card border-t border-midnight-purple/20">
            <nav className="container mx-auto px-4 py-4 space-y-1">
              {/* Main Links */}
              <Link to="/" onClick={closeMobileMenu} className="block py-2 text-midnight-silver/80 hover:text-wow-gold transition-colors">
                Home
              </Link>
              <Link to="/services" onClick={closeMobileMenu} className="block py-2 text-midnight-silver/80 hover:text-wow-gold transition-colors">
                Services
              </Link>
              <Link to="/affiliate" onClick={closeMobileMenu} className="block py-2 text-midnight-silver/80 hover:text-wow-gold transition-colors">
                Affiliate
              </Link>
              <Link to="/join-team" onClick={closeMobileMenu} className="block py-2 text-midnight-silver/80 hover:text-wow-gold transition-colors">
                Join Team
              </Link>

              {/* Personal section (when logged in) */}
              {isAuthenticated && (
                <>
                  <div className="pt-2 mt-2 border-t border-midnight-purple/20">
                    <span className="text-xs text-gray-500 uppercase tracking-wider">My Account</span>
                  </div>
                  <Link to="/dashboard" onClick={closeMobileMenu} className="block py-2 text-midnight-silver/80 hover:text-wow-gold transition-colors">
                    📦 My Orders
                  </Link>
                  <Link to="/lookup" onClick={closeMobileMenu} className="block py-2 text-midnight-silver/80 hover:text-wow-gold transition-colors">
                    🔍 Order Lookup
                  </Link>
                  <Link to="/disputes" onClick={closeMobileMenu} className="block py-2 text-midnight-silver/80 hover:text-wow-gold transition-colors">
                    🎫 Disputes
                  </Link>
                  <Link to="/settings" onClick={closeMobileMenu} className="block py-2 text-midnight-silver/80 hover:text-wow-gold transition-colors">
                    ⚙️ Settings
                  </Link>
                </>
              )}

              {/* Staff Links */}
              {(hasRole(user, 'booster') || hasRole(user, 'advertiser') || hasRole(user, 'admin')) && (
                <>
                  <div className="pt-2 mt-2 border-t border-midnight-purple/20">
                    <span className="text-xs text-gray-500 uppercase tracking-wider">Staff</span>
                  </div>
                  {(hasRole(user, 'booster') || hasRole(user, 'admin') || parseDiscordRoles(user?.discord_roles).includes(import.meta.env.VITE_BOOSTER_ROLE_ID)) && (
                    <Link to="/booster" onClick={closeMobileMenu} className="block py-2 text-midnight-silver/80 hover:text-wow-gold transition-colors">
                      Booster Dashboard
                    </Link>
                  )}
                  {(hasRole(user, 'advertiser') || hasRole(user, 'admin') || parseDiscordRoles(user?.discord_roles).includes(import.meta.env.VITE_ADVERTISER_ROLE_ID)) && (
                    <Link to="/advertiser" onClick={closeMobileMenu} className="block py-2 text-midnight-silver/80 hover:text-wow-gold transition-colors">
                      Advertiser Dashboard
                    </Link>
                  )}
                  {hasRole(user, 'admin') && (
                    <Link to="/admin" onClick={closeMobileMenu} className="block py-2 text-midnight-silver/80 hover:text-wow-gold transition-colors">
                      Admin Panel
                    </Link>
                  )}
                </>
              )}

              {/* Mobile Auth */}
              <div className="pt-3 mt-3 border-t border-midnight-purple/20">
                {isAuthenticated ? (
                  <div className="space-y-3">
                    <div className="flex items-center space-x-2">
                      {user?.discord_avatar && (
                        <img
                          src={user.discord_avatar}
                          alt={user.discord_username}
                          className="w-8 h-8 rounded-full"
                        />
                      )}
                      <span className="text-sm">{user?.discord_username}</span>
                    </div>
                    <button
                      onClick={() => { handleLogout(); closeMobileMenu(); }}
                      className="text-sm text-red-400 hover:text-red-300 transition-colors"
                    >
                      🚪 Logout
                    </button>
                  </div>
                ) : (
                  <button onClick={() => { handleLogin(); closeMobileMenu(); }} className="btn-primary flex items-center space-x-2 w-full justify-center">
                    <svg className="w-5 h-5" viewBox="0 0 24 24" fill="currentColor">
                      <path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028c.462-.63.874-1.295 1.226-1.994a.076.076 0 0 0-.041-.106 13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.928 1.793 8.18 1.793 12.062 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.892.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.03z" />
                    </svg>
                    <span>Login with Discord</span>
                  </button>
                )}
              </div>
            </nav>
          </div>
        )}
      </header>

      {/* Main Content */}
      <main className="flex-1">
        {/* Show restricted page for authenticated non-guild members (admins bypass, or admin preview) */}
        {isAuthenticated && user && (isPreviewingRestricted || (!user.is_guild_member && !hasRole(user, 'admin'))) ? (
          <div className="container mx-auto px-4 py-16">
            <div className="max-w-2xl mx-auto text-center">
              <div className="bg-wow-card border border-yellow-500/30 rounded-lg p-8">
                <div className="text-6xl mb-6">🔒</div>
                <h1 className="text-2xl font-bold text-wow-gold mb-4">
                  Discord Membership Required
                </h1>
                <p className="text-gray-400 mb-6">
                  To use Infinity Boost services, you must be a member of our Discord server.
                  Join our community to access all features and place orders.
                </p>
                <div className="space-y-4">
                  <a
                    href={DISCORD_INVITE_URL}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="btn-primary inline-flex items-center gap-2"
                  >
                    <svg className="w-5 h-5" viewBox="0 0 24 24" fill="currentColor">
                      <path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028c.462-.63.874-1.295 1.226-1.994a.076.076 0 0 0-.041-.106 13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.928 1.793 8.18 1.793 12.062 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.892.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.03z" />
                    </svg>
                    Join Our Discord
                  </a>
                  <p className="text-sm text-gray-500">
                    After joining, please log out and log back in to refresh your membership status.
                  </p>
                  <button
                    onClick={handleLogout}
                    className="text-sm text-gray-400 hover:text-white transition-colors"
                  >
                    Logout to refresh
                  </button>
                </div>
              </div>
            </div>
          </div>
        ) : (
          <Outlet />
        )}
      </main>

      {/* Footer */}
      <footer className="relative border-t border-midnight-purple/20 pt-8 pb-5" style={{ background: 'linear-gradient(180deg, #0c0b1a 0%, #080812 100%)' }}>
        {/* Gradient top-border accent */}
        <div className="absolute top-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-midnight-purple to-transparent" />
        <div className="container mx-auto px-4">
          {/* 4-column grid */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-8 mb-8">
            {/* Column 1: Logo + tagline */}
            <div>
              <Link to="/" className="flex items-center gap-2 mb-3">
                <img src="/logo.webp" alt="Infinity Boost" className="w-8 h-8" />
                <div className="flex items-center space-x-1">
                  <span className="text-wow-gold text-lg font-bold">Infinity</span>
                  <span className="text-midnight-ethereal text-lg font-bold">Boost</span>
                </div>
              </Link>
              <p className="text-midnight-silver/60 text-sm mb-4">
                Professional WoW boosting services. Pay with in-game gold only.
              </p>
              <a
                href={DISCORD_INVITE_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-2 text-midnight-silver/60 hover:text-wow-gold transition-colors text-sm"
              >
                <svg className="w-4 h-4" fill="currentColor" viewBox="0 0 24 24">
                  <path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028c.462-.63.874-1.295 1.226-1.994a.076.076 0 0 0-.041-.106 13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.928 1.793 8.18 1.793 12.062 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.892.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.03z" />
                </svg>
                Join our Discord
              </a>
            </div>

            {/* Column 2: Quick Links */}
            <div>
              <h4 className="text-white font-semibold text-sm mb-3">Quick Links</h4>
              <ul className="space-y-2">
                <li><Link to="/" className="text-midnight-silver/60 hover:text-wow-gold transition-colors text-sm">Home</Link></li>
                <li><Link to="/services" className="text-midnight-silver/60 hover:text-wow-gold transition-colors text-sm">Services</Link></li>
                <li><Link to="/affiliate" className="text-midnight-silver/60 hover:text-wow-gold transition-colors text-sm">Affiliate</Link></li>
                <li><Link to="/join-team" className="text-midnight-silver/60 hover:text-wow-gold transition-colors text-sm">Join Team</Link></li>
              </ul>
            </div>

            {/* Column 3: Legal */}
            <div>
              <h4 className="text-white font-semibold text-sm mb-3">Legal</h4>
              <ul className="space-y-2">
                <li><Link to="/terms" className="text-midnight-silver/60 hover:text-wow-gold transition-colors text-sm">Terms of Service</Link></li>
                <li><Link to="/privacy" className="text-midnight-silver/60 hover:text-wow-gold transition-colors text-sm">Privacy Policy</Link></li>
                <li><Link to="/legal" className="text-midnight-silver/60 hover:text-wow-gold transition-colors text-sm">Legal Notice</Link></li>
              </ul>
            </div>

            {/* Column 4: Community */}
            <div>
              <h4 className="text-white font-semibold text-sm mb-3">Community</h4>
              <p className="text-midnight-silver/60 text-sm mb-3">
                Join our Discord server for support, updates, and to connect with other players.
              </p>
              <a
                href={DISCORD_INVITE_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="btn-secondary text-xs px-4 py-2 inline-flex items-center gap-1.5"
              >
                <svg className="w-4 h-4" fill="currentColor" viewBox="0 0 24 24">
                  <path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028c.462-.63.874-1.295 1.226-1.994a.076.076 0 0 0-.041-.106 13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.928 1.793 8.18 1.793 12.062 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.892.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.03z" />
                </svg>
                Discord Server
              </a>
            </div>
          </div>

          {/* Bottom bar */}
          <div className="border-t border-midnight-purple/20 pt-6">
            <div className="flex flex-col sm:flex-row items-center justify-between gap-2 text-xs text-midnight-silver/50">
              <p>&copy; 2026 Infinity Boost. All services are paid with in-game currency only.</p>
              <p>World of Warcraft and Blizzard Entertainment are trademarks of Blizzard Entertainment, Inc.</p>
            </div>
          </div>
        </div>
      </footer>

      {/* PWA Install Prompt */}
      <InstallPrompt />

      {/* Push Notification Prompt */}
      <NotificationPrompt />
    </div>
    </WebSocketProvider>
  )
}

export default Layout
