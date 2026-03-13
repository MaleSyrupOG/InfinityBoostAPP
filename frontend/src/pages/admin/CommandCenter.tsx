import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import {
  Package,
  Wallet,
  FileText,
  AlertTriangle,
  ArrowRight,
  CheckCircle,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import {
  ordersApi,
  adminApi,
  boosterApplicationsApi,
  operationsApi,
} from '../../services/api'

interface ActionItem {
  label: string
  count: number
  loading: boolean
  icon: LucideIcon
  color: string
  bgColor: string
  borderColor: string
  link: string
  description: string
}

export default function CommandCenter() {
  const { data: pendingOrdersData, isLoading: ordersLoading } = useQuery({
    queryKey: ['admin-pending-orders'],
    queryFn: () => ordersApi.list({ status: 'pending' }),
    staleTime: 30_000,
  })
  const pendingOrdersCount: number = pendingOrdersData?.data?.orders?.length ?? 0

  const { data: earningsData, isLoading: earningsLoading } = useQuery({
    queryKey: ['admin-booster-earnings'],
    queryFn: () => adminApi.getBoosterEarnings(),
    staleTime: 30_000,
  })
  const unpaidBoostersCount: number = (
    earningsData?.data?.booster_totals ?? []
  ).filter((b: { total_unpaid: number }) => b.total_unpaid > 0).length

  const { data: appStatsData, isLoading: appsLoading } = useQuery({
    queryKey: ['admin-application-stats'],
    queryFn: () => boosterApplicationsApi.getStats(),
    staleTime: 30_000,
  })
  const pendingAppsCount: number = appStatsData?.data?.pending ?? 0

  const { data: slaActiveData, isLoading: slaLoading } = useQuery({
    queryKey: ['sla-active', 'warning,critical,breached'],
    queryFn: () => operationsApi.getActiveSLA({ status_filter: 'warning,critical,breached' }),
    staleTime: 30_000,
  })
  const slaOrders = slaActiveData?.data?.orders ?? []
  const slaAtRiskCount: number = slaOrders.length

  const actionItems: ActionItem[] = [
    {
      label: 'Pending Orders',
      count: pendingOrdersCount,
      loading: ordersLoading,
      icon: Package,
      color: 'text-yellow-400',
      bgColor: 'bg-yellow-400/10',
      borderColor: 'border-yellow-400/30',
      link: '/admin/orders',
      description: 'Orders awaiting confirmation',
    },
    {
      label: 'Unpaid Boosters',
      count: unpaidBoostersCount,
      loading: earningsLoading,
      icon: Wallet,
      color: 'text-red-400',
      bgColor: 'bg-red-400/10',
      borderColor: 'border-red-400/30',
      link: '/admin/payments/booster',
      description: 'Boosters with outstanding earnings',
    },
    {
      label: 'Open Applications',
      count: pendingAppsCount,
      loading: appsLoading,
      icon: FileText,
      color: 'text-blue-400',
      bgColor: 'bg-blue-400/10',
      borderColor: 'border-blue-400/30',
      link: '/admin/people/applications',
      description: 'Applications pending review',
    },
    {
      label: 'Orders at Risk',
      count: slaAtRiskCount,
      loading: slaLoading,
      icon: AlertTriangle,
      color: 'text-orange-400',
      bgColor: 'bg-orange-400/10',
      borderColor: 'border-orange-400/30',
      link: '/admin/orders',
      description: `${slaOrders.filter(o => o.sla_status === 'warning').length} warning, ${slaOrders.filter(o => o.sla_status === 'critical').length} critical, ${slaOrders.filter(o => o.sla_status === 'breached').length} breached`,
    },
  ]

  return (
    <div>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {actionItems.map((item) => (
          <Link
            key={item.label}
            to={item.link}
            className={`block ${item.bgColor} border ${item.borderColor} rounded-xl p-5 hover:scale-[1.02] transition-transform`}
          >
            <div className="flex items-start justify-between">
              <div className="flex items-center gap-3">
                <div className={`p-2 rounded-lg ${item.bgColor}`}>
                  <item.icon className={item.color} size={24} />
                </div>
                <div>
                  <div className="text-sm text-gray-400">{item.label}</div>
                  <div
                    className={`text-3xl font-bold ${item.count > 0 ? item.color : 'text-gray-500'}`}
                  >
                    {item.loading ? (
                      <div className="h-9 w-12 bg-wow-accent animate-pulse rounded" />
                    ) : (
                      item.count
                    )}
                  </div>
                </div>
              </div>
              <ArrowRight className="text-gray-600" size={20} />
            </div>
            <div className="mt-2 text-xs text-gray-500">
              {item.description}
            </div>
            {item.count === 0 && !item.loading && (
              <div className="mt-2 flex items-center gap-1 text-xs text-green-500/70">
                <CheckCircle size={12} />
                <span>All clear</span>
              </div>
            )}
          </Link>
        ))}
      </div>
    </div>
  )
}
