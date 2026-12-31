import { useState } from 'react'
import { LogOut, Menu, Package, Scale, Settings, X } from 'lucide-react'
import { Link, NavLink, Outlet, useLocation, useNavigate, useSearchParams, type LinkProps } from 'react-router'
import { useAuth } from '../context/AuthContext'
import { WebSocketProvider } from '../context/WebSocketContext'
import Avatar from './Avatar'
import JoinDiscord from './JoinDiscord'
import LoginButton from './LoginButton'
import NotificationBell from './NotificationBell'
import { SessionUnread } from './NoSession'
import PersonMenu from './PersonMenu'
import ServerFirst from './ServerFirst'
import { InstallPrompt } from './InstallPrompt'
import { NotificationPrompt } from './NotificationPrompt'
import { useReferralCapture } from '../hooks/useReferral'
import { pagePath, PANELS } from '../utils/panels'
import { ROUTES } from '../constants'
import { hasRole } from '../services/api/auth'

/** The pages for everybody, in the header, in the menu of a phone and in the footer. The raid runs are in Services, with the raids. */
const PAGES = [
  { to: ROUTES.home, name: 'Home' }, { to: ROUTES.services, name: 'Services' }, { to: ROUTES.affiliate, name: 'Affiliate' }, { to: ROUTES.joinTeam, name: 'Join Team' },
]
const LEGAL = [{ to: ROUTES.terms, name: 'Terms of Service' }, { to: ROUTES.privacy, name: 'Privacy Policy' }, { to: ROUTES.legal, name: 'Legal Notice' }]
const MINE = [
  { to: ROUTES.dashboard, name: 'My Orders', Icon: Package }, { to: ROUTES.disputes, name: 'My Disputes', Icon: Scale }, { to: ROUTES.settings, name: 'Settings', Icon: Settings },
]
/** The page that is open is gold, as in the panels. */
const colour = ({ isActive }: { isActive: boolean }) => `transition-colors hover:text-wow-gold ${isActive ? 'text-wow-gold' : 'text-midnight-silver/80'}`
const inMenu = (state: { isActive: boolean }) => `flex items-center gap-3 min-h-[44px] ${colour(state)}`
/** What is sold has addresses of its own, and is in Services. */
const IN_SERVICES = /^\/(services|service|bundle|raids)(\/|$)/

/** One of PAGES, which is the one that is open in the pages of what it sells too. */
function PageLink({ to, name, look, ...rest }: { to: string; name: string; look: typeof colour } & Omit<LinkProps, 'to' | 'className'>) {
  const { pathname } = useLocation()
  const isActive = to === ROUTES.services ? IN_SERVICES.test(pathname) : pagePath(pathname) === pagePath(to)
  return <Link to={to} aria-current={isActive ? 'page' : undefined} className={look({ isActive })} {...rest}>{name}</Link>
}

function FooterLinks({ title, links }: { title: string; links: { to: string; name: string }[] }) {
  return (
    <div>
      <h4 className="text-white font-semibold text-sm mb-3">{title}</h4>
      <ul className="md:space-y-2">
        {links.map(({ to, name }) => (
          <li key={to}><Link to={to} className="inline-flex items-center max-md:min-h-[44px] text-midnight-silver/70 hover:text-wow-gold transition-colors text-sm">{name}</Link></li>
        ))}
      </ul>
    </div>
  )
}

