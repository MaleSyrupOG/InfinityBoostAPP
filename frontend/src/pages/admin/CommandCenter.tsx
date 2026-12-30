import { formatGold } from '../../utils/format'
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
} from 'lucide-react'
import {
  ordersApi,
  adminApi,
  boosterApplicationsApi,
  operationsApi,
  boosterPaymentsApi,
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

  const { data: earningsData, isLoading: earningsLoading, isLoadingError: earningsFailed } = useQuery({
    queryKey: ['admin-booster-earnings'],
    queryFn: () => adminApi.getBoosterEarnings(),
    enabled: managesPayments,
    staleTime: 30_000,
  })
  const unpaidBoosters = (earningsData?.data?.booster_totals ?? [])
    .filter((b: { total_unpaid: number; pending_payout?: number }) => b.total_unpaid > 0 || (b.pending_payout ?? 0) > 0)

  const { data: appStatsData, isLoading: appsLoading, isLoadingError: appsFailed } = useQuery({
    queryKey: ['admin-application-stats'],
    queryFn: () => boosterApplicationsApi.getStats(),
    enabled: managesApplications,
    staleTime: 30_000,
  })

  const { data: slaActiveData, isLoading: slaLoading, isLoadingError: slaFailed } = useQuery({
    queryKey: ['sla-active', 'warning,critical,breached'],
    queryFn: () => operationsApi.getActiveSLA({ status_filter: 'warning,critical,breached' }),
    enabled: managesOrders,
    staleTime: 30_000,
  })
  const slaOrders = slaActiveData?.data?.orders ?? []
  const slaWarning = slaOrders.filter((o: any) => o.sla_status === 'warning').length
  const slaCritical = slaOrders.filter((o: any) => o.sla_status === 'critical').length
  const slaBreached = slaOrders.filter((o: any) => o.sla_status === 'breached').length

  const { data: payoutQueueData, isLoading: payoutLoading, isLoadingError: payoutFailed } = useQuery({
    queryKey: ['admin-payout-queue'],
    queryFn: () => boosterPaymentsApi.getPayoutQueue(),
    enabled: managesPayments,
    refetchInterval: 10000,
    staleTime: 30_000,
  })
  const payoutQueue = payoutQueueData?.data?.queue ?? []
  const totalUnpaidGold = payoutQueue.reduce((sum: number, b: any) => sum + (b.total_unpaid_gold || 0), 0)

  const { data: disputeStatsData, isLoading: disputesLoading, isLoadingError: disputesFailed } = useQuery({
    queryKey: QUERY_KEYS.disputeStats,
    queryFn: () => operationsApi.getDisputeStats(),
    enabled: managesOrders,
    staleTime: 30_000,
  })
  const disputeStats = disputeStatsData?.data ?? { total: 0, open: 0, resolved: 0, resolution_rate: 0 }

  // --- Helper: time since ---
  const timeSince = (dateStr: string) => {
    const diff = Date.now() - deadline(dateStr).getTime()
    const hours = Math.floor(diff / 3600000)
    if (hours < 1) return 'just now'
    if (hours < 24) return `${hours}h ago`
    return `${Math.floor(hours / 24)}d ago`
  }

  return (
    <div className="space-y-6">
      {/* Main action cards */}
      <div data-walkthrough="command-center" className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">

        {/* Pending Orders */}
        {managesOrders && <Link
          to="/admin/orders"
          className="block bg-yellow-400/10 border border-yellow-400/30 rounded-xl p-5 hover:scale-[1.02] transition-transform"
        >
          <div className="flex items-start justify-between">
            <div className="flex items-center gap-3">
              <div className="p-2 rounded-lg bg-yellow-400/10">
                <Package className="text-yellow-400" size={24} />
              </div>
              <div>
                <div className="text-sm text-gray-400 flex items-center gap-1">Pending Orders <HelpTooltip content="Orders awaiting payment confirmation. Click to view and process them." /></div>
                <div className={`text-3xl font-bold ${pendingOrders.length > 0 ? 'text-yellow-400' : 'text-gray-500'}`}>
                  <Count loading={ordersLoading} failed={ordersFailed} value={pendingOrders.length} />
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
                    {timeSince(o.created_at)}
                  </span>
                </div>
              ))}
            </div>
          )}
          <Clear loading={ordersLoading} failed={ordersFailed} value={pendingOrders.length} />
        </Link>}

        {/* Payment Queue */}
        {managesPayments && <Link
          to="/admin/payments/booster"
          className="block bg-red-400/10 border border-red-400/30 rounded-xl p-5 hover:scale-[1.02] transition-transform"
        >
          <div className="flex items-start justify-between">
            <div className="flex items-center gap-3">
              <div className="p-2 rounded-lg bg-red-400/10">
                <CreditCard className="text-red-400" size={24} />
              </div>
              <div>
                <div className="text-sm text-gray-400 flex items-center gap-1">Payment Queue <HelpTooltip content="Boosters with completed orders awaiting gold payout. Initiate payouts from this section." /></div>
                <div className={`text-3xl font-bold ${payoutQueue.length > 0 ? 'text-red-400' : 'text-gray-500'}`}>
                  <Count loading={payoutLoading} failed={payoutFailed} value={payoutQueue.length} />
                </div>
              </div>
            </div>
            <ArrowRight className="text-gray-500" size={20} />
          </div>
          {payoutQueue.length > 0 && (
            <div className="mt-3 space-y-1">
              <div className="text-xs text-gray-500">
                Ready to pay <span className="text-red-400 font-medium">{formatGold(totalUnpaidGold)}</span>
              </div>
              {payoutQueue.slice(0, 3).map((b) => (
                <div key={b.booster_id} className="flex items-center justify-between text-xs">
                  <span className="text-gray-300 truncate">{b.booster_name || 'Unknown'}</span>
                  <span className="text-red-400">{formatGold(b.total_unpaid_gold)}</span>
                </div>
              ))}
            </div>
          )}
          <Clear loading={payoutLoading} failed={payoutFailed} value={payoutQueue.length} says="No new payouts to initiate" />
        </Link>}

        {/* SLA Alerts */}
        {managesOrders && <Link
          to="/admin/analytics/operations"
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
                <div className={`text-3xl font-bold ${slaOrders.length > 0 ? (slaBreached > 0 ? 'text-red-400' : 'text-orange-400') : 'text-gray-500'}`}>
                  <Count loading={slaLoading} failed={slaFailed} value={slaOrders.length} />
                </div>
              </div>
            </div>
            <ArrowRight className="text-gray-500" size={20} />
          </div>
          {slaOrders.length > 0 && (
            <div className="mt-3 flex gap-3 text-xs">
              {slaWarning > 0 && (
                <span className="px-2 py-0.5 rounded bg-yellow-500/20 text-yellow-400">{slaWarning} warning</span>
              )}
              {slaCritical > 0 && (
                <span className="px-2 py-0.5 rounded bg-orange-500/20 text-orange-400">{slaCritical} critical</span>
              )}
              {slaBreached > 0 && (
                <span className="px-2 py-0.5 rounded bg-red-500/20 text-red-400">{slaBreached} breached</span>
              )}
            </div>
          )}
          <Clear loading={slaLoading} failed={slaFailed} value={slaOrders.length} />
        </Link>}

        {/* Active Disputes */}
        {managesOrders && <Link
          to={ROUTES.adminDisputes}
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
              {disputeStats.resolved} resolved ({disputeStats.resolution_rate}% rate)
            </div>
          )}
          <Clear loading={disputesLoading} failed={disputesFailed} value={disputeStats.open} />
        </Link>}

        {/* Unpaid Boosters */}
        {managesPayments && <Link
          to="/admin/payments/booster"
          className="block bg-amber-400/10 border border-amber-400/30 rounded-xl p-5 hover:scale-[1.02] transition-transform"
        >
          <div className="flex items-start justify-between">
            <div className="flex items-center gap-3">
              <div className="p-2 rounded-lg bg-amber-400/10">
                <Wallet className="text-amber-400" size={24} />
              </div>
              <div>
                <div className="text-sm text-gray-400 flex items-center gap-1">Unpaid Boosters <HelpTooltip content="Boosters who have completed work but haven't received gold yet." /></div>
                <div className={`text-3xl font-bold ${unpaidBoosters.length > 0 ? 'text-amber-400' : 'text-gray-500'}`}>
                  <Count loading={earningsLoading} failed={earningsFailed} value={unpaidBoosters.length} />
                </div>
              </div>
            </div>
            <ArrowRight className="text-gray-500" size={20} />
          </div>
          <div className="mt-2 text-xs text-gray-500">Boosters with outstanding earnings</div>
          <Clear loading={earningsLoading} failed={earningsFailed} value={unpaidBoosters.length} />
        </Link>}

        {/* Open Applications */}
        {managesApplications && <Link
          to="/admin/people/applications"
          className="block bg-blue-400/10 border border-blue-400/30 rounded-xl p-5 hover:scale-[1.02] transition-transform"
        >
          <div className="flex items-start justify-between">
            <div className="flex items-center gap-3">
              <div className="p-2 rounded-lg bg-blue-400/10">
                <FileText className="text-blue-400" size={24} />
              </div>
              <div>
                <div className="text-sm text-gray-400 flex items-center gap-1">Open Applications <HelpTooltip content="Booster and advertiser applications pending your review." /></div>
                <div className={`text-3xl font-bold ${(appStatsData?.data?.pending ?? 0) > 0 ? 'text-blue-400' : 'text-gray-500'}`}>
                  <Count loading={appsLoading} failed={appsFailed} value={appStatsData?.data?.pending ?? 0} />
                </div>
              </div>
            </div>
            <ArrowRight className="text-gray-500" size={20} />
          </div>
          <div className="mt-2 text-xs text-gray-500">Applications pending review</div>
          <Clear loading={appsLoading} failed={appsFailed} value={appStatsData?.data?.pending ?? 0} />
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
