import type { ReactNode } from 'react'
import PageTitle from '../../components/PageTitle'
import { counted, formatGold, formatPercent, timeAgo } from '../../utils/format'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import {
  Package,
  Wallet,
  FileText,
  AlertTriangle,
  ArrowRight,
  CheckCircle,
  Scale,
  CreditCard,
  type LucideIcon,
} from 'lucide-react'
import {
  ordersApi,
  adminApi,
  boosterApplicationsApi,
  advertiserApplicationsApi,
  operationsApi,
  type Order,
} from '../../services/api'
import { useAuth } from '../../context/AuthContext'
import { hasPermission } from '../../services/api/auth'
import AdminStatsBar from '../../components/admin/AdminStatsBar'
import HelpTooltip from '../../components/admin/shared/HelpTooltip'
import StatusBadge from '../../components/ui/StatusBadge'
import { QUERY_KEYS } from '../../constants/queryKeys'
import { ROUTES } from '../../constants/routes'
import { deadline } from '../booster/shared/RollCountdown'

interface Counted { loading: boolean; failed: boolean; value: number }

/** How many there are. A dash if it could not be read: a zero says that there is nothing to do. When only a refresh fails, the
 *  figures of before stay, as in the lists under them. */
function Count({ loading, failed, value }: Counted) {
  if (loading) return <div className="h-9 w-12 bg-wow-accent animate-pulse rounded" />
  return failed ? '—' : value
}

/** Under a card with nothing to do, or that could not know it. */
function Clear({ loading, failed, value, says = 'All clear' }: Counted & { says?: string }) {
  if (failed) return <div className="mt-2 text-xs text-red-400">Could not be loaded</div>
  if (loading || value > 0) return null
  return (
    <div className="mt-2 flex items-center gap-1 text-xs text-gray-400">
      <CheckCircle size={12} /><span>{says}</span>
    </div>
  )
}

/** The look of a card with something to do. */
const COLORS = {
  yellow: { box: 'bg-yellow-400/10 border-yellow-400/30', text: 'text-yellow-400' },
  amber: { box: 'bg-amber-400/10 border-amber-400/30', text: 'text-amber-400' },
  orange: { box: 'bg-orange-400/10 border-orange-400/30', text: 'text-orange-400' },
  red: { box: 'bg-red-500/10 border-red-500/40', text: 'text-red-400' },
  purple: { box: 'bg-purple-400/10 border-purple-400/30', text: 'text-purple-400' },
  blue: { box: 'bg-blue-400/10 border-blue-400/30', text: 'text-blue-400' },
}
/** And of one without anything: the one of every figure. */
const PLAIN = { box: 'bg-midnight-deep border-midnight-purple/30', text: 'text-gray-400' }

interface CardProps extends Counted {
  to: string
  icon: LucideIcon
  color: keyof typeof COLORS
  title: string
  help: string
  /** With nothing to do. */
  clear?: string
  children?: ReactNode
}

/** How many of something wait for an admin, and the way to them. It has its colour while there is one. */
function Card({ to, icon: Icon, color, title, help, clear, children, ...counted }: CardProps) {
  const { box, text } = counted.value > 0 ? COLORS[color] : PLAIN
  return (
    <Link to={to} className={`block border rounded-xl p-5 hover:scale-[1.02] transition-transform ${box}`}>
      <div className="flex items-start justify-between">
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-lg bg-white/5">
            <Icon className={text} size={24} />
          </div>
          <div>
            <div className="text-sm text-gray-400 flex items-center gap-1">{title} <HelpTooltip content={help} /></div>
            <div className={`text-3xl font-bold ${text}`}><Count {...counted} /></div>
          </div>
        </div>
        <ArrowRight className="text-gray-500" size={20} />
      </div>
      {children}
      <Clear {...counted} says={clear} />
    </Link>
  )
}

type Owed = Awaited<ReturnType<typeof adminApi.getOwed>>['data']['boosters']