function Layout() {
  const { user, isAuthenticated, isUnread, logout } = useAuth()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const { pathname } = useLocation()
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false)

  // Capture referral codes from URL (?ref=CODE)
  useReferralCapture()

  // Admin preview mode for restricted page
  const isPreviewingRestricted = searchParams.get('preview') === 'restricted' && hasRole(user, 'admin')

  const handleLogout = () => {
    logout()
    navigate('/')
  }

  const closeMobileMenu = () => setIsMobileMenuOpen(false)
  const panels = PANELS.filter(({ isFor }) => isFor(user))

  return (
    <WebSocketProvider>
    <div className="min-h-screen flex flex-col">
      {/* Header */}
      <header className="bg-black/50 backdrop-blur-md border-b border-midnight-purple/20 sticky top-0 z-40 shadow-lg shadow-midnight-purple/5">
        <div className="container mx-auto px-4">
          <div className="relative flex items-center justify-between h-16">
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

            {/* Desktop navigation. On a tablet its links do not fit next to the account, so they are in the menu of the phone */}
            <nav className="hidden lg:flex items-center space-x-4 xl:space-x-6 whitespace-nowrap">
              {PAGES.map((page) => <PageLink key={page.to} {...page} look={colour} />)}
              {/* There is only room for the first word of the name of a panel */}
              {panels.map(({ home, name }) => <NavLink key={home} to={home} className={colour}>{name.split(' ')[0]}</NavLink>)}
            </nav>

            <div className="flex items-center gap-2 md:gap-3 ml-auto lg:ml-0">
            {isAuthenticated && <NotificationBell />}

            {/* Desktop Auth & Profile */}
            <div className="hidden md:flex items-center space-x-4">
              {isAuthenticated ? (
                <PersonMenu nameClassName="lg:max-w-16 xl:max-w-none" />
              ) : !isUnread && (
                <LoginButton />
              )}
            </div>

            {/* Mobile Menu Button */}
            <button
              onClick={() => setIsMobileMenuOpen(!isMobileMenuOpen)}
              className="lg:hidden flex h-11 w-11 items-center justify-center text-gray-400 hover:text-white"
              aria-label="Toggle menu"
              aria-expanded={isMobileMenuOpen}
            >
              {isMobileMenuOpen ? <X size={24} aria-hidden="true" /> : <Menu size={24} aria-hidden="true" />}
            </button>
            </div>
          </div>
        </div>

        {/* Mobile Menu */}
        {isMobileMenuOpen && (
          <div className="lg:hidden bg-wow-card border-t border-midnight-purple/20">
            <nav className="container mx-auto px-4 py-4">
              {PAGES.map((page) => <PageLink key={page.to} {...page} look={inMenu} onClick={closeMobileMenu} />)}

              {/* From a tablet on, the header has all that is of the account */}
              {isAuthenticated && (
                <div className="md:hidden">
                  <p className="pt-3 mt-2 border-t border-midnight-purple/20 text-xs text-gray-400">My Account</p>
                  {MINE.map(({ to, name, Icon }) => (
                    <NavLink key={to} to={to} onClick={closeMobileMenu} className={inMenu}><Icon size={18} aria-hidden="true" /> {name}</NavLink>
                  ))}
                </div>
              )}

              {panels.length > 0 && (
                <>
                  <p className="pt-3 mt-2 border-t border-midnight-purple/20 text-xs text-gray-400">Staff</p>
                  {panels.map(({ home, name }) => <NavLink key={home} to={home} onClick={closeMobileMenu} className={inMenu}>{name}</NavLink>)}
                </>
              )}

              {/* Mobile Auth */}
              <div className="md:hidden pt-3 mt-3 border-t border-midnight-purple/20">
                {isAuthenticated ? (
                  <>
                    <div className="flex items-center space-x-2">
                      <Avatar src={user?.discord_avatar} name={user?.discord_username} />
                      <span className="text-sm min-w-0 break-words">{user?.discord_username}</span>
                    </div>
                    <button
                      type="button"
                      onClick={() => { handleLogout(); closeMobileMenu(); }}
                      className="flex w-full items-center gap-3 min-h-[44px] text-red-400 hover:text-red-300 transition-colors"
                    >
                      <LogOut size={18} aria-hidden="true" /> Sign Out
                    </button>
                  </>
                ) : !isUnread && (
                  <LoginButton className="w-full" onPress={closeMobileMenu} />
                )}
              </div>
            </nav>
          </div>
        )}
      </header>

      {/* Main Content */}
      <main className="flex-1">
        {isUnread && <SessionUnread />}
        {/* Show restricted page for authenticated non-guild members (admins bypass, or admin preview). Join Team says it in its own words */}
        {isAuthenticated && user && (isPreviewingRestricted || (!user.is_guild_member && !hasRole(user, 'admin') && pagePath(pathname) !== ROUTES.joinTeam)) ? (
          <div className="mx-auto max-w-xl px-4 py-24 text-center"><ServerFirst /></div>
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
            {/* Logo, and how one pays */}
            <div>
              <Link to="/" className="flex items-center gap-2 mb-3">
                <img src="/logo.webp" alt="Infinity Boost" className="w-8 h-8" />
                <div className="flex items-center space-x-1">
                  <span className="text-wow-gold text-lg font-bold">Infinity</span>
                  <span className="text-midnight-ethereal text-lg font-bold">Boost</span>
                </div>
              </Link>
              <p className="text-midnight-silver/70 text-sm">
                Professional WoW boosting services. Pay with in-game gold only.
              </p>
            </div>

            <FooterLinks title="Quick Links" links={PAGES} />
            <FooterLinks title="Legal" links={LEGAL} />

            <div>
              <h4 className="text-white font-semibold text-sm mb-3">Community</h4>
              <p className="text-midnight-silver/70 text-sm mb-3">Get help with your orders, read the news, and meet other players.</p>
              <JoinDiscord className="text-sm px-4 py-2" />
            </div>
          </div>

          {/* Bottom bar */}
          <div className="border-t border-midnight-purple/20 pt-6">
            <div className="flex flex-col sm:flex-row items-center justify-between gap-2 text-xs text-center sm:text-left text-midnight-silver/70">
              <p>&copy; {new Date().getFullYear()} Infinity Boost</p>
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
