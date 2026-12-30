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
} from '../../services/api'
import { useAuth } from '../../context/AuthContext'
import { hasPermission } from '../../services/api/auth'
import AdminStatsBar from '../../components/admin/AdminStatsBar'
import HelpTooltip from '../../components/admin/shared/HelpTooltip'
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
    <div className="mt-2 flex items-center gap-1 text-xs text-green-500/70">
      <CheckCircle size={12} /><span>{says}</span>
    </div>
  )
}

type Owed = Awaited<ReturnType<typeof adminApi.getOwed>>['data']['boosters']

/** The ones who wait for gold that nobody has sent. The payouts that somebody has started are in their page too. */
function OwedCard({ to, icon: Icon, color, box, title, help, loading, failed, owed }: Omit<Counted, 'value'> & {
  to: string; icon: LucideIcon; color: string; box: string; title: string; help: string; owed?: Owed
}) {
  const waiting = owed?.waiting ?? [], started = owed?.started
  return (
    <Link to={to} className={`block border rounded-xl p-5 hover:scale-[1.02] transition-transform ${box}`}>
      <div className="flex items-start justify-between">
        <div className="flex items-center gap-3">
          <div className={`p-2 rounded-lg ${box.split(' ')[0]}`}>
            <Icon className={color} size={24} />
          </div>
          <div>
            <div className="text-sm text-gray-400 flex items-center gap-1">{title} <HelpTooltip content={help} /></div>
            <div className={`text-3xl font-bold ${waiting.length > 0 ? color : 'text-gray-500'}`}>
              <Count loading={loading} failed={failed} value={waiting.length} />
            </div>
          </div>
        </div>
        <ArrowRight className="text-gray-500" size={20} />
      </div>
      {waiting.length > 0 && (
        <div className="mt-3 space-y-1">
          <div className="text-xs text-gray-500">
            Wait for <span className={`${color} font-medium`}>{formatGold(waiting.reduce((sum, one) => sum + one.gold, 0))}</span>
          </div>
          {waiting.slice(0, 3).map((one) => (
            <div key={one.id} className="flex items-center justify-between gap-2 text-xs">
              <span className="text-gray-300 truncate">{one.name}</span>
              <span className={color}>{formatGold(one.gold)}</span>
            </div>
          ))}
        </div>
      )}
      <Clear loading={loading} failed={failed} value={waiting.length} says="Nobody waits for gold" />
      {!!started?.payouts && <div className="mt-2 text-xs text-gray-500">{counted(started.payouts, 'payout')} started: {formatGold(started.gold)}</div>}
    </Link>
  )
}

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
  const { warning: slaWarning = 0, critical: slaCritical = 0, breached: slaBreached = 0 } = slaActiveData?.data?.by_status ?? {}

  const { data: disputeStatsData, isLoading: disputesLoading, isLoadingError: disputesFailed } = useQuery({
    queryKey: QUERY_KEYS.disputeStats,
    queryFn: () => operationsApi.getDisputeStats(),
    enabled: managesOrders,
    staleTime: 30_000,
  })
  const disputeStats = disputeStatsData?.data ?? { total: 0, open: 0, resolved: 0, resolution_rate: 0 }

  return (
    <div className="space-y-6">
      <PageTitle />

      {/* Main action cards */}
      <div data-walkthrough="command-center" className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">

        {/* Pending Orders */}
        {managesOrders && <Link
          to={`${ROUTES.adminOrders}?status=pending`}
          className="block bg-yellow-400/10 border border-yellow-400/30 rounded-xl p-5 hover:scale-[1.02] transition-transform"
        >
          <div className="flex items-start justify-between">
            <div className="flex items-center gap-3">
              <div className="p-2 rounded-lg bg-yellow-400/10">
                <Package className="text-yellow-400" size={24} />
              </div>
              <div>
                <div className="text-sm text-gray-400 flex items-center gap-1">Pending Orders <HelpTooltip content="Orders awaiting payment confirmation. Click to view and process them." /></div>
                <div className={`text-3xl font-bold ${pendingTotal > 0 ? 'text-yellow-400' : 'text-gray-500'}`}>
                  <Count loading={ordersLoading} failed={ordersFailed} value={pendingTotal} />
                </div>
              </div>
            </div>
            <ArrowRight className="text-gray-500" size={20} />
          </div>
          {pendingOrders.length > 0 && (
            <div className="mt-3 space-y-1">
              {pendingOrders.slice(0, 3).map((o: any) => (
                <div key={o.id} className="flex items-center justify-between text-xs">
                  <span className="text-gray-300 truncate">{o.order_number}</span>
                  <span className={`text-gray-500 ${
                    Date.now() - deadline(o.created_at).getTime() > 86400000 ? 'text-amber-400' : ''
                  }`}>
                    {timeAgo(o.created_at)}
                  </span>
                </div>
              ))}
            </div>
          )}
          <Clear loading={ordersLoading} failed={ordersFailed} value={pendingTotal} />
        </Link>}

        {managesPayments && (
          <OwedCard
            to={ROUTES.adminPaymentsBooster} icon={Wallet} color="text-amber-400" box="bg-amber-400/10 border-amber-400/30" title="Unpaid Boosters"
            help="Boosters who finished an order and whose gold nobody has sent yet." loading={owedLoading} failed={owedFailed} owed={owed?.boosters}
          />
        )}

        {/* SLA Alerts */}
        {managesOrders && <Link
          to={`${ROUTES.adminOrders}?sla=late`}
          className={`block border rounded-xl p-5 hover:scale-[1.02] transition-transform ${
            slaBreached > 0
              ? 'bg-red-500/10 border-red-500/40 animate-pulse'
              : 'bg-orange-400/10 border-orange-400/30'
          }`}
        >
          <div className="flex items-start justify-between">
            <div className="flex items-center gap-3">
              <div className={`p-2 rounded-lg ${slaBreached > 0 ? 'bg-red-500/10' : 'bg-orange-400/10'}`}>
                <AlertTriangle className={slaBreached > 0 ? 'text-red-400' : 'text-orange-400'} size={24} />
              </div>
              <div>
                <div className="text-sm text-gray-400 flex items-center gap-1">SLA Alerts <HelpTooltip content="Orders at risk of missing their expected completion time. Red pulsing = breached SLA." /></div>
                <div className={`text-3xl font-bold ${slaOrders > 0 ? (slaBreached > 0 ? 'text-red-400' : 'text-orange-400') : 'text-gray-500'}`}>
                  <Count loading={slaLoading} failed={slaFailed} value={slaOrders} />
                </div>
              </div>
            </div>
            <ArrowRight className="text-gray-500" size={20} />
          </div>
          {slaOrders > 0 && (
            <div className="mt-3 flex flex-wrap gap-x-3 gap-y-1 text-xs">
              {slaWarning > 0 && (
                <span className="px-2 py-0.5 rounded whitespace-nowrap bg-yellow-500/20 text-yellow-400">{slaWarning} warning</span>
              )}
              {slaCritical > 0 && (
                <span className="px-2 py-0.5 rounded whitespace-nowrap bg-orange-500/20 text-orange-400">{slaCritical} critical</span>
              )}
              {slaBreached > 0 && (
                <span className="px-2 py-0.5 rounded whitespace-nowrap bg-red-500/20 text-red-400">{slaBreached} breached</span>
              )}
            </div>
          )}
          <Clear loading={slaLoading} failed={slaFailed} value={slaOrders} />
        </Link>}

        {/* Active Disputes */}
        {managesOrders && <Link
          to={`${ROUTES.adminDisputes}?status=unresolved`}
          className="block bg-purple-400/10 border border-purple-400/30 rounded-xl p-5 hover:scale-[1.02] transition-transform"
        >
          <div className="flex items-start justify-between">
            <div className="flex items-center gap-3">
              <div className="p-2 rounded-lg bg-purple-400/10">
                <Scale className="text-purple-400" size={24} />
              </div>
              <div>
                <div className="text-sm text-gray-400 flex items-center gap-1">Active Disputes <HelpTooltip content="Customer-opened disputes that need admin review and resolution." /></div>
                <div className={`text-3xl font-bold ${disputeStats.open > 0 ? 'text-purple-400' : 'text-gray-500'}`}>
                  <Count loading={disputesLoading} failed={disputesFailed} value={disputeStats.open} />
                </div>
              </div>
            </div>
            <ArrowRight className="text-gray-500" size={20} />
          </div>
          {disputeStats.total > 0 && (
            <div className="mt-3 text-xs text-gray-500">
              {disputeStats.resolved} resolved ({formatPercent(disputeStats.resolution_rate)} rate)
            </div>
          )}
          <Clear loading={disputesLoading} failed={disputesFailed} value={disputeStats.open} />
        </Link>}

        {managesPayments && (
          <OwedCard
            to={`${ROUTES.adminPaymentsAdvertiser}#payout-queue`} icon={CreditCard} color="text-red-400" box="bg-red-400/10 border-red-400/30" title="Unpaid Advertisers"
            help="Advertisers with completed orders whose commission nobody has sent yet." loading={owedLoading} failed={owedFailed} owed={owed?.advertisers}
          />
        )}

        {/* Open Applications */}
        {managesApplications && <Link
          to={`${ROUTES.adminPeopleApplications}?boosters=pending&advertisers=pending${toSell > 0 && toBoost === 0 ? '&tab=advertisers' : ''}`}
          className="block bg-blue-400/10 border border-blue-400/30 rounded-xl p-5 hover:scale-[1.02] transition-transform"
        >
          <div className="flex items-start justify-between">
            <div className="flex items-center gap-3">
              <div className="p-2 rounded-lg bg-blue-400/10">
                <FileText className="text-blue-400" size={24} />
              </div>
              <div>
                <div className="text-sm text-gray-400 flex items-center gap-1">Open Applications <HelpTooltip content="Booster and advertiser applications pending your review." /></div>
                <div className={`text-3xl font-bold ${applications > 0 ? 'text-blue-400' : 'text-gray-500'}`}>
                  <Count loading={appsLoading} failed={appsFailed} value={applications} />
                </div>
              </div>
            </div>
            <ArrowRight className="text-gray-500" size={20} />
          </div>
          {applications > 0 && <div className="mt-2 text-xs text-gray-500">{counted(toBoost, 'booster')} · {counted(toSell, 'advertiser')}</div>}
          <Clear loading={appsLoading} failed={appsFailed} value={applications} />
        </Link>}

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