/** The ones who wait for gold that nobody has sent. The payouts that somebody has started are in their page too. Gold that is owed has one colour. */
function OwedCard({ owed, ...card }: Omit<CardProps, 'value' | 'color' | 'clear' | 'children'> & { owed?: Owed }) {
  const waiting = owed?.waiting ?? [], started = owed?.started
  return (
    <Card {...card} color="amber" value={waiting.length} clear="Nobody waits for gold">
      {waiting.length > 0 && (
        <div className="mt-3 space-y-1">
          <div className="text-xs text-gray-400">
            Wait for <span className="text-amber-400 font-medium">{formatGold(waiting.reduce((sum, one) => sum + one.gold, 0))}</span>
          </div>
          {waiting.slice(0, 3).map((one) => (
            <div key={one.id} className="flex items-center justify-between gap-2 text-xs">
              <span className="text-gray-300 truncate">{one.name}</span>
              <span className="text-amber-400">{formatGold(one.gold)}</span>
            </div>
          ))}
        </div>
      )}
      {!!started?.payouts && <div className="mt-2 text-xs text-gray-400">{counted(started.payouts, 'payout')} started: {formatGold(started.gold)}</div>}
    </Card>
  )
}

/** The states of a time limit, from the one that needs somebody least. */
const LATE = ['warning', 'critical', 'breached'] as const

