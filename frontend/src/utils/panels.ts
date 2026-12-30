import {
  Activity, ArrowLeftRight, BarChart3, CalendarDays, ClipboardCheck, CreditCard, Dice6, FileText, Gamepad2, HandCoins, KeyRound, LayoutDashboard,
  LayoutList, Package, Percent, PlusCircle, Scale, ScrollText, Settings, Shield, Star, Tag, TrendingUp, Upload, Users, Wallet, type LucideIcon,
} from 'lucide-react'
import { ROUTES } from '../constants/routes'
import { hasRole, type User } from '../services/api/auth'
import { parseDiscordRoles } from './discord'

export interface NavItem {
  label: string
  to: string
  icon: LucideIcon
  end?: boolean
  badge?: number
}

export interface NavSection {
  /** The home of the admins has none: it is called Command Center everywhere. */
  title?: string
  /** The page that is the section itself. Without one, the route opens the first page of the section that the account can use. */
  to?: string
  items: NavItem[]
  helpText?: string
}

/** The pages of each panel. The name of one is written here and nowhere else: its menu, its title, the tab and the route read it. */
export const ADMIN_PAGES: NavSection[] = [
  {
    items: [
      { label: 'Command Center', to: ROUTES.admin, icon: LayoutDashboard, end: true },
    ],
  },
  {
    title: 'Orders',
    to: ROUTES.adminOrders,
    helpText: 'View, assign, and manage all customer orders, settle their disputes, and schedule the raid runs.',
    items: [
      { label: 'All Orders', to: ROUTES.adminOrders, icon: Package, end: true },
      { label: 'Disputes', to: ROUTES.adminDisputes, icon: Scale },
      { label: 'Bulk Import', to: ROUTES.adminOrdersImport, icon: Upload },
      { label: 'Raid Runs', to: ROUTES.adminRaids, icon: CalendarDays },
    ],
  },
  {
    title: 'Payments',
    helpText: 'Process booster payouts and advertiser commissions, and set who receives the gold, the rates and the rewards.',
    items: [
      { label: 'Booster Payouts', to: ROUTES.adminPaymentsBooster, icon: Wallet },
      { label: 'Advertiser Payouts', to: ROUTES.adminPaymentsAdvertiser, icon: CreditCard },
      { label: 'Transactions', to: ROUTES.adminPaymentsTransactions, icon: ArrowLeftRight },
      { label: 'Gold Receivers', to: ROUTES.adminPaymentsReceivers, icon: HandCoins },
      { label: 'Rates & Rewards', to: ROUTES.adminPaymentsRates, icon: Percent },
    ],
  },
  {
    title: 'People',
    helpText: 'Manage users, answer the applications, and read the reviews.',
    items: [
      { label: 'Users', to: ROUTES.adminPeopleUsers, icon: Users },
      { label: 'Applications', to: ROUTES.adminPeopleApplications, icon: FileText },
      { label: 'Reviews', to: ROUTES.adminPeopleReviews, icon: Star },
    ],
  },
  {
    title: 'Analytics',
    helpText: 'Revenue trends, SLA monitoring, and operational metrics.',
    items: [
      { label: 'Revenue & Trends', to: ROUTES.adminAnalyticsRevenue, icon: TrendingUp },
      { label: 'Operations & SLA', to: ROUTES.adminAnalyticsOperations, icon: Activity },
    ],
  },
  {
    title: 'Catalog',
    helpText: 'Manage games, services, bundles, and flash sales.',
    items: [
      { label: 'Games', to: ROUTES.adminCatalogGames, icon: Gamepad2 },
      { label: 'Services', to: ROUTES.adminCatalogServices, icon: Settings },
      { label: 'Bundles & Sales', to: ROUTES.adminCatalogBundles, icon: Tag },
    ],
  },
  {
    title: 'System',
    helpText: 'Partners and audit logs.',
    items: [
      { label: 'Partners', to: ROUTES.adminSystemPartners, icon: KeyRound },
      { label: 'Audit Log', to: ROUTES.adminSystemAudit, icon: ScrollText },
    ],
  },
]

export const BOOSTER_PAGES: NavSection[] = [
  {
    title: 'Orders',
    items: [
      { label: 'Available Orders', to: ROUTES.boosterQueue, icon: LayoutList },
      { label: 'Rolling', to: ROUTES.boosterRolling, icon: Dice6 },
      { label: 'Assigned', to: ROUTES.boosterAssigned, icon: ClipboardCheck },
      { label: 'My Orders', to: ROUTES.boosterOrders, icon: Package },
      { label: 'Raid Runs', to: ROUTES.boosterRaids, icon: CalendarDays },
    ],
  },
  {
    title: 'Earnings',
    items: [
      { label: 'Earnings', to: ROUTES.boosterEarnings, icon: Wallet },
    ],
  },
  {
    title: 'Stats',
    items: [
      { label: 'Performance', to: ROUTES.boosterPerformance, icon: BarChart3 },
    ],
  },
]

export const ADVERTISER_PAGES: NavSection[] = [
  {
    title: 'Orders',
    items: [
      { label: 'My Orders', to: ROUTES.advertiserOrders, icon: Package },
      { label: 'Create Order', to: ROUTES.advertiserCreate, icon: PlusCircle },
    ],
  },
  {
    title: 'Earnings',
    items: [
      { label: 'Commissions', to: ROUTES.advertiserCommissions, icon: TrendingUp },
      { label: 'Tier Progress', to: ROUTES.advertiserTier, icon: Shield },
      { label: 'Payouts', to: ROUTES.advertiserEarnings, icon: Wallet },
    ],
  },
]

const EVERY_PAGE = [...ADMIN_PAGES, ...BOOSTER_PAGES, ...ADVERTISER_PAGES].flatMap(({ items }) => items)

/** An address as the lists have it. The router opens the same page with a bar at the end. */
export const pagePath = (pathname: string): string => pathname.replace(/\/+$/, '')

/** The name of the page of a panel that has this address. Undefined for the one of an order or of a run, which says its own number. */
export const pageName = (pathname: string): string | undefined => EVERY_PAGE.find(({ to }) => to === pagePath(pathname))?.label

/** Who can open each panel. An admin can open the three. */
export const PANELS: { name: string; home: string; isFor: (user: User | null) => boolean }[] = [
  { name: 'Booster Dashboard', home: ROUTES.booster, isFor: (user) => hasRole(user, 'booster') || hasRole(user, 'admin') },
  {
    name: 'Advertiser Dashboard', home: ROUTES.advertiser,
    isFor: (user) => hasRole(user, 'advertiser') || hasRole(user, 'admin') || parseDiscordRoles(user?.discord_roles).includes(import.meta.env.VITE_ADVERTISER_ROLE_ID),
  },
  { name: 'Admin Panel', home: ROUTES.admin, isFor: (user) => hasRole(user, 'admin') },
]

/** Whether somebody can open the panel that starts there. */
export const canOpenPanel = (user: User | null, home: string): boolean => PANELS.some((panel) => panel.home === home && panel.isFor(user))

/** The panels that somebody can go to from the one with this address, for the menus of a panel. */
export const otherPanels = (user: User | null, pathname: string) =>
  PANELS.filter(({ home, isFor }) => isFor(user) && pathname !== home && !pathname.startsWith(`${home}/`))