export default function CommandCenter() {
  // Each card is for whoever can open its page: the API refuses what it asks for to the rest.
  const { user } = useAuth()
  const managesOrders = hasPermission(user, 'MANAGE_ORDERS')
  const managesPayments = hasPermission(user, 'MANAGE_PAYMENTS')
  const managesApplications = hasPermission(user, 'MANAGE_RECRUITMENT')

  // --- Data queries ---
  const { data: pendingOrdersData, isLoading: ordersLoading, isLoadingError: ordersFailed } = useQuery({
    queryKey: ['admin-pending-orders'],
    queryFn: () => ordersApi.list({ status: 'pending' }),
    enabled: managesOrders,
    staleTime: 30_000,
  })
  const pendingOrders = pendingOrdersData?.data?.orders ?? []
  const pendingTotal = pendingOrdersData?.data?.total ?? 0  // the list only brings the first ones

  const { data: owedData, isLoading: owedLoading, isLoadingError: owedFailed } = useQuery({
    queryKey: QUERY_KEYS.owed,
    queryFn: () => adminApi.getOwed(),
    enabled: managesPayments,
    staleTime: 30_000,
  })
  const owed = owedData?.data

  const boosterApps = useQuery({
    queryKey: ['admin-application-stats'],
    queryFn: () => boosterApplicationsApi.getStats(),
    enabled: managesApplications,
    staleTime: 30_000,
  })
  const advertiserApps = useQuery({
    queryKey: QUERY_KEYS.adminAdvertiserApplicationStats,
    queryFn: () => advertiserApplicationsApi.getStats(),
    enabled: managesApplications,
    staleTime: 30_000,
  })
  // Without one of the two it is not known how many there are
  const appsLoading = boosterApps.isLoading || advertiserApps.isLoading, appsFailed = boosterApps.isLoadingError || advertiserApps.isLoadingError
  const toBoost = boosterApps.data?.data?.pending ?? 0, toSell = advertiserApps.data?.data?.pending ?? 0
  const applications = appsFailed ? 0 : toBoost + toSell

  const { data: slaActiveData, isLoading: slaLoading, isLoadingError: slaFailed } = useQuery({
    queryKey: ['sla-active', 'warning,critical,breached'],
    queryFn: () => operationsApi.getActiveSLA({ status_filter: 'warning,critical,breached' }),
    enabled: managesOrders,
    staleTime: 30_000,
  })
  const slaOrders = slaActiveData?.data?.total ?? 0
  const late = slaActiveData?.data?.by_status ?? {}

  const { data: disputeStatsData, isLoading: disputesLoading, isLoadingError: disputesFailed } = useQuery({
    queryKey: QUERY_KEYS.disputeStats,
    queryFn: () => operationsApi.getDisputeStats(),
    enabled: managesOrders,
    staleTime: 30_000,
  })
  const disputeStats = disputeStatsData?.data

  return (
    <div className="space-y-6">
      <PageTitle />

      {/* Main action cards */}
      <div data-walkthrough="command-center" className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">

        {managesOrders && (
          <Card
            to={`${ROUTES.adminOrders}?status=pending`} icon={Package} color="yellow" title="Pending Orders"
            help="Orders awaiting payment confirmation. Click to view and process them." loading={ordersLoading} failed={ordersFailed} value={pendingTotal}
          >
            {pendingOrders.length > 0 && (
              <div className="mt-3 space-y-1">
                {pendingOrders.slice(0, 3).map((o: Order) => (
                  <div key={o.id} className="flex items-center justify-between text-xs">
                    <span className="text-gray-300 truncate">{o.order_number}</span>
                    <span className={Date.now() - deadline(o.created_at).getTime() > 86400000 ? 'text-amber-400' : 'text-gray-400'}>
                      {timeAgo(o.created_at)}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </Card>
        )}

        {managesPayments && (
          <OwedCard
            to={ROUTES.adminPaymentsBooster} icon={Wallet} title="Unpaid Boosters"
            help="Boosters who finished an order and whose gold nobody has sent yet." loading={owedLoading} failed={owedFailed} owed={owed?.boosters}
          />
        )}

        {managesOrders && (
          <Card
            to={`${ROUTES.adminOrders}?sla=late`} icon={AlertTriangle} color={late.breached ? 'red' : 'orange'} title="Late Orders"
            help="Orders that are late, or about to be. The time limits are in Operations." loading={slaLoading} failed={slaFailed} value={slaOrders}
          >
            {slaOrders > 0 && (
              <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1">
                {LATE.filter((state) => late[state]).map((state) => (
                  <span key={state} className="inline-flex items-center gap-1.5 text-xs text-gray-300">{late[state]} <StatusBadge kind="sla" status={state} /></span>
                ))}
              </div>
            )}
          </Card>
        )}

        {managesOrders && (
          <Card
            to={`${ROUTES.adminDisputes}?status=unresolved`} icon={Scale} color="purple" title="Disputes Not Settled"
            help="Disputes that need an answer of an admin." loading={disputesLoading} failed={disputesFailed} value={disputeStats?.open ?? 0}
          >
            {!!disputeStats?.total && (
              <div className="mt-3 text-xs text-gray-400">
                {disputeStats.resolved} resolved, {formatPercent(disputeStats.resolution_rate ?? 0)} of all the disputes
              </div>
            )}
          </Card>
        )}

        {managesPayments && (
          <OwedCard
            to={ROUTES.adminPaymentsAdvertiser} icon={CreditCard} title="Unpaid Advertisers"
            help="Advertisers with completed orders whose commission nobody has sent yet." loading={owedLoading} failed={owedFailed} owed={owed?.advertisers}
          />
        )}

        {managesApplications && (
          <Card
            to={`${ROUTES.adminPeopleApplications}?boosters=pending&advertisers=pending${toSell > 0 && toBoost === 0 ? '&tab=advertisers' : ''}`}
            icon={FileText} color="blue" title="Open Applications" help="Booster and advertiser applications pending your review."
            loading={appsLoading} failed={appsFailed} value={applications}
          >
            {applications > 0 && <div className="mt-2 text-xs text-gray-400">{counted(toBoost, 'booster')} · {counted(toSell, 'advertiser')}</div>}
          </Card>
        )}

        {!managesOrders && !managesPayments && !managesApplications && (
          <p className="text-sm text-gray-400">
            Nothing here for the permissions of your account. What you can use is in the menu, and the owner of the website can give you more in Users.
          </p>
        )}

      </div>

      {managesOrders && <AdminStatsBar />}
    </div>
  )
}
